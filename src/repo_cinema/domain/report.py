"""Transforma a análise validada em um texto com o diagrama do sistema."""

import re

from repo_cinema.domain.analysis import Analysis, Claim, Evidence

_LABELS = {"fact": "fato", "inference": "dedução", "unknown": "não encontrado"}


def render(name: str, analysis: Analysis) -> str:
    lines = [f"# {name}", "", analysis.summary, "", "## Visão geral", "```mermaid"]
    lines.append("flowchart LR")
    lines += [f'    n_{c.id}["{_safe(c.name)}"]' for c in analysis.components]
    lines += [
        f'    n_{c.source} -->|"{_safe(c.protocol)}: {_safe(c.data)}"| n_{c.target}'
        for c in analysis.connections
    ]
    lines += ["```", "", "## Pastas"]
    lines += [f"- `{f.path}`: {f.purpose}" for f in analysis.folders]

    lines += ["", "## Peças"]
    lines += [
        f"- **{c.name}** ({c.kind}): {c.responsibility} {_refs(c.evidence)}"
        for c in analysis.components
    ]

    lines += ["", "## Quem fala com quem"]
    names = {c.id: c.name for c in analysis.components}
    lines += [
        f"- {names[c.source]} → {names[c.target]} ({c.protocol}): {c.data} "
        f"{_refs(c.evidence)}"
        for c in analysis.connections
    ]

    for flow in analysis.flows:
        lines += ["", f"## Fluxo: {flow.name}"]
        lines += [
            f"{n}. **{names[s.component]}:** {s.action} {_refs(s.evidence)}"
            for n, s in enumerate(flow.steps, 1)
        ]
        lines.append(f"\nSe der errado: {_claim(flow.on_error)}")

    lines += ["", "## Dados"] + [f"- {_claim(c)}" for c in analysis.data]

    lines += ["", "## Decisões e preço"]
    lines += [
        f"- **{d.choice}.** Ganho: {d.gain}. Custo: {d.cost}. "
        f"Porquê: {_claim(d.reason)}"
        for d in analysis.decisions
    ]

    lines += ["", "## O que pode quebrar"]
    lines += [f"- **{f.trigger}:** {_claim(f.effect)}" for f in analysis.failures]

    lines += ["", "## Operação"]
    for title, claims in (
        ("Configuração", analysis.operations.configuration),
        ("Deploy", analysis.operations.deploy),
        ("CI", analysis.operations.ci),
        ("Observabilidade", analysis.operations.observability),
        ("Testes", analysis.operations.tests),
    ):
        lines += [f"**{title}**"] + [f"- {_claim(c)}" for c in claims]

    lines += ["", "## Como mudar"] + [f"- {_claim(c)}" for c in analysis.how_to_change]
    lines += ["", "## O que ficou sem resposta"]
    lines += [f"- {item}" for item in analysis.unknowns]

    return "\n".join(lines)


def _claim(claim: Claim) -> str:
    return f"{claim.text} _[{_LABELS[claim.kind]}]_ {_refs(claim.evidence)}".rstrip()


def _refs(evidence: list[Evidence]) -> str:
    refs = ", ".join(f"`{e.path}:{e.start_line}-{e.end_line}`" for e in evidence)
    return f"({refs})" if refs else ""


def _safe(label: str) -> str:
    # caracteres que quebrariam a sintaxe do Mermaid
    return re.sub(r'[\[\]{}()|"<>`\n\r;]', " ", label).strip()
