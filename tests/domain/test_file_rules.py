from pathlib import PurePosixPath

import pytest

from repo_cinema.domain.file_rules import Role, role_of, should_include


@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".ENV",
        "config/.env.production",
        "certs/server.pem",
        "id_rsa",
        "node_modules/lib/index.js",
        ".git/config",
        "logo.png",
        "package-lock.json",
        "static/app.min.js",
        "prod.env",
        "config/app.env",
        ".envrc",
        "terraform.tfstate.backup",
        ".aws/credentials",
        "service-account.json",
        "gcp-service-account.json",
        "serviceAccountKey.json",
        "my-project-firebase-adminsdk-abc.json",
        "client_secret_123.json",
        "prod.env.json",
        "config.env.yaml",
        "app.env.yml",
        "secrets.env.toml",
        "prod.env.sh",
        ".htpasswd",
    ],
)
def test_secrets_and_noise_are_left_out(path):
    assert not should_include(PurePosixPath(path))


@pytest.mark.parametrize(
    "path",
    [
        ".env.example",
        "example.env",
        "prod.env.example",
        "src/config/load.env.ts",
        "app/config.env.js",
        "src/app.py",
        "Dockerfile",
    ],
)
def test_project_files_are_included(path):
    assert should_include(PurePosixPath(path))


@pytest.mark.parametrize(
    ("path", "role"),
    [
        ("README.md", Role.DOCS),
        ("backend/pyproject.toml", Role.MANIFEST),
        ("src/main.py", Role.ENTRY_POINT),
        ("src/main.tsx", Role.ENTRY_POINT),
        ("src/components/Sidebar/Main.tsx", Role.SOURCE),
        ("src/index.ts", Role.ENTRY_POINT),
        ("src/a/b/index.ts", Role.SOURCE),
        ("src/routes/orders.py", Role.INPUT_LAYER),
        ("src/services/billing.py", Role.SOURCE),
        ("tests/routes/test_orders.py", Role.TEST),
        ("src/OrderServiceTest.java", Role.TEST),
        ("data/values.json", Role.OTHER),
    ],
)
def test_role_of_a_file(path, role):
    assert role_of(PurePosixPath(path)) == role
