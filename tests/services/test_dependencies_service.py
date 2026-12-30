import time
from pathlib import Path

import pytest

from repo_cinema.services import dependencies, repository


def graph(tmp_path: Path, files: dict[str, str]) -> dict[str, set[str]]:
    for name, text in files.items():
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
    project = repository.Project(project_id="p", name="p", slug="p", path=tmp_path)
    return dependencies.graph_of(project)


def test_go_links_to_the_file_that_declares_what_is_used(tmp_path):
    found = graph(
        tmp_path,
        {
            "go.mod": "module example.com/shop\n",
            "cmd/main.go": (
                'package main\n\nimport (\n\t"fmt"\n'
                '\tst "example.com/shop/store"\n)\n\n'
                "func main() { fmt.Println(st.NewStore(), helper()) }\n"
            ),
            "cmd/helper.go": "package main\n\nfunc helper() int { return 1 }\n",
            "store/store.go": "package store\n\ntype Store struct{}\n",
            "store/new.go": "package store\n\nfunc NewStore() Store { return Store{} }\n",
            "store/other.go": "package store\n\nfunc Unused() {}\n",
        },
    )

    assert found["cmd/main.go"] == {"cmd/helper.go", "store/new.go"}


def test_go_module_inside_another_module(tmp_path):
    found = graph(
        tmp_path,
        {
            "go.mod": "module example.com/shop\n",
            "lib/go.mod": "module example.com/shop/lib\n",
            "lib/log/log.go": "package log\n\nfunc Info() {}\n",
            "api/api.go": (
                'package api\n\nimport "example.com/shop/lib/log"\n\n'
                "func Run() { log.Info() }\n"
            ),
        },
    )

    assert found["api/api.go"] == {"lib/log/log.go"}


def test_csharp_uses_namespaces_and_global_usings(tmp_path):
    found = graph(
        tmp_path,
        {
            "Domain/Item.cs": "namespace Shop.Domain;\npublic class Item {}\n",
            "Other/Item.cs": "namespace Shop.Other;\npublic class Item {}\n",
            "App/IStore.cs": "namespace Shop.App;\npublic interface IStore {}\n",
            "App/Usings.cs": "global using Shop.Domain;\n",
            "App/Create.cs": (
                "namespace Shop.App;\n"
                "public class Create { IStore store; Item Make() => new Item(); }\n"
            ),
        },
    )

    assert found["App/Create.cs"] == {"App/IStore.cs", "Domain/Item.cs"}


def test_java_and_kotlin_share_packages(tmp_path):
    found = graph(
        tmp_path,
        {
            "a/shop/Price.java": "package shop;\npublic class Price {}\n",
            "a/shop/data/Repo.kt": "package shop.data\n\ninterface Repo\n",
            "a/shop/util/Text.kt": "package shop.util\n\nfun shout() = 1\n",
            "a/shop/App.kt": (
                "package shop\n\nimport shop.data.Repo\nimport shop.util.*\n\n"
                "class App(val repo: Repo) { val p = Price(); val s = shout() }\n"
            ),
        },
    )

    assert found["a/shop/App.kt"] == {
        "a/shop/Price.java",
        "a/shop/data/Repo.kt",
        "a/shop/util/Text.kt",
    }


def test_php_use_same_namespace_and_require(tmp_path):
    found = graph(
        tmp_path,
        {
            "app/Models/User.php": "<?php namespace App\\Models;\nclass User {}\n",
            "app/Models/Tag.php": "<?php namespace App\\Models;\nclass Tag {}\n",
            "app/Http/Base.php": "<?php namespace App\\Http;\nclass Base {}\n",
            "app/helpers.php": "<?php\nfunction money() {}\n",
            "app/Http/Users.php": (
                "<?php namespace App\\Http;\n"
                "use App\\Models\\{User, Tag as Label};\n"
                "require __DIR__.'/../helpers.php';\n"
                "class Users extends Base { function f(User $u) { new Label(); } }\n"
            ),
        },
    )

    assert found["app/Http/Users.php"] == {
        "app/Models/User.php",
        "app/Models/Tag.php",
        "app/Http/Base.php",
        "app/helpers.php",
    }


def test_rust_modules_and_workspace_crates_but_not_test_modules(tmp_path):
    found = graph(
        tmp_path,
        {
            "Cargo.toml": '[workspace]\nmembers = ["core", "text-utils"]\n',
            "core/Cargo.toml": '[package]\nname = "core"\n',
            "core/src/lib.rs": "pub mod search;\nmod config;\n",
            "core/src/config.rs": "pub struct Config;\n",
            "core/src/search.rs": (
                "use crate::config::Config;\nuse text_utils::{trim, Other};\n\n"
                "#[cfg(test)]\nmod tests {\n    use fixtures::sample;\n}\n"
            ),
            "text-utils/Cargo.toml": '[package]\nname = "text-utils"\n',
            "text-utils/src/lib.rs": "pub fn trim() {}\n",
            "fixtures/Cargo.toml": '[package]\nname = "fixtures"\n',
            "fixtures/src/lib.rs": "pub fn sample() {}\n",
        },
    )

    assert found["core/src/lib.rs"] == {"core/src/search.rs", "core/src/config.rs"}
    assert found["core/src/search.rs"] == {
        "core/src/config.rs",
        "text-utils/src/lib.rs",
    }


def test_ruby_constants_associations_and_require(tmp_path):
    found = graph(
        tmp_path,
        {
            "app/models/user.rb": "class User < Base\n  has_many :comments\nend\n",
            "app/models/comment.rb": "class Comment < Base\nend\n",
            "app/models/base.rb": "class Base\nend\n",
            "lib/slug.rb": "module Slug\n  def self.call; end\nend\n",
            "app/controllers/users.rb": (
                "require 'slug'\nrequire_relative '../models/base'\n"
                "class Users\n  def show = User.find(1)\nend\n"
            ),
        },
    )

    assert found["app/models/user.rb"] == {
        "app/models/base.rb",
        "app/models/comment.rb",
    }
    assert found["app/controllers/users.rb"] == {
        "lib/slug.rb",
        "app/models/base.rb",
        "app/models/user.rb",
    }


def test_tsconfig_aliases_and_workspace_packages(tmp_path):
    found = graph(
        tmp_path,
        {
            "tsconfig.base.json": (
                '{\n  // comentário\n  "compilerOptions": {\n'
                '    "paths": { "#lib/*": ["./shared/*"], },\n  },\n}\n'
            ),
            "web/tsconfig.json": '{ "extends": "../tsconfig.base.json" }',
            "web/page.ts": (
                'import a from "#lib/date"\nimport b from "@acme/ui"\n'
                'import c from "@acme/ui/theme"\nimport d from "@acme/auth/env"\n'
                'import e from "react"\n'
            ),
            "shared/date.ts": "export default 1\n",
            "packages/ui/package.json": (
                '{"name": "@acme/ui", "exports": {".": "./src/index.ts",'
                ' "./theme": {"types": "./src/theme.tsx"}}}'
            ),
            "packages/ui/src/index.ts": "export default 1\n",
            "packages/ui/src/theme.tsx": "export default 1\n",
            "packages/auth/package.json": '{"name": "@acme/auth"}',
            "packages/auth/env.ts": "export default 1\n",
        },
    )

    assert found["web/page.ts"] == {
        "shared/date.ts",
        "packages/ui/src/index.ts",
        "packages/ui/src/theme.tsx",
        "packages/auth/env.ts",
    }


@pytest.mark.parametrize(
    ("name", "text"),
    [
        # aninhamento enorme: andar pela árvore tem que continuar linear
        ("deep.go", "package a\nvar x = " + "f(" * 100_000 + ")" * 100_000),
        ("deep.cs", "class A { object x = " + "f(" * 100_000 + ")" * 100_000 + "; }"),
        ("tsconfig.json", "/*" * 300_000),
        ("jsconfig.json", '"\\' * 300_000),
        (
            "many.cs",
            "".join(f"using N{i};\nclass C{i} : T{i} {{}}\n" for i in range(5000)),
        ),
        ("many.go", "package a\n" + "var x = y.Z\n" * 50_000),
    ],
)
def test_hostile_files_do_not_hang_the_reading(tmp_path, name, text):
    started = time.monotonic()

    graph(tmp_path, {name: text})

    assert time.monotonic() - started < 20


def test_go_method_call_links_only_when_one_file_has_the_method(tmp_path):
    found = graph(
        tmp_path,
        {
            "go.mod": "module m\n",
            "hour/type.go": "package hour\n\ntype Hour struct{}\n",
            "hour/make.go": "package hour\n\nfunc (h *Hour) Reserve() {}\n",
            "app/app.go": (
                'package app\n\nimport "m/hour"\n\n'
                "func Run(h *hour.Hour) { h.Reserve(); h.String() }\n"
            ),
        },
    )

    assert found["app/app.go"] == {"hour/type.go", "hour/make.go"}


def test_csharp_extension_method_links_the_file_that_declares_it(tmp_path):
    found = graph(
        tmp_path,
        {
            "Infra/Setup.cs": (
                "namespace Shop.Infra;\npublic static class Setup {\n"
                "  public static void AddStores(this Builder b) {}\n}\n"
            ),
            "Web/Program.cs": "var builder = Make();\nbuilder.AddStores();\n",
        },
    )

    assert found["Web/Program.cs"] == {"Infra/Setup.cs"}


def test_csharp_nested_types_do_not_link_every_feature(tmp_path):
    feature = "namespace S;\npublic class {0} {{ public class Command {{}} }}\n"
    found = graph(
        tmp_path,
        {
            "Create.cs": feature.format("Create"),
            "Delete.cs": feature.format("Delete"),
            "Page.cs": "namespace S;\npublic class Page { Command c; }\n",
        },
    )

    assert "Page.cs" not in found


def test_laravel_and_rails_routes_reach_the_controllers(tmp_path):
    found = graph(
        tmp_path,
        {
            "routes/api.php": ("<?php\nRoute::get('users', 'UserController@index');\n"),
            "app/Http/Controllers/UserController.php": (
                "<?php namespace App\\Http\\Controllers;\nclass UserController {}\n"
            ),
            "config/routes.rb": (
                "draw do\n  resource :user\n  get 'feed' => 'articles#feed'\nend\n"
            ),
            "app/controllers/users_controller.rb": "class UsersController\nend\n",
            "app/controllers/articles_controller.rb": (
                "class ArticlesController\nend\n"
            ),
        },
    )

    assert found["routes/api.php"] == {"app/Http/Controllers/UserController.php"}
    assert found["config/routes.rb"] == {
        "app/controllers/users_controller.rb",
        "app/controllers/articles_controller.rb",
    }


def test_reexports_lead_to_the_file_that_defines_the_name(tmp_path):
    found = graph(
        tmp_path,
        {
            "web/index.ts": (
                'export * from "./a"\nexport { b as c } from "./b"\n'
                "export const own = 1\n"
            ),
            "web/a.ts": "export function a() {}\n",
            "web/b.ts": "export const b = 1\n",
            "web/one.ts": 'import { a, c } from "./index"\n',
            "web/two.ts": 'import { own } from "./index"\n',
            "web/text.ts": "const hint = \"import x from './a'\"\n",
            "Cargo.toml": '[package]\nname = "app"\n',
            "src/lib.rs": "mod glob;\npub use crate::glob::Glob;\n",
            "src/glob.rs": "pub struct Glob;\n",
            "src/user.rs": "use crate::Glob;\n",
        },
    )

    assert found["web/one.ts"] == {"web/a.ts", "web/b.ts"}
    assert found["web/two.ts"] == {"web/index.ts"}
    assert "web/text.ts" not in found
    assert found["src/user.rs"] == {"src/glob.rs"}


def test_dart_packages_reexports_and_parts(tmp_path):
    found = graph(
        tmp_path,
        {
            "pubspec.yaml": "name: shop\n",
            "lib/common.dart": "export 'styles.dart';\n",
            "lib/styles.dart": "final styles = Object();\n",
            "lib/money.dart": "class Money {}\n",
            "lib/page.dart": (
                "import 'package:shop/common.dart';\nimport 'money.dart';\n"
                "part 'page_body.dart';\n"
            ),
            "lib/page_body.dart": (
                "part of 'page.dart';\nvoid show() { print(styles); Money(); }\n"
            ),
        },
    )

    assert found["lib/page_body.dart"] == {"lib/styles.dart", "lib/money.dart"}


def test_swift_types_are_seen_inside_the_module_and_through_imports(tmp_path):
    found = graph(
        tmp_path,
        {
            "Sources/Models/Tag.swift": "public struct Tag {}\n",
            "Sources/Models/List.swift": "struct List { let tags: [Tag] }\n",
            "Sources/App/Home.swift": "import Models\nstruct Home { let t = Tag() }\n",
            "Sources/App/Own.swift": "struct Own { struct Tag {}; let t: Tag }\n",
        },
    )

    assert found["Sources/Models/List.swift"] == {"Sources/Models/Tag.swift"}
    assert found["Sources/App/Home.swift"] == {"Sources/Models/Tag.swift"}
    assert "Sources/App/Own.swift" not in found


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("deep.ts", "const x = " + "f(" * 100_000 + ")" * 100_000),
        ("deep.dart", "var x = " + "f(" * 100_000 + ")" * 100_000 + ";"),
        ("deep.swift", "let x = " + "f(" * 100_000 + ")" * 100_000),
        ("many.ts", "".join(f'export * from "./m{i}"\n' for i in range(5000))),
        ("many.rs", "".join(f"pub use crate::a{i}::*;\n" for i in range(5000))),
        ("routes.rb", "resources " + ":a, " * 50_000 + ":b\n"),
    ],
)
def test_hostile_code_in_the_new_readers(tmp_path, name, text):
    started = time.monotonic()

    graph(tmp_path, {name: text})

    assert time.monotonic() - started < 20


def test_python_package_reexports_lead_to_the_defining_module(tmp_path):
    found = graph(
        tmp_path,
        {
            "shop/__init__.py": (
                "from .models import User as Person\nfrom .money import *\n"
                "VERSION = 1\n"
            ),
            "shop/models.py": "class User:\n    pass\n",
            "shop/money.py": "def total():\n    return 0\n",
            "shop/cli.py": "",
            "a.py": "from shop import Person, total\n",
            "b.py": "from shop import VERSION\n",
            "c.py": "from shop import cli\n",
        },
    )

    assert found["a.py"] == {"shop/models.py", "shop/money.py"}
    assert found["b.py"] == {"shop/__init__.py"}
    assert found["c.py"] == {"shop/cli.py"}
