"""Modelo do documento de leitura: transforma a análise validada em Markdown.

A estrutura é sempre a mesma e é montada aqui, não pela LLM.
"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from itertools import groupby, pairwise
from textwrap import shorten
from urllib.parse import quote

from repo_cinema.domain import terms
from repo_cinema.domain.analysis import (
    Analysis,
    Claim,
    Component,
    Evidence,
    Recipe,
    RecipeStep,
    StartHere,
    Term,
)
from repo_cinema.domain.diagram import messages

_LABELS = {"inference": "dedução", "unknown": "não encontrado"}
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
# em que grupo entram as peças que não são parte do produto
_OUTSIDE = {"person": "Quem usa", "external": "Serviços de fora"}
# da mais fácil à mais difícil; sem nível, vem antes
_LEVELS = {
    "": "",
    "small": "*Pequena:* boa para a primeira vez.",
    "medium": "*Média:* muda o comportamento e pede teste.",
    "deep": "*Atravessa o sistema:* antes, confira dados e clientes de outras versões.",
}
_SIZES = {"": "-", "small": "pequena", "medium": "média", "deep": "grande"}
_DOCKER = re.compile(r"\bdocker\b")
MAX_LISTED_FILES = 30
# mais que isso em um parágrafo só ninguém lê: vira tabela
MAX_WORDS_IN_A_ROW = 4
# letras do assunto na lista de provas
MAX_SUBJECT = 60


@dataclass(frozen=True)
class Coverage:
    """O que foi aberto durante a análise. Quem calcula é o servidor, não a LLM."""

    total: int = 0
    opened: int = 0
    # arquivos importantes que ninguém abriu, ou que foram abertos só em parte
    unread: tuple[str, ...] = ()
    partial: tuple[str, ...] = ()
    undescribed_folders: tuple[str, ...] = ()


def render(
    name: str, analysis: Analysis, coverage: Coverage, file_url: str | None = None
) -> str:
    """file_url: modelo do endereço de um arquivo, com {path} e {line}."""
    refs = _References(file_url)
    sections = (
        ("Em 1 minuto", _in_a_minute(analysis, refs)),
        ("Comece por aqui", _start_here(analysis, refs)),
        ("Quero mudar", _recipes(analysis, refs)),
        ("Como funciona", _how_it_works(analysis, refs)),
        ("Dados, decisões e riscos", _data_and_risks(analysis, refs)),
        ("Para consulta", _reference(analysis, coverage, refs)),
        # por último: lista o que as outras citaram
        ("Onde conferir", _sources(refs)),
    )
    lines = [f"# {name}", "", _flat(analysis.summary)]
    pending = list(analysis.glossary)
    for title, body in sections:
        if title == "Para consulta":
            text = "\n".join([*lines, *body])
            body = [*_words(analysis.glossary, text), *body]
            pending = []  # dali em diante, todas já foram explicadas
        if title == "Comece por aqui":
            # quem nunca programou começa aqui: até as palavras comuns são ditas.
            # Nas outras seções, a dica da página explica
            words = terms.common_in("\n".join(body), analysis.glossary)
            pending += [word for word in words if word.term in terms.FIRST_STEPS]
        if body:
            lines += ["", f"## {title}", "", *_explained(body, pending)]
    return "\n".join(lines)


def _words(glossary: list[Term], text: str) -> list[str]:
    known = [*glossary, *terms.common_in(text, glossary)]
    if not known:
        return []
    return [
        "### Palavras do projeto e da programação",
        "",
        *_table(("Palavra", "O que é"), ((f"**{t.term}**", t.meaning) for t in known)),
        "",
    ]


def _explained(body: list[str], pending: list[Term]) -> list[str]:
    """Põe, ao fim de cada parte, as palavras do glossário que estreiam nela."""
    if not pending:
        return body
    starts = [n for n, line in enumerate(body) if line.startswith("### ")]
    lines = []
    for start, end in pairwise([0, *starts, len(body)]):
        part = body[start:end]
        # endereço de link não é texto lido
        text = re.sub(r"\]\([^)]*\)", "]", "\n".join(part))
        new = [term for term in pending if terms.cites(text, term.term)]
        for term in new:
            pending.remove(term)
        lines += part
        if len(new) > MAX_WORDS_IN_A_ROW:
            rows = ((f"**{t.term}**", _sentence(t.meaning)) for t in new)
            lines += ["", *_table(("Palavras novas", "O que são"), rows), ""]
        elif new:
            told = " ".join(f"**{_flat(t.term)}:** {_sentence(t.meaning)}" for t in new)
            lines += ["", f"> Palavras novas. {told}", ""]
    return lines


def _sentence(text: str) -> str:
    text = _flat(text)
    return text if text.endswith((".", "!", "?")) else f"{text}."


class _References:
    """Prova junto da frase. O que foi citado vai também para Onde conferir."""

    def __init__(self, file_url: str | None) -> None:
        self._file_url = file_url
        self._used: dict[tuple[str, int, int], dict[str, None]] = {}

    def __call__(self, evidence: list[Evidence], subject: str) -> str:
        """A primeira prova, em um link curto. subject: o que ela sustenta."""
        for e in evidence:
            used = self._used.setdefault((e.path, e.start_line, e.end_line), {})
            used[_short(subject)] = None
        if not evidence:
            return ""
        first = evidence[0]
        name = first.path.rsplit("/", 1)[-1]
        return self.link(f"{name}:{first.start_line}", first.path, first.start_line)

    def link(self, label: str, path: str, line: int = 1) -> str:
        if not self._file_url:
            return f"`{label}`"
        # colchete no nome ([id].tsx) fecharia o link antes da hora
        label = label.replace("[", "‹").replace("]", "›")
        url = self._file_url.format(path=quote(path), line=line)
        return f"[{label}]({url})"

    def rows(self) -> Iterable[tuple[str, str]]:
        for (path, start, end), subjects in sorted(self._used.items()):
            span = str(start) if start == end else f"{start}-{end}"
            yield self.link(f"{path}:{span}", path, start), "; ".join(subjects)


def _in_a_minute(analysis: Analysis, refs: _References) -> list[str]:
    names = {c.id: c.name for c in analysis.components}
    main = analysis.flows[0]
    path = [names[step.component] for step in main.steps]
    # a mesma peça em passos seguidos aparece uma vez
    path = [name for name, _ in groupby(path)]

    lines = [
        f"**Para quem é:** {_flat(analysis.audience)}",
        "",
        "**O que dá para fazer:**",
        "",
        *(_claim(c, refs) for c in analysis.uses),
        "",
    ]
    return [
        *lines,
        f"**O caminho principal, {_flat(main.name)}:** {' → '.join(path)}",
        "",
        (
            "> O link ao lado da frase abre o trecho do código que a sustenta. "
            "*(dedução)* é uma conclusão nossa; *(não encontrado)*, algo que não "
            "aparece nos arquivos lidos."
        ),
    ]


def _start_here(analysis: Analysis, refs: _References) -> list[str]:
    guide = analysis.start_here
    if guide is None:
        return []
    lines = []
    if needs := _needs(guide):
        lines += ["**Instale antes:**", "", *(f"- {need}" for need in needs), ""]
    if guide.run:
        lines += ["**Rode o projeto**, no terminal, um comando por vez:", ""]
        if any(_DOCKER.search(command) for command in guide.run):
            lines += [
                "Antes, abra o Docker: os comandos só funcionam com ele ligado.",
                "",
            ]
    after = guide.result_after or len(guide.run)
    if guide.explain:
        cautions = {c.command: c.text for c in guide.cautions}
        for n, (command, told) in enumerate(
            zip(guide.run, guide.explain, strict=True), 1
        ):
            lines += [f"**{n}.** {_flat(told)}", ""]
            if n in cautions:
                lines += [f"> **Cuidado:** {_flat(cautions[n])}", ""]
            lines += ["```bash", command, "```", ""]
            if n == after:
                lines += _result(guide)
    else:
        if guide.run:
            lines += ["```bash", *guide.run, "```", ""]
        for caution in guide.cautions:
            told = f"no comando {caution.command}, {_flat(caution.text)}"
            lines += [f"> **Cuidado:** {told}", ""]
        lines += _result(guide)
    if guide.files:
        lines += [
            "**Leia estes arquivos, nesta ordem:**",
            "",
            *(
                f"{n}. {refs.link(file.path, file.path)}: {_flat(file.why)}"
                for n, file in enumerate(guide.files, 1)
            ),
            "",
        ]
    if guide.pull_request:
        lines += [
            "**Antes de abrir um pull request:**",
            "",
            *(_claim(c, refs) for c in guide.pull_request),
            "",
            "**Para enviar a mudança:** se você não é da equipe, faça antes um fork no "
            + "GitHub (a sua cópia do projeto) e baixe a cópia. Na pasta do projeto:",
            "",
            "```bash",
            "git switch -c minha-mudanca",
            "git add -p",
            'git commit -m "O que mudou"',
            "git push -u origin minha-mudanca",
            "```",
            "",
            "O GitHub mostra um link para abrir o pull request.",
        ]
    return lines


def _needs(guide: StartHere) -> list[str]:
    needs = [_flat(need) for need in guide.needs]
    for tool, use in (("Git", "para baixar o código"), ("Docker", "roda o sistema")):
        used = any(re.search(rf"\b{tool.lower()}\b", line) for line in guide.run)
        if used and not any(re.search(rf"\b{tool}\b", need) for need in needs):
            needs.insert(0, f"{tool}, {use}")
    return needs


def _result(guide: StartHere) -> list[str]:
    lines = []
    if guide.result:
        lines += [f"**O que você deve ver:** {_flat(guide.result)}", ""]
    if guide.account:
        lines += [f"**Conta inicial:** {_flat(guide.account)}", ""]
    return lines


def _recipes(analysis: Analysis, refs: _References) -> list[str]:
    recipes = sorted(analysis.recipes, key=lambda r: list(_LEVELS).index(r.level))
    lines = []
    if len(recipes) > 2:
        lines += [
            *_table(
                ("Mudança", "Tamanho", "Arquivos"),
                (
                    (
                        f"[{_title(r.goal)}](#{_anchor(r.goal)})",
                        _SIZES[r.level],
                        str(len({step.path for step in r.steps})),
                    )
                    for r in recipes
                ),
            ),
            "",
        ]
    for recipe in recipes:
        lines += _recipe(recipe, refs)
    if analysis.defaults:
        lines += [
            "### Valores que já vêm prontos",
            "",
            *_table(
                ("O que", "Valor", "Onde mudar"),
                (
                    (d.name, d.value, _place(d.path, d.line, refs))
                    for d in analysis.defaults
                ),
            ),
            "",
        ]
    if lines:
        lines += ["### Outras mudanças", ""]
    return [*lines, *(_claim(c, refs) for c in analysis.how_to_change)]


def _recipe(recipe: Recipe, refs: _References) -> list[str]:
    lines = [f"### {_title(recipe.goal)}", ""]
    if recipe.level:
        lines += [_LEVELS[recipe.level], ""]
    for n, step in enumerate(recipe.steps, 1):
        # "Some o nome à lista" se lê como "sumir"
        change = re.sub(r"^Some (?=[oa]s? |um)", "Acrescente ", _flat(step.change))
        code = _code(step)
        if code and lines[-1].startswith("```"):
            lines.append("")
        lines += [f"{n}. {_place(step.path, step.line, refs)}: {change}", *code]
    lines += ["", f"**Confira:** {_flat(recipe.check)}", ""]
    if recipe.similar:
        lines += [f"**Para fazer outra parecida:** {_flat(recipe.similar)}", ""]
    if recipe.risk:
        lines += [f"> **Cuidado:** {_flat(recipe.risk)}", ""]
    return lines


def _code(step: RecipeStep) -> list[str]:
    """Dois blocos seguidos: a página os põe lado a lado."""
    lines = []
    for name, code in (("antes", step.before), ("depois", step.after)):
        if code:
            lines += ["", f"```{name}", *code, "```"]
    return lines


def _title(text: str) -> str:
    # sem o ponto: "O banco cai.:" ficaria estranho
    text = _flat(text).rstrip(" .:;")
    return f"{text[:1].upper()}{text[1:]}"


def _anchor(text: str) -> str:
    """O mesmo endereço que a página dá ao título."""
    plain = unicodedata.normalize("NFD", _title(text).lower())
    plain = re.sub(r"[\u0300-\u036f]", "", plain)
    return re.sub(r"[^a-z0-9]+", "-", plain).strip("-")


def _place(path: str, line: int | None, refs: _References) -> str:
    return refs.link(f"{path}:{line}" if line else path, path, line or 1)


def _how_it_works(analysis: Analysis, refs: _References) -> list[str]:
    names = {c.id: c.name for c in analysis.components}
    lines = _diagram(analysis)
    for flow in analysis.flows:
        lines += [
            "",
            f"### {_flat(flow.name)}",
            "",
            *(
                _join(
                    f"{n}. **{names[step.component]}:** {_flat(step.action)}",
                    refs(step.evidence, f"{flow.name}, passo {n}"),
                )
                for n, step in enumerate(flow.steps, 1)
            ),
            "",
            f"**Se der errado:** {_told(flow.on_error, refs)}",
        ]
    return lines


def _data_and_risks(analysis: Analysis, refs: _References) -> list[str]:
    lines = [
        "### Onde ficam os dados",
        "",
        *(_claim(c, refs) for c in analysis.data),
        "",
        "### Decisões e seu preço",
    ]
    for decision in analysis.decisions:
        lines += [
            "",
            f"**{_title(decision.choice)}**",
            "",
            f"- Ganho: {_flat(decision.gain)}",
            f"- Custo: {_flat(decision.cost)}",
            f"- Por quê: {_told(decision.reason, refs, decision.choice)}",
        ]
        if decision.alternative:
            lines.append(f"- O que ficou de lado: {_flat(decision.alternative)}")
    for title, production in (
        ("Riscos de quem põe no ar", True),
        ("O que pode quebrar", False),
    ):
        found = [f for f in analysis.failures if f.production == production]
        if found:
            lines += [
                "",
                f"### {title}",
                "",
                *(
                    f"- **{_title(f.trigger)}:** {_told(f.effect, refs, f.trigger)}"
                    for f in found
                ),
            ]
    return lines


def _reference(analysis: Analysis, coverage: Coverage, refs: _References) -> list[str]:
    names = {c.id: c.name for c in analysis.components}
    told = messages(analysis)
    lines = [
        "### Peças",
        "",
        *_table(
            ("Peça", "Parte", "O que faz", "Onde fica", "Prova"),
            (
                (
                    f"**{c.name}** ({_kind(c)})",
                    c.group or _OUTSIDE.get(c.kind, ""),
                    c.responsibility,
                    ", ".join(f"`{path}`" for path in c.paths[:3]),
                    refs(c.evidence, c.name),
                )
                for c in analysis.components
            ),
        ),
        "",
        "### Quem fala com quem",
        "",
        *_table(
            ("De", "Para", "Como", "O que passa", "Prova"),
            (
                (
                    names[c.source],
                    names[c.target],
                    f"{c.protocol} (assíncrono)" if n in told else c.protocol,
                    c.data,
                    refs(c.evidence, f"{names[c.source]} → {names[c.target]}"),
                )
                for n, c in enumerate(analysis.connections)
            ),
        ),
    ]
    for title, key in _OPERATIONS:
        claims = getattr(analysis.operations, key)
        lines += ["", f"### {title}", "", *(_claim(c, refs) for c in claims)]
    return [
        *lines,
        "",
        "### Pastas",
        "",
        *_table(
            ("Pasta", "Para que serve"),
            ((f"`{f.path}`", f.purpose) for f in analysis.folders),
        ),
        "",
        "### Perguntas em aberto",
        "",
        *_table(
            ("Pergunta", "Por que ficou sem resposta"),
            ((u.question, u.reason) for u in analysis.unknowns),
        ),
        "",
        *_coverage(coverage),
    ]


def _kind(component: Component) -> str:
    return ", ".join(filter(None, (_KINDS[component.kind], component.technology)))


def _sources(refs: _References) -> list[str]:
    rows = list(refs.rows())
    return _table(("Trecho", "O que ele prova"), rows) if rows else []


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


def _claim(claim: Claim, refs: _References) -> str:
    return f"- {_told(claim, refs)}"


def _told(claim: Claim, refs: _References, subject: str = "") -> str:
    """Só o que não é fato vem marcado: o resto já tem o link da prova."""
    mark = "" if claim.kind == "fact" else f"*({_LABELS[claim.kind]})*"
    return _join(_flat(claim.text), mark, refs(claim.evidence, subject or claim.text))


def _join(*parts: str) -> str:
    return " ".join(filter(None, parts))


def _flat(text: str) -> str:
    # uma quebra de linha no texto começaria outro bloco do Markdown
    return " ".join(text.split())


def _short(text: str) -> str:
    return shorten(_flat(text), MAX_SUBJECT, placeholder="...")


def _table(header: tuple[str, ...], rows: Iterable[tuple[str, ...]]) -> list[str]:
    return [
        "| " + " | ".join(header) + " |",
        "|" + " --- |" * len(header),
        *("| " + " | ".join(_cell(c) for c in row) + " |" for row in rows),
    ]


def _cell(text: str) -> str:
    # quebra de linha ou barra vertical desmontariam a tabela
    return _flat(text).replace("|", "\\|") or "-"


def _safe(label: str) -> str:
    # caracteres que quebrariam a sintaxe do Mermaid
    return re.sub(r'[\[\]{}()|"<>`\n\r;]', " ", label).strip()
