"""Fatos tirados do texto dos arquivos, sem IA. São funções puras e aproximadas."""

import json
import re
import tomllib
from collections import defaultdict
from collections.abc import Iterable
from pathlib import PurePosixPath

from repo_cinema.domain import file_rules

_JS_SUFFIXES = (".ts", ".tsx", ".js", ".jsx")

# o texto vem de repositórios não confiáveis: nenhuma expressão pode ter dois trechos
# seguidos disputando os mesmos caracteres, nem procurar sem limite
_PY_FROM = re.compile(
    r"^[ \t]*from[ \t]+(\.+(?:\w[\w.]*)?|\w[\w.]*)[ \t]+import[ \t]+"
    r"(\([^)]{0,5000}\)|[^\n]+)",
    re.MULTILINE,
)
_PY_IMPORT = re.compile(
    r"^[ \t]*import[ \t]+([\w.]+(?:[ \t]*,[ \t]*[\w.]+)*)", re.MULTILINE
)
_JS_IMPORT = re.compile(
    r"""(?:\bfrom|\bimport|\brequire\()[ \t]*(?:\([ \t]*)?["']([^"'\n]{1,500})["']"""
)
_JAVA_IMPORT = re.compile(
    r"^[ \t]*import[ \t]+(?:static[ \t]+)?([\w.]+)[ \t]*;", re.MULTILINE
)

_ENV_PATTERNS = (
    re.compile(
        r"""(?:environ(?:\.get)?[\[\(]|getenv\()[ \t]*["']([A-Z][A-Z0-9_]+)["']"""
    ),
    re.compile(r"(?:process|import\.meta)\.env\.([A-Z][A-Z0-9_]+)"),
    re.compile(
        r"""(?:System\.getenv|GetEnvironmentVariable|os\.Getenv|os\.LookupEnv)"""
        r'\([ \t]*"([A-Z][A-Z0-9_]+)"'
    ),
)
_COMPOSE_VARIABLE = re.compile(r"\$\{([A-Z][A-Z0-9_]+)")
_TEMPLATE_LINE = re.compile(
    r"^[ \t]*(?:export[ \t]+)?([A-Z][A-Z0-9_]+)[ \t]*=", re.MULTILINE
)

_TABLE_PATTERNS = {
    ".py": (
        re.compile(
            r"^[ \t]*class[ \t]+(\w+)\([^)]{0,500}\btable[ \t]*=[ \t]*True",
            re.MULTILINE,
        ),
        re.compile(r"""__tablename__[ \t]*=[ \t]*["'](\w+)["']"""),
    ),
    ".java": (re.compile(r"@Entity\b[\s\S]{0,200}?\bclass[ \t]+(\w+)"),),
    ".ts": (re.compile(r"@Entity\([^)]{0,500}\)\s*(?:export[ \t]+)?class[ \t]+(\w+)"),),
    ".cs": (re.compile(r"\bDbSet<(\w+)>"),),
    ".sql": (
        re.compile(
            r"\bCREATE[ \t]+TABLE[ \t]+(?:IF[ \t]+NOT[ \t]+EXISTS[ \t]+)?[\"`\[]?([\w.]+)",
            re.IGNORECASE,
        ),
    ),
    ".prisma": (re.compile(r"^[ \t]*model[ \t]+(\w+)[ \t]*\{", re.MULTILINE),),
}


class FileIndex:
    """Acha o arquivo do repositório que um import aponta."""

    def __init__(self, paths: Iterable[str]) -> None:
        self.paths = set(paths)
        self._by_name: dict[str, list[str]] = defaultdict(list)
        for path in self.paths:
            self._by_name[path.rsplit("/", 1)[-1]].append(path)

    def find_suffix(self, suffix: str, importer: str) -> str | None:
        matches = [
            path
            for path in self._by_name.get(suffix.rsplit("/", 1)[-1], [])
            if path == suffix or path.endswith("/" + suffix)
        ]
        # havendo mais de um, fica o mais perto de quem importa
        return max(
            sorted(matches), key=lambda p: _common_parts(p, importer), default=None
        )


def imports_of(path: str, text: str, index: FileIndex) -> set[str]:
    """Arquivos do próprio repositório que este arquivo importa."""
    suffix = PurePosixPath(path).suffix

    if suffix == ".py":
        found = _python_imports(path, text, index)
    elif suffix in _JS_SUFFIXES:
        found = {_javascript_target(path, m, index) for m in _JS_IMPORT.findall(text)}
    elif suffix == ".java":
        found = {
            index.find_suffix(name.replace(".", "/") + ".java", path)
            for name in _JAVA_IMPORT.findall(text)
        }
    else:
        return set()

    return {target for target in found if target and target != path}


def python_imported_names(text: str) -> dict[str, tuple[str, str | None]]:
    """Apelido usado no arquivo -> (módulo, nome importado dele)."""
    names: dict[str, tuple[str, str | None]] = {}

    for module, imported in _PY_FROM.findall(text):
        for item in re.sub(r"#[^\n]*", "", imported).strip("()").split(","):
            name, _, alias = item.strip().partition(" as ")
            if name.isidentifier():
                names[alias.strip() or name] = (module, name)

    for imported in _PY_IMPORT.findall(text):
        for module in imported.split(","):
            names[module.strip()] = (module.strip(), None)

    return names


def _python_imports(path: str, text: str, index: FileIndex) -> set[str | None]:
    modules: list[str] = []

    for module, names in _PY_FROM.findall(text):
        modules.append(module)
        # o comentário sai antes de separar por vírgula, senão some o nome seguinte
        names = re.sub(r"#[^\n]*", "", names)
        # "from pacote import modulo" também aponta para pacote/modulo.py
        for name in names.strip("()").split(","):
            word = name.split(" as ")[0].strip()
            if word.isidentifier():
                separator = "" if module.endswith(".") else "."
                modules.append(f"{module}{separator}{word}")

    for names in _PY_IMPORT.findall(text):
        modules.extend(name.strip() for name in names.split(","))

    return {python_target(path, module, index) for module in modules}


def python_target(path: str, module: str, index: FileIndex) -> str | None:
    dots = len(module) - len(module.lstrip("."))
    name = module.lstrip(".").replace(".", "/")

    if dots:
        parents = PurePosixPath(path).parents
        if dots > len(parents):
            return None
        base = (parents[dots - 1] / name).as_posix()
        candidates = (f"{base}.py", f"{base}/__init__.py")
        return next((c for c in candidates if c in index.paths), None)

    for candidate in (f"{name}.py", f"{name}/__init__.py"):
        if "/" in name:
            target = index.find_suffix(candidate, path)
        else:
            # um nome só ("logging") só vale ao lado do arquivo ou na raiz
            sibling = (PurePosixPath(path).parent / candidate).as_posix()
            target = next((c for c in (sibling, candidate) if c in index.paths), None)
        if target:
            return target

    return None


def _javascript_target(path: str, module: str, index: FileIndex) -> str | None:
    if module.startswith("."):
        parts: list[str] = list(PurePosixPath(path).parent.parts)
        for part in module.split("/"):
            if part == "..":
                if not parts:
                    return None
                parts.pop()
            elif part != ".":
                parts.append(part)
        base = "/".join(parts)
        exact = True
    elif module.startswith(("@/", "~/")):
        base = "src/" + module[2:]
        exact = False
    else:
        return None  # pacote externo

    names = [base] if base.endswith(_JS_SUFFIXES) else []
    if base.endswith((".js", ".jsx")):
        stem = base.rsplit(".", 1)[0]
        names += [f"{stem}.ts", f"{stem}.tsx"]
    names += [base + s for s in _JS_SUFFIXES] + [
        f"{base}/index{s}" for s in _JS_SUFFIXES
    ]

    for name in names:
        if exact and name in index.paths:
            return name
        if not exact and (target := index.find_suffix(name, path)):
            return target

    return None


def _common_parts(first: str, second: str) -> int:
    count = 0
    for a, b in zip(first.split("/"), second.split("/"), strict=False):
        if a != b:
            break
        count += 1
    return count


def tables_in(path: str, text: str) -> list[tuple[str, int]]:
    """Nome e linha das tabelas ou entidades declaradas no arquivo."""
    patterns = _TABLE_PATTERNS.get(PurePosixPath(path).suffix.lower(), ())

    return [
        (match.group(1), text.count("\n", 0, match.start(1)) + 1)
        for pattern in patterns
        for match in pattern.finditer(text)
    ]


def is_compose_file(path: str) -> bool:
    name = PurePosixPath(path).name.lower()
    return name.startswith(("compose", "docker-compose")) and name.endswith(
        (".yml", ".yaml")
    )


def env_names_in(path: str, text: str) -> set[str]:
    """Só os nomes das variáveis de ambiente, nunca os valores."""
    names = {name for pattern in _ENV_PATTERNS for name in pattern.findall(text)}
    lower = PurePosixPath(path).name.lower()

    if is_compose_file(path):
        names.update(_COMPOSE_VARIABLE.findall(text))
    if file_rules.is_env_template(lower):
        names.update(_TEMPLATE_LINE.findall(text))

    return names


# "api:" ou "api: &ancora"
_SERVICE_LINE = re.compile(r"""^["']?([\w.-]+)["']?:(?:[ \t]+&[\w.-]+)?$""")


def compose_services(text: str) -> list[dict]:
    """Lê os serviços de um compose pela indentação, sem um parser de YAML."""
    services: list[dict] = []
    current: dict | None = None
    inside = False
    indent = None
    section = ""
    section_level = 0

    for line in text.split("\n"):
        stripped = line.split(" #")[0].strip()
        if not stripped or stripped.startswith("#"):
            continue

        level = len(line) - len(line.lstrip())
        if level == 0:
            inside = stripped == "services:"
            current = None
            continue
        if not inside:
            continue

        indent = level if indent is None else indent

        if level == indent:
            # uma linha neste nível nunca é propriedade do serviço anterior
            match = _SERVICE_LINE.match(stripped)
            current = None
            section = ""
            if match:
                current = {
                    "name": match.group(1),
                    "image": None,
                    "ports": [],
                    "depends_on": [],
                }
                services.append(current)
            continue

        if current is None:
            continue

        key, _, value = stripped.partition(":")
        value = value.strip()

        if key == "image" and value:
            current["image"] = value.strip("\"'")
            section = ""
        elif key in ("ports", "depends_on"):
            section_level = level
            # forma em linha: depends_on: [db, cache]
            if value.startswith("[") and value.endswith("]"):
                items = (item.strip(" \"'") for item in value[1:-1].split(","))
                current[key] += [item for item in items if item]
                section = ""
            else:
                section = key
        elif section and level > section_level:
            item = stripped.removeprefix("- ").strip(" \"'")
            if section == "ports" and stripped.startswith("- "):
                current["ports"].append(item)
            # depends_on aceita lista ou mapa; no mapa, só o primeiro nível é nome
            elif section == "depends_on" and (
                stripped.startswith("- ") or level == section_level + indent
            ):
                current["depends_on"].append(item.rstrip(":"))
        else:
            section = ""

    return services


def manifest_dependencies(path: str, text: str) -> list[str]:
    """Nomes das bibliotecas declaradas, para mostrar as tecnologias usadas."""
    name = PurePosixPath(path).name.lower()

    if name == "package.json":
        try:
            data = json.loads(text)
            return sorted(
                {
                    *(data.get("dependencies") or {}),
                    *(data.get("devDependencies") or {}),
                }
            )
        except (ValueError, TypeError, AttributeError):
            return []
    if name == "pyproject.toml":
        try:
            data = tomllib.loads(text)
            dependencies = data.get("project", {}).get("dependencies", [])
            return [re.split(r"[\s<>=!~\[;]", item)[0] for item in dependencies]
        except (ValueError, TypeError, AttributeError):
            return []
    if name == "requirements.txt":
        return re.findall(r"^([A-Za-z][\w.-]*)", text, re.MULTILINE)
    if name == "pom.xml":
        return re.findall(
            r"<dependency>[\s\S]{0,1000}?<artifactId>([^<]{1,200})</artifactId>", text
        )
    if name.endswith(".csproj"):
        return re.findall(r'PackageReference\s+Include="([^"]+)"', text)

    return []
