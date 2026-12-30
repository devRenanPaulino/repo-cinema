"""Etapa do roteiro: entrega o material à LLM, confere o que volta e grava."""

import math
import re
import unicodedata
from fnmatch import fnmatchcase
from itertools import pairwise

from repo_cinema import prompts
from repo_cinema.domain import redaction, storyboard
from repo_cinema.domain import script as contract
from repo_cinema.domain.analysis import Analysis, Evidence
from repo_cinema.domain.script import Script
from repo_cinema.services import architecture, mapping, page, pictures, symbols
from repo_cinema.services.repository import Project, get_project

# linha que só existe dentro de um bloco ainda aberto
_CONTINUES_BLOCK = re.compile(r"[}\])]|</|/>|>$|(else|elif|except|finally|catch)\b")
# parâmetro dentro de um segmento de rota: {id}, <int:id>, [id], :id ou *
_PARAM = re.compile(
    r"\{(?:[^{}]|\{[^{}]*\})*\}|<[^<>]*>|\[[^\[\]]*\]|:\w+(?:\([^()]*\))?|\*+\w*"
)
# segmento que captura o resto do caminho, com as barras
_CATCH_ALL = re.compile(r"\*|\{\*|\{\w+:path\}|<path:|\[\.\.\.")

_MATERIAL = {
    "summary": True,
    "audience": True,
    "uses": True,
    "components": True,
    "connections": True,
    "flows": True,
    "data": True,
    "decisions": True,
    "failures": True,
    "how_to_change": True,
    "operations": True,
}


def prepare_script(project_id: str, mode: contract.Mode = "short") -> dict:
    project = get_project(project_id)
    material = _analysis_of(project).model_dump(include=_MATERIAL)
    # nem todo README tem imagem: sem nenhuma, a instrução nem fala nisso
    images = pictures.pictures_of(project)

    return {
        "mode": mode,
        "instructions": prompts.script_instructions(mode, has_pictures=bool(images)),
        "material": {"name": project.name, **material},
        "pictures": [
            {"id": p.id, "path": p.path, "alt": p.alt, "size": f"{p.width}x{p.height}"}
            for p in images
        ],
    }


def validate_script(project_id: str, script: Script) -> dict:
    project = get_project(project_id)
    analysis = _analysis_of(project)
    errors: list[str] = []
    code: dict[tuple[int, int], dict] = {}

    _check_topics(script, errors)

    ids = {c.id for c in analysis.components}
    calls: dict[str, set[str]] = {}
    linked: dict[str, set[str]] = {}
    for link in analysis.connections:
        calls.setdefault(link.source, set()).add(link.target)
        linked.setdefault(link.source, set()).add(link.target)
        linked.setdefault(link.target, set()).add(link.source)
    images = {p.id for p in pictures.pictures_of(project)}
    used_images: set[str] = set()

    for c, chapter in enumerate(script.chapters):
        for s, scene in enumerate(chapter.scenes):
            where = f"chapters[{c}].scenes[{s}]"
            narration, marks = storyboard.split_marks(scene.narration)
            words = len(narration.split())
            if words > contract.MAX_WORDS_PER_SCENE:
                errors.append(
                    f"{where}: narração com {words} palavras; o máximo é "
                    f"{contract.MAX_WORDS_PER_SCENE}. Divida a cena."
                )
            shown = (scene.highlight, scene.arrows, scene.bullets, scene.code)
            if not (any(shown) or scene.panel):
                errors.append(f"{where}: a cena não mostra nada na tela")
            if error := _mark_error(scene, narration, marks):
                errors.append(f"{where}: {error}")

            errors += [
                f"{where}: componente inexistente: {value}"
                for value in scene.highlight
                if value not in ids
            ]
            errors += [
                f"{where}: a análise não liga {a.source} a {a.target}, nem em "
                f"{contract.MAX_LINKS_PER_ARROW} ligações no mesmo sentido. "
                + "; ".join(_links_of(end, linked) for end in (a.source, a.target))
                for a in scene.arrows
                if not _joined(a.source, a.target, calls)
            ]

            # com code ou panel, o diagrama não aparece
            if scene.code or scene.panel:
                if scene.arrows:
                    errors.append(
                        f"{where}: arrows só aparecem no diagrama. Com code ou panel, "
                        "use highlight"
                    )
            elif len(pieces := _shown_in(scene)) > 1:
                ends = {end for a in scene.arrows for end in (a.source, a.target)}
                if loose := sorted(pieces - ends):
                    errors.append(
                        f"{where}: peças sem seta: {', '.join(loose)}. Mostre em arrows "
                        "o que passa entre elas, ou tire de highlight"
                    )

            if scene.code and scene.panel:
                errors.append(f"{where}: use code ou panel, não os dois")
            if scene.panel:
                errors += [
                    f"{where}: {error}"
                    for error in _panel_errors(project, scene.panel, images)
                ]
            if isinstance(scene.panel, contract.Picture):
                if scene.panel.id in used_images:
                    errors.append(
                        f"{where}: a imagem {scene.panel.id} já apareceu. Mostre aqui o "
                        "que mudou no exemplo"
                    )
                used_images.add(scene.panel.id)
            if scene.code and chapter.topic == "project":
                errors.append(
                    f"{where}: o capítulo project apresenta o projeto, sem código"
                )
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

    video = storyboard.build(script, code)
    result["warnings"] = _warnings(project, analysis, script, video["duration"])
    result["duration_seconds"] = video["duration"]
    result["scenes"] = sum(len(c.scenes) for c in script.chapters)
    # o outro modo, se já existir, continua no arquivo
    project.cache.setdefault("videos", {})[script.mode] = video
    result["saved_to"] = str(page.save(project))
    return result


def _analysis_of(project: Project) -> Analysis:
    analysis = project.cache.get("analysis")
    if analysis is None:
        raise ValueError(
            "Ainda não há análise validada. Chame validate_analysis até valid ser "
            "verdadeiro."
        )
    return analysis


def _links_of(piece: str, linked: dict[str, set[str]]) -> str:
    return f"{piece} se liga a: {', '.join(sorted(linked.get(piece, ()))) or 'nada'}"


def _joined(source: str, target: str, calls: dict[str, set[str]]) -> bool:
    """Uma seta pode resumir ligações seguidas, todas na ida ou todas na volta."""
    if source == target:
        return False
    for start, end in ((source, target), (target, source)):
        reached = {start}
        for _ in range(contract.MAX_LINKS_PER_ARROW):
            reached = {piece for r in reached for piece in calls.get(r, ())}
            if end in reached:
                return True
    return False


def _mark_error(
    scene: contract.Scene, narration: str, marks: list[tuple[int, int]]
) -> str | None:
    """Cada item da tela tem a sua marca na fala, e cada marca tem o seu item."""
    if "[" in narration or "]" in narration:
        return "colchetes na narration só servem para marcas como [1]"

    on_screen = scene.screen_items()
    total = on_screen + len(scene.bullets)
    # a primeira vez de cada marca, na ordem da fala
    first = list(dict.fromkeys(item for item, _ in marks))
    if set(first) != set(range(1, total + 1)):
        wanted = " ".join(f"[{n}]" for n in range(1, total + 1)) or "nenhuma"
        return (
            f"marcas esperadas na narration: {wanted}. São {on_screen} itens na tela "
            f"e {len(scene.bullets)} bullets, numerados nessa ordem"
        )
    for group in (
        [n for n in first if n <= on_screen],
        [n for n in first if n > on_screen],
    ):
        if group != sorted(group):
            return (
                "a primeira vez de cada marca segue a ordem da lista, e vieram "
                f"{', '.join(map(str, group))}. Reordene os itens como a fala os cita"
            )
    left = len(narration.split()) - max((before for _, before in marks), default=0)
    if marks and left < contract.MIN_WORDS_AFTER_MARK:
        return "a marca vem antes do trecho que fala do item, não depois dele"
    return None


def _check_topics(script: Script, errors: list[str]) -> None:
    topics = [chapter.topic for chapter in script.chapters]
    wanted = contract.FORMATS[script.mode]

    extra = [topic for topic in topics if topic not in wanted.topics]
    if extra:
        errors.append(f"o modo {script.mode} não tem topic: {', '.join(extra)}")
        return

    missing = [t for t in wanted.topics if t not in topics and t != "release"]
    if missing:
        errors.append(f"faltam capítulos com topic: {', '.join(missing)}")

    if topics.count("flow") > wanted.max_flows:
        errors.append(
            f"no máximo {wanted.max_flows} capítulo(s) de fluxo: fique com o principal"
        )

    if topics != sorted(topics, key=wanted.topics.index):
        errors.append(f"a ordem dos capítulos é: {', '.join(wanted.topics)}")


def _panel_errors(
    project: Project, panel: contract.Panel, images: set[str]
) -> list[str]:
    """O que o painel mostra precisa existir no projeto, até onde dá para conferir."""
    if isinstance(panel, contract.Picture) and panel.id not in images:
        available = ", ".join(sorted(images)) or "nenhuma"
        return [f"imagem inexistente: {panel.id}. Disponíveis: {available}"]

    if isinstance(panel, contract.Tree):
        known = mapping.inventory_of(project).files
        paths = {path: mapping.normalize_path(path) for path in panel.paths}
        errors = [
            f"caminho inexistente na árvore: {path}"
            for path, wanted in paths.items()
            if not any(k == wanted or k.startswith(f"{wanted}/") for k in known)
        ]
        errors += [
            f"focus precisa estar em paths: {path}"
            for path in panel.focus
            if path not in panel.paths
        ]
        return errors

    if isinstance(panel, contract.Table):
        size = len(panel.columns)
        return [
            f"a linha {n} da tabela tem {len(row)} células para {size} colunas"
            for n, row in enumerate(panel.rows, 1)
            if len(row) != size
        ]
    return []


def _cut(project: Project, cut: contract.CodeCut) -> tuple[dict | None, str | None]:
    if cut.end_line - cut.start_line >= contract.MAX_CODE_LINES:
        return None, f"o trecho de código passa de {contract.MAX_CODE_LINES} linhas"

    outside = [n for n in cut.focus if not cut.start_line <= n <= cut.end_line]
    if outside:
        return None, (
            f"focus traz linha fora do trecho {cut.start_line}-{cut.end_line}: "
            f"{', '.join(map(str, outside))}"
        )

    evidence = Evidence(**cut.model_dump(exclude={"focus"}))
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
    shown = redaction.redact(source, path)[cut.start_line - 1 : cut.end_line]
    # linha longa quebra e ocupa mais de uma na tela
    height = sum(
        max(1, math.ceil(len(line.expandtabs(4)) / contract.SCREEN_LETTERS))
        for line in shown
    )
    if height > contract.SCREEN_LINES:
        return None, (
            f"o trecho de {path} ocupa {height} linhas na tela e cabem "
            f"{contract.SCREEN_LINES}, porque há linhas com mais de "
            f"{contract.SCREEN_LETTERS} letras. Mostre menos linhas ou outras, mais "
            "curtas"
        )
    return {
        "path": path,
        "start_line": cut.start_line,
        "lines": shown,
        "focus": cut.focus,
    }, None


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


def _warnings(
    project: Project, analysis: Analysis, script: Script, seconds: float
) -> list[str]:
    warnings: list[str] = []
    wanted = contract.FORMATS[script.mode]
    warnings += _opening_warnings(project, script)
    warnings += _unknown_routes(project, script)
    warnings += _still_scenes(script)
    warnings += _label_scenes(script)
    warnings += _table_scenes(script)
    warnings += _unused_pictures(project, script)

    flow_chapters = sum(chapter.topic == "flow" for chapter in script.chapters)
    expected = min(len(analysis.flows), wanted.max_flows)
    # num vídeo que já tem o tamanho certo, mais um fluxo o faria passar da faixa
    if flow_chapters < expected and seconds < wanted.min_seconds:
        # a análise não marca quais fluxos são rotina de equipe; quem escreve decide
        warnings.append(
            f"O vídeo tem {flow_chapters} capítulos de fluxo; cabem até {expected}. "
            "Se o que ficou de fora é deploy ou rotina de equipe, ignore este aviso"
        )

    shown = _shown(script.chapters)
    debuts = shown - _shown(script.chapters[:-1])
    if debuts:
        names = [c.name for c in analysis.components if c.id in debuts]
        warnings.append(
            f"Peças que estreiam no último capítulo: {', '.join(names)}. "
            "Apresente antes ou deixe de fora"
        )

    unsaid = _unsaid(analysis, script, shown)
    if unsaid:
        warnings.append(
            f"Peças na tela que a fala nunca cita: {', '.join(unsaid)}. Diga o que "
            "fazem, ou pule por cima delas: uma seta resume até "
            f"{contract.MAX_LINKS_PER_ARROW} ligações"
        )

    unused = [c.name for c in analysis.components if c.id not in shown]
    # no curto, e em análises grandes, deixar peças de fora é o certo
    if unused and script.mode == "full" and len(ids := analysis.components) <= 12:
        warnings.append(
            f"Peças que nunca aparecem ({len(unused)} de {len(ids)}): "
            f"{', '.join(unused)}"
        )

    warnings += _length_warnings(script.mode, seconds)
    return warnings + _core_warnings(script)


def _label_scenes(script: Script) -> list[str]:
    bare = [
        f"chapters[{c}].scenes[{s}]"
        for c, chapter in enumerate(script.chapters)
        if chapter.topic != "project"
        for s, scene in enumerate(chapter.scenes)
        if scene.bullets
        and not (scene.highlight or scene.arrows or scene.code or scene.panel)
    ]
    if not bare:
        return []
    return [
        (
            f"Só palavras na tela: {', '.join(bare)}. Mostre o que a fala descreve "
            "com arrows, table, tree, terminal ou code"
        )
    ]


def _table_scenes(script: Script) -> list[str]:
    scenes = [
        (f"chapters[{c}].scenes[{s}]", scene)
        for c, chapter in enumerate(script.chapters)
        for s, scene in enumerate(chapter.scenes)
    ]
    tables = [w for w, scene in scenes if isinstance(scene.panel, contract.Table)]
    allowed = max(2, len(scenes) // contract.SCENES_PER_TABLE)
    if len(tables) <= allowed:
        return []
    return [
        (
            f"Tabelas demais: {len(tables)} de {len(scenes)} cenas "
            f"({', '.join(tables)}); fique com até {allowed}. Tabela que repete a fala "
            "não mostra nada: troque por arrows, picture, code, terminal ou request"
        )
    ]


def _unused_pictures(project: Project, script: Script) -> list[str]:
    images = pictures.pictures_of(project)
    used = any(
        isinstance(scene.panel, contract.Picture)
        for chapter in script.chapters
        for scene in chapter.scenes
    )
    if used or not images:
        return []
    return [
        (
            "O README tem imagens e nenhuma apareceu "
            f"({', '.join(p.id for p in images)}). Veja com view_picture: se uma "
            "mostrar o produto em uso, mostre no capítulo project"
        )
    ]


def _core_warnings(script: Script) -> list[str]:
    """Sem os capítulos opcionais, o completo cabe em poucos minutos."""
    if script.mode != "full":
        return []
    seconds = sum(
        storyboard.seconds_of(len(storyboard.split_marks(scene.narration)[0].split()))
        for chapter in script.chapters
        if chapter.topic not in contract.OPTIONAL_TOPICS
        for scene in chapter.scenes
    )
    if seconds <= contract.MAX_CORE_SECONDS:
        return []
    extra = math.ceil(
        (seconds - contract.MAX_CORE_SECONDS) * storyboard.WORDS_PER_SECOND
    )
    return [
        (
            f"O essencial (sem risk e release) tem {seconds:.0f} segundos; mire em até "
            f"{contract.MAX_CORE_SECONDS}. Corte cerca de {extra} palavras ou passe o "
            "que só importa quando algo dá errado para risk"
        )
    ]


def _still_scenes(script: Script) -> list[str]:
    still = []
    for c, chapter in enumerate(script.chapters):
        for s, scene in enumerate(chapter.scenes):
            # uma imagem tem o que olhar enquanto a fala segue
            if isinstance(scene.panel, contract.Picture):
                continue
            narration, marks = storyboard.split_marks(scene.narration)
            words = len(narration.split())
            # repetir a marca do item que já está aceso não muda a tela
            changes = [
                before
                for n, (item, before) in enumerate(marks)
                if not n or marks[n - 1][0] != item
            ]
            stops = [0, *changes, words]
            longest = max(b - a for a, b in pairwise(stops)) / words
            seconds = storyboard.seconds_of(words) * longest
            if seconds > contract.MAX_STILL_SECONDS:
                still.append(f"chapters[{c}].scenes[{s}] ({seconds:.0f} s)")
    if not still:
        return []
    return [
        (
            f"Tela parada por mais de {contract.MAX_STILL_SECONDS} s, sem marca: "
            f"{', '.join(still)}. Volte a citar e marcar outro item da tela (repetir o que "
            "já está aceso não muda nada), ou mostre mais um passo"
        )
    ]


def _unsaid(analysis: Analysis, script: Script, shown: set[str]) -> list[str]:
    spoken = _plain(
        " ".join(scene.narration for ch in script.chapters for scene in ch.scenes)
    )
    return [
        c.name
        for c in analysis.components
        if c.id in shown
        # o começo da palavra basta: "captura" vale para "capturar"
        and not any(
            f" {word[:5]}" in f" {spoken}"
            for word in _plain(c.name).split()
            if len(word) > 2 or word == _plain(c.name)
        )
    ]


def _plain(text: str) -> str:
    letters = unicodedata.normalize("NFD", text.lower())
    return " ".join(re.findall(r"[a-z0-9]+", re.sub(r"[\u0300-\u036f]", "", letters)))


def _length_warnings(mode: contract.Mode, seconds: float) -> list[str]:
    wanted = contract.FORMATS[mode]
    if seconds < wanted.min_seconds:
        return [
            (
                f"O vídeo tem {seconds:.0f} segundos; o modo {mode} costuma ter ao "
                f"menos {wanted.min_seconds}. Confira se faltou: falha de cada fluxo, "
                "até três riscos, como perceber cada um, caminho até a produção. Se o "
                "projeto é pequeno, ignore"
            )
        ]
    if seconds <= wanted.max_seconds:
        return []

    extra = math.ceil((seconds - wanted.max_seconds) * storyboard.WORDS_PER_SECOND)
    warning = (
        f"O vídeo tem {seconds:.0f} segundos; o modo {mode} mira em até "
        f"{wanted.max_seconds}. Corte cerca de {extra} palavras que não mudam a história"
    )
    if mode == "full":
        warning += (
            f". Ir até {contract.MAX_FULL_SECONDS} segundos só se justifica com três "
            "fluxos que façam falta"
        )
    return [warning]


def _opening_warnings(project: Project, script: Script) -> list[str]:
    """A primeira cena diz o que é o projeto, antes de qualquer problema ou dúvida."""
    opening = script.chapters[0].scenes[0].narration
    words = [w for w in re.split(r"[^a-z0-9]+", project.name.lower()) if len(w) > 2]
    warnings = []
    if words and not any(word in opening.lower() for word in words):
        warnings.append(
            f"A primeira cena não cita o projeto ({project.name}). Comece dizendo o "
            "nome dele, o que é e para quem serve"
        )
    if "?" in opening:
        warnings.append(
            "A primeira cena faz uma pergunta. Primeiro diga o que é o projeto; a "
            "situação de exemplo vem depois"
        )
    return warnings


def _unknown_routes(project: Project, script: Script) -> list[str]:
    asked = [
        (scene.panel.method, scene.panel.path)
        for chapter in script.chapters
        for scene in chapter.scenes
        if isinstance(scene.panel, contract.Request)
    ]
    routes = symbols.routes_of(project.project_id) if asked else []
    # sem rotas reconhecidas não há com o que comparar
    if not routes:
        return []
    known = [(method, _segments(path)) for method, path in routes]
    unknown = [
        f"{method} {path}"
        for method, path in asked
        if not any(
            # uma rota pode aceitar vários métodos: "GET,POST"
            (other == "ANY" or method in other.split(","))
            and _same_route(_segments(path.split("?")[0]), segments)
            for other, segments in known
        )
    ]
    if not unknown:
        return []
    return [
        (
            "Pedidos que não batem com nenhuma rota de list_routes: "
            f"{', '.join(unknown)}. Confira; se o prefixo é montado em outro "
            "arquivo, ignore"
        )
    ]


def _segments(path: str) -> list[str]:
    return [part for part in path.split("/") if part]


def _same_route(asked: list[str], route: list[str]) -> bool:
    """A rota pode ter perdido o prefixo na leitura: compara a partir do fim."""
    if not route:
        return not asked
    # quantos segmentos do pedido sobram, em cada jeito de casar a rota até aqui
    left = {len(asked)}
    for part in reversed(route):
        if _CATCH_ALL.match(part):
            left = {fewer for n in left for fewer in range(n)}
            continue
        # sem regex montada com texto do repositório: o fnmatch não trava
        pattern = _PARAM.sub("*", part.removesuffix("?"))
        taken = {n - 1 for n in left if n and fnmatchcase(asked[n - 1], pattern)}
        # ":id?" e "{id?}" podem faltar no pedido
        left = taken | left if part.endswith(("?", "?}")) else taken
    return bool(left)


def _shown(chapters: list[contract.Chapter]) -> set[str]:
    return {
        value
        for chapter in chapters
        for scene in chapter.scenes
        for value in _shown_in(scene)
    }


def _shown_in(scene: contract.Scene) -> set[str]:
    ends = (end for a in scene.arrows for end in (a.source, a.target))
    return {*scene.highlight, *ends}
