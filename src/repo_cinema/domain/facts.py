"""Fatos tirados do texto dos arquivos, sem IA. São funções puras e aproximadas."""

import json
import re
import tomllib
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import PurePosixPath

from repo_cinema.domain import file_rules, import_graph, js_modules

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

_PY_STAR = re.compile(
    r"^[ \t]*from[ \t]+(\.+(?:\w[\w.]*)?|\w[\w.]*)[ \t]+import[ \t]+\*", re.MULTILINE
)
_PY_DECLARATION = re.compile(
    r"^(?:(?:async[ \t]+)?def[ \t]+|class[ \t]+)?(\w+)(?=[ \t]*[(:=])",
    re.MULTILINE,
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

    def __init__(
        self,
        paths: Iterable[str],
        aliases: Iterable[js_modules.Alias] = (),
        packages: dict[str, tuple[str, dict[str, str]]] | None = None,
    ) -> None:
        self.paths = set(paths)
        # o apelido do tsconfig mais fundo, e o padrão mais longo, valem primeiro
        self.aliases = sorted(aliases, key=lambda a: (-len(a.scope), -len(a.prefix)))
        # nome do pacote -> (pasta, entradas)
        self.packages = packages or {}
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


_GO_MODULE = re.compile(r"^module[ \t]+\"?([^\s\"]+)", re.MULTILINE)


_PUBSPEC_NAME = re.compile(r"^name:[ \t]*[\"']?(\w+)", re.MULTILINE)


def dart_package(text: str) -> str | None:
    found = _PUBSPEC_NAME.search(text)
    return found[1] if found else None


def go_module(text: str) -> str | None:
    found = _GO_MODULE.search(text)
    return found[1] if found else None


def rust_crates(folder: str, text: str, paths: Iterable[str]) -> dict[str, str]:
    """Nome de cada crate do Cargo.toml -> arquivo raiz."""
    try:
        data = tomllib.loads(text)
    except (tomllib.TOMLDecodeError, RecursionError):
        return {}

    package = data.get("package")
    name = package.get("name") if isinstance(package, dict) else None
    if not isinstance(name, str):
        return {}

    bins = data.get("bin")
    declared = [data.get("lib"), *(bins if isinstance(bins, list) else [])]
    written = [d["path"] for d in declared if isinstance(d, dict) and "path" in d]
    for relative in [*written, "src/lib.rs", "src/main.rs"]:
        root = js_modules.join(folder, str(relative))
        if root in paths:
            return {name.replace("-", "_"): root}
    return {}


def python_links(texts: dict[str, str], index: FileIndex) -> dict[str, set[str]]:
    """Arquivos do próprio repositório que cada arquivo Python importa.

    "from pacote import Nome" é seguido através do __init__.py até quem define o nome.
    """
    modules: dict[str, tuple] = {}

    def module_of(path: str):
        if path not in modules and path in texts:
            modules[path] = _python_module(path, texts[path], index)
        return modules.get(path)

    links: dict[str, set[str]] = {}
    for path, text in texts.items():
        found: set[str | None] = set()
        for module, names in _python_from(text):
            base = python_target(path, module, index)
            for name, _ in names:
                # "from pacote import modulo" aponta para pacote/modulo.py
                separator = "" if module.endswith(".") else "."
                child = python_target(path, f"{module}{separator}{name}", index)
                if child:
                    found.add(child)
                elif base and base.endswith("__init__.py"):
                    found.add(_python_follow(module_of, base, name, set()) or base)
                else:
                    found.add(base)
            if not names:
                found.add(base)
        for imported in _PY_IMPORT.findall(text):
            for module in imported.split(","):
                found.add(python_target(path, module.strip(), index))

        targets = {target for target in found if target and target != path}
        if targets:
            links[path] = targets

    return links


def _python_from(text: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """Cada "from X import a as b" como (X, [(a, b)])."""
    found = []
    for module, imported in _PY_FROM.findall(text):
        # o comentário sai antes de separar por vírgula, senão some o nome seguinte
        imported = re.sub(r"#[^\n]*", "", imported).strip("()")
        names = []
        for item in imported.split(","):
            name, _, alias = item.strip().partition(" as ")
            if name.strip().isidentifier():
                names.append((name.strip(), alias.strip() or name.strip()))
        found.append((module, names))
    return found


def _python_module(
    path: str, text: str, index: FileIndex
) -> tuple[set[str], dict[str, tuple[str, str]], list[str]]:
    """O que um módulo define, repassa pelo nome e repassa inteiro."""
    declared = set(_PY_DECLARATION.findall(text))
    named: dict[str, tuple[str, str]] = {}
    stars: list[str] = []
    for module, names in _python_from(text):
        target = python_target(path, module, index)
        if not target:
            continue
        for name, alias in names:
            named[alias] = (target, name)
    for module in _PY_STAR.findall(text):
        if target := python_target(path, module, index):
            stars.append(target)
    return declared, named, stars


def _python_follow(
    module_of: Callable, current: str, name: str, seen: set, depth: int = 0
) -> str | None:
    # "seen" só evita ciclo e largura; a profundidade é contada à parte
    if current in seen or depth > import_graph.MAX_FORWARD_DEPTH:
        return None
    if len(seen) >= import_graph.MAX_BARREL or (module := module_of(current)) is None:
        return None
    seen.add(current)
    declared, named, stars = module
    if name in declared:
        return current
    if name in named:
        target, original = named[name]
        found = _python_follow(module_of, target, original, seen, depth + 1)
        return found or target
    for target in stars[: import_graph.MAX_BARREL]:
        if found := _python_follow(module_of, target, name, seen, depth + 1):
            return found
    return None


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


def javascript_target(path: str, module: str, index: FileIndex) -> str | None:
    """O arquivo do repositório que um "import" do JavaScript aponta."""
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
    else:
        target = _alias_target(path, module, index)
        if target or not module.startswith(("@/", "~/")):
            return target  # None: pacote externo
        base = "src/" + module[2:]
        exact = False

    return _javascript_file(path, base, index, exact)


def _alias_target(path: str, module: str, index: FileIndex) -> str | None:
    """Apelido do tsconfig ou pacote do próprio monorepo."""
    for alias in index.aliases:
        if alias.scope and not path.startswith(f"{alias.scope}/"):
            continue
        middle = js_modules.wildcard(module, alias.prefix, alias.suffix, alias.exact)
        if middle is None:
            continue
        for target in alias.targets:
            found = _javascript_file(path, target.replace("*", middle), index, True)
            if found:
                return found

    # "@acme/ui/button": o nome do pacote tem uma ou duas partes
    parts = module.split("/")
    size = 2 if module.startswith("@") else 1
    package = index.packages.get("/".join(parts[:size]))
    if package is None:
        return None

    folder, entries = package
    rest = "/".join(parts[size:])
    candidates = [entries.get(rest)]
    # "exports": {"./*": "./src/*.tsx"}
    for key, value in entries.items():
        prefix, star, suffix = key.partition("*")
        if star and rest:
            middle = js_modules.wildcard(rest, prefix, suffix, exact=False)
            if middle is not None:
                candidates.append(value.replace("*", middle))
    bases = [rest, f"src/{rest}"] if rest else ["index", "src/index"]
    candidates += [js_modules.join(folder, b) for b in bases]
    for candidate in candidates:
        if candidate and (found := _javascript_file(path, candidate, index, True)):
            return found
    return None


def _javascript_file(path: str, base: str, index: FileIndex, exact: bool) -> str | None:
    """O arquivo que responde por um caminho escrito sem extensão."""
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
