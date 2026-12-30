"""O diagrama completo: confere cada seta contra o código e monta os dados da página."""

import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import PurePosixPath

from repo_cinema.domain.analysis import Analysis, Component
from repo_cinema.domain.repository_map import RepositoryMap

MAX_MISSING = 8
# o mesmo teto que o prompt pede: acima dele, mais setas só atrapalham
MAX_CONNECTIONS = 32
# menos usos que isso podem ser só um detalhe
MIN_USES_TO_SUGGEST = 3
# um diagrama grande sem grupos vira um emaranhado
MIN_COMPONENTS_WITH_GROUPS = 7

# o que passa por fora do código: nenhum import mostra
_WIRE = re.compile(
    r"https?|\brest\b|graphql|rpc|web ?socket|\bws\b|\bsse\b|amqp|mqtt|kafka|fila|queue|"
    r"event|callback|mensag|pub/?sub|sql|\btcp|\budp|redis|webhook|smtp|e-?mail|socket|stdio|"
    r"stdin|\bcli\b|subprocess|arquivo|file|disco|\bipc\b|navegador|browser|bucket|\bs3\b",
    re.IGNORECASE,
)
_FAMILIES = (
    {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".vue", ".svelte"},
    {".java", ".kt", ".kts"},
)


@dataclass(frozen=True)
class Checked:
    """O que o código diz de cada seta, na ordem de analysis.connections."""

    # setas que o código deveria mostrar e não mostra: saem tracejadas
    unseen: frozenset[int] = frozenset()
    warnings: tuple[str, ...] = ()


def check(
    analysis: Analysis,
    graph: Mapping[str, set[str]],
    files: Iterable[str],
    places: RepositoryMap,
) -> Checked:
    owners = _owners(analysis.components, files)
    owned: dict[str, set[str]] = defaultdict(set)
    for path, ids in owners.items():
        for key in ids:
            owned[key].add(path)

    uses: Counter[tuple[str, str]] = Counter()
    for source, targets in graph.items():
        for target in targets:
            for a in owners.get(source, ()):
                for b in owners.get(target, ()):
                    if a != b and target not in owned[a] and source not in owned[b]:
                        uses[a, b] += 1

    speaking = {_family(path) for path, targets in graph.items() if targets}
    names = {c.id: c.name for c in analysis.components}
    unseen: set[int] = set()
    warnings: list[str] = []

    for n, link in enumerate(analysis.connections):
        a, b = link.source, link.target
        shared = {_family(p) for p in owned[a]} & {_family(p) for p in owned[b]}
        if (
            a == b
            or uses[a, b]
            or owned[a] & owned[b]
            or _WIRE.search(link.protocol)
            or not shared & speaking
        ):
            continue
        unseen.add(n)
        if uses[b, a]:
            warnings.append(
                f"connections[{n}]: no código é {names[b]} que usa {names[a]}, e não o "
                "contrário. Confira o sentido da seta"
            )
        else:
            warnings.append(
                f"connections[{n}]: nenhum arquivo de {names[a]} usa {names[b]}. Corrija, "
                "ou deixe se a ligação acontece em tempo de execução: ela sai tracejada"
            )

    drawn = {frozenset((c.source, c.target)) for c in analysis.connections}
    missing = [
        f"{names[a]} -> {names[b]} ({count} usos)"
        for (a, b), count in uses.most_common()
        if count >= MIN_USES_TO_SUGGEST and frozenset((a, b)) not in drawn
    ]
    if missing and len(analysis.connections) < MAX_CONNECTIONS:
        warnings.append(
            "Ligações que o código mostra e a análise não tem; inclua as que ajudam a "
            f"entender o sistema: {', '.join(missing[:MAX_MISSING])}. Confira antes: "
            "pode ser só o import de um tipo"
        )

    without_piece = [
        place.path
        for place in places.places
        if place.starred and not any(path in owners for path in place.files)
    ]
    if without_piece:
        warnings.append(
            "Lugares importantes do file_map que não estão em paths de nenhuma peça: "
            f"{', '.join(without_piece[:MAX_MISSING])}"
        )

    joined = {end for c in analysis.connections for end in (c.source, c.target)}
    alone = [c.name for c in analysis.components if c.id not in joined]
    if alone:
        warnings.append(f"Peças sem nenhuma seta: {', '.join(alone)}")

    ungrouped = [c for c in analysis.components if not c.group and _inside(c)]
    if len(analysis.components) >= MIN_COMPONENTS_WITH_GROUPS and ungrouped:
        warnings.append(
            f"Peças sem group: {', '.join(c.name for c in ungrouped)}. Use de 3 a 6 "
            "grupos, na ordem do caminho principal"
        )

    return Checked(frozenset(unseen), tuple(warnings))


def describe(analysis: Analysis, unseen: frozenset[int]) -> dict:
    """Peças, setas e fluxos como a página os desenha."""
    return {
        "components": [
            {
                "id": c.id,
                "name": c.name,
                "kind": c.kind,
                "group": c.group,
                "responsibility": c.responsibility,
                "files": _files(c),
            }
            for c in analysis.components
        ],
        "connections": [
            {
                "source": c.source,
                "target": c.target,
                "protocol": c.protocol,
                "data": c.data,
                "dashed": n in unseen,
            }
            for n, c in enumerate(analysis.connections)
        ],
        "flows": [
            {
                "name": flow.name,
                "steps": [
                    {"component": s.component, "action": s.action} for s in flow.steps
                ],
            }
            for flow in analysis.flows
        ],
    }


def _inside(component: Component) -> bool:
    return component.kind not in ("person", "external")


def _files(component: Component) -> list[dict]:
    first_line: dict[str, int | None] = {path: None for path in component.paths}
    for item in component.evidence:
        if first_line.get(item.path) is None:
            first_line[item.path] = item.start_line
    return [{"path": path, "line": line} for path, line in first_line.items()]


def _owners(
    components: Iterable[Component], files: Iterable[str]
) -> dict[str, set[str]]:
    """Arquivo -> peças. Vale o caminho mais específico que o contém."""
    claimed: dict[str, set[str]] = defaultdict(set)
    for component in components:
        # quem está fora do repositório não tem arquivo: a prova é de quem o chama
        if not _inside(component):
            continue
        # sem paths, a prova é a melhor pista de onde a peça mora
        for path in component.paths or [e.path for e in component.evidence]:
            claimed[path.strip("/")].add(component.id)

    owners: dict[str, set[str]] = {}
    for path in files:
        at = path
        while at:
            if at in claimed:
                owners[path] = claimed[at]
                break
            at = at.rpartition("/")[0]
    return owners


def _family(path: str) -> str:
    suffix = PurePosixPath(path).suffix.lower()
    for number, family in enumerate(_FAMILIES):
        if suffix in family:
            return str(number)
    return suffix
