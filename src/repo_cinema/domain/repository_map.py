"""O repositório em uma página: os lugares mais importantes e quem usa quem.

A ideia de numerar os lugares e de repartir o espaço por pasta vem do GitDiagram
(licença MIT). Sem repartir, um pacote enorme ocuparia o mapa inteiro.
"""

import posixpath
import re
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field

MAX_PLACES = 46
MAX_USES_SHOWN = 6
MAX_STARS = 14
# usado por esta parte dos outros lugares, vira base comum e sai das linhas
COMMON_SHARE = 0.5
MIN_PLACES_WITH_COMMON = 12
# abaixo de 1: o dobro do tamanho não vale o dobro do espaço
BALANCE = 0.75

# declaram coisas, mas não contam o que o sistema faz
_SUPPORTING = re.compile(
    r"(?:^|/)(?:types?|constants?|utils?|helpers?|errors?|exceptions?)\.[^/]+$",
    re.IGNORECASE,
)
# pastas que só servem às outras
_SHARED_FOLDER = re.compile(
    r"(?:^|/)(?:common|shared|types?|constants?|utils?|helpers?)/", re.IGNORECASE
)
_BARREL = re.compile(r"(?:^|/)(?:__init__\.py|index\.[jt]sx?|mod\.rs)$")
_BESIDE = re.compile(
    r"(?:^|/)(?:scripts?|tools?|examples?|samples?|docs?|website|benchmarks?|"
    r"[^/]*migrations?|alembic|generated|vendor|third_party|static|public|assets|hack|"
    r"components/ui)/",
    re.IGNORECASE,
)
# nem entram no mapa, a não ser que não haja outra coisa
_LEFT_OUT = re.compile(
    r"\.config\.[^/]+$|\.(?:gen|generated|min)\.[^/]+$|\.d\.ts$|\.(?:s?css|less)$"
    # gerados do Protocol Buffers
    r"|\.pb\.[^/]+$|_pb2?(?:_grpc)?\.[^/]+$|\.connect\.go$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Place:
    path: str
    # todos os arquivos que ele representa
    files: tuple[str, ...]
    # os arquivos de uma pasta que não ganharam linha própria
    is_rest: bool = False
    starred: bool = False
    uses: tuple[int, ...] = ()
    lines: int = 0


@dataclass(frozen=True)
class RepositoryMap:
    places: tuple[Place, ...] = ()
    common: tuple[int, ...] = field(default=())

    def text(self) -> str:
        rows = []
        for number, place in enumerate(self.places, 1):
            size = f"{place.lines} linhas"
            if len(place.files) > 1:
                size = f"{len(place.files)} arquivos, {size}"
            row = f"{number}{'*' if place.starred else ''} {place.path} ({size})"
            if place.is_rest:
                row += " [restante da pasta]"
            if number in self.common:
                row += " < usado pela maioria"
            if place.uses:
                row += " > " + ", ".join(map(str, place.uses))
            rows.append(row)
        return "\n".join(rows)


def build(
    lines_of: Mapping[str, int],
    graph: Mapping[str, set[str]],
    entry_points: frozenset[str] = frozenset(),
) -> RepositoryMap:
    """lines_of: arquivo de código -> linhas. graph: arquivo -> arquivos que usa."""
    if not lines_of:
        return RepositoryMap()
    lines_of = {
        p: size for p, size in lines_of.items() if not _LEFT_OUT.search(p)
    } or lines_of

    users: dict[str, int] = defaultdict(int)
    for source, targets in graph.items():
        if source in lines_of:
            for target in targets:
                users[target] += 1
    weights = {
        path: _weight(path, size, users[path], len(graph.get(path, ())))
        * (2 if path in entry_points else 1)
        for path, size in lines_of.items()
    }

    groups = _divide(sorted(lines_of), "", MAX_PLACES, weights)
    groups.sort(key=lambda g: g[0])
    owner = {path: n for n, (_, files, _) in enumerate(groups, 1) for path in files}

    strength: dict[int, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    for source, targets in graph.items():
        for target in targets:
            a, b = owner.get(source), owner.get(target)
            if a and b and a != b:
                strength[a][b] += 1

    callers: dict[int, int] = defaultdict(int)
    for uses in strength.values():
        for target in uses:
            callers[target] += 1
    common = ()
    if len(groups) >= MIN_PLACES_WITH_COMMON:
        limit = COMMON_SHARE * (len(groups) - 1)
        common = tuple(n for n, count in sorted(callers.items()) if count >= limit)

    totals = [sum(weights[f] for f in files) for _, files, _ in groups]
    ranked = sorted(range(len(groups)), key=lambda n: -totals[n])
    stars = set(ranked[: min(MAX_STARS, max(1, len(groups) // 3))])

    places = []
    for number, (path, files, is_rest) in enumerate(groups, 1):
        # primeiro o que mais usa; no empate, o que menos gente usa diz mais
        uses = sorted(
            (t for t in strength[number] if t not in common),
            key=lambda t, n=number: (-strength[n][t], callers[t], t),
        )
        places.append(
            Place(
                path=path,
                files=tuple(files),
                is_rest=is_rest,
                starred=number - 1 in stars,
                uses=tuple(uses[:MAX_USES_SHOWN]),
                lines=sum(lines_of[f] for f in files),
            )
        )
    return RepositoryMap(tuple(places), common)


def is_supporting(path: str) -> bool:
    """Tipos, constantes e utilitários: não viram peça do diagrama."""
    return bool(_SUPPORTING.search(path) or _SHARED_FOLDER.search(path))


def _weight(path: str, lines: int, users: int, uses: int) -> float:
    weight = (1 + lines / 30) ** 0.8 * (1 + users) ** 0.5 * (1 + uses) ** 0.3
    if _BARREL.search(path) and lines < 150:
        weight *= 0.05
    if _SUPPORTING.search(path):
        weight *= 0.6
    if _BESIDE.search(path):
        weight *= 0.05
    return weight


def _divide(
    files: list[str], folder: str, slots: int, weights: Mapping[str, float]
) -> list[tuple[str, list[str], bool]]:
    """Reparte as vagas entre os filhos da pasta, conforme o peso de cada um."""
    if len(files) == 1:
        return [(files[0], files, False)]
    if slots <= 1:
        return [(folder or "./", files, False)]

    common = posixpath.commonpath(files)
    folder = f"{common}/" if common else ""
    children: dict[str, list[str]] = defaultdict(list)
    for path in files:
        head, slash, _ = path[len(folder) :].partition("/")
        children[f"{folder}{head}{slash}"].append(path)

    worth = {n: sum(weights[f] for f in c) ** BALANCE for n, c in children.items()}
    given = dict.fromkeys(children, 0)
    # uma vaga por vez, para quem mais merece (método D'Hondt)
    room = slots if len(children) <= slots else slots - 1
    for _ in range(room):
        open_ones = [n for n in children if given[n] < len(children[n])]
        if not open_ones:
            break
        # filho sem vaga nenhuma vem antes quando há lugar para todos
        given[
            max(
                open_ones,
                key=lambda n: (
                    room >= len(children) and given[n] == 0,
                    worth[n] / (given[n] + 1),
                    n,
                ),
            )
        ] += 1

    places = []
    rest: list[str] = []
    for name, inside in children.items():
        if given[name]:
            places += _divide(inside, name, given[name], weights)
        else:
            rest += inside
    if len(rest) == 1:
        places.append((rest[0], rest, False))
    elif rest:
        places.append((folder or "./", rest, True))
    return places
