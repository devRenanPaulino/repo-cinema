"""Liga cada arquivo aos arquivos do repositório que ele usa.

Vale para as linguagens em que um import não aponta direto para um arquivo: é preciso
saber antes o que cada arquivo declara.
"""

from collections import defaultdict
from collections.abc import Callable
from pathlib import PurePosixPath

from repo_cinema.domain import js_modules, reexports
from repo_cinema.domain.source_file import ParsedFile

# um nome declarado em mais lugares que isto não diz a qual deles se refere
MAX_DECLARERS = 5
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
            # o módulo de nome mais longo ganha: há módulos dentro de módulos
            module = _enclosing(item.target, modules)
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

        reachable = list(dict.fromkeys(reachable))[:MAX_NAMESPACES]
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

    # "a.B" pode ser um namespace e também um tipo: só o tipo tem membros
    known = {n for parsed in files.values() for n in namespaces_of(parsed)}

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
        # do mais próximo ao mais distante: um nome para no primeiro que o declara
        levels = [namespaces_of(parsed)]
        imported = list(everywhere)
        if family == "cs":
            outer = [n.split(".")[:20] for n in levels[0][:MAX_NAMESPACES]]
            for up in range(1, max(map(len, outer), default=0)):
                levels.append([".".join(p[:-up]) for p in outer if len(p) > up])
            levels.append([""])  # tipo sem namespace é visto de todo lugar

        aliases: dict[str, str] = {}
        for item in parsed.imports:
            if item.wildcard:
                imported.append(item.target)
                continue
            if item.alias == "global":
                continue
            short = item.alias or item.target.rsplit(".", 1)[-1]
            aliases[short] = item.target
            # "import a.b.C" já é uma ligação, mesmo sem uso reconhecido
            if family == "jvm" or family == "php":
                links[path] |= _declarers(declared, item.target, known)

        levels.append(imported)
        room = MAX_NAMESPACES
        for n, level in enumerate(levels):
            levels[n] = list(dict.fromkeys(level))[:room]
            room -= len(levels[n])
        visible = [namespace for level in levels for namespace in level]
        for name in parsed.calls - COMMON_METHODS:
            owners = extensions.get(name, set())
            # o "using" pode ser implícito: basta o nome ser de um arquivo só
            if len(owners) > 1:
                seen_here = set(visible)
                owners = {
                    p
                    for p in owners
                    if not files[p].namespaces or files[p].namespaces & seen_here
                }
            if len(owners) == 1:
                links[path] |= owners
        for name in parsed.names:
            if name in aliases:
                links[path] |= _declarers(declared, aliases[name], known)
                continue
            for level in levels:
                full_names = [_join(namespace, name) for namespace in level]
                for full in full_names:
                    links[path] |= _declarers(declared, full, known)
                if any(full in declared for full in full_names):
                    break

        for kind, name in parsed.qualified:
            if kind in ("file", "dir", "suffix"):
                links[path] |= _by_suffix(by_name, kind, name, path)
                continue
            if kind == "route":
                matches = [
                    full
                    for full in by_short.get(name.rsplit(".", 1)[-1], ())
                    if full == name or full.endswith(f".{name}")
                ]
                if len(matches) == 1:
                    links[path] |= _declarers(declared, matches[0], known)
                continue
            head, _, tail = name.partition(".")
            if head in aliases:
                name = _join(aliases[head], tail)
            links[path] |= _declarers(declared, name, known)

    return links


def _join(namespace: str, name: str) -> str:
    return f"{namespace}.{name}" if namespace and name else namespace or name


def _declarers(
    declared: dict[str, set[str]], name: str, namespaces: set[str]
) -> set[str]:
    found = declared.get(name, set())
    if not found and "." in name:
        # membro de um tipo, como "import static a.B.metodo"; se "a.B" também é um
        # namespace, um nome que não existe nele não diz nada sobre o tipo
        owner = name.rsplit(".", 1)[0]
        if owner not in namespaces:
            found = declared.get(owner, set())
    return found if len(found) <= MAX_DECLARERS else set()


def _by_suffix(
    by_name: dict[str, list[str]], kind: str, written: str, importer: str
) -> set[str]:
    """Arquivo de um require: o caminho escrito, ou o único que termina como ele."""
    exact = js_modules.join(_folder(importer), written.lstrip("/"))
    if (
        kind != "suffix"
        and exact
        and exact in by_name.get(PurePosixPath(exact).name, ())
    ):
        return {exact}
    if kind == "dir":
        return set()

    parts = [p for p in written.split("/") if p not in ("", ".", "..")]
    wanted = "/".join(parts)
    candidates = by_name.get(parts[-1], ()) if parts else ()
    matches = [p for p in candidates if p == wanted or p.endswith(f"/{wanted}")]
    # com vários parecidos, escolher um seria adivinhar
    return set(matches) if len(matches) == 1 else set()


# Rust: o caminho do módulo acompanha as pastas


def _rust(files: dict[str, ParsedFile], crates: dict[str, str]) -> dict[str, set[str]]:
    # montados uma vez: percorrer os crates a cada "use" não escala
    crate_roots = set(crates.values())
    root_of: dict[str, str] = {}  # pasta -> arquivo raiz
    for root in crates.values():
        root_of.setdefault(_folder(root), root)
    folders: dict[str, str] = {}  # arquivo -> pasta do crate dele
    children: dict[str, str] = {}
    modules: dict[str, dict[str, str]] = {}
    for path, parsed in files.items():
        stem = PurePosixPath(path).stem
        # "a.rs" guarda os filhos em "a/"; main, lib e mod, na própria pasta
        is_root = stem in ("main", "lib", "mod") or path in crate_roots
        children[path] = _folder(path) if is_root else _join_path(_folder(path), stem)
        modules[path] = {
            i.target: target
            for i in parsed.imports
            if i.alias == "mod"
            and (target := _module_file(files, _join_path(children[path], i.target)))
        }

    # caminho escrito -> (arquivo do módulo, nomes que sobram), sem seguir "pub use"
    located: dict[tuple[str, str], tuple[str, list[str]] | None] = {}

    def locate(path: str, written: str) -> tuple[str, list[str]] | None:
        key = (path, written)
        if key not in located:
            located[key] = search(path, written)
        return located[key]

    def search(path: str, written: str) -> tuple[str, list[str]] | None:
        head, *rest = written.split(".")
        if path not in folders:
            folders[path] = _enclosing(_folder(path), root_of) or ""
        root = folders[path]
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
            current = current or root_of.get(base)
        return (current, rest[used:]) if current else None

    # "pub use" de um módulo inteiro, como "pub extern crate x as y"
    module_names: dict[str, dict[str, str]] = {}
    forwards: dict[str, reexports.Module] = {}

    def module_of(path: str) -> reexports.Module:
        if path not in forwards:
            named: dict[str, tuple[str, str]] = {}
            stars: list[str] = []
            whole = module_names.setdefault(path, {})
            for item in files[path].imports:
                if not item.exported or not (found := locate(path, item.target)):
                    continue
                target, rest = found
                if item.wildcard:
                    if not rest:
                        stars.append(target)
                # o mesmo nome repassado duas vezes (tipo e macro): vale o primeiro
                elif item.names and rest:
                    named.setdefault(item.names[0][0], (target, rest[0]))
                elif item.names:
                    whole.setdefault(item.names[0][0], target)
            forwards[path] = (files[path].declares, named, stars)
        return forwards[path]

    exports = reexports.Exports(module_of)

    def follow(current: str, names: list[str]) -> str:
        """Arquivo que define o primeiro nome pedido ao módulo."""
        for _ in range(reexports.MAX_DEPTH):
            if not names or names[0] in files[current].declares:
                break
            module_of(current)
            if names[0] not in module_names[current]:
                return exports.of(current).get(names[0], current)
            current, names = module_names[current][names[0]], names[1:]
        return current

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        links[path] |= set(modules[path].values())
        used = [i.target for i in parsed.imports if i.alias != "mod"]
        used += [name for _, name in parsed.qualified]
        for written in used:
            if found := locate(path, written):
                links[path].add(follow(*found))

    return links


def _enclosing(path: str, known: dict[str, str]) -> str | None:
    """O prefixo mais longo de "path" (ele mesmo incluído) que está em "known"."""
    # limite de partes: um caminho forjado não custa tempo quadrático
    parts = path.split("/")[:50]
    for size in range(len(parts), -1, -1):
        prefix = "/".join(parts[:size])
        if prefix in known:
            return prefix
    return None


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


def _scripts(
    files: dict[str, ParsedFile], locate: Callable[[str, str], str | None]
) -> dict[str, set[str]]:
    targets = {
        (path, item.target): locate(path, item.target)
        for path, parsed in files.items()
        for item in parsed.imports
    }
    forwards: dict[str, reexports.Module] = {}
    for path, parsed in files.items():
        named: dict[str, tuple[str, str]] = {}
        stars: list[str] = []
        for item in parsed.imports:
            target = targets[path, item.target]
            if not item.exported or not target:
                continue
            if item.wildcard:
                stars.append(target)
            for exposed, original in item.names:
                named[exposed] = (target, original)
        forwards[path] = (parsed.declares, named, stars)
    exports = reexports.Exports(forwards.get)

    links: dict[str, set[str]] = defaultdict(set)
    for path, parsed in files.items():
        for item in parsed.imports:
            target = targets[path, item.target]
            if not target:
                continue
            if item.exported or item.wildcard or not item.names:
                links[path].add(target)
                continue
            found = exports.of(target)
            links[path].update(found.get(name, target) for _, name in item.names)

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

    forwards: dict[str, reexports.Module] = {}
    barrels: set[str] = set()
    for path, parsed in files.items():
        stars = [
            target
            for item in parsed.imports
            if item.exported and (target := locate(path, item.target))
        ]
        if any(i.alias == "export" for i in parsed.imports):
            barrels.add(path)
        forwards[path] = (parsed.declares, {}, stars)
    exports = reexports.Exports(forwards.get)

    # o que cada "part" herda da biblioteca, calculado uma vez
    inherited: dict[str, list] = {}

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
            if library not in inherited:
                inherited[library] = [
                    (library, i) for i in files[library].imports if not i.exported
                ][: reexports.MAX_BARREL]
            imports += inherited[library]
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
            if origin != path and target not in barrels:
                if used & files[target].declares:
                    links[path].add(target)
                continue
            found = set()
            if target in barrels:
                # só o arquivo de repasse tem o caminho até quem define
                index = exports.of(target)
                found = {index[name] for name in used & index.keys()}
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
