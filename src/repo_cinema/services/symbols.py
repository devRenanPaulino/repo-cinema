"""Junta o mapa com o analisador de código: símbolos de um arquivo e rotas do projeto."""

from dataclasses import asdict
from pathlib import PurePosixPath

from repo_cinema.domain import facts, file_rules
from repo_cinema.infra import code_parser
from repo_cinema.services import mapping
from repo_cinema.services.repository import get_project

MAX_SYMBOLS = 500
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
        "routes": [
            {"method": r.method, "path": r.path, "line": r.line} for r in routes
        ],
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
    routes: list[dict] = []
    not_analyzed: dict[str, int] = {}
    index = facts.FileIndex(inventory.files)
    # (arquivo, roteador) -> quem inclui: (arquivo, roteador, prefixo)
    parents: dict[tuple[str, str], tuple[str, str, str | None]] = {}
    owners: list[tuple[str, str]] = []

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
            _collect_includes(source.path, text, index, parents)

        for route in _parse(suffix, text)[1]:
            owners.append((source.path, route.router))
            routes.append(
                {
                    "method": route.method,
                    "route": route.path,
                    "path": source.path,
                    "line": route.line,
                }
            )

    # só agora todos os include_router do projeto são conhecidos
    for route, owner in zip(routes, owners, strict=True):
        prefix, complete = _included_prefix(owner, parents)
        route["route"] = code_parser.join_path(prefix, route["route"])
        if not complete:
            route["incomplete_prefix"] = True

    return routes, not_analyzed


def _collect_includes(
    path: str,
    text: str,
    index: facts.FileIndex,
    parents: dict[tuple[str, str], tuple[str, str, str | None]],
) -> None:
    includes = code_parser.router_includes(text)
    if not includes:
        return

    imported = facts.python_imported_names(text)

    for include in includes:
        head, _, attribute = include.child.rpartition(".")
        child = (path, include.child)  # roteador declarado no próprio arquivo

        if head and head in imported:  # users.router
            module, name = imported[head]
            if name is not None:
                separator = "" if module.endswith(".") else "."
                module = f"{module}{separator}{name}"
            target = facts.python_target(path, module, index)
            if target:
                child = (target, attribute)
        elif not head and attribute in imported:  # from x import router as y
            module, name = imported[attribute]
            target = facts.python_target(path, module, index)
            if target and name:
                child = (target, name)

        parents.setdefault(child, (path, include.parent, include.prefix))


def _included_prefix(
    owner: tuple[str, str],
    parents: dict[tuple[str, str], tuple[str, str, str | None]],
) -> tuple[str, bool]:
    """Soma os prefixos até a aplicação. O segundo valor diz se está completo."""
    prefix = ""
    complete = True
    seen: set[tuple[str, str]] = set()

    while owner in parents and owner not in seen:
        seen.add(owner)
        path, parent, added = parents[owner]
        if added is None:
            complete = False
        else:
            prefix = code_parser.join_path(added, prefix) if prefix else added
        owner = (path, parent)

    return prefix, complete


def _parse(suffix: str, text: str):
    # mesmas quebras de linha do read_file, para os números baterem
    return code_parser.parse(suffix, "\n".join(mapping.split_lines(text)))
