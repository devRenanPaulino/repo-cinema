"""Compara a leitura de imports com o que o compilador enxerga.

    uv run python scripts/compare_with_compiler.py <pasta-do-repo> [-v]

A pasta precisa ter um ou mais "index.scip", gerados por um indexador da linguagem
(veja tests/golden/README.md). Precisão é quanto das nossas ligações o compilador
confirma; abrangência é quanto das ligações dele nós achamos.
"""

import sys
from collections import defaultdict
from collections.abc import Iterator
from pathlib import Path

from repo_cinema.domain import file_rules
from repo_cinema.services import dependencies, mapping, repository

# campos do formato SCIP (scip.proto)
_DOCUMENTS = 2
_PATH, _OCCURRENCES = 1, 2
_SYMBOL, _ROLES = 2, 3
_DEFINITION = 1


def _number(data: bytes, at: int) -> tuple[int, int]:
    value = shift = 0
    while True:
        byte = data[at]
        value |= (byte & 0x7F) << shift
        at, shift = at + 1, shift + 7
        if byte < 0x80:
            return value, at


def _fields(data: bytes) -> Iterator[tuple[int, int | bytes]]:
    """Lê uma mensagem protobuf sem precisar do esquema compilado."""
    at = 0
    while at < len(data):
        key, at = _number(data, at)
        kind = key & 7
        if kind == 0:
            value, at = _number(data, at)
        elif kind == 2:
            size, at = _number(data, at)
            value, at = data[at : at + size], at + size
        else:
            size = 8 if kind == 1 else 4
            value, at = data[at : at + size], at + size
        yield key >> 3, value


def compiler_edges(root: Path) -> tuple[set[str], set[tuple[str, str]]]:
    documents: list[tuple[str, list[tuple[str, int]]]] = []
    for index in root.rglob("index.scip"):
        if "node_modules" in index.parts:
            continue
        for number, document in _fields(index.read_bytes()):
            if number != _DOCUMENTS:
                continue
            path, occurrences = "", []
            for field, value in _fields(document):
                if field == _PATH:
                    path = (index.parent / value.decode()).relative_to(root).as_posix()
                elif field == _OCCURRENCES:
                    found = dict(_fields(value))
                    symbol = found.get(_SYMBOL, b"").decode()
                    occurrences.append((symbol, found.get(_ROLES, 0)))
            documents.append((path, occurrences))

    defined: dict[str, set[str]] = defaultdict(set)
    for path, occurrences in documents:
        for symbol, roles in occurrences:
            if roles & _DEFINITION and not symbol.startswith("local "):
                defined[symbol].add(path)

    edges = set()
    for path, occurrences in documents:
        for symbol, roles in occurrences:
            where = defined.get(symbol, set())
            # pacotes e namespaces são definidos em vários arquivos: não apontam um
            if roles & _DEFINITION or len(where) != 1 or symbol.endswith("/"):
                continue
            target = next(iter(where))
            if target != path:
                edges.add((path, target))

    return {path for path, _ in documents}, edges


def main() -> None:
    root = Path(sys.argv[1]).resolve()
    seen, truth = compiler_edges(root)
    if not seen:
        sys.exit("nenhum index.scip com documentos em " + str(root))

    project = repository.Project(
        project_id=root.name, name=root.name, slug=root.name, path=root
    )
    inventory = mapping.inventory_of(project)
    graph = dependencies.graph_of(project)

    # só arquivos que os dois leram, sem testes
    both = {
        path
        for path in seen
        if path in inventory.files
        and inventory.files[path].role != file_rules.Role.TEST
    }
    # um __init__.py vazio não é uma peça: ligar a ele não diz nada
    empty = {path for path in both if inventory.files[path].lines == 0}
    truth = {(a, b) for a, b in truth if a in both and b in both - empty}
    ours = {(a, b) for a, targets in graph.items() for b in targets if {a, b} <= both}
    hits = truth & ours

    print(f"arquivos {len(both)}, compilador {len(truth)}, nosso {len(ours)}")
    print(f"precisão {len(hits) / max(1, len(ours)):.3f}")
    print(f"abrangência {len(hits) / max(1, len(truth)):.3f}")
    if "-v" in sys.argv:
        for label, edges in (("a mais", ours - truth), ("faltou", truth - ours)):
            for source, target in sorted(edges)[:50]:
                print(f"    {label}: {source} -> {target}")


if __name__ == "__main__":
    main()
