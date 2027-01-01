import copy
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import pytest

from repo_cinema.domain import player, storyboard
from repo_cinema.domain.analysis import Analysis
from repo_cinema.domain.analysis import Term as AnalysisTerm
from repo_cinema.domain.script import Script
from repo_cinema.infra import code_parser, output
from repo_cinema.services import architecture, mapping, repository, script

URL = "https://github.com/dono/projeto"
EVIDENCE = [{"path": "main.py", "start_line": 1, "end_line": 2}]
FACT = {"text": "está no código", "kind": "fact", "evidence": EVIDENCE}
UNKNOWN = {"text": "não encontrei", "kind": "unknown"}
ANALYSIS = {
    "summary": "Uma API que grava usuários no banco.",
    "audience": "Quem mantém o cadastro",
    "uses": [FACT],
    "folders": [{"path": ".", "purpose": "tudo"}],
    "components": [
        {
            "id": key,
            "name": key.upper(),
            "kind": "service",
            "responsibility": "faz algo",
            "evidence": EVIDENCE,
        }
        for key in ("api", "db", "mail")
    ],
    "connections": [
        {
            "source": "api",
            "target": "db",
            "protocol": "SQL",
            "data": "usuário",
            "evidence": EVIDENCE,
        }
    ],
    "flows": [
        {
            "name": "Cadastro",
            "steps": [{"component": "api", "action": "recebe", "evidence": EVIDENCE}]
            * 2,
            "on_error": UNKNOWN,
        }
    ],
    "data": [FACT],
    "decisions": [
        {"choice": "um banco", "gain": "simples", "cost": "gargalo", "reason": UNKNOWN}
    ]
    * 2,
    "failures": [{"trigger": "banco cai", "effect": FACT}] * 2,
    "operations": {
        key: [UNKNOWN]
        for key in ("configuration", "deploy", "ci", "observability", "tests")
    },
    "how_to_change": [FACT],
    "unknowns": [{"question": "Aguenta carga?", "reason": "Não rodei nada"}],
}
SCENE = {
    "title": "A API",
    "narration": "A API recebe o pedido. Depois ela grava o usuário no banco.",
    "highlight": ["api"],
}
SCRIPT = {
    "mode": "full",
    "title": "Como o projeto funciona",
    "chapters": [
        {"topic": topic, "title": f"Parte {topic}", "scenes": [copy.deepcopy(SCENE)]}
        for topic in ("project", "overview", "flow", "data", "change", "risk")
    ],
}

SCRIPT["chapters"][0]["scenes"][0]["narration"] = (
    "O Projeto guarda cadastros. Ele serve para quem atende o público todo dia."
)


@pytest.fixture
def project_id(monkeypatch):
    def fake_clone(url, destination, timeout=120):
        (destination / "main.py").write_bytes(b"import os\r\nprint('oi')\r\n")

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)

    yield project.project_id

    repository.close_repository(project.project_id)


@pytest.fixture
def analyzed(project_id):
    mapping.read_file(project_id, "main.py")
    result = architecture.validate_analysis(
        project_id, Analysis.model_validate(ANALYSIS)
    )
    assert result["valid"], result["errors"]
    return project_id


def validate(project_id, change=None):
    data = copy.deepcopy(SCRIPT)
    if change:
        change(data)
    return script.validate_script(project_id, Script.model_validate(data))


def first_scene(data):
    return data["chapters"][1]["scenes"][0]


def show(scene, items=1, **screen):
    """Troca o que a cena mostra e põe uma marca na fala para cada item."""
    marks = "".join(f"[{n}] " for n in range(1, items + 1))
    scene.update(screen, narration=marks + SCENE["narration"])


def test_script_needs_a_validated_analysis(project_id):
    with pytest.raises(ValueError, match="validate_analysis"):
        script.prepare_script(project_id)


def test_report_is_saved_for_the_user(analyzed, output_folder):
    page = (output_folder / "dono+projeto" / "player.html").read_text(encoding="utf-8")
    board = player.extract(page)

    assert board["report"].startswith("# projeto")
    assert [c["id"] for c in board["components"]] == ["api", "db", "mail"]
    assert board["videos"] == []


def test_prepare_gives_instructions_and_material(analyzed):
    result = script.prepare_script(analyzed)

    assert "overview" in result["instructions"]
    assert result["material"]["components"][0]["id"] == "api"
    # o completo ensina a rodar, testar e levar à produção
    assert {"deploy", "ci", "tests"} <= set(result["material"]["operations"])


def test_valid_script_becomes_a_storyboard_with_real_code(analyzed):
    def add_code(data):
        code = {"path": "main.py", "start_line": 1, "end_line": 2, "focus": [2]}
        first_scene(data).update(
            code=code, narration="A API recebe o pedido. [1] Depois ela grava tudo."
        )

    result = validate(analyzed, add_code)

    assert result["valid"], result["errors"]
    page = Path(result["saved_to"]).read_text(encoding="utf-8")
    board = player.extract(page)
    # só o player fica: o resto está dentro dele
    assert [p.name for p in Path(result["saved_to"]).parent.iterdir()] == [
        "player.html"
    ]
    scene = board["videos"][0]["chapters"][1]["scenes"][0]
    assert scene["code"]["lines"] == ["import os", "print('oi')"]
    assert scene["code"]["focus"] == [2]
    assert "Como o projeto funciona" in page
    assert board["report"].startswith("# projeto")
    assert board["videos"][0]["duration"] == result["duration_seconds"] == 29.4
    assert scene["narration"] == "A API recebe o pedido. Depois ela grava tudo."
    # cinco de nove palavras já foram ditas
    assert scene["cues"] == {"screen": [[0, 2.22]], "bullets": []}
    assert scene["captions"][0]["start"] == scene["start"]
    assert scene["captions"][-1]["end"] == scene["start"] + scene["duration"]
    assert "Peças que nunca aparecem (2 de 3): DB, MAIL" in result["warnings"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["chapters"][4].update(topic="data"), "faltam capítulos"),
        (lambda d: d["chapters"].reverse(), "a ordem dos capítulos"),
        (
            lambda d: d["chapters"].__setitem__(
                slice(2, 3), [copy.deepcopy(d["chapters"][2]) for _ in range(4)]
            ),
            "no máximo 3 capítulo(s) de fluxo",
        ),
        (lambda d: first_scene(d).update(highlight=["fila"]), "inexistente"),
        (lambda d: first_scene(d).update(highlight=[]), "não mostra nada"),
        (
            lambda d: first_scene(d).update(narration="a " * 51),
            "palavras",
        ),
        (
            lambda d: first_scene(d).update(
                arrows=[{"source": "api", "target": "mail", "label": "x"}]
            ),
            "no mesmo sentido. api se liga a: db; mail se liga a: nada",
        ),
        (
            lambda d: first_scene(d).update(
                code={"path": "main.py", "start_line": 1, "end_line": 40, "focus": [1]}
            ),
            "passa de 14 linhas",
        ),
        (
            lambda d: first_scene(d).update(
                code={"path": "main.py", "start_line": 1, "end_line": 2, "focus": [3]}
            ),
            "focus traz linha fora do trecho 1-2: 3",
        ),
        (
            lambda d: first_scene(d).update(
                code={"path": "../x.py", "start_line": 1, "end_line": 2, "focus": [1]}
            ),
            "não existe no mapa",
        ),
    ],
)
def test_broken_scripts_are_rejected(
    analyzed, output_folder, change, message, monkeypatch
):
    monkeypatch.setattr(script.contract, "MAX_WORDS_PER_SCENE", 50)

    result = validate(analyzed, change)

    assert not result["valid"]
    assert any(message in error for error in result["errors"]), result["errors"]
    # a página continua lá, com o relatório, mas sem o vídeo recusado
    page = (output_folder / "dono+projeto" / "player.html").read_text(encoding="utf-8")
    assert player.extract(page)["videos"] == []


@pytest.mark.parametrize(("chapters", "warned"), [(2, True), (3, False)])
def test_flow_warning_never_asks_for_more_than_the_limit(project_id, chapters, warned):
    result = validate_with_four_flows(project_id, chapters)

    assert result["valid"], result["errors"]
    flow_warnings = [w for w in result["warnings"] if "capítulos de fluxo" in w]
    assert bool(flow_warnings) == warned
    assert all("cabem até 3" in w for w in flow_warnings)


def test_flow_warning_is_silent_when_the_video_is_long_enough(project_id):
    result = validate_with_four_flows(project_id, 2, narration="uma " * 60, scenes=5)

    assert result["duration_seconds"] >= 240
    assert not [w for w in result["warnings"] if "capítulos de fluxo" in w]


def validate_with_four_flows(project_id, chapters, scenes=1, **change):
    data = copy.deepcopy(ANALYSIS)
    data["flows"] = [{**data["flows"][0], "name": f"Fluxo {n}"} for n in range(4)]
    mapping.read_file(project_id, "main.py")
    analysis = Analysis.model_validate(data)
    assert architecture.validate_analysis(project_id, analysis)["valid"]

    def set_flow_chapters(script_data):
        flow = script_data["chapters"][2]
        flow["scenes"] = [{**flow["scenes"][0], **change}] * scenes
        script_data["chapters"][2:3] = [copy.deepcopy(flow) for _ in range(chapters)]

    return validate(project_id, set_flow_chapters)


PYTHON_IF = "def f(x):\n    if not x:\n        return None\n"
PYTHON_BODY = "def f():\n    a()\n    b()\n"
PYTHON_TRY = "def f():\n    try:\n        a()\n    except E:\n        b()\n"
SCRIPT_IF = "if (x) {\n  a()\n} else {\n  b()\n}\nc()\n"
SCRIPT_BODY = "function f() {\n  const x = 1\n  return x\n}\n"
OWN_LINE_BRACE = "if (x)\n{\n  a();\n}\n"
JSX_SELF_CLOSING = "<Input\n  value={v}\n/>\n"
JSX_OPEN_TAG = "<div\n  id={i}\n>\n  x\n</div>\n"
BRACE_LIST = "[\n  { a: 1 },\n  {\n    a: 2,\n  },\n]\n"


@pytest.mark.parametrize(
    ("source", "start_line", "end_line", "accepted"),
    [
        (PYTHON_IF, 1, 2, False),
        (PYTHON_IF, 1, 3, True),
        (PYTHON_BODY, 1, 2, False),
        (PYTHON_BODY, 2, 2, True),
        (PYTHON_TRY, 2, 3, False),
        (PYTHON_TRY, 2, 5, True),
        (SCRIPT_IF, 1, 2, False),
        (SCRIPT_IF, 1, 4, False),
        (SCRIPT_IF, 1, 5, True),
        (SCRIPT_BODY, 1, 3, False),
        (SCRIPT_BODY, 2, 3, True),
        (OWN_LINE_BRACE, 1, 1, False),
        (OWN_LINE_BRACE, 1, 4, True),
        (BRACE_LIST, 2, 2, True),
        (JSX_SELF_CLOSING, 1, 2, False),
        (JSX_SELF_CLOSING, 1, 3, True),
        (JSX_OPEN_TAG, 1, 2, False),
        (JSX_OPEN_TAG, 1, 5, True),
    ],
)
def test_code_cut_cannot_leave_a_block_open(
    monkeypatch, source, start_line, end_line, accepted
):
    def fake_clone(url, destination, timeout=120):
        (destination / "main.py").write_bytes(source.encode())

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)
    try:
        mapping.read_file(project.project_id, "main.py")
        analysis = Analysis.model_validate(ANALYSIS)
        assert architecture.validate_analysis(project.project_id, analysis)["valid"]

        result = validate(
            project.project_id,
            lambda d: show(
                first_scene(d),
                code={
                    "path": "main.py",
                    "start_line": start_line,
                    "end_line": end_line,
                    "focus": [start_line],
                },
            ),
        )
    finally:
        repository.close_repository(project.project_id)

    assert result["valid"] == accepted, result["errors"]
    assert accepted or "pela metade" in result["errors"][0]


def test_piece_that_debuts_in_the_last_chapter_is_warned(analyzed):
    def add_piece_at_the_end(data):
        data["chapters"][-1]["scenes"][0]["highlight"] = ["mail"]

    result = validate(analyzed, add_piece_at_the_end)

    assert any("estreiam no último capítulo: MAIL" in w for w in result["warnings"])


def test_captions_are_short_and_keep_every_word():
    narration = "uma " * 25 + "fim. Outra frase curta."

    parts = storyboard.captions(narration)

    assert all(len(p.split()) <= storyboard.MAX_CAPTION_WORDS for p in parts)
    assert " ".join(parts) == " ".join(narration.split())
    assert parts[-1] == "Outra frase curta."


@pytest.mark.parametrize(
    ("narration", "expected"),
    [
        (
            "O servidor confere a senha e responde junto com um token, que é o crachá",
            [
                "O servidor confere a senha e responde junto com um token,",
                "que é o crachá",
            ],
        ),
        # vírgula perto demais da ponta deixaria uma palavra sozinha
        (
            "Depois, o servidor grava o endereço no banco e avisa a tela da Ana",
            ["Depois, o servidor grava o endereço no", "banco e avisa a tela da Ana"],
        ),
    ],
)
def test_captions_prefer_to_break_at_a_comma(narration, expected):
    assert storyboard.captions(narration) == expected


@pytest.mark.parametrize(
    ("seconds", "message"),
    [
        (168, "falha de cada fluxo, até três riscos"),
        (300, None),
        (478, "Corte cerca de 28"),
    ],
)
def test_length_of_the_full_video_only_guides(analyzed, seconds, message):
    words = round(seconds * storyboard.WORDS_PER_SECOND)

    def fill(data):
        for n, chapter in enumerate(data["chapters"]):
            # 24 cenas de tamanho parecido, que somam as palavras pedidas
            sizes = [(words + n * 4 + s) // 24 for s in range(4)]
            chapter["scenes"] = [{**SCENE, "narration": "uma " * k} for k in sizes]

    result = validate(analyzed, fill)

    assert result["valid"], result["errors"]
    assert result["duration_seconds"] == pytest.approx(seconds, abs=1)
    length = [w for w in result["warnings"] if w.startswith("O vídeo tem")]
    assert len(length) == (message is not None)
    assert not message or message in length[0]


def test_output_folder_name_cannot_hide_or_escape(output_folder):
    assert output.output_dir(".github") == output_folder / "github"
    assert output.output_dir("...") == output_folder / "projeto"


def test_report_is_still_returned_when_it_cannot_be_saved(project_id, monkeypatch):
    def broken(*args):
        raise OSError("sem permissão em C:/Users/alguem")

    monkeypatch.setattr(output, "save", broken)
    mapping.read_file(project_id, "main.py")

    result = architecture.validate_analysis(
        project_id, Analysis.model_validate(ANALYSIS)
    )

    assert result["valid"]
    assert result["report"].startswith("# projeto")
    assert result["saved_to"] is None
    assert "alguem" not in str(result["warnings"])


@pytest.mark.parametrize("root", ["~/videos", "videos"])
def test_output_folder_from_the_environment_is_absolute(monkeypatch, tmp_path, root):
    monkeypatch.setenv("REPO_CINEMA_OUTPUT", root)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.chdir(tmp_path)

    assert output.output_dir("app") == tmp_path.resolve() / "videos" / "app"


def test_secrets_in_code_never_reach_the_video(monkeypatch):
    def fake_clone(url, destination, timeout=120):
        (destination / "main.py").write_bytes(b'API_KEY = "valor-muito-secreto"\n')

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)
    try:
        mapping.read_file(project.project_id, "main.py")
        data = copy.deepcopy(ANALYSIS)
        for group in (data["components"], data["connections"]):
            for item in group:
                item["evidence"] = [{**EVIDENCE[0], "end_line": 1}]
        data["flows"][0]["steps"] = [
            {**step, "evidence": [{**EVIDENCE[0], "end_line": 1}]}
            for step in data["flows"][0]["steps"]
        ]
        data["data"] = [{**FACT, "evidence": [{**EVIDENCE[0], "end_line": 1}]}]
        data["uses"] = data["how_to_change"] = data["data"]
        for failure in data["failures"]:
            failure["effect"] = data["data"][0]
        analysis = Analysis.model_validate(data)
        checked = architecture.validate_analysis(project.project_id, analysis)
        assert checked["valid"], checked["errors"]

        result = validate(
            project.project_id,
            lambda d: show(
                first_scene(d),
                code={"path": "main.py", "start_line": 1, "end_line": 1, "focus": [1]},
            ),
        )
    finally:
        repository.close_repository(project.project_id)

    assert "valor-muito-secreto" not in Path(result["saved_to"]).read_text("utf-8")


def test_failed_write_keeps_the_previous_file(output_folder, monkeypatch):
    path = output.save("app", "a.txt", "antigo")

    def broken(*args):
        raise OSError("disco cheio")

    monkeypatch.setattr(Path, "replace", broken)
    with pytest.raises(OSError):
        output.save("app", "a.txt", "novo")

    assert path.read_text(encoding="utf-8") == "antigo"
    assert [p.name for p in path.parent.iterdir()] == ["a.txt"]


def short(change=None):
    data = {
        "mode": "short",
        "title": "O projeto em um minuto",
        "chapters": [
            {"topic": topic, "title": topic, "scenes": [copy.deepcopy(SCENE)]}
            for topic in ("project", "overview", "flow", "decision")
        ],
    }
    if change:
        change(data)
    return Script.model_validate(data)


def test_both_modes_live_in_the_same_page(analyzed):
    full = validate(analyzed)
    result = script.validate_script(analyzed, short())

    assert result["valid"], result["errors"]
    assert result["saved_to"] == full["saved_to"]
    board = player.extract(Path(result["saved_to"]).read_text(encoding="utf-8"))
    # o curto abre primeiro, seja qual for a ordem em que foram feitos
    assert [v["mode"] for v in board["videos"]] == ["short", "full"]


def test_checking_the_analysis_again_drops_the_old_videos(analyzed):
    script.validate_script(analyzed, short())

    result = architecture.validate_analysis(analyzed, Analysis.model_validate(ANALYSIS))

    board = player.extract(Path(result["saved_to"]).read_text(encoding="utf-8"))
    assert board["videos"] == []


def test_short_mode_refuses_topics_of_the_full_one(analyzed):
    result = script.validate_script(
        analyzed, short(lambda d: d["chapters"][3].update(topic="risk"))
    )

    assert "não tem topic: risk" in result["errors"][0]


def test_the_project_is_presented_without_code(analyzed):
    code = {"path": "main.py", "start_line": 1, "end_line": 2, "focus": [1]}

    result = script.validate_script(
        analyzed, short(lambda d: show(d["chapters"][0]["scenes"][0], code=code))
    )

    assert "sem código" in result["errors"][0]


TABLE = {"type": "table", "title": "user", "columns": ["id", "email"]}


@pytest.mark.parametrize(
    ("panel", "items", "message"),
    [
        ({"type": "picture", "id": "img1"}, 0, "Disponíveis: nenhuma"),
        ({"type": "tree", "paths": ["main.py", "web/"]}, 2, "na árvore: web/"),
        ({"type": "tree", "paths": ["main.py"], "focus": ["x"]}, 1, "focus precisa"),
        ({**TABLE, "rows": [["1"]]}, 1, "1 células para 2 colunas"),
    ],
)
def test_panels_cannot_show_what_does_not_exist(analyzed, panel, items, message):
    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), items, panel=panel))
    )

    assert message in result["errors"][0]


@pytest.mark.parametrize(
    ("panel", "items"),
    [
        ({"type": "tree", "paths": ["main.py"], "focus": ["main.py"]}, 1),
        ({**TABLE, "rows": [["1", "a@b.c"]]}, 1),
        ({"type": "terminal", "lines": ["$ uv run main.py", "oi"]}, 2),
        ({"type": "number", "value": "46", "label": "lugares no mapa"}, 0),
        ({"type": "request", "method": "GET", "path": "/users", "status": 200}, 2),
        ({"type": "request", "method": "GET", "path": "/users"}, 1),
        ({"type": "steps", "items": [{"title": "Abrir", "detail": "o site"}] * 2}, 2),
        ({"type": "term", "name": "API", "meaning": "A porta do sistema"}, 0),
    ],
)
def test_panels_reach_the_page(analyzed, panel, items):
    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), items, panel=panel))
    )

    assert result["valid"], result["errors"]
    board = player.extract(Path(result["saved_to"]).read_text(encoding="utf-8"))
    shown = board["videos"][0]["chapters"][1]["scenes"][0]["panel"]
    assert shown == shown | panel


def test_a_repository_without_pictures_never_hears_about_them(analyzed):
    result = script.prepare_script(analyzed)

    assert result["pictures"] == []
    assert "view_picture" not in result["instructions"]


def test_opening_that_hides_the_project_is_warned(analyzed):
    result = script.validate_script(analyzed, short())

    assert any("não cita o projeto (projeto)" in w for w in result["warnings"])


def test_unknown_route_is_told_without_blaming_a_prefix(analyzed, monkeypatch):
    monkeypatch.setattr(script.symbols, "routes_of", lambda _: [("GET", "/")])
    panel = {"type": "request", "method": "GET", "path": "/api/users"}

    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), panel=panel))
    )

    [warning] = [w for w in result["warnings"] if "/api/users" in w]
    assert "prefixo é montado em outro arquivo" in warning


@pytest.mark.parametrize(
    ("method", "warned"), [("GET", False), ("POST", False), ("DELETE", True)]
)
def test_route_with_several_methods_accepts_each_one(analyzed, method, warned):
    project = repository.get_project(analyzed)
    route = '@app.route("/login", methods=["GET", "POST"])\ndef login():\n    pass\n'
    (project.path / "web.py").write_text(route, encoding="utf-8")
    # o arquivo novo só é lido sem o que já estava guardado
    project.cache.pop("inventory", None)
    project.cache.pop("routes", None)
    panel = {"type": "request", "method": method, "path": "/login"}

    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), panel=panel))
    )

    assert result["valid"], result["errors"]
    assert any("list_routes" in w for w in result["warnings"]) == warned


@pytest.mark.parametrize(
    ("suffix", "source", "path", "warned"),
    [
        (".py", '@app.get("/files/{p:path}")', "/files/a/b.txt", False),
        (".py", '@app.route("/files/<path:p>")', "/files/a/b.txt", False),
        (".js", 'app.get("/files/*", h)', "/files/a/b", False),
        (".js", 'app.get("/users/:id?", h)', "/users", False),
        (".js", 'app.get("/users/:id?", h)', "/users/42", False),
        (".py", '@app.get("/report.{fmt}")', "/report.csv", False),
        (".py", '@app.get("/users/{id}")', "/api/users/42?full=1", False),
        (".py", '@app.get("/users/me")', "/orders", True),
        (".py", '@app.get("/report.{fmt}")', "/users.csv", True),
        (".py", '@app.get("/files/{p:path}")', "/images/a/b", True),
        (".js", 'app.get("/users/:id?", h)', "/orders", True),
        (".py", '@app.get("/api/users")', "/users", True),
    ],
)
def test_route_parameters_are_not_taken_for_unknown_routes(
    analyzed, monkeypatch, suffix, source, path, warned
):
    # o formato da rota é o que o analisador devolve
    code = f"{source}\ndef f(): pass\n" if suffix == ".py" else f"{source}\n"
    routes = [(r.method, r.path) for r in code_parser.parse(suffix, code)[1]]
    monkeypatch.setattr(script.symbols, "routes_of", lambda _: routes)
    panel = {"type": "request", "method": "GET", "path": path}

    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), panel=panel))
    )

    assert result["valid"], result["errors"]
    assert any("list_routes" in w for w in result["warnings"]) == warned


@pytest.mark.parametrize(("letters", "accepted"), [(250, True), (251, False)])
def test_code_that_does_not_fit_the_screen_is_refused(analyzed, letters, accepted):
    project = repository.get_project(analyzed)
    # 14 linhas; a primeira quebra em duas ou em três
    text = "\n".join(["x" * letters, *["y = 1"] * 13])
    (project.path / "main.py").write_text(text, encoding="utf-8")
    del project.cache["inventory"]
    mapping.read_file(analyzed, "main.py")
    code = {"path": "main.py", "start_line": 1, "end_line": 14, "focus": [2]}

    result = validate(analyzed, lambda d: show(first_scene(d), code=code))

    assert result["valid"] == accepted, result["errors"]
    assert accepted or "ocupa 16 linhas na tela e cabem 15" in result["errors"][0]


def arrow(source, target):
    return {"source": source, "target": target, "label": "usuário"}


@pytest.fixture
def chain_id(project_id):
    """Uma análise com as peças em fila: a > b > c > d > e."""
    data = copy.deepcopy(ANALYSIS)
    data["components"] = [
        {**data["components"][0], "id": key, "name": f"Peça {key}"} for key in "abcde"
    ]
    data["connections"] = [
        {**data["connections"][0], "source": source, "target": target}
        for source, target in pairwise("abcde")
    ]
    data["flows"][0]["steps"] = [
        {**step, "component": "a"} for step in data["flows"][0]["steps"]
    ]
    mapping.read_file(project_id, "main.py")
    checked = architecture.validate_analysis(project_id, Analysis.model_validate(data))
    assert checked["valid"], checked["errors"]
    return project_id


@pytest.mark.parametrize(
    ("source", "target", "accepted"),
    [
        ("a", "b", True),
        ("a", "d", True),
        ("d", "a", True),
        ("a", "e", False),
        ("a", "a", False),
    ],
)
def test_arrow_can_sum_up_a_short_path(chain_id, source, target, accepted):
    def set_arrow(data):
        for chapter in data["chapters"]:
            chapter["scenes"][0]["highlight"] = []
            show(chapter["scenes"][0], arrows=[arrow(source, target)])

    result = validate(chain_id, set_arrow)

    assert result["valid"] == accepted, result["errors"]
    assert accepted or f"não liga {source} a {target}" in result["errors"][0]


def test_arrow_cannot_mix_directions(analyzed):
    project = repository.get_project(analyzed)
    links = project.cache["analysis"].connections
    # mail > db: de api a mail só se chega indo e depois voltando
    links.append(links[0].model_copy(update={"source": "mail"}))

    result = validate(
        analyzed, lambda d: show(first_scene(d), arrows=[arrow("api", "mail")])
    )

    assert "não liga api a mail" in result["errors"][0]


def test_loose_piece_is_refused(analyzed):
    result = validate(
        analyzed,
        lambda d: show(first_scene(d), highlight=["mail"], arrows=[arrow("api", "db")]),
    )

    assert "peças sem seta: mail" in result["errors"][0]


def test_arrows_are_only_for_the_diagram(analyzed):
    panel = {**TABLE, "rows": [["1", "a@b.c"]]}

    result = validate(
        analyzed,
        lambda d: show(first_scene(d), arrows=[arrow("api", "db")], panel=panel),
    )

    assert "arrows só aparecem no diagrama" in result["errors"][0]


@pytest.mark.parametrize(
    ("narration", "message"),
    [
        (
            "A API recebe e depois ela grava tudo.",
            "esperadas na narration: [1] [2] [3]",
        ),
        ("[1] A API recebe, [2] grava, [3] e avisa [4] quem pediu isso.", "2 itens"),
        ("[2] A API recebe e [1] grava, [3] e avisa quem pediu.", "vieram 2, 1"),
        ("[1] A API recebe, [2] grava e avisa quem pediu. [3]", "antes do trecho"),
        ("[1] A API recebe, [2] grava, [3] e avisa [quem] pediu.", "colchetes"),
        ("[3] A API recebe, [1] grava, [2] e [1] avisa quem pediu.", None),
    ],
)
def test_every_item_has_its_mark_in_the_narration(analyzed, narration, message):
    panel = {**TABLE, "rows": [["1", "a@b.c"], ["2", "d@e.f"]]}

    result = validate(
        analyzed,
        lambda d: first_scene(d).update(
            panel=panel, bullets=["avisa"], narration=narration
        ),
    )

    assert result["valid"] == (message is None), result["errors"]
    assert message is None or message in result["errors"][0]


def test_marks_leave_the_narration_and_keep_their_place():
    text, marks = storyboard.split_marks("[1][2] Pago [1], vira enviado.[3] Chega já")

    assert text == "Pago, vira enviado. Chega já"
    assert marks == [(1, 0), (2, 0), (1, 1), (3, 3)]


@pytest.mark.parametrize(
    ("narration", "warned"),
    [
        ("[1] " + "uma " * 25, True),
        # repetir a marca do item aceso não muda a tela
        ("[1] " + "uma " * 12 + "[1] " + "uma " * 13, True),
        ("[1] " + "uma " * 12 + "[2] " + "uma " * 13, False),
    ],
)
def test_still_screen_is_warned(analyzed, narration, warned):
    rows = [["1", "a"], ["2", "b"]][: 1 + ("[2]" in narration)]

    result = validate(
        analyzed,
        lambda d: first_scene(d).update(
            panel={**TABLE, "rows": rows}, narration=narration
        ),
    )

    assert result["valid"], result["errors"]
    assert any("Tela parada" in w for w in result["warnings"]) == warned


@pytest.mark.parametrize(("words", "warned"), [(28, False), (30, True)])
@pytest.mark.parametrize(
    "panel",
    [
        {"type": "term", "name": "API", "meaning": "A porta do sistema"},
        {"type": "number", "value": "46", "label": "lugares no mapa"},
    ],
)
def test_screens_without_marks_may_stay_longer(analyzed, panel, words, warned):
    result = validate(
        analyzed,
        lambda d: first_scene(d).update(panel=panel, narration="uma " * words),
    )

    assert result["valid"], result["errors"]
    assert any("Tela parada" in w for w in result["warnings"]) == warned


def test_piece_the_narration_never_names_is_warned(analyzed):
    result = validate(
        analyzed, lambda d: show(first_scene(d), arrows=[arrow("api", "db")])
    )

    assert [w for w in result["warnings"] if "nunca cita: DB." in w]


def test_picture_is_shown_only_once(analyzed, monkeypatch):
    picture = SimpleNamespace(id="img1")
    monkeypatch.setattr(script.pictures, "pictures_of", lambda _: [picture])
    panel = {"type": "picture", "id": "img1"}

    def twice(data):
        for n in (0, -1):
            data["chapters"][n]["scenes"][0].update(panel=panel)

    result = validate(analyzed, twice)

    assert "a imagem img1 já apareceu" in result["errors"][0]


def test_long_keyword_is_refused():
    with pytest.raises(ValueError, match="bullets"):
        short(lambda d: d["chapters"][1]["scenes"][0].update(bullets=["a" * 33]))


@pytest.mark.parametrize(
    ("narration", "spoken"),
    [
        ("A chave fica em [1] .env aqui.", "A chave fica em .env aqui."),
        ('Ela pergunta: "[1] já foi pago?"', 'Ela pergunta: "já foi pago?"'),
        ("Guarda ([1] só o número) e segue.", "Guarda (só o número) e segue."),
        ("O pedido [1], já pago [2].", "O pedido, já pago."),
    ],
)
def test_marks_do_not_change_the_punctuation(narration, spoken):
    assert storyboard.split_marks(narration)[0] == spoken


@pytest.mark.parametrize("chapter", [0, 3])
def test_scene_with_only_words_is_warned(analyzed, chapter):
    def only_words(data):
        scene = data["chapters"][chapter]["scenes"][0]
        scene["highlight"] = []
        scene["bullets"] = ["banco"]
        scene["narration"] = "[1] " + scene["narration"]

    result = validate(analyzed, only_words)

    assert result["valid"], result["errors"]
    [warning] = [w for w in result["warnings"] if "Só palavras" in w]
    assert f"chapters[{chapter}].scenes[0]" in warning
    assert "steps, picture, terminal ou arrows" in warning


def test_publication_shown_only_with_words_is_warned(analyzed):
    scene = {**SCENE, "highlight": [], "bullets": ["imagem"]}
    scene["narration"] = "[1] " + SCENE["narration"]
    release = {"topic": "release", "title": "Publicação", "scenes": [scene]}

    result = validate(analyzed, lambda d: d["chapters"].append(release))

    assert result["valid"], result["errors"]
    assert any("Só palavras" in w for w in result["warnings"])


def long_chapter(data, topic, scenes):
    [chapter] = [c for c in data["chapters"] if c["topic"] == topic]
    chapter["scenes"] = [{**SCENE, "narration": "uma " * 55}] * scenes


def test_optional_chapters_do_not_count_for_the_core(analyzed):
    result = validate(analyzed, lambda d: long_chapter(d, "risk", 8))

    assert not any(w.startswith("O essencial") for w in result["warnings"])


def test_a_long_core_is_warned(analyzed):
    result = validate(
        analyzed,
        lambda d: [long_chapter(d, t, 4) for t in ("flow", "data", "change")],
    )

    assert any(w.startswith("O essencial") for w in result["warnings"])


def test_publication_is_an_optional_last_chapter(analyzed):
    release = {"topic": "release", "title": "Publicação", "scenes": [SCENE]}

    result = validate(analyzed, lambda d: d["chapters"].append(release))

    assert result["valid"], result["errors"]
    page = Path(result["saved_to"]).read_text(encoding="utf-8")
    [video] = player.extract(page)["videos"]
    optional = [c["topic"] for c in video["chapters"] if c.get("optional")]
    assert optional == ["risk", "release"]


def test_change_comes_before_risks(analyzed):
    def swap(data):
        chapters = data["chapters"]
        chapters[4], chapters[5] = chapters[5], chapters[4]

    result = validate(analyzed, swap)

    assert "data, change, risk" in result["errors"][0]


@pytest.mark.parametrize(("tables", "warned"), [(2, False), (3, True)])
def test_too_many_tables_are_warned(analyzed, tables, warned):
    def fill(data):
        for chapter in data["chapters"][:tables]:
            show(chapter["scenes"][0], panel={**TABLE, "rows": [["1", "a"]]})

    result = validate(analyzed, fill)

    assert result["valid"], result["errors"]
    assert any("Tabelas demais" in w for w in result["warnings"]) is warned


def test_unused_readme_pictures_are_pointed_out(analyzed, monkeypatch):
    picture = SimpleNamespace(id="img1", data_url="data:image/png;base64,", alt="Tela")
    monkeypatch.setattr(script.pictures, "pictures_of", lambda _: [picture])

    unused = validate(analyzed)
    used = validate(
        analyzed,
        lambda d: show(first_scene(d), 0, panel={"type": "picture", "id": "img1"}),
    )

    assert any("nenhuma apareceu" in w for w in unused["warnings"])
    assert not any("nenhuma apareceu" in w for w in used["warnings"])


DIFF = {
    "type": "diff",
    "path": "main.py",
    "start_line": 2,
    "end_line": 2,
    "after": ["print('olá')"],
}


def diff_of(result):
    page = Path(result["saved_to"]).read_text(encoding="utf-8")
    return player.extract(page)["videos"][0]["chapters"][4]["scenes"][0]["panel"]


def test_diff_shows_the_real_lines_before_the_change(analyzed):
    result = validate(
        analyzed, lambda d: show(d["chapters"][4]["scenes"][0], 2, panel=DIFF)
    )

    assert result["valid"], result["errors"]
    assert diff_of(result) == {**DIFF, "before": ["print('oi')"], "note": ""}
    assert not any("não mostra a edição" in w for w in result["warnings"])
    assert any("não mostra a edição" in w for w in validate(analyzed)["warnings"])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"path": "../x.py"}, "não existe no mapa"),
        ({"end_line": 3}, "inválidas em main.py"),
        ({"start_line": 1, "end_line": 7}, "passa de 6 linhas"),
        ({"after": ["print('oi')"]}, "after repete"),
    ],
)
def test_diff_only_changes_lines_that_exist(analyzed, change, message):
    panel = {**DIFF, **change}

    result = validate(
        analyzed, lambda d: show(d["chapters"][4]["scenes"][0], 2, panel=panel)
    )

    assert message in result["errors"][0]


def test_diff_hides_secrets_and_stays_out_of_the_introduction(analyzed):
    project = repository.get_project(analyzed)
    text = 'import os\nAPI_KEY = "valor-muito-secreto"\n'
    (project.path / "main.py").write_text(text, encoding="utf-8")
    panel = {**DIFF, "after": ['API_KEY = "outro-valor-secreto"  # nova']}

    result = validate(
        analyzed, lambda d: show(d["chapters"][4]["scenes"][0], 2, panel=panel)
    )
    intro = validate(
        analyzed, lambda d: show(d["chapters"][0]["scenes"][0], 2, panel=panel)
    )

    shown = diff_of(result)
    assert "secreto" not in str(shown)
    assert "API_KEY" in shown["before"][0]
    assert "sem código" in intro["errors"][0]


@pytest.mark.parametrize(
    ("line", "after", "message"),
    [
        # a LLM só vê a linha mascarada, e a repete
        ('API_KEY = "valor-muito-secreto"', 'API_KEY = "••••••"', "after repete"),
        ("x" * 91, "y", "mais de 90 letras"),
    ],
)
def test_diff_refuses_what_the_screen_cannot_show(analyzed, line, after, message):
    project = repository.get_project(analyzed)
    (project.path / "main.py").write_text(f"import os\n{line}\n", encoding="utf-8")
    panel = {**DIFF, "after": [after]}

    result = validate(
        analyzed, lambda d: show(d["chapters"][4]["scenes"][0], 2, panel=panel)
    )

    assert message in result["errors"][0]


@pytest.mark.parametrize(("focus", "warned"), [([2], False), ([1, 2], True)])
def test_the_short_video_highlights_one_line_of_code(analyzed, focus, warned):
    code = {"path": "main.py", "start_line": 1, "end_line": 2, "focus": focus}
    code["notes"] = ["o que faz"] * len(focus)

    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), len(focus), code=code))
    )

    assert result["valid"], result["errors"]
    assert any("mais de uma linha" in w for w in result["warnings"]) is warned


def test_the_short_word_range_fits_the_time_limit(analyzed):
    assert "De 190 a 230 palavras" in script.prompts.script_instructions("short", False)

    def fill(data):
        sizes = [[26, 26, 26], [26], [26, 26], [26, 48]]
        for chapter, words in zip(data["chapters"], sizes, strict=True):
            chapter["scenes"] = [{**SCENE, "narration": "uma " * n} for n in words]

    result = script.validate_script(analyzed, short(fill))

    assert result["duration_seconds"] <= 100
    assert not any(w.startswith("O vídeo tem") for w in result["warnings"])


@pytest.mark.parametrize(
    ("notes", "error", "warned"),
    [([], None, True), (["escreve oi"], None, False), (["a b", "c d"], "2 itens", 0)],
)
def test_code_explains_each_highlighted_line(analyzed, notes, error, warned):
    code = {"path": "main.py", "start_line": 1, "end_line": 2, "focus": [2]}
    code["notes"] = notes

    result = validate(analyzed, lambda d: show(first_scene(d), code=code))

    if error:
        assert error in result["errors"][0]
        return
    assert any("Código sem notes" in w for w in result["warnings"]) is warned
    page = player.extract(Path(result["saved_to"]).read_text(encoding="utf-8"))
    shown = page["videos"][0]["chapters"][1]["scenes"][0]["code"]
    assert shown["notes"] == notes


@pytest.mark.parametrize(
    ("narration", "term", "warned"),
    [
        ("Depois a cena vai para o Firestore e fica guardada.", None, True),
        ("A cena vai para o Firestore, um banco na nuvem, e fica lá.", None, False),
        ("A cena vai para um banco na nuvem, o Firestore, e fica lá.", None, False),
        ("A cena vai para um banco chamado Firestore e fica guardada.", None, False),
        ("Depois a cena vai para o Firestore e fica guardada.", "Firestore", False),
        ("O Firestore é um banco de dados na nuvem do Google.", None, False),
        ("Quem guarda o desenho na nuvem é o Firestore, e pronto.", None, False),
        ("Para guardar o desenho na nuvem, o projeto usa o Firestore.", None, False),
        ("Para a Ana, o projeto usa o Firestore e o servidor.", None, True),
        ("O Firestore e o servidor guardam uma cópia do desenho.", None, True),
        ("Os firestorms não são o mesmo nome, então nada muda.", None, False),
    ],
)
def test_term_of_the_glossary_needs_an_explanation(analyzed, narration, term, warned):
    project = repository.get_project(analyzed)
    project.cache["analysis"].glossary = [
        AnalysisTerm(term="Firestore (banco)", meaning="Banco de dados na nuvem")
    ]

    def speak(data):
        scene = data["chapters"][2]["scenes"][0]
        scene["narration"] = narration
        if term:
            panel = {"type": "term", "name": term, "meaning": "Um banco na nuvem"}
            data["chapters"][1]["scenes"][0]["panel"] = panel

    result = validate(analyzed, speak)

    assert result["valid"], result["errors"]
    found = [w for w in result["warnings"] if "antes de serem explicados" in w]
    assert bool(found) is warned
    assert not found or "Firestore (chapters[2].scenes[0])" in found[0]


def test_two_new_terms_in_one_scene_are_warned(analyzed):
    project = repository.get_project(analyzed)
    project.cache["analysis"].glossary = [
        AnalysisTerm(term=name, meaning="Algo do projeto") for name in ("API", "banco")
    ]

    result = validate(analyzed)

    assert any("chapters[1].scenes[0] (API, banco)" in w for w in result["warnings"])


def test_same_kind_of_screen_in_a_row_is_warned(analyzed):
    def vary(data):
        for n in (1, 3):
            term = {"type": "term", "name": "API", "meaning": "A porta do sistema"}
            data["chapters"][n]["scenes"][0]["panel"] = term

    repeated, varied = validate(analyzed), validate(analyzed, vary)

    [warning] = [w for w in repeated["warnings"] if "se repete em seguida" in w]
    assert "arrows em 6 cenas" in warning
    assert not any("se repete em seguida" in w for w in varied["warnings"])


def test_a_slow_start_is_warned(analyzed):
    result = validate(analyzed, lambda d: long_chapter(d, "project", 2))

    assert any("só começa a funcionar na tela" in w for w in result["warnings"])


def test_the_short_video_shows_few_pieces(chain_id):
    analysis = repository.get_project(chain_id).cache["analysis"]
    last = analysis.components[0]
    analysis.components.append(last.model_copy(update={"id": "f"}))

    def show_all(count):
        scenes = [{**SCENE, "highlight": [i]} for i in "abcdef"[:count]]
        others = [{**SCENE, "highlight": ["a"]}]

        def fill(data):
            for chapter in data["chapters"]:
                chapter["scenes"] = others
            data["chapters"][1]["scenes"] = scenes

        return short(fill)

    many = script.validate_script(chain_id, show_all(6))
    few = script.validate_script(chain_id, show_all(5))

    assert any("O curto mostra 6 peças" in w for w in many["warnings"])
    assert not any("O curto mostra" in w for w in few["warnings"])


def block(shape="box", x=0, y=0, w=4, h=2, **more):
    return {"shape": shape, "x": x, "y": y, "w": w, "h": h, **more}


def mock(*blocks):
    screen = {"kind": "browser", "title": "agenda.exemplo", "blocks": list(blocks)}
    return {"type": "mock", "screens": [screen]}


def test_mock_reaches_the_page_with_its_marks_and_recap(analyzed):
    panel = mock(block(until=2), block("alert", step=2), block("text", y=4, step=1))

    def fill(data):
        show(first_scene(data), 2, panel=panel)
        data["chapters"][1]["recap"] = "A API recebe tudo"

    result = script.validate_script(analyzed, short(fill))

    assert result["valid"], result["errors"]
    page = Path(result["saved_to"]).read_text(encoding="utf-8")
    [video] = player.extract(page)["videos"]
    scene = video["chapters"][1]["scenes"][0]
    [screen] = scene["panel"]["screens"]
    assert [(b["step"], b["until"]) for b in screen["blocks"]] == [
        (0, 2),
        (2, None),
        (1, None),
    ]
    assert [item for item, _ in scene["cues"]["screen"]] == [0, 1]
    assert [c.get("recap") for c in video["chapters"][:2]] == [
        None,
        "A API recebe tudo",
    ]
    [warning] = [w for w in result["warnings"] if "sem recap" in w]
    assert "chapters[0], chapters[2]." in warning


@pytest.mark.parametrize(
    ("blocks", "items", "message"),
    [
        ([block(x=9)], 0, "screens[0].blocks[0] sai da tela"),
        ([block(y=7)], 0, "screens[0].blocks[0] sai da tela"),
        ([block(step=1, until=1)], 1, "until precisa ser maior que step"),
        ([block(step=2)], 2, "nas marcas 1."),
        ([block(step=1)], 0, "marcas esperadas na narration: [1]"),
    ],
)
def test_mock_stays_inside_the_screen_and_in_order(analyzed, blocks, items, message):
    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), items, panel=mock(*blocks)))
    )

    assert any(message in error for error in result["errors"]), result["errors"]


@pytest.mark.parametrize(
    ("blocks", "warned"),
    [
        ([block(), block(x=2)], True),
        ([block(text="a"), block(text="b")], True),
        ([block(), block(x=4)], False),
        ([block(), block("text", w=2, h=1)], False),
        ([block(), block("cursor", x=3)], False),
        ([block(until=1), block(x=2, step=1)], False),
    ],
)
def test_blocks_that_cover_each_other_are_only_warned(analyzed, blocks, warned):
    items = max(b.get("step", 0) for b in blocks)

    result = script.validate_script(
        analyzed, short(lambda d: show(first_scene(d), items, panel=mock(*blocks)))
    )

    assert result["valid"], result["errors"]
    assert any("se cobrem" in w for w in result["warnings"]) is warned


@pytest.mark.parametrize(
    ("chapters", "message"),
    [
        ([0, 3], None),
        ([0], "há 1 cenas com panel mock e o mínimo é 2"),
        ([1, 3], "project não mostra o produto"),
        ([0, 1], "decision não termina com o resultado"),
    ],
)
def test_the_product_opens_and_closes_the_story(analyzed, chapters, message):
    def fill(data):
        for n in chapters:
            data["chapters"][n]["scenes"][0]["panel"] = mock(block())

    result = script.validate_script(analyzed, short(fill))

    found = [w for w in result["warnings"] if "produto em uso" in w]
    assert bool(found) is bool(message)
    assert not message or message in found[0]


@pytest.mark.parametrize(("count", "warned"), [(2, False), (3, True)])
def test_too_many_cards_are_warned(analyzed, count, warned):
    cards = {"type": "steps", "items": [{"title": "Abrir", "detail": "o site"}] * 2}

    def fill(data):
        for chapter in data["chapters"][:count]:
            show(chapter["scenes"][0], 2, panel=cards)

    result = script.validate_script(analyzed, short(fill))

    assert result["valid"], result["errors"]
    assert any("Cartões steps demais" in w for w in result["warnings"]) is warned


@pytest.mark.parametrize(("last", "warned"), [("c", False), ("d", True)])
def test_a_scene_brings_few_new_pieces(chain_id, last, warned):
    links = [arrow(a, b) for a, b in pairwise("abcd") if b <= last]

    def fill(data):
        for chapter in data["chapters"]:
            chapter["scenes"][0]["highlight"] = ["a"]
        data["chapters"][0]["scenes"][0]["highlight"] = []
        show(data["chapters"][0]["scenes"][0], len(links), arrows=links)

    result = script.validate_script(chain_id, short(fill))

    assert result["valid"], result["errors"]
    assert any("peças novas" in w for w in result["warnings"]) is warned


@pytest.mark.parametrize(("piece", "warned"), [("api", False), ("db", True)])
def test_the_same_code_keeps_its_piece_in_both_videos(analyzed, piece, warned):
    code = {"path": "main.py", "start_line": 1, "end_line": 2, "focus": [2]}
    validate(analyzed, lambda d: show(first_scene(d), code=code, highlight=["api"]))

    result = script.validate_script(
        analyzed,
        short(lambda d: show(first_scene(d), code=code, highlight=[piece])),
    )

    assert result["valid"], result["errors"]
    found = [w for w in result["warnings"] if "mesmo código" in w]
    assert bool(found) is warned
    assert not found or "main.py:1 (api e db)" in found[0]
