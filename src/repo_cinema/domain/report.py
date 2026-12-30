"""Modelo do documento de leitura: transforma a análise validada em Markdown.

A estrutura é sempre a mesma e é montada aqui, não pela LLM.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass

from repo_cinema.domain.analysis import Analysis, Claim, Evidence
from repo_cinema.domain.diagram import messages

_LABELS = {"fact": "fato", "inference": "dedução", "unknown": "não encontrado"}
_KINDS = {
    "person": "pessoa",
    "screen": "tela",
    "service": "serviço",
    "database": "banco de dados",
    "cache": "cache",
    "storage": "arquivos",
    "queue": "fila",
    "job": "tarefa",
    "gateway": "porta de entrada",
    "cdn": "CDN",
    "external": "externo",
}
_OPERATIONS = (
    ("Configuração", "configuration"),
    ("Deploy", "deploy"),
    ("CI", "ci"),
    ("Observabilidade", "observability"),
    ("Testes", "tests"),
)
MAX_LISTED_FILES = 30


@dataclass(frozen=True)
class Coverage:
    """O que foi aberto durante a análise. Quem calcula é o servidor, não a LLM."""

    total: int = 0
    opened: int = 0
    # arquivos importantes que ninguém abriu, ou que foram abertos só em parte
    unread: tuple[str, ...] = ()
    partial: tuple[str, ...] = ()
    undescribed_folders: tuple[str, ...] = ()


def render(name: str, analysis: Analysis, coverage: Coverage) -> str:
    names = {c.id: c.name for c in analysis.components}
    refs = _References()
    told = messages(analysis)

    lines = [
        f"# {name}",
        "",
        analysis.summary,
        "",
        f"**Para quem é:** {analysis.audience}",
        "",
        "**O que se faz com ele:**",
        "",
        *(
            f"- {' '.join(c.text.split())} *({_LABELS[c.kind]})* "
            f"{_marks(refs(c.evidence))}".rstrip()
            for c in analysis.uses
        ),
        "",
        (
            "> **Certeza:** *fato* está no código, *dedução* é uma conclusão e "
            "*não encontrado* não aparece nos arquivos lidos. Os números na coluna "
            "**Prova** apontam para a lista [Onde conferir](#onde-conferir)."
        ),
        "",
        "## 1. Visão geral",
        "",
        *_diagram(analysis),
        "",
        *_table(
            ("Peça", "Tipo", "O que faz", "Prova"),
            (
                (
                    f"**{c.name}**",
                    ", ".join(filter(None, (_KINDS[c.kind], c.technology))),
                    c.responsibility,
                    refs(c.evidence),
                )
                for c in analysis.components
            ),
        ),
        "",
        "## 2. Como as peças conversam",
        "",
        *_table(
            ("De", "Para", "Como", "O que trafega", "Prova"),
            (
                (
                    names[c.source],
                    names[c.target],
                    f"{c.protocol} (assíncrono)" if n in told else c.protocol,
                    c.data,
                    refs(c.evidence),
                )
                for n, c in enumerate(analysis.connections)
            ),
        ),
        "",
        "## 3. Principais fluxos",
    ]

    for number, flow in enumerate(analysis.flows, 1):
        lines += [
            "",
            f"### 3.{number} {flow.name}",
            "",
            *_table(
                ("Passo", "Peça", "O que acontece", "Prova"),
                (
                    (str(n), names[s.component], s.action, refs(s.evidence))
                    for n, s in enumerate(flow.steps, 1)
                ),
            ),
            "",
            f"**Se der errado** *({_LABELS[flow.on_error.kind]})*: "
            f"{flow.on_error.text} {_marks(refs(flow.on_error.evidence))}".rstrip(),
        ]

    lines += [
        "",
        "## 4. Onde ficam os dados",
        "",
        *_table(
            ("Dado", "Certeza", "Prova"),
            (_claim_row(c, refs) for c in analysis.data),
        ),
        "",
        "## 5. Decisões e seu preço",
        "",
        *_table(
            ("Decisão", "Ganho", "Custo", "Por quê", "Prova"),
            (
                (
                    f"**{d.choice}**",
                    d.gain,
                    d.cost,
                    f"{d.reason.text} *({_LABELS[d.reason.kind]})*",
                    refs(d.reason.evidence),
                )
                for d in analysis.decisions
            ),
        ),
        "",
        "## 6. O que pode quebrar",
        "",
        *_table(
            ("Situação", "O que acontece", "Certeza", "Prova"),
            (
                (f"**{f.trigger}**", *_claim_row(f.effect, refs))
                for f in analysis.failures
            ),
        ),
        "",
        "## 7. Operação",
    ]

    for title, key in _OPERATIONS:
        claims = getattr(analysis.operations, key)
        lines += [
            "",
            f"### {title}",
            "",
            *_table(
                ("Informação", "Certeza", "Prova"),
                (_claim_row(c, refs) for c in claims),
            ),
        ]

    lines += [
        "",
        "## 8. Por onde começar uma mudança",
        "",
        *_table(
            ("Como", "Certeza", "Prova"),
            (_claim_row(c, refs) for c in analysis.how_to_change),
        ),
        "",
        "## 9. Pastas",
        "",
        *_table(
            ("Pasta", "Para que serve"),
            ((f"`{f.path}`", f.purpose) for f in analysis.folders),
        ),
        "",
        "## 10. O que ficou de fora",
        "",
        *_table(
            ("Pergunta em aberto", "Por que ficou sem resposta"),
            ((u.question, u.reason) for u in analysis.unknowns),
        ),
        "",
        *_coverage(coverage),
        "",
        "## Onde conferir",
        "",
        *_table(("Nº", "Arquivo", "Linhas"), refs.rows()),
    ]

    return "\n".join(lines)


class _References:
    """Numera cada trecho citado uma única vez, na ordem em que aparece."""

    def __init__(self) -> None:
        self._numbers: dict[tuple[str, int, int], int] = {}

    def __call__(self, evidence: list[Evidence]) -> str:
        found = dict.fromkeys(
            self._numbers.setdefault(
                (e.path, e.start_line, e.end_line), len(self._numbers) + 1
            )
            for e in evidence
        )
        return ", ".join(str(number) for number in found)

    def rows(self) -> Iterable[tuple[str, str, str]]:
        for (path, start, end), number in self._numbers.items():
            span = str(start) if start == end else f"{start}-{end}"
            yield str(number), f"`{path}`", span


def _diagram(analysis: Analysis) -> list[str]:
    # nas setas vai só o protocolo; o que trafega está na tabela
    arrows: dict[tuple[str, str], list[str]] = {}
    for link in analysis.connections:
        arrows.setdefault((link.source, link.target), []).append(_safe(link.protocol))

    lines = ["```mermaid", "flowchart LR"]
    lines += [f'    n_{c.id}["{_safe(c.name)}"]' for c in analysis.components]
    lines += [
        f'    n_{source} -->|"{" / ".join(dict.fromkeys(labels))}"| n_{target}'
        for (source, target), labels in arrows.items()
    ]
    return [*lines, "```"]


def _coverage(coverage: Coverage) -> list[str]:
    lines = [
        "### Cobertura da leitura",
        "",
        (
            f"Foram abertos {coverage.opened} dos {coverage.total} arquivos do mapa, "
            "inteiros ou em parte."
        ),
    ]
    for title, items in (
        ("Arquivos importantes não abertos", coverage.unread),
        ("Arquivos importantes lidos só em parte", coverage.partial),
        ("Pastas com código sem descrição", coverage.undescribed_folders),
    ):
        if not items:
            continue
        shown = ", ".join(f"`{item}`" for item in items[:MAX_LISTED_FILES])
        rest = len(items) - MAX_LISTED_FILES
        more = f" e mais {rest}" if rest > 0 else ""
        lines += ["", f"**{title}:** {shown}{more}."]

    return lines


def _claim_row(claim: Claim, refs: _References) -> tuple[str, str, str]:
    return claim.text, _LABELS[claim.kind], refs(claim.evidence)


def _table(header: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> list[str]:
    return [
        "| " + " | ".join(header) + " |",
        "|" + " --- |" * len(header),
        *("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows),
    ]


def _cell(text: str) -> str:
    # quebra de linha ou barra vertical desmontariam a tabela
    return " ".join(text.split()).replace("|", "\\|") or "-"


def _marks(numbers: str) -> str:
    return f"(prova: {numbers})" if numbers else ""


def _safe(label: str) -> str:
    # caracteres que quebrariam a sintaxe do Mermaid
    return re.sub(r'[\[\]{}()|"<>`\n\r;]', " ", label).strip()
