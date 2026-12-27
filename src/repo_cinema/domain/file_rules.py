"""Regras sobre os arquivos de um repositório. Só olha o caminho, nunca o disco."""

from enum import IntEnum
from pathlib import PurePosixPath


class Role(IntEnum):
    """Papel do arquivo. Quanto menor o número, mais cedo ele deve ser lido."""

    DOCS = 1
    MANIFEST = 2
    ENTRY_POINT = 3
    INPUT_LAYER = 4
    SOURCE = 5
    TEST = 6
    OTHER = 7


IMPORTANT_ROLES = frozenset(
    {Role.DOCS, Role.MANIFEST, Role.ENTRY_POINT, Role.INPUT_LAYER}
)

# pastas com dependências, resultado de build ou cache
IGNORED_DIRS = frozenset(
    {
        ".git",
        ".gradle",
        ".idea",
        ".next",
        ".nuxt",
        ".pytest_cache",
        ".ruff_cache",
        ".terraform",
        ".venv",
        ".vs",
        "__pycache__",
        "build",
        "coverage",
        "dist",
        "node_modules",
        "obj",
        "target",
        "vendor",
        "venv",
    }
)

# arquivos que costumam guardar senhas, chaves ou tokens
_SECRET_NAMES = frozenset(
    {
        ".envrc",
        ".git-credentials",
        ".htpasswd",
        ".netrc",
        ".npmrc",
        ".pypirc",
        "credentials.json",
        "id_dsa",
        "id_ecdsa",
        "id_ed25519",
        "id_rsa",
        "local.settings.json",
        "secrets.json",
        "secrets.yaml",
        "secrets.yml",
    }
)
_SECRET_SUFFIXES = frozenset(
    {".jks", ".key", ".keystore", ".p12", ".pem", ".pfx", ".tfstate", ".tfvars"}
)
_TEMPLATE_ENDINGS = (".example", ".sample", ".template")
# palavras que aparecem em chaves de conta de serviço (Google, Firebase, OAuth)
_SERVICE_KEY_WORDS = (
    "service-account",
    "service_account",
    "serviceaccount",
    "firebase-adminsdk",
    "client_secret",
)
# lista fechada: JSON, YAML, TOML, XML e Shell costumam guardar valores de ambiente
_SOURCE_SUFFIXES = frozenset(
    {".cs", ".go", ".java", ".js", ".jsx", ".kt", ".py", ".rs", ".ts", ".tsx"}
)
ENV_TEMPLATES = frozenset(
    {
        ".env.example",
        ".env.sample",
        ".env.template",
        "example.env",
        "sample.env",
        "template.env",
    }
)

# gerados por ferramentas: ocupam contexto e não explicam a arquitetura
_GENERATED_NAMES = frozenset(
    {
        "cargo.lock",
        "composer.lock",
        "gemfile.lock",
        "go.sum",
        "package-lock.json",
        "pnpm-lock.yaml",
        "poetry.lock",
        "uv.lock",
        "yarn.lock",
    }
)
_GENERATED_ENDINGS = (".min.css", ".min.js", ".map")

_BINARY_SUFFIXES = frozenset(
    {
        ".7z", ".bin", ".bmp", ".class", ".dll", ".doc", ".docx", ".eot", ".exe",
        ".gif", ".gz", ".ico", ".jar", ".jpeg", ".jpg", ".mov", ".mp3", ".mp4",
        ".otf", ".pdf", ".png", ".pyc", ".so", ".tar", ".ttf", ".wav", ".webm",
        ".webp", ".woff", ".woff2", ".xls", ".xlsx", ".zip",
    }
)  # fmt: skip

_LANGUAGES = {
    ".c": "C",
    ".cpp": "C++",
    ".cs": "C#",
    ".css": "CSS",
    ".go": "Go",
    ".html": "HTML",
    ".java": "Java",
    ".js": "JavaScript",
    ".json": "JSON",
    ".jsx": "JavaScript",
    ".kt": "Kotlin",
    ".md": "Markdown",
    ".php": "PHP",
    ".py": "Python",
    ".rb": "Ruby",
    ".rs": "Rust",
    ".scala": "Scala",
    ".sh": "Shell",
    ".sql": "SQL",
    ".swift": "Swift",
    ".tf": "Terraform",
    ".toml": "TOML",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".vue": "Vue",
    ".xml": "XML",
    ".yaml": "YAML",
    ".yml": "YAML",
}
CODE_LANGUAGES = frozenset(_LANGUAGES.values()) - {
    "JSON",
    "Markdown",
    "TOML",
    "XML",
    "YAML",
}

_MANIFEST_NAMES = frozenset(
    {
        "build.gradle",
        "build.gradle.kts",
        "cargo.toml",
        "compose.yaml",
        "compose.yml",
        "composer.json",
        "docker-compose.yaml",
        "docker-compose.yml",
        "dockerfile",
        "gemfile",
        "go.mod",
        "package.json",
        "pom.xml",
        "pyproject.toml",
        "requirements.txt",
    }
)
_MANIFEST_SUFFIXES = frozenset({".csproj", ".sln"})

_ENTRY_NAMES = frozenset(
    {
        "__main__.py",
        "app.js",
        "app.py",
        "app.ts",
        "app.tsx",
        "asgi.py",
        "main.go",
        "main.js",
        "main.py",
        "main.rs",
        "main.ts",
        "main.tsx",
        "manage.py",
        "program.cs",
        "server.js",
        "server.py",
        "server.ts",
        "startup.cs",
        "wsgi.py",
    }
)
# index.* fundo na árvore costuma só reexportar módulos
_INDEX_NAMES = frozenset({"index.js", "index.ts", "index.tsx"})

# pastas por onde os pedidos costumam chegar
_INPUT_DIRS = frozenset(
    {
        "api",
        "consumers",
        "controllers",
        "endpoints",
        "handlers",
        "jobs",
        "listeners",
        "routers",
        "routes",
        "tools",
        "workers",
    }
)
_TEST_DIRS = frozenset({"__tests__", "spec", "test", "tests"})


def is_ignored_dir(name: str) -> bool:
    return name.lower() in IGNORED_DIRS


def is_env_template(name: str) -> bool:
    """Modelo de variáveis, sem valores reais: .env.example, sample.env..."""
    name = name.lower()

    return name in ENV_TEMPLATES or (
        ".env" in name and name.endswith(_TEMPLATE_ENDINGS)
    )


def is_secret(path: PurePosixPath) -> bool:
    name = path.name.lower()

    if is_env_template(name):
        return False

    # .env, .envrc, prod.env, config/app.env
    if name.startswith(".env") or name.endswith(".env"):
        return True

    # prod.env.json e config.env.sh são segredo; load.env.ts é código e fica
    if ".env." in name and path.suffix.lower() not in _SOURCE_SUFFIXES:
        return True

    # terraform.tfstate e terraform.tfstate.backup
    if ".tfstate" in name:
        return True

    if path.suffix.lower() == ".json" and any(
        word in name for word in _SERVICE_KEY_WORDS
    ):
        return True

    if path.as_posix().lower().endswith(".aws/credentials"):
        return True

    return name in _SECRET_NAMES or path.suffix.lower() in _SECRET_SUFFIXES


def should_include(path: PurePosixPath) -> bool:
    """Diz se o arquivo entra no mapa e pode ser lido."""
    name = path.name.lower()

    if any(is_ignored_dir(part) for part in path.parts[:-1]):
        return False

    if is_secret(path) or name in _GENERATED_NAMES:
        return False

    return not (
        name.endswith(_GENERATED_ENDINGS) or path.suffix.lower() in _BINARY_SUFFIXES
    )


def language_of(path: PurePosixPath) -> str:
    return _LANGUAGES.get(path.suffix.lower(), "Outros")


def role_of(path: PurePosixPath) -> Role:
    """Estima a importância do arquivo pelo nome e pela pasta."""
    name = path.name.lower()
    folders = {part.lower() for part in path.parts[:-1]}
    is_code = language_of(path) in CODE_LANGUAGES

    if name.startswith("readme"):
        return Role.DOCS

    if name in _MANIFEST_NAMES or path.suffix.lower() in _MANIFEST_SUFFIXES:
        return Role.MANIFEST

    if is_code and (folders & _TEST_DIRS or _is_test_name(path)):
        return Role.TEST

    # "components/Sidebar/Main.tsx" é uma peça de tela, não a entrada
    is_component = "components" in folders

    if not is_component and (
        name in _ENTRY_NAMES or (name in _INDEX_NAMES and len(path.parts) <= 2)
    ):
        return Role.ENTRY_POINT

    if path.name.endswith("Application.java"):
        return Role.ENTRY_POINT

    if is_code:
        return Role.INPUT_LAYER if folders & _INPUT_DIRS else Role.SOURCE

    return Role.OTHER


def _is_test_name(path: PurePosixPath) -> bool:
    stem = path.stem

    return (
        stem.lower().startswith("test_")
        or stem.lower().endswith(("_test", ".test", ".spec"))
        or (path.suffix in {".java", ".cs", ".kt"} and stem.endswith(("Test", "Tests")))
    )
