import copy
from pathlib import Path

import pytest

from repo_cinema.domain import player
from repo_cinema.domain.analysis import Analysis
from repo_cinema.services import architecture, mapping, repository

URL = "https://github.com/dono/projeto"
FILES = {
    "README.md": "# x\n",
    "app/main.py": 'from app import db\nimport os\nos.getenv("DB_URL")\n',
    "app/db.py": "class User(Base, table=True):\n    pass\n",
    ".env": "SENHA=123\n",
}
EVIDENCE = [{"path": "app/main.py", "start_line": 1, "end_line": 3}]
FACT = {"text": "está no código", "kind": "fact", "evidence": EVIDENCE}
UNKNOWN = {"text": "não encontrei", "kind": "unknown"}
ANALYSIS = {
    "summary": "Uma API que grava usuários no banco.",
    "audience": "Quem mantém o cadastro",
    "uses": [FACT],
    "folders": [{"path": "app", "purpose": "o backend"}],
    "components": [
        {
            "id": key,
            "name": key.upper(),
            "kind": "service",
            "responsibility": "faz algo",
            "evidence": EVIDENCE,
        }
        for key in ("api", "db")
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


@pytest.fixture
def project_id(monkeypatch):
    def fake_clone(url, destination, timeout=120):
        for name, content in FILES.items():
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode())

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)

    yield project.project_id

    repository.close_repository(project.project_id)


def validate(project_id, change=None):
    data = copy.deepcopy(ANALYSIS)
    if change:
        change(data)
    result = architecture.validate_analysis(project_id, Analysis.model_validate(data))
    # gravado, o relatório não volta na resposta: os testes o leem da página
    if result["saved_to"]:
        assert result["report"] is None
        page = Path(result["saved_to"]).read_text(encoding="utf-8")
        result["report"] = player.extract(page)["report"]
    return result


def test_facts_about_the_repository(project_id):
    result = architecture.analyze_architecture(project_id)

    assert result["most_imported_files"] == [{"path": "app/db.py", "imported_by": 1}]
    assert result["tables"] == [{"name": "User", "path": "app/db.py", "line": 1}]
    assert result["environment_variables"] == ["DB_URL"]
    assert result["hidden_for_security"] == [".env"]
    assert "123" not in str(result)


def test_evidence_must_have_been_read(project_id):
    result = validate(project_id)

    assert not result["valid"]
    assert result["report"] is None
    assert "não foi lido" in result["errors"][0]


def test_valid_analysis_produces_a_report_with_a_diagram(project_id):
    mapping.read_file(project_id, "app/main.py")

    result = validate(project_id)

    assert result["errors"] == []
    assert 'n_api -->|"SQL"| n_db' in result["report"]
    assert "| API | DB | SQL | usuário | 1 |" in result["report"]
    assert "| 1 | `app/main.py` | 1-3 |" in result["report"]
    assert "| Aguenta carga? | Não rodei nada |" in result["report"]
    assert "Foram abertos 1 dos 3 arquivos" in result["report"]
    assert "README.md" in result["warnings"][0]


def test_uses_show_how_sure_they_are(project_id):
    mapping.read_file(project_id, "app/main.py")

    assert "- está no código *(fato)* (prova: 1)" in validate(project_id)["report"]


def test_dot_in_a_path_changes_nothing(project_id):
    mapping.read_file(project_id, "app/main.py")

    def paths(prefix):
        def change(data):
            data["components"][0]["paths"] = [f"{prefix}app/main.py"]
            data["components"][1]["paths"] = [f"{prefix}app/db.py"]
            # invertida de propósito: o aviso só existe se os caminhos forem entendidos
            data["connections"][0].update(source="db", target="api", protocol="chamada")
            data["data"][0]["evidence"][0]["path"] = f"{prefix}app/main.py"

        return change

    plain, dotted = validate(project_id, paths("")), validate(project_id, paths("./"))

    assert any("Confira o sentido da seta" in w for w in plain["warnings"])
    assert dotted == plain


def test_report_lists_what_was_only_partly_read(project_id):
    mapping.read_file(project_id, "app/main.py", end_line=2)

    # a prova cita as linhas 1-3, então esta análise é recusada: olhamos os avisos
    result = validate(project_id)

    assert any("lidos só em parte: app/main.py" in w for w in result["warnings"])


def test_text_cannot_break_a_table(project_id):
    mapping.read_file(project_id, "app/main.py")

    result = validate(project_id, lambda d: d["connections"][0].update(data="a | b\nc"))

    assert "| a \\| b c |" in result["report"]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: d["connections"][0].update(target="fila"), "componente inexistente"),
        (lambda d: d["folders"][0].update(path="web"), "pasta não existe"),
        (lambda d: d["data"][0].update(evidence=[]), "um fato precisa de evidência"),
        (lambda d: d["uses"][0].update(evidence=[]), "um fato precisa de evidência"),
        (
            lambda d: d["data"][0]["evidence"][0].update(end_line=99),
            "inválidas",
        ),
        (
            lambda d: d["data"][0]["evidence"][0].update(path=".env"),
            "não existe no mapa",
        ),
    ],
)
def test_invented_things_are_rejected(project_id, change, message):
    mapping.read_file(project_id, "app/main.py")

    result = validate(project_id, change)

    assert not result["valid"]
    assert any(message in error for error in result["errors"])


def test_dot_is_the_root_folder(project_id):
    mapping.read_file(project_id, "app/main.py")

    result = validate(project_id, lambda d: d["folders"][0].update(path="."))

    assert result["errors"] == []


def test_cut_lists_are_reported(project_id, monkeypatch):
    names = "".join(f'os.getenv("VAR_{n}")\n' for n in range(101))
    path = repository.get_project(project_id).path / "app" / "many.py"
    path.write_text(names, encoding="utf-8")

    result = architecture.analyze_architecture(project_id)

    assert result["truncated"] == ["environment_variables"]
