import time

import pytest

from repo_cinema.domain import facts

PATHS = [
    "backend/app/main.py",
    "backend/app/core/config.py",
    "backend/app/api/deps.py",
    "backend/app/logging.py",
    "web/src/main.tsx",
    "web/src/hooks/useAuth.ts",
    "web/src/utils/index.ts",
]


def imports(path, text):
    return facts.imports_of(path, text, facts.FileIndex(PATHS))


def test_python_imports_point_to_repository_files():
    text = (
        "from app.core.config import settings\n"
        "from app.api import (\n    deps,\n)\n"
        "import logging\n"
        "import os\n"
    )

    assert imports("backend/app/main.py", text) == {
        "backend/app/core/config.py",
        "backend/app/api/deps.py",
        # "logging" está ao lado do arquivo que importa
        "backend/app/logging.py",
    }


def test_relative_and_aliased_javascript_imports():
    text = (
        'import { useAuth } from "./hooks/useAuth"\n'
        'import x from "@/utils"\n'
        'import React from "react"\n'
    )

    assert imports("web/src/main.tsx", text) == {
        "web/src/hooks/useAuth.ts",
        "web/src/utils/index.ts",
    }


def test_tables_with_line_numbers():
    python = (
        "class UserBase:\n    pass\n\nclass User(UserBase, table=True):\n    pass\n"
    )
    sql = 'CREATE TABLE IF NOT EXISTS "orders" (id int);'

    assert facts.tables_in("models.py", python) == [("User", 4)]
    assert facts.tables_in("schema.sql", sql) == [("orders", 1)]


def test_environment_variables_return_only_names():
    assert facts.env_names_in("a.py", 'os.getenv("DB_URL", "segredo")') == {"DB_URL"}
    assert facts.env_names_in("a.ts", "process.env.API_KEY") == {"API_KEY"}
    assert facts.env_names_in(".env.example", "TOKEN=abc123\n") == {"TOKEN"}
    assert facts.env_names_in("compose.yml", "x: ${SECRET_KEY?}") == {"SECRET_KEY"}


def test_compose_services():
    text = """services:
  db:
    image: postgres:18
    ports:
      - "5432:5432"
  api:
    image: app
    depends_on:
      db:
        condition: service_healthy
      cache:
        condition: service_started
volumes:
  data:
"""
    assert facts.compose_services(text) == [
        {
            "name": "db",
            "image": "postgres:18",
            "ports": ["5432:5432"],
            "depends_on": [],
        },
        {"name": "api", "image": "app", "ports": [], "depends_on": ["db", "cache"]},
    ]


def test_manifest_dependencies():
    pyproject = '[project]\ndependencies = ["fastapi[standard]>=1", "sqlmodel"]\n'

    assert facts.manifest_dependencies("pyproject.toml", pyproject) == [
        "fastapi",
        "sqlmodel",
    ]
    assert facts.manifest_dependencies("package.json", "[]") == []


def test_typescript_esm_import_with_js_extension():
    assert imports("web/src/main.tsx", 'import "./hooks/useAuth.js"\n') == {
        "web/src/hooks/useAuth.ts"
    }


def test_comments_inside_parentheses_do_not_hide_names():
    text = "from app.api import (\n    deps,  # um\n    missing,\n)\n"

    assert facts.python_imported_names(text).keys() == {"deps", "missing"}


@pytest.mark.parametrize(
    ("path", "line"),
    [
        ("a.py", "from " + "." * 200_000),
        ("a.py", "from" + " " * 200_000),
        ("a.py", "from a import (\n" * 20_000),
        ("a.ts", "import" + " " * 200_000),
        ("a.ts", "@Entity(" * 20_000),
        ("a.py", "class A(" * 20_000),
    ],
)
def test_hostile_text_does_not_freeze_the_analysis(path, line):
    start = time.perf_counter()

    imports(path, line)
    facts.tables_in(path, line)

    assert time.perf_counter() - start < 2


def test_compose_with_anchor_and_inline_lists():
    text = """services:
  db:
    image: postgres
  api: &api
    image: app
    depends_on: [db]
    ports: ['80:80', "443:443"]
  worker: {image: x}
    image: nao-pertence-a-ninguem
"""
    services = facts.compose_services(text)

    assert [s["name"] for s in services] == ["db", "api"]
    assert services[0]["image"] == "postgres"
    assert services[1]["depends_on"] == ["db"]
    assert services[1]["ports"] == ["80:80", "443:443"]


@pytest.mark.parametrize("path", ["sample.env", "template.env", "prod.env.example"])
def test_every_template_file_gives_variable_names(path):
    assert facts.env_names_in(path, "TOKEN=x\n") == {"TOKEN"}


def test_go_environment_variables():
    text = 'os.Getenv("A_URL"); os.LookupEnv("B_URL")'

    assert facts.env_names_in("a.go", text) == {"A_URL", "B_URL"}
