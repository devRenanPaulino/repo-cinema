"""Junta o mapa com o analisador de código: símbolos de um arquivo e rotas do projeto."""

from dataclasses import asdict
from pathlib import PurePosixPath

from repo_cinema.domain import facts, file_rules
from repo_cinema.domain.symbol import Route
from repo_cinema.infra import code_parser
from repo_cinema.services import mapping
from repo_cinema.services.repository import Project, get_project

MAX_SYMBOLS = 500
# o código analisado não é confiável: as montagens têm limite em todas as direções
MAX_MOUNTS = 20
MAX_PREFIX_CHARS = 500
ROUTES_PAGE_SIZE = 200


def list_symbols(project_id: str, path: str) -> dict:
    relative, text = mapping.load_text(project_id, path)
    suffix = PurePosixPath(relative).suffix

    if not code_parser.supports(suffix):
        raise ValueError(f"Não há analisador para {relative}. Use read_file.")

    symbols, routes = _parse(suffix, text)

    return {
        "path": relative,
        "symbols": [asdict(s) for s in symbols[:MAX_SYMBOLS]],
        "routes": [_route_of_file(r) for r in routes],
        "truncated": len(symbols) > MAX_SYMBOLS,
    }


def list_routes(project_id: str, folder: str = "", offset: int = 0) -> dict:
    project = get_project(project_id)

    if offset < 0:
        raise ValueError("offset não pode ser negativo.")

    prefix = mapping.normalize_path(folder)
    prefix = f"{prefix}/" if prefix else ""
    found, not_analyzed = _scanned(project)
    routes = [r for r in found if r["path"].startswith(prefix)]
    page = routes[offset : offset + ROUTES_PAGE_SIZE]
    next_offset = offset + len(page)

    result = {
        "total": len(routes),
        "routes": page,
        "next_offset": next_offset if next_offset < len(routes) else None,
        # para a LLM saber o que a busca não cobriu
        "files_not_analyzed": not_analyzed,
    }
    if not routes and found:
        result["note"] = (
            f"Nenhuma rota reconhecida nesta pasta, mas há {len(found)} no restante do "
            "projeto. Confira o nome em folder. Se estiver certo, a pasta pode usar "
            "um framework que não é lido (ex.: pages/api do Next.js): use read_file."
        )
    elif not routes:
        result["note"] = (
            "Nenhuma rota reconhecida. O projeto ainda pode ter rotas: alguns "
            "frameworks não são lidos, como os que criam a rota pelo nome do arquivo "
            "(pages/api do Next.js). Procure no mapa e confirme com read_file."
        )
    return result


def routes_of(project_id: str) -> list[tuple[str, str]]:
    """(método, rota) de todas as rotas reconhecidas."""
    routes, _ = _scanned(get_project(project_id))
    return [(route["method"], route["route"]) for route in routes]


def _scanned(project: Project) -> tuple[list[dict], dict[str, int]]:
    found = project.cache.get("routes")
    if found is None:
        found = _scan(project.project_id)
        project.cache["routes"] = found
    return found


def _scan(project_id: str) -> tuple[list[dict], dict[str, int]]:
    inventory = mapping.inventory_of(get_project(project_id))
    found: list[tuple[str, Route]] = []
    not_analyzed: dict[str, int] = {}
    index = facts.FileIndex(inventory.files)
    mounts = _Mounts()

    for source in sorted(inventory.files.values(), key=lambda f: f.path):
        suffix = PurePosixPath(source.path).suffix

        # rotas declaradas em teste não são entradas do sistema
        if source.role == file_rules.Role.TEST:
            continue

        if not code_parser.supports(suffix) or source.lines is None:
            if source.language in file_rules.CODE_LANGUAGES:
                not_analyzed[source.language] = not_analyzed.get(source.language, 0) + 1
            continue

        try:
            _, text = mapping.load_text(project_id, source.path)
        except OSError:
            continue

        if suffix == ".py":
            mounts.add_file(source.path, text, index)

        found += [(source.path, route) for route in _parse(suffix, text)[1]]

    routes: list[dict] = []
    prefixes = mounts.resolve({(p, r.router) for p, r in found if p.endswith(".py")})
    # só agora todos os include_router do projeto são conhecidos
    for path, route in found:
        paths = [(route.path, not route.incomplete)]
        cut = False
        if path.endswith(".py"):
            mounted, cut = prefixes[path, route.router]
            paths = [
                (code_parser.join_path(prefix, route.local), complete)
                for prefix, complete in mounted
            ]

        for full_path, complete in paths:
            item = {
                "method": route.method,
                "route": full_path,
                "path": path,
                "line": route.line,
            }
            if not complete:
                item["incomplete_prefix"] = True
            if cut:
                item["mounts_truncated"] = True
            routes.append(item)

    return routes, not_analyzed


class _Mounts:
    """Onde cada roteador Python foi declarado e incluído: (arquivo, variável)."""

    def __init__(self) -> None:
        self._own: dict[tuple[str, str], str | None] = {}
        # roteador -> montagens (pai, prefixo, substitui), sem repetidas
        self._parents: dict[tuple[str, str], dict[tuple, None]] = {}
        self._cut: set[tuple[str, str]] = set()

    def add_file(self, path: str, text: str, index: facts.FileIndex) -> None:
        for name, prefix in code_parser.router_prefixes(text).items():
            self._own[path, name] = prefix

        includes = code_parser.router_includes(text)
        if not includes:
            return

        imported = facts.python_imported_names(text)
        found: dict[str, tuple[str, str]] = {}

        def router(expression: str) -> tuple[str, str]:
            if expression not in found:
                found[expression] = _router_of(path, expression, imported, index)
            return found[expression]

        for include in includes:
            child = router(include.child)
            mount = (router(include.parent), include.prefix, include.replaces)
            mounts = self._parents.setdefault(child, {})

            if len(mounts) < MAX_MOUNTS:
                mounts[mount] = None
            elif mount not in mounts:
                self._cut.add(child)

    def resolve(self, routers: set[tuple[str, str]]) -> dict:
        """(roteador) -> (prefixos, houve corte). Cada prefixo diz se é completo.

        Usa pilha e guarda os resultados: cada roteador é calculado uma vez, e
        uma cadeia longa não estoura o limite de recursão.
        """
        done: dict[tuple[str, str], tuple[list[tuple[str, bool]], bool]] = {}
        active: set[tuple[str, str]] = set()
        stack = list(routers)

        while stack:
            router = stack[-1]
            if router in done:
                stack.pop()
                continue

            if router not in active:
                active.add(router)
                waiting = [
                    parent
                    for parent, _, _ in self._parents.get(router, {})
                    if parent not in done and parent not in active
                ]
                if waiting:
                    stack += waiting
                    continue

            done[router] = self._compose(router, done)
            active.discard(router)
            stack.pop()

        return done

    def _compose(
        self, router: tuple[str, str], done: dict
    ) -> tuple[list[tuple[str, bool]], bool]:
        own = self._own.get(router, "")
        if router not in self._parents:
            return [(own or "", own is not None)], False

        found: dict[tuple[str, bool], None] = {}
        cut = router in self._cut

        for parent, added, replaces in self._parents[router]:
            # um pai sem resultado fecha um ciclo de inclusões
            above, above_cut = done.get(parent, ([("", False)], False))
            cut = cut or above_cut
            kept = "" if replaces else own

            for prefix, complete in above:
                full = code_parser.join_path(prefix, added or "")
                full = code_parser.join_path(full, kept or "")
                known = added is not None and kept is not None
                if len(full) > MAX_PREFIX_CHARS:
                    full, known = full[:MAX_PREFIX_CHARS], False

                item = (full, complete and known)
                if len(found) < MAX_MOUNTS:
                    found[item] = None
                elif item not in found:
                    cut = True

        return list(found), cut


def _router_of(
    path: str,
    expression: str,
    imported: dict[str, tuple[str, str | None]],
    index: facts.FileIndex,
) -> tuple[str, str]:
    """Qual roteador include_router(expression) está montando."""
    head, _, attribute = expression.rpartition(".")

    if head and head in imported:  # users.router
        module, name = imported[head]
        if name is not None:
            separator = "" if module.endswith(".") else "."
            module = f"{module}{separator}{name}"
        target = facts.python_target(path, module, index)
        if target:
            return target, attribute
    elif not head and attribute in imported:  # from x import router as y
        module, name = imported[attribute]
        target = facts.python_target(path, module, index)
        if target and name:
            return target, name

    return path, expression  # declarado no próprio arquivo


def _route_of_file(route: Route) -> dict:
    item = {"method": route.method, "path": route.path, "line": route.line}
    if route.incomplete:
        item["incomplete_prefix"] = True

    return item


def _parse(suffix: str, text: str):
    # mesmas quebras de linha do read_file, para os números baterem
    return code_parser.parse(suffix, "\n".join(mapping.split_lines(text)))
