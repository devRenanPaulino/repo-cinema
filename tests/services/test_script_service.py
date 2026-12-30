import copy
from pathlib import Path

import pytest

from repo_cinema.domain import player, storyboard
from repo_cinema.domain.analysis import Analysis
from repo_cinema.domain.script import Script
from repo_cinema.infra import output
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
    "title": "Como o projeto funciona",
    "chapters": [
        {"topic": topic, "title": f"Parte {topic}", "scenes": [copy.deepcopy(SCENE)]}
        for topic in ("overview", "flow", "data", "risk", "change")
    ],
}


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
    return data["chapters"][0]["scenes"][0]


def test_script_needs_a_validated_analysis(project_id):
    with pytest.raises(ValueError, match="validate_analysis"):
        script.prepare_script(project_id)


def test_report_is_saved_for_the_user(analyzed, output_folder):
    page = (output_folder / "dono+projeto" / "player.html").read_text(encoding="utf-8")

    assert player.extract(page)["report"].startswith("# projeto")


def test_prepare_gives_instructions_and_material(analyzed):
    result = script.prepare_script(analyzed)

    assert "overview" in result["instructions"]
    assert result["material"]["components"][0]["id"] == "api"
    assert list(result["material"]["operations"]) == ["observability"]


def test_valid_script_becomes_a_storyboard_with_real_code(analyzed):
    def add_code(data):
        first_scene(data)["code"] = {
            "path": "main.py",
            "start_line": 1,
            "end_line": 2,
        }

    result = validate(analyzed, add_code)

    assert result["valid"], result["errors"]
    page = Path(result["saved_to"]).read_text(encoding="utf-8")
    board = player.extract(page)
    # só o player fica: o resto está dentro dele
    assert [p.name for p in Path(result["saved_to"]).parent.iterdir()] == [
        "player.html"
    ]
    scene = board["videos"][0]["chapters"][0]["scenes"][0]
    assert scene["code"]["lines"] == ["import os", "print('oi')"]
    assert "Como o projeto funciona" in page
    assert board["report"].startswith("# projeto")
    assert board["videos"][0]["duration"] == result["duration_seconds"] == 25.0
    assert scene["captions"][0]["start"] == 0.0
    assert scene["captions"][-1]["end"] == scene["duration"]
    assert result["warnings"] == ["Peças que nunca aparecem: DB, MAIL"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["chapters"][3].update(topic="data"), "faltam capítulos"),
        (lambda d: d["chapters"].reverse(), "a ordem dos capítulos"),
        (
            lambda d: d["chapters"].__setitem__(
                slice(1, 2), [copy.deepcopy(d["chapters"][1]) for _ in range(4)]
            ),
            "capítulos de fluxo",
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
            "não liga",
        ),
        (
            lambda d: first_scene(d).update(
                code={"path": "main.py", "start_line": 1, "end_line": 40}
            ),
            "passa de 14 linhas",
        ),
        (
            lambda d: first_scene(d).update(
                code={"path": "../x.py", "start_line": 1, "end_line": 2}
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
    page = (output_folder / "dono+projeto" / "player.html").read_text(encoding="utf-8")
    assert player.extract(page)["videos"] == []


@pytest.mark.parametrize(("chapters", "warned"), [(2, True), (3, False)])
def test_flow_warning_never_asks_for_more_than_the_limit(project_id, chapters, warned):
    data = copy.deepcopy(ANALYSIS)
    data["flows"] = [{**data["flows"][0], "name": f"Fluxo {n}"} for n in range(4)]
    mapping.read_file(project_id, "main.py")
    analysis = Analysis.model_validate(data)
    assert architecture.validate_analysis(project_id, analysis)["valid"]

    def set_flow_chapters(script_data):
        flow = script_data["chapters"][1]
        script_data["chapters"][1:2] = [copy.deepcopy(flow) for _ in range(chapters)]

    result = validate(project_id, set_flow_chapters)

    assert result["valid"], result["errors"]
    flow_warnings = [w for w in result["warnings"] if "capítulos de fluxo" in w]
    assert bool(flow_warnings) == warned
    assert all("cabem até 3" in w for w in flow_warnings)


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
            lambda d: first_scene(d).update(
                code={
                    "path": "main.py",
                    "start_line": start_line,
                    "end_line": end_line,
                }
            ),
        )
    finally:
        repository.close_repository(project.project_id)

    assert result["valid"] == accepted, result["errors"]
    assert accepted or "pela metade" in result["errors"][0]


def test_piece_that_debuts_in_the_last_chapter_is_warned(analyzed):
    def add_piece_at_the_end(data):
        data["chapters"][-1]["scenes"][0]["highlight"] = ["api", "mail"]

    result = validate(analyzed, add_piece_at_the_end)

    assert any("estreiam no último capítulo: MAIL" in w for w in result["warnings"])


def test_captions_are_short_and_keep_every_word():
    narration = "uma " * 25 + "fim. Outra frase curta."

    parts = storyboard.captions(narration)

    assert all(len(p.split()) <= storyboard.MAX_CAPTION_WORDS for p in parts)
    assert " ".join(parts) == " ".join(narration.split())
    assert parts[-1] == "Outra frase curta."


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
        data["how_to_change"] = data["uses"] = data["data"]
        for failure in data["failures"]:
            failure["effect"] = data["data"][0]
        analysis = Analysis.model_validate(data)
        checked = architecture.validate_analysis(project.project_id, analysis)
        assert checked["valid"], checked["errors"]

        result = validate(
            project.project_id,
            lambda d: first_scene(d).update(
                code={"path": "main.py", "start_line": 1, "end_line": 1}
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
