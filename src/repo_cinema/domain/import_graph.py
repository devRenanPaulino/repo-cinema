"""Liga cada arquivo aos arquivos do repositório que ele usa.

Vale para as linguagens em que um import não aponta direto para um arquivo: é preciso
saber antes o que cada arquivo declara.
"""

from collections import defaultdict
from collections.abc import Callable
from pathlib import PurePosixPath

from repo_cinema.domain import js_modules
from repo_cinema.domain.source_file import ParsedFile

# um nome declarado em mais lugares que isto não diz a qual deles se refere
MAX_DECLARERS = 5
# arquivos de repasse percorridos atrás de um nome: largura e profundidade
MAX_BARREL = 500
MAX_FORWARD_DEPTH = 10
# métodos da biblioteca padrão que quase todo tipo tem: o nome não diz de quem é
COMMON_METHODS = frozenset(
    """
    Add All Any Close Contains Count Delete Do Error Exec Find First Format Get
    Index Join Len Less Load Lock Map Name New Next Open Parse Read Remove Run
    Select Set Sort Start Stop String Swap Unlock Update Value Where Write
    Bool Bytes Clone Decode Encode Header In Info Insert Reset WriteHeader
    """.split()  # noqa: SIM905
)
# cada nome usado é procurado em cada namespace aberto: sem limite, um arquivo forjado
# com milhares de "using" travaria a leitura
MAX_NAMESPACES = 200


def resolve(
    files: dict[str, ParsedFile],
    go_modules: dict[str, str],
    crates: dict[str, str],
    scripts: Callable[[str, str], str | None],
    dart_packages: dict[str, str],
) -> dict[str, set[str]]:
    """go_modules: nome do módulo -> pasta. crates: nome do crate -> arquivo raiz.
    scripts: (arquivo, módulo escrito) -> arquivo, para JavaScript e TypeScript.
    dart_packages: nome no pubspec -> pasta.
    """
    families: dict[str, dict[str, ParsedFile]] = defaultdict(dict)
    for path, parsed in files.items():
        families[parsed.family][path] = parsed

    links: dict[str, set[str]] = {}
    for family, members in families.items():
        if family == "go":
            found = _go(members, go_modules)
        elif family == "rust":
            found = _rust(members, crates)
        elif family == "js":
            found = _scripts(members, scripts)
        elif family == "dart":
            found = _dart(members, dart_packages)
        elif family == "swift":
            found = _swift(members)
        elif family == "ruby":
            found = _ruby(members)
        else:
            found = _namespaces(family, members)

        for path, targets in found.items():
            targets.discard(path)
            if targets:
                links[path] = targets

    return links


def _folder(path: str) -> str:
    parent = PurePosixPath(path).parent.as_posix()
    return "" if parent == "." else parent


# Go: importa-se uma pasta, e o que se usa dela diz qual arquivo


def _go(files: dict[str, ParsedFile], modules: dict[str, str]) -> dict[str, set[str]]:
    packages: dict[str, list[str]] = defaultdict(list)
    declared: dict[tuple[str, str], set[str]] = defaultdict(set)
    for path, parsed in sorted(files.items()):
        folder = _folder(path)
        packages[folder].append(path)
        for name in parsed.declares:
            declared[folder, name].add(path)
    methods: dict[tuple[str, str], set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for name in parsed.members:
            methods[_folder(path), name].add(path)

    # o módulo de nome mais longo ganha: há módulos dentro de módulos
    ordered = sorted(modules, key=len, reverse=True)

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        folder = _folder(path)
        # no mesmo pacote usa-se sem importar
        for name in parsed.names - parsed.declares:
            links[path] |= declared.get((folder, name), set())
        reachable = [folder]

        used_by_qualifier: dict[str, set[str]] = defaultdict(set)
        for qualifier, name in parsed.qualified:
            used_by_qualifier[qualifier].add(name)

        for item in parsed.imports:
            module = next(
                (
                    m
                    for m in ordered
                    if item.target == m or item.target.startswith(f"{m}/")
                ),
                None,
            )
            if module is None:
                continue
            rest = item.target.removeprefix(module).strip("/")
            target = "/".join(p for p in (modules[module], rest) if p)
            members = packages.get(target)
            if not members:
                continue

            reachable.append(target)
            package = files[members[0]].package
            alias = item.alias or package
            used: set[str] = set()
            for name in used_by_qualifier.get(alias, ()):
                used |= declared.get((target, name), set())
            # import só pelo efeito (_), ou nada reconhecido: um arquivo do pacote
            links[path] |= used or {_main_file(members, package)}

        # "h.Make()": o método está em um só arquivo dos pacotes ao alcance
        for name in parsed.calls - parsed.members - COMMON_METHODS:
            owners = set().union(*(methods.get((f, name), set()) for f in reachable))
            if len(owners) == 1:
                links[path] |= owners

    return links


def _main_file(members: list[str], package: str) -> str:
    preferred = (f"{package}.go", "doc.go")
    for name in preferred:
        for member in members:
            if PurePosixPath(member).name == name:
                return member
    return members[0]


# C#, Java, Kotlin e PHP: nomes dentro de namespaces


def _namespaces(family: str, files: dict[str, ParsedFile]) -> dict[str, set[str]]:
    declared: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for name in parsed.declares:
            declared[_join(parsed.package, name)].add(path)

    def namespaces_of(parsed: ParsedFile) -> list[str]:
        return sorted(parsed.namespaces) or [parsed.package]

    everywhere = [
        item.target
        for parsed in files.values()
        for item in parsed.imports
        if item.alias == "global"
    ]

    by_name: dict[str, list[str]] = defaultdict(list)
    for path in files:
        by_name[PurePosixPath(path).name].append(path)

    extensions: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for name in parsed.members:
            extensions[name].add(path)

    # nome curto -> nomes completos, para as rotas escritas como texto
    by_short: dict[str, list[str]] = defaultdict(list)
    for name in declared:
        by_short[name.rsplit(".", 1)[-1]].append(name)

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        visible = [*namespaces_of(parsed), *everywhere]
        if family == "cs":
            for namespace in namespaces_of(parsed)[:MAX_NAMESPACES]:
                parts = namespace.split(".")[:20]
                visible += [".".join(parts[:n]) for n in range(1, len(parts))]

        aliases: dict[str, str] = {}
        for item in parsed.imports:
            if item.wildcard:
                visible.append(item.target)
                continue
            if item.alias == "global":
                continue
            short = item.alias or item.target.rsplit(".", 1)[-1]
            aliases[short] = item.target
            # "import a.b.C" já é uma ligação, mesmo sem uso reconhecido
            if family == "jvm" or family == "php":
                links[path] |= _declarers(declared, item.target)

        visible = list(dict.fromkeys(visible))[:MAX_NAMESPACES]
        for name in parsed.calls - COMMON_METHODS:
            owners = extensions.get(name, set())
            # o "using" pode ser implícito: basta o nome ser de um arquivo só
            if len(owners) > 1:
                seen_here = set(visible)
                owners = {p for p in owners if files[p].namespaces & seen_here}
            if len(owners) == 1:
                links[path] |= owners
        for name in parsed.names:
            if name in aliases:
                links[path] |= _declarers(declared, aliases[name])
                continue
            for namespace in visible:
                links[path] |= _declarers(declared, _join(namespace, name))

        for kind, name in parsed.qualified:
            if kind == "file":
                links[path] |= _by_suffix(by_name, name, path)
                continue
            if kind == "route":
                matches = [
                    full
                    for full in by_short.get(name.rsplit(".", 1)[-1], ())
                    if full == name or full.endswith(f".{name}")
                ]
                if len(matches) == 1:
                    links[path] |= _declarers(declared, matches[0])
                continue
            head, _, tail = name.partition(".")
            if head in aliases:
                name = _join(aliases[head], tail)
            links[path] |= _declarers(declared, name)

    return links


def _join(namespace: str, name: str) -> str:
    return f"{namespace}.{name}" if namespace and name else namespace or name


def _declarers(declared: dict[str, set[str]], name: str) -> set[str]:
    found = declared.get(name, set())
    if not found and "." in name:
        # membro de um tipo, como "import static a.B.metodo"
        found = declared.get(name.rsplit(".", 1)[0], set())
    return found if len(found) <= MAX_DECLARERS else set()


def _by_suffix(by_name: dict[str, list[str]], written: str, importer: str) -> set[str]:
    """Arquivo de um require: o caminho escrito, ou o único que termina como ele."""
    exact = js_modules.join(_folder(importer), written.lstrip("/"))
    if exact and exact in by_name.get(PurePosixPath(exact).name, ()):
        return {exact}

    parts = [p for p in written.split("/") if p not in ("", ".", "..")]
    wanted = "/".join(parts)
    candidates = by_name.get(parts[-1], ()) if parts else ()
    matches = [p for p in candidates if p == wanted or p.endswith(f"/{wanted}")]
    # com vários parecidos, escolher um seria adivinhar
    return set(matches) if len(matches) == 1 else set()


# Rust: o caminho do módulo acompanha as pastas


def _rust(files: dict[str, ParsedFile], crates: dict[str, str]) -> dict[str, set[str]]:
    roots = sorted({_folder(root) for root in crates.values()}, key=len, reverse=True)
    children: dict[str, str] = {}
    modules: dict[str, dict[str, str]] = {}
    for path, parsed in files.items():
        stem = PurePosixPath(path).stem
        # "a.rs" guarda os filhos em "a/"; main, lib e mod, na própria pasta
        is_root = stem in ("main", "lib", "mod") or path in crates.values()
        children[path] = _folder(path) if is_root else _join_path(_folder(path), stem)
        modules[path] = {
            i.target: target
            for i in parsed.imports
            if i.alias == "mod"
            and (target := _module_file(files, _join_path(children[path], i.target)))
        }

    # cada caminho é procurado uma vez: sem isso, vários "pub use x::*" que não
    # existem se chamam uns aos outros e o custo cresce exponencialmente
    located: dict[tuple[str, str], str | None] = {}

    def locate(path: str, written: str, depth: int = 0) -> str | None:
        key = (path, written)
        if key not in located:
            located[key] = None  # em andamento: corta o ciclo
            located[key] = search(path, written, depth)
        return located[key]

    def search(path: str, written: str, depth: int) -> str | None:
        head, *rest = written.split(".")
        root = next((r for r in roots if path.startswith(f"{r}/") or not r), "")
        if head == "crate":
            base, start = root, None
        elif head == "self":
            base, start = children[path], path
        elif head == "super":
            base, start = _folder(children[path]), None
            while rest and rest[0] == "super":
                base, rest = _folder(base), rest[1:]
        elif head in modules[path]:
            base, start = _join_path(children[path], head), modules[path][head]
        elif head in crates:
            base, start = _folder(crates[head]), crates[head]
        else:
            return None

        # o último nome que ainda é arquivo
        current, used = start, 0
        for size in range(min(len(rest), 20), 0, -1):
            found = _module_file(files, _join_path(base, "/".join(rest[:size])))
            if found:
                current, used = found, size
                break
        if current is None:
            current = _module_file(files, base) or _module_file(
                files, _join_path(base, "mod")
            )
            current = current or next(
                (c for c in crates.values() if _folder(c) == base), None
            )
        return follow(current, rest[used:], depth) if current else None

    def follow(current: str, names: list[str], depth: int) -> str:
        """Segue "pub use" até o arquivo que define o primeiro nome."""
        if not names or depth >= 4 or names[0] in files[current].declares:
            return current
        name = names[0]
        forwards = exported.get(current, ([], []))
        for item in forwards[0]:
            if item.names and item.names[0][0] == name:
                target = locate(current, item.target, depth + 1)
                if target is None:
                    return current
                return follow(target, names[1:], depth + 1)
        for item in forwards[1][:MAX_BARREL]:
            target = locate(current, item.target, depth + 1)
            if target and name in files[target].declares:
                return target
        return current

    # por arquivo: os "pub use" com nome e os com "*"
    exported = {
        path: (
            [i for i in parsed.imports if i.exported and i.names],
            [i for i in parsed.imports if i.exported and i.wildcard],
        )
        for path, parsed in files.items()
    }

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        links[path] |= set(modules[path].values())
        used = [i.target for i in parsed.imports if i.alias != "mod"]
        used += [name for _, name in parsed.qualified]
        for written in used:
            if target := locate(path, written):
                links[path].add(target)

    return links


def _join_path(folder: str, name: str) -> str:
    return f"{folder}/{name}" if folder else name


def _module_file(files: dict[str, ParsedFile], base: str) -> str | None:
    for candidate in (f"{base}.rs", f"{base}/mod.rs"):
        if candidate in files:
            return candidate
    return None


# Ruby: constantes carregadas pelo nome, e require


def _ruby(files: dict[str, ParsedFile]) -> dict[str, set[str]]:
    declared: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for name in parsed.declares:
            declared[name].add(path)

    controllers: dict[str, list[str]] = defaultdict(list)
    for path in sorted(files, key=len):
        _, found, name = path.rpartition("app/controllers/")
        if found:
            controllers[name].append(path)

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for item in parsed.imports:
            if item.alias == "route":
                if PurePosixPath(path).name == "routes.rb":
                    links[path].update(controllers.get(item.target, [])[:1])
                continue
            target = f"{item.target.removesuffix('.rb')}.rb"
            if item.alias == "require_relative":
                found = PurePosixPath(_folder(path), target).as_posix()
                found = _normalize(found)
                if found in files:
                    links[path].add(found)
            else:
                for candidate in (f"lib/{target}", target):
                    if candidate in files:
                        links[path].add(candidate)
                        break

        for scope, name in parsed.qualified:
            parts = scope.split(".") if scope else []
            # do escopo mais fundo para o topo, como o Ruby procura
            for size in range(len(parts), -1, -1):
                found = declared.get(_join(".".join(parts[:size]), name))
                if found:
                    if len(found) <= MAX_DECLARERS:
                        links[path] |= found
                    break

    return links


def _normalize(path: str) -> str:
    parts: list[str] = []
    for part in path.split("/"):
        if part == "..":
            if parts:
                parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts)


# JavaScript, TypeScript e Dart: seguir o arquivo que só repassa

# nome pedido -> (arquivo de origem, nome lá); origem com "*" repassa tudo
Forwards = dict[str, list[tuple[str, dict[str, str] | None]]]


def _follow(
    files: dict[str, ParsedFile],
    forwards: Forwards,
    current: str,
    name: str,
    seen: set[str],
    depth: int = 0,
) -> str | None:
    """Arquivo que define o nome pedido a "current", ou None se não der para saber."""
    # "seen" só evita ciclo e largura; a profundidade é contada à parte
    if current not in files or current in seen or depth > MAX_FORWARD_DEPTH:
        return None
    if len(seen) >= MAX_BARREL:
        return None
    seen.add(current)
    if name in files[current].declares:
        return current
    for target, names in forwards.get(current, ()):
        if names is None:
            if found := _follow(files, forwards, target, name, seen, depth + 1):
                return found
        elif name in names:
            original = names[name]
            found = _follow(files, forwards, target, original, set(seen), depth + 1)
            return found or target
    return None


def _scripts(
    files: dict[str, ParsedFile], locate: Callable[[str, str], str | None]
) -> dict[str, set[str]]:
    targets = {
        (path, item.target): locate(path, item.target)
        for path, parsed in files.items()
        for item in parsed.imports
    }
    forwards: Forwards = defaultdict(list)
    for path, parsed in files.items():
        for item in parsed.imports:
            target = targets[path, item.target]
            if item.exported and target:
                names = None if item.wildcard else dict(item.names)
                forwards[path].append((target, names))

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for item in parsed.imports:
            target = targets[path, item.target]
            if not target:
                continue
            if item.exported or item.wildcard or not item.names:
                links[path].add(target)
                continue
            for _, original in item.names:
                found = _follow(files, forwards, target, original, set())
                links[path].add(found or target)

    return links


def _dart(
    files: dict[str, ParsedFile], packages: dict[str, str]
) -> dict[str, set[str]]:
    def locate(path: str, uri: str) -> str | None:
        if uri.startswith("package:"):
            name, _, rest = uri.removeprefix("package:").partition("/")
            if name not in packages:
                return None
            found = _join_path(packages[name], f"lib/{rest}")
        elif ":" in uri:
            return None
        else:
            found = _normalize(_join_path(_folder(path), uri))
        return found if found in files else None

    forwards: Forwards = defaultdict(list)
    for path, parsed in files.items():
        for item in parsed.imports:
            if item.exported and (target := locate(path, item.target)):
                forwards[path].append((target, None))

    # "part" não tem import próprio: enxerga o que a biblioteca importa e declara
    libraries: dict[str, str] = {}
    pieces: dict[str, list[str]] = defaultdict(list)
    for path, parsed in files.items():
        for item in parsed.imports:
            if item.alias == "part" and (target := locate(path, item.target)):
                libraries[target] = path
                pieces[path].append(target)

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        used = parsed.names - parsed.declares
        library = libraries.get(path)
        imports = [(path, item) for item in parsed.imports]
        if library:
            imports += [(library, i) for i in files[library].imports if not i.exported]
            for sibling in [library, *pieces[library]][:100]:
                if used & files[sibling].declares:
                    links[path].add(sibling)

        for origin, item in imports:
            target = locate(origin, item.target)
            if not target:
                continue
            if item.exported:
                links[path].add(target)
                continue
            # o que a parte não usa não é ligação dela
            if origin != path and target not in forwards:
                if used & files[target].declares:
                    links[path].add(target)
                continue
            found = set()
            if target in forwards:
                # só o arquivo de repasse tem o caminho até quem define
                for name in used:
                    if owner := _follow(files, forwards, target, name, set()):
                        found.add(owner)
            links[path] |= found or ({target} if origin == path else set())

    return links


# Swift: os arquivos de um módulo se enxergam sem import


def _swift_module(path: str) -> str:
    parts = path.split("/")
    for marker in ("Sources", "Tests"):
        if marker in parts[:-1]:
            after = parts.index(marker) + 1
            if after < len(parts) - 1:
                return parts[after]
    return parts[0] if len(parts) > 1 else ""


def _swift(files: dict[str, ParsedFile]) -> dict[str, set[str]]:
    declared: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for name in parsed.declares:
            declared[name].add(path)

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        visible = {_swift_module(path), *(i.target for i in parsed.imports)}
        for name in parsed.names - parsed.declares:
            owners = declared.get(name, set())
            near = {p for p in owners if _swift_module(p) in visible}
            owners = near or (owners if len(owners) == 1 else set())
            if len(owners) <= MAX_DECLARERS:
                links[path] |= owners

    return links
