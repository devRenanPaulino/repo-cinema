"""Junta o mapa com o analisador de código: símbolos de um arquivo e rotas do projeto."""

from dataclasses import asdict
from pathlib import PurePosixPath

from repo_cinema.domain import facts, file_rules
from repo_cinema.domain.symbol import Route, RouterInclude
from repo_cinema.infra import code_parser
from repo_cinema.services import mapping
from repo_cinema.services.repository import get_project

MAX_SYMBOLS = 500
# um roteador montado em muitos lugares não pode multiplicar a lista sem limite
MAX_MOUNTS = 20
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
    found = project.cache.get("routes")

    if found is None:
        found = _scan(project_id)
        project.cache["routes"] = found

    routes, not_analyzed = found
    routes = [r for r in routes if r["path"].startswith(prefix)]
    page = routes[offset : offset + ROUTES_PAGE_SIZE]
    next_offset = offset + len(page)

    return {
        "total": len(routes),
        "routes": page,
        "next_offset": next_offset if next_offset < len(routes) else None,
        # para a LLM saber o que a busca não cobriu
        "files_not_analyzed": not_analyzed,
    }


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
    # só agora todos os include_router do projeto são conhecidos
    for path, route in found:
        paths = [(route.path, not route.incomplete)]
        if path.endswith(".py"):
            paths = [
                (code_parser.join_path(prefix, route.local), complete)
                for prefix, complete in mounts.prefixes((path, route.router))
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
            routes.append(item)

    return routes, not_analyzed


class _Mounts:
    """Onde cada roteador Python foi declarado e incluído: (arquivo, variável)."""

    def __init__(self) -> None:
        self._own: dict[tuple[str, str], str | None] = {}
        self._parents: dict[tuple[str, str], list[tuple[str, RouterInclude]]] = {}

    def add_file(self, path: str, text: str, index: facts.FileIndex) -> None:
        for name, prefix in code_parser.router_prefixes(text).items():
            self._own[path, name] = prefix

        includes = code_parser.router_includes(text)
        if not includes:
            return

        imported = facts.python_imported_names(text)
        for include in includes:
            child = _router_of(path, include.child, imported, index)
            self._parents.setdefault(child, []).append((path, include))

    def prefixes(
        self, router: tuple[str, str], seen: frozenset = frozenset()
    ) -> list[tuple[str, bool]]:
        """Um prefixo por montagem. O segundo valor diz se ele está completo."""
        if router in seen:
            return [("", True)]

        own = self._own.get(router, "")
        if router not in self._parents:
            return [(own or "", own is not None)]

        found: list[tuple[str, bool]] = []
        for path, include in self._parents[router]:
            kept = "" if include.replaces else own
            for above, complete in self.prefixes(
                (path, include.parent), seen | {router}
            ):
                prefix = code_parser.join_path(above, include.prefix or "")
                prefix = code_parser.join_path(prefix, kept or "")
                known = include.prefix is not None and kept is not None
                found.append((prefix, complete and known))

        return list(dict.fromkeys(found))[:MAX_MOUNTS]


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
