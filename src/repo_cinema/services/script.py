"""Etapa do roteiro: entrega o material à LLM, confere o que volta e grava."""

import re

from repo_cinema import prompts
from repo_cinema.domain import player, redaction, storyboard
from repo_cinema.domain import script as contract
from repo_cinema.domain.analysis import Analysis, Evidence
from repo_cinema.domain.script import Script
from repo_cinema.infra import output
from repo_cinema.services import architecture, mapping
from repo_cinema.services.repository import Project, get_project

# acima disto o vídeo começa a cansar
LONG_VIDEO_SECONDS = 8 * 60

# linha que só existe dentro de um bloco ainda aberto
_CONTINUES_BLOCK = re.compile(r"[}\])]|</|/>|>$|(else|elif|except|finally|catch)\b")

_MATERIAL = {
    "summary": True,
    "components": True,
    "connections": True,
    "flows": True,
    "data": True,
    "decisions": True,
    "failures": True,
    "how_to_change": True,
    "operations": {"observability"},
}


def prepare_script(project_id: str) -> dict:
    project = get_project(project_id)

    return {
        "instructions": prompts.script_instructions(),
        "material": _analysis_of(project).model_dump(include=_MATERIAL),
    }


def validate_script(project_id: str, script: Script) -> dict:
    project = get_project(project_id)
    analysis = _analysis_of(project)
    errors: list[str] = []
    code: dict[tuple[int, int], dict] = {}

    _check_topics(script, errors)

    ids = {c.id for c in analysis.components}
    linked = {frozenset((c.source, c.target)) for c in analysis.connections}

    for c, chapter in enumerate(script.chapters):
        for s, scene in enumerate(chapter.scenes):
            where = f"chapters[{c}].scenes[{s}]"
            words = len(scene.narration.split())
            if words > contract.MAX_WORDS_PER_SCENE:
                errors.append(
                    f"{where}: narração com {words} palavras; o máximo é "
                    f"{contract.MAX_WORDS_PER_SCENE}. Divida a cena."
                )
            if not (scene.highlight or scene.arrows or scene.bullets or scene.code):
                errors.append(f"{where}: a cena não mostra nada na tela")

            errors += [
                f"{where}: componente inexistente: {value}"
                for value in scene.highlight
                if value not in ids
            ]
            errors += [
                f"{where}: a análise não liga {a.source} a {a.target}"
                for a in scene.arrows
                if frozenset((a.source, a.target)) not in linked
            ]

            if scene.code:
                cut, error = _cut(project, scene.code)
                if error:
                    errors.append(f"{where}: {error}")
                else:
                    code[c, s] = cut

    result = {
        "valid": not errors,
        "errors": errors[: architecture.MAX_ERRORS],
        "total_errors": len(errors),
        "warnings": [],
    }
    if errors:
        return result

    board = storyboard.build(project.name, analysis, script, code)
    report = project.cache.get("report", "")
    # o documento é texto da LLM: pode ter copiado um segredo do código
    board["report"] = "\n".join(redaction.redact(report.split("\n")))
    result["warnings"] = _warnings(analysis, script, board["duration"])
    result["duration_seconds"] = board["duration"]
    result["scenes"] = sum(len(c.scenes) for c in script.chapters)
    path = output.save(project.slug, "player.html", player.render(board))
    result["saved_to"] = str(path)
    # o relatório já está dentro da página: sobra um arquivo só para o usuário
    output.remove(project.slug, "relatorio.md", "storyboard.json")
    return result


def _analysis_of(project: Project) -> Analysis:
    analysis = project.cache.get("analysis")
    if analysis is None:
        raise ValueError(
            "Ainda não há análise validada. Chame validate_analysis até valid ser "
            "verdadeiro."
        )
    return analysis


def _check_topics(script: Script, errors: list[str]) -> None:
    topics = [chapter.topic for chapter in script.chapters]

    missing = [topic for topic in contract.TOPICS if topic not in topics]
    if missing:
        errors.append(f"faltam capítulos com topic: {', '.join(missing)}")

    if topics.count("flow") > contract.MAX_FLOW_CHAPTERS:
        errors.append(
            f"no máximo {contract.MAX_FLOW_CHAPTERS} capítulos de fluxo: fique com os "
            "principais"
        )

    if topics != sorted(topics, key=contract.TOPICS.index):
        errors.append(f"a ordem dos capítulos é: {', '.join(contract.TOPICS)}")


def _cut(project: Project, cut: contract.CodeCut) -> tuple[dict | None, str | None]:
    if cut.end_line - cut.start_line >= contract.MAX_CODE_LINES:
        return None, f"o trecho de código passa de {contract.MAX_CODE_LINES} linhas"

    evidence = Evidence(**cut.model_dump())
    error = architecture.evidence_error(project, evidence)
    if error:
        return None, error

    path, text = mapping.load_text(project.project_id, cut.path)
    source = mapping.split_lines(text)
    lines = source[cut.start_line - 1 : cut.end_line]
    if _leaves_block_open(lines, source[cut.end_line :]):
        return None, (
            f"o trecho de {path} termina na linha {cut.end_line} e deixa um bloco "
            "pela metade: mude o fim, para incluir o resto ou parar antes da linha "
            f"que o abre. Se passar de {contract.MAX_CODE_LINES} linhas, avance "
            "também o início"
        )
    shown = redaction.redact(lines)
    return {"path": path, "start_line": cut.start_line, "lines": shown}, None


def _leaves_block_open(lines: list[str], rest: list[str]) -> bool:
    """O trecho para antes de acabar um bloco que ele mesmo mostra.

    Comandos inteiros do meio de um corpo longo são aceitos: funções passam do limite
    de linhas. A checagem é por recuo e pelas palavras que fecham ou continuam um
    bloco, sem interpretar a linguagem.
    """
    shown = [line for line in lines if line.strip()]
    following = next((line for line in rest if line.strip()), "")
    if not shown or not following:
        return False
    level = min(_indent(shown[0]), _indent(shown[-1]))
    # fechamento ou continuação abaixo desse nível é de um bloco que o trecho não mostra
    if _CONTINUES_BLOCK.match(following.strip()):
        return _indent(following) >= level
    # chave sozinha abre o bloco do cabeçalho mostrado; depois de vírgula é item de lista
    if following.strip() == "{" and not shown[-1].rstrip().endswith(","):
        return _indent(following) >= level
    # mais recuada que a primeira ou a última: o que uma delas abriu continua
    return _indent(following) > level


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())


def _warnings(analysis: Analysis, script: Script, seconds: float) -> list[str]:
    warnings: list[str] = []

    flow_chapters = sum(chapter.topic == "flow" for chapter in script.chapters)
    expected = min(len(analysis.flows), contract.MAX_FLOW_CHAPTERS)
    if flow_chapters < expected:
        # a análise não marca quais fluxos são rotina de equipe; quem escreve decide
        warnings.append(
            f"O vídeo tem {flow_chapters} capítulos de fluxo; cabem até {expected}. "
            "Se o que ficou de fora é deploy ou rotina de equipe, ignore este aviso"
        )

    shown = _shown(script.chapters)
    debuts = _shown([c for c in script.chapters if c.topic == "change"]) - _shown(
        [c for c in script.chapters if c.topic != "change"]
    )
    if debuts:
        names = [c.name for c in analysis.components if c.id in debuts]
        warnings.append(
            f"Peças que estreiam no último capítulo: {', '.join(names)}. "
            "Apresente antes ou deixe de fora"
        )

    unused = [c.name for c in analysis.components if c.id not in shown]
    if unused:
        warnings.append(f"Peças que nunca aparecem: {', '.join(unused)}")

    if seconds > LONG_VIDEO_SECONDS:
        warnings.append(f"O vídeo passa de {LONG_VIDEO_SECONDS // 60} minutos")

    return warnings


def _shown(chapters: list[contract.Chapter]) -> set[str]:
    return {
        value
        for chapter in chapters
        for scene in chapter.scenes
        for value in [
            *scene.highlight,
            *(a.source for a in scene.arrows),
            *(a.target for a in scene.arrows),
        ]
    }
