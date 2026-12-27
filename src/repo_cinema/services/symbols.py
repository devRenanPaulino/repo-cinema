"""Junta o mapa com o analisador de código: símbolos de um arquivo e rotas do projeto."""

from dataclasses import asdict
from pathlib import PurePosixPath

from repo_cinema.domain import file_rules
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
        "routes": [asdict(r) for r in routes],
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

        for route in _parse(suffix, text)[1]:
            routes.append(
                {
                    "method": route.method,
                    "route": route.path,
                    "path": source.path,
                    "line": route.line,
                }
            )

    return routes, not_analyzed


def _parse(suffix: str, text: str):
    # mesmas quebras de linha do read_file, para os números baterem
    return code_parser.parse(suffix, "\n".join(mapping.split_lines(text)))
