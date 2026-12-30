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


# casos que a revisão do código reproduziu: não podem voltar

CRATE = '[package]\nname = "app"\n'


def test_many_rust_globs_to_missing_modules_stay_fast(tmp_path):
    lines = "".join(f"pub use crate::a{i}::*;\n" for i in range(3000))
    started = time.monotonic()

    graph(tmp_path, {"Cargo.toml": CRATE, "src/lib.rs": lines})

    assert time.monotonic() - started < 10


@pytest.mark.parametrize(
    ("name", "text"),
    [
        ("Cargo.toml", CRATE + "bin = 5\n"),
        ("Cargo.toml", "bin = true\n" + CRATE),
        ("Cargo.toml", CRATE + "lib = 5\n"),
        ("Cargo.toml", CRATE + "[lib]\npath = 5\n"),
        ("Cargo.toml", "package = 5\n"),
        ("Cargo.toml", "[package]\nname = 5\n"),
        ("package.json", '{"name": 5}'),
        ("package.json", '{"name": "a", "exports": 5, "main": 5}'),
        ("package.json", '{"name": "a", "exports": {".": [5]}}'),
        ("tsconfig.json", '{"compilerOptions": 5, "extends": 5}'),
        ("tsconfig.json", '{"compilerOptions": {"paths": 5, "baseUrl": 5}}'),
        ("tsconfig.json", '{"compilerOptions": {"paths": {"a": 5}}}'),
        ("tsconfig.json", '{"extends": [5, {}]}'),
    ],
)
def test_wrong_types_in_manifests_do_not_break_the_reading(tmp_path, name, text):
    found = graph(tmp_path, {name: text, "a.py": "import b\n", "b.py": ""})

    assert found["a.py"] == {"b.py"}


@pytest.mark.parametrize(
    ("barrel", "line", "leaf", "use", "suffix"),
    [
        ("index.ts", 'export * from "./m{}"\n', "export const n{} = 1\n",
         'import {{ n49 }} from "./index"\n', "ts"),
        ("index.dart", "export 'm{}.dart';\n", "class N{} {{}}\n",
         "import 'index.dart';\nvar x = N49();\n", "dart"),
        ("__init__.py", "from .m{} import *\n", "def n{}():\n    pass\n",
         "from . import n49\n", "py"),
    ],
)  # fmt: skip
def test_large_barrels_reach_the_last_file(tmp_path, barrel, line, leaf, use, suffix):
    files = {f"pkg/m{i}.{suffix}": leaf.format(i) for i in range(50)}
    files[f"pkg/{barrel}"] = "".join(line.format(i) for i in range(50))
    files[f"pkg/use.{suffix}"] = use

    assert graph(tmp_path, files)[f"pkg/use.{suffix}"] == {f"pkg/m49.{suffix}"}


def test_exact_and_overlapping_aliases(tmp_path):
    found = graph(
        tmp_path,
        {
            "tsconfig.json": (
                '{"compilerOptions": {"paths": {"@app": ["./main.ts"],'
                ' "react": ["./shim.ts"], "a*a": ["./main.ts"]}}}'
            ),
            "main.ts": "",
            "shim.ts": "",
            "no.ts": 'import "@app/other"\nimport "react-dom"\nimport "a"\n',
            "yes.ts": 'import "@app"\n',
        },
    )

    assert "no.ts" not in found
    assert found["yes.ts"] == {"main.ts"}


@pytest.mark.parametrize(
    ("files", "written"),
    [
        (
            {"tsconfig.json": '{"compilerOptions": {"baseUrl": "src"}}'},
            "c/B",
        ),
        (
            {
                "tsconfig.json": '{"extends": ["./tsconfig.base.json"]}',
                "tsconfig.base.json": (
                    '{"compilerOptions": {"paths": {"~/*": ["./src/c/*"]}}}'
                ),
            },
            "~/B",
        ),
        (
            {
                "tsconfig.base.json": '{"compilerOptions": {"baseUrl": "./src"}}',
                "web/tsconfig.json": (
                    '{"extends": "../tsconfig.base.json",'
                    ' "compilerOptions": {"paths": {"~/*": ["c/*"]}}}'
                ),
            },
            "~/B",
        ),
        (
            {
                "src/package.json": (
                    '{"name": "@acme/ui", "exports": {"./*": "./c/*.ts"}}'
                )
            },
            "@acme/ui/B",
        ),
    ],
    ids=["baseUrl", "extends-list", "inherited-baseUrl", "exports-wildcard"],
)
def test_common_configuration_shapes(tmp_path, files, written):
    files |= {"src/c/B.ts": "", "web/page.ts": f'import "{written}"\n'}

    assert graph(tmp_path, files)["web/page.ts"] == {"src/c/B.ts"}


def test_php_require_follows_the_written_path(tmp_path):
    found = graph(
        tmp_path,
        {
            "config.php": "<?php\n",
            "a/config.php": "<?php\n",
            "a/b/config.php": "<?php\n",
            "a/b/x.php": "<?php require '../config.php';\n",
            "z/x.php": "<?php require __DIR__.'/../config.php';\n",
            "app/page.php": "<?php require 'views/top.php';\n",
            "application/views/top.php": "<?php\n",
            "lib/views/top.php": "<?php\n",
        },
    )

    assert found["a/b/x.php"] == {"a/config.php"}
    assert found["z/x.php"] == {"config.php"}
    # dois candidatos e nenhum é o caminho escrito: não se adivinha
    assert "app/page.php" not in found


def test_typescript_import_equals_require(tmp_path):
    found = graph(tmp_path, {"b.ts": "", "a.ts": 'import b = require("./b")\n'})

    assert found["a.ts"] == {"b.ts"}


def test_csharp_keeps_the_namespace_of_each_declaration(tmp_path):
    found = graph(
        tmp_path,
        {
            "two.cs": (
                "namespace A { class X {} }\nnamespace M { class W {} }\n"
                "namespace B { class Y {} }\n"
            ),
            "use.cs": "using A;\nclass U { X x; }\n",
        },
    )

    assert found["use.cs"] == {"two.cs"}


def test_go_declarations_with_several_names(tmp_path):
    found = graph(
        tmp_path,
        {
            "go.mod": "module m\n",
            "p/p.go": "package p\n",
            "p/vars.go": "package p\n\nvar A, B, C = 1, 2, 3\n",
            "p/consts.go": "package p\n\nconst (\n\tD, E, F = 1, 2, 3\n)\n",
            "use.go": 'package main\n\nimport "m/p"\n\nvar x = p.B + p.E\n',
        },
    )

    assert found["use.go"] == {"p/vars.go", "p/consts.go"}


def test_kotlin_top_level_property(tmp_path):
    found = graph(
        tmp_path,
        {
            "a/Limits.kt": "package a\n\nval FIRST = 0\nval LIMIT = 1\nval Z = 2\n",
            "b/Use.kt": "package b\n\nimport a.LIMIT\n\nval x = LIMIT\n",
        },
    )

    assert found["b/Use.kt"] == {"a/Limits.kt"}


def test_java_static_wildcard_import(tmp_path):
    found = graph(
        tmp_path,
        {
            "a/B.java": "package a;\nclass B { static void f() {} }\n",
            "c/C.java": (
                "package c;\nimport static a.B.*;\nclass C { void g() { f(); } }\n"
            ),
        },
    )

    assert found["c/C.java"] == {"a/B.java"}


def test_most_specific_exports_pattern_wins(tmp_path):
    found = graph(
        tmp_path,
        {
            "ui/package.json": (
                '{"name": "@a/ui", "exports":'
                ' {"./*": "./src/*.ts", "./icons/*": "./gen/*.ts"}}'
            ),
            "ui/src/icons/x.ts": "",
            "ui/gen/x.ts": "",
            "app.ts": 'import "@a/ui/icons/x"\n',
        },
    )

    assert found["app.ts"] == {"ui/gen/x.ts"}


@pytest.mark.parametrize(
    ("files", "user", "text"),
    [
        (
            {
                "ui/package.json": '{"name": "u", "exports": {'
                + ",".join(f'"./a{i}/*": "./*.ts"' for i in range(20_000))
                + "}}"
            },
            "app.ts",
            "".join(f'import "u/z{i}"\n' for i in range(20_000)),
        ),
        (
            {f"m{i}.ts": "export const x = 1\n" for i in range(400)}
            | {"index.ts": "".join(f'export * from "./m{i}"\n' for i in range(400))},
            "app.ts",
            "import {"
            + ",".join(f"z{i}" for i in range(20_000))
            + "} from './index'\n",
        ),
        (
            {f"p/m{i}.py": "x = 1\n" for i in range(400)}
            | {"p/__init__.py": "".join(f"from .m{i} import *\n" for i in range(400))},
            "app.py",
            "from p import " + ", ".join(f"z{i}" for i in range(20_000)) + "\n",
        ),
        (
            {f"m{i}.dart": "class A {}\n" for i in range(400)}
            | {"all.dart": "".join(f"export 'm{i}.dart';\n" for i in range(400))},
            "app.dart",
            "import 'all.dart';\n" + "".join(f"Z{i} v{i};\n" for i in range(20_000)),
        ),
    ],
    ids=["exports", "ts-barrel", "python-barrel", "dart-barrel"],
)
def test_many_unknown_names_stay_fast(tmp_path, files, user, text):
    started = time.monotonic()

    graph(tmp_path, files | {user: text})

    assert time.monotonic() - started < 10


@pytest.mark.parametrize("earlier_user", [False, True])
def test_long_pub_use_chain_does_not_depend_on_file_order(tmp_path, earlier_user):
    files = {
        "Cargo.toml": CRATE,
        "src/lib.rs": "".join(f"mod m{i};\n" for i in range(1, 8)),
        "src/m7.rs": "pub struct X;\n",
    }
    for i in range(1, 7):
        files[f"src/m{i}.rs"] = f"pub use crate::m{i + 1}::X;\n"
    if earlier_user:
        files["src/a_use.rs"] = "use crate::m1::X;\n"

    found = graph(tmp_path, files)

    assert found["src/m2.rs"] == {"src/m7.rs"}


@pytest.mark.parametrize(
    ("first", "second", "use"),
    [
        (
            ("Order.php", "<?php namespace App\\Models;\nclass Order {}\n"),
            ("Order/Line.php", "<?php namespace App\\Models\\Order;\nclass Line {}\n"),
            "<?php namespace App\\Models\\Order;\nclass Tax { Money $m; }\n",
        ),
        (
            ("B.java", "package a;\nclass B {}\n"),
            ("B/Line.java", "package a.B;\nclass Line {}\n"),
            "package a.B;\nclass Tax { Money m; }\n",
        ),
    ],
    ids=["php", "java"],
)
def test_class_named_like_the_namespace_is_not_linked(tmp_path, first, second, use):
    name = "Order/Tax.php" if use.startswith("<?php") else "B/Tax.java"

    found = graph(tmp_path, dict([first, second, (name, use)]))

    assert name not in found


@pytest.mark.parametrize(
    ("target", "user", "text"),
    [
        (
            ("A/B.cs", "namespace A;\nstatic class B { static void F() {} }\n"),
            "C.cs",
            "using static A.B;\nnamespace C;\nclass U { void G() { F(); } }\n",
        ),
        (
            ("a/O.kt", "package a\n\nobject O { fun f() = 1 }\n"),
            "c/U.kt",
            "package c\n\nimport a.O.*\n\nval x = f()\n",
        ),
    ],
    ids=["using-static", "kotlin-object"],
)
def test_members_of_an_imported_type_still_link(tmp_path, target, user, text):
    found = graph(tmp_path, dict([target, (user, text)]))

    assert found[user] == {target[0]}


def test_csharp_type_without_namespace_is_visible_everywhere(tmp_path):
    found = graph(
        tmp_path,
        {
            "Player.cs": "public class Player {}\n",
            "Use.cs": "namespace G { class U { Player p; } }\n",
        },
    )

    assert found["Use.cs"] == {"Player.cs"}


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("__DIR__.'/config.php'", "a/pub/config.php"),
        ("dirname(__FILE__).'/config.php'", "a/pub/config.php"),
        ("dirname(__DIR__).'/config.php'", "a/config.php"),
        ("(dirname(__DIR__, 2) . '/config.php')", "config.php"),
        ("dirname(dirname(__FILE__)).'/config.php'", "a/config.php"),
        ("__DIR__.'/missing/config.php'", None),
        ("$root.'/config.php'", None),
        ("ROOT . '/config.php'", None),
    ],
)
def test_php_require_reads_what_comes_before_the_text(tmp_path, expression, expected):
    found = graph(
        tmp_path,
        {
            "config.php": "<?php\n",
            "a/config.php": "<?php\n",
            "a/pub/config.php": "<?php\n",
            "a/pub/x.php": f"<?php require {expression};\n",
        },
    )

    assert found.get("a/pub/x.php") == ({expected} if expected else None)


@pytest.mark.parametrize(
    "definition", ["class Box[T]:\n    pass", "def Box[T](x):\n    pass"]
)
def test_python_generics_are_declarations(tmp_path, definition):
    found = graph(
        tmp_path,
        {
            "p/__init__.py": 'from .m import *\nCONFIG["Box"] = 1\n',
            "p/m.py": definition + "\n",
            "use.py": "from p import Box\n",
        },
    )

    assert found["use.py"] == {"p/m.py"}


def test_first_pub_use_of_a_repeated_name_wins(tmp_path):
    found = graph(
        tmp_path,
        {
            "Cargo.toml": CRATE,
            "src/lib.rs": "mod a;\nmod b;\nmod c;\nmod user;\n",
            "src/a.rs": "pub struct X;\n",
            "src/b.rs": "pub fn derive() {}\n",
            # o tipo e o macro com o mesmo nome, como no axum
            "src/c.rs": "pub use crate::a::X;\npub use crate::b::X;\n",
            "src/user.rs": "use crate::c::X;\n",
        },
    )

    assert "src/a.rs" in found["src/user.rs"]
    assert "src/b.rs" not in found["src/user.rs"]


# terceira rodada: repasse explícito vence o "*"


@pytest.mark.parametrize(
    ("files", "user", "expected"),
    [
        (
            {
                "index.ts": 'export * from "./other"\nexport { X } from "./mid"\n',
                "mid.ts": 'export * from "./real"\n',
                "real.ts": "export class X {}\n",
                "other.ts": "export class X {}\n",
                "app.ts": 'import { X } from "./index"\n',
            },
            "app.ts",
            "real.ts",
        ),
        (
            {
                "p/__init__.py": "from .other import *\nfrom .mid import X\n",
                "p/mid.py": "from .real import *\n",
                "p/real.py": "class X:\n    pass\n",
                "p/other.py": "class X:\n    pass\n",
                "app.py": "from p import X\n",
            },
            "app.py",
            "p/real.py",
        ),
        (
            {
                "Cargo.toml": CRATE,
                "src/lib.rs": "mod c;\nmod mid;\nmod real;\nmod other;\nmod user;\n",
                "src/c.rs": "pub use crate::other::*;\npub use crate::mid::X;\n",
                "src/mid.rs": "pub use crate::real::*;\n",
                "src/real.rs": "pub struct X;\n",
                "src/other.rs": "pub struct X;\n",
                "src/user.rs": "use crate::c::X;\n",
            },
            "src/user.rs",
            "src/real.rs",
        ),
        (
            # a origem escrita vale mais que o "*", mesmo sem achar a definição
            {
                "index.ts": 'export * from "./other"\nexport { X } from "./real"\n',
                "real.ts": "export default 1\n",
                "other.ts": "export class X {}\n",
                "app.ts": 'import { X } from "./index"\n',
            },
            "app.ts",
            "real.ts",
        ),
    ],
    ids=["ts", "python", "rust", "written-origin"],
)
def test_explicit_reexport_wins_over_star(tmp_path, files, user, expected):
    found = graph(tmp_path, files)

    assert expected in found[user]
    assert not any("other" in target for target in found[user])


def test_two_aliases_of_the_same_name_are_both_followed(tmp_path):
    found = graph(
        tmp_path,
        {
            "index.ts": 'export { X as A } from "./m"\nexport * from "./n"\n',
            "n.ts": 'export { X as B } from "./m"\n',
            "m.ts": 'export * from "./real"\n',
            "real.ts": "export class X {}\n",
            "app.ts": 'import { B } from "./index"\nimport { A } from "./index"\n',
        },
    )

    assert found["app.ts"] == {"real.ts"}


def test_reexports_that_point_to_each_other_stay_fast(tmp_path):
    size = 150
    files = {
        f"m{i}.ts": "".join(
            f'export * from "./m{j}"\nexport {{ a{j} as b{j} }} from "./m{j}"\n'
            for j in range(size)
        )
        + f'import {{ z }} from "./m{(i + 1) % size}"\n'
        for i in range(size)
    }
    started = time.monotonic()

    graph(tmp_path, files)

    assert time.monotonic() - started < 20


@pytest.mark.parametrize(
    "expression",
    [
        "__DIR__ . DIRECTORY_SEPARATOR . 'config.php'",
        "(__DIR__.DIRECTORY_SEPARATOR.'config.php')",
    ],
)
def test_php_require_with_directory_separator(tmp_path, expression):
    found = graph(
        tmp_path,
        {
            "config.php": "<?php\n",
            "a/config.php": "<?php\n",
            "a/x.php": f"<?php require {expression};\n",
        },
    )

    assert found["a/x.php"] == {"a/config.php"}


def test_php_require_with_many_spaces_stays_fast(tmp_path):
    line = "require" + " " * 480 + "$x;\n"
    started = time.monotonic()

    graph(tmp_path, {"x.php": "<?php\n" + line * 4000})

    assert time.monotonic() - started < 10


@pytest.mark.parametrize(
    ("files", "user", "expected"),
    [
        (
            {
                "A.cs": "namespace G.H;\npublic class Log {}\n",
                "B.cs": "namespace G;\npublic class Log {}\n",
                "C.cs": "public class Log {}\n",
                "Use.cs": "namespace G.H;\nclass U { Log l; }\n",
            },
            "Use.cs",
            "A.cs",
        ),
        (
            {
                "B.cs": "namespace G;\npublic class Log {}\n",
                "C.cs": "public class Log {}\n",
                "Use.cs": "namespace G.H;\nclass U { Log l; }\n",
            },
            "Use.cs",
            "B.cs",
        ),
        (
            {
                "C.cs": "public class Log {}\n",
                "L.cs": "namespace Lib;\npublic class Log {}\n",
                "Use.cs": "using Lib;\nnamespace G;\nclass U { Log l; }\n",
            },
            "Use.cs",
            "C.cs",
        ),
        (
            {
                "a/Log.java": "package a;\npublic class Log {}\n",
                "lib/Log.java": "package lib;\npublic class Log {}\n",
                "a/Use.java": "package a;\nimport lib.*;\nclass U { Log l; }\n",
            },
            "a/Use.java",
            "a/Log.java",
        ),
    ],
    ids=["own", "parent", "global", "java-package"],
)
def test_nearest_namespace_wins(tmp_path, files, user, expected):
    found = graph(tmp_path, files)

    assert found[user] == {expected}


def test_many_crates_stay_fast(tmp_path):
    files = {}
    for i in range(500):
        files[f"c{i}/Cargo.toml"] = f'[package]\nname = "c{i}"\n'
        files[f"c{i}/src/lib.rs"] = "pub struct T;\n"
    files["c499/src/u.rs"] = "".join(f"use crate::T{k};\n" for k in range(10_000))
    started = time.monotonic()

    found = graph(tmp_path, files)

    assert time.monotonic() - started < 10
    assert found["c499/src/u.rs"] == {"c499/src/lib.rs"}
