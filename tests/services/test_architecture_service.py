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
    proof = "[main.py:1](https://github.com/dono/projeto/blob/HEAD/app/main.py#L1)"
    assert f"| API | DB | SQL | usuário | {proof} |" in result["report"]
    assert "| [app/main.py:1-3](" in result["report"]
    assert "| Aguenta carga? | Não rodei nada |" in result["report"]
    assert "Foram abertos 1 dos 3 arquivos" in result["report"]
    assert "README.md" in result["warnings"][0]


def test_only_what_is_not_a_fact_is_marked(project_id):
    mapping.read_file(project_id, "app/main.py")

    text = validate(project_id)["report"]

    assert "- está no código [main.py:1](" in text
    assert "- não encontrei *(não encontrado)*" in text
    assert "(fato)" not in text


GUIDE = {
    "glossary": [{"term": "ORM", "meaning": "Liga classes a tabelas do banco"}],
    "start_here": {
        "run": ["uv run app"],
        "files": [{"path": "./app/main.py", "why": "Onde tudo começa"}],
    },
    "recipes": [
        {
            "goal": "mudar o banco usado",
            "steps": [{"path": "app/main.py", "line": 3, "change": "Troque DB_URL"}],
            "check": "Rode e veja o novo banco",
            "risk": "Os dados antigos ficam no outro",
        }
    ],
}


def test_guide_opens_the_report_and_reaches_the_page(project_id):
    mapping.read_file(project_id, "app/main.py")

    result = validate(project_id, lambda d: d.update(copy.deepcopy(GUIDE)))

    text = result["report"]
    assert [line[3:] for line in text.split("\n") if line.startswith("## ")] == [
        "Em 1 minuto",
        "Comece por aqui",
        "Quero mudar",
        "Como funciona",
        "Dados, decisões e riscos",
        "Para consulta",
        "Onde conferir",
    ]
    assert "```bash\nuv run app\n```" in text
    assert "### Mudar o banco usado\n\n1. [app/main.py:3](https://" in text
    assert "app/main.py#L3)" in text
    assert "| **ORM** | Liga classes a tabelas do banco |" in text
    page = Path(result["saved_to"]).read_text(encoding="utf-8")
    assert player.extract(page)["glossary"][:1] == GUIDE["glossary"]
    assert not any("citam arquivos" in w for w in result["warnings"])


def test_commands_keep_their_lines_and_hide_secrets(project_id):
    mapping.read_file(project_id, "app/main.py")
    secret = "hunter2secret"

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["start_here"]["run"] = [
            "# instala\nnpm install\n",
            " ",
            f"docker run \\\n  -e DB_PASSWORD={secret} app",
            f"API_TOKEN={secret} npm start",
        ]
        data["recipes"][0]["steps"][0]["change"] = f"Troque `DB_PASSWORD={secret}`"
        data["how_to_change"][0]["text"] = f"Mude DB_PASSWORD={secret} no .env"

    text = validate(project_id, add)["report"]

    assert (
        "```bash\n# instala\nnpm install\ndocker run \\\n  -e DB_PASSWORD=•••••• app\n"
        "API_TOKEN=•••••• npm start\n```"
    ) in text
    assert "Troque `DB_PASSWORD=••••••`" in text
    assert secret not in text


def test_start_explains_each_command_and_what_to_expect(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["start_here"].update(
            needs=["Python 3.13"],
            run=["uv sync", " ", "uv run app"],
            explain=["Baixa as dependências", "nada", "Abre a API"],
            result="Em localhost:8000, a página inicial",
            pull_request=[{**FACT, "text": "Rode os testes"}],
        )

    text = validate(project_id, add)["report"]

    start = text.split("## Comece por aqui")[1].split("## Quero mudar")[0]
    assert "**Instale antes:**\n\n- Python 3.13" in start
    assert "**1.** Baixa as dependências\n\n```bash\nuv sync\n```" in start
    assert "**2.** Abre a API\n\n```bash\nuv run app\n```" in start
    assert "**O que você deve ver:** Em localhost:8000" in start
    assert (
        "**Antes de abrir um pull request:**\n\n- Rode os testes [main.py:1](" in start
    )


def test_recipes_go_from_easy_to_hard_with_the_initial_values(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        [recipe] = data["recipes"]
        data["recipes"] = [
            {**recipe, "goal": f"fazer {level}", "level": level}
            for level in ("deep", "small", "medium")
        ]
        data["defaults"] = [
            {"name": "Banco", "value": "local", "path": "./app/main.py", "line": 3}
        ]
        data["decisions"][0] = {
            **data["decisions"][0],
            "alternative": "Dedução: dois bancos, com mais custo",
        }

    text = validate(project_id, add)["report"]

    found = [text.index(f"### Fazer {n}") for n in ("small", "medium", "deep")]
    assert found == sorted(found)
    assert "| Banco | local | [app/main.py:3](" in text
    assert "- O que ficou de lado: Dedução: dois bancos" in text


def test_a_term_is_explained_where_it_first_appears(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["glossary"].append({"term": "main", "meaning": "O arquivo inicial"})
        data["recipes"][0]["risk"] = "O ORM guarda a conexão"

    text = validate(project_id, add)["report"]

    note = "> Palavras novas. **ORM:** Liga classes a tabelas do banco."
    assert text.count(note) == 1
    assert text.index("### Mudar o banco") < text.index(note)
    assert text.index(note) < text.index("### Outras mudanças")


@pytest.mark.parametrize(
    ("other", "warned"),
    [
        ("tenta por até 30 segundos", True),
        ("espera 10 segundos", False),
        ("guarda 30 MB", False),
    ],
)
def test_two_numbers_for_the_same_proof_are_warned(project_id, other, warned):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data["data"] = [{**FACT, "text": "espera entre 0,5 e 10 segundos"}]
        data["how_to_change"] = [{**FACT, "text": other}]

    warnings = validate(project_id, add)["warnings"]

    found = [w for w in warnings if "números diferentes" in w]
    assert bool(found) is warned
    assert not found or "data[0] e how_to_change[0] (segundo)" in found[0]


def test_a_command_cannot_close_the_code_block(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["start_here"]["run"] = ["```bash\nnpm install\n```"]

    assert "start_here.run" in validate(project_id, add)["errors"][0]


def test_an_analysis_without_the_guide_is_still_valid(project_id):
    mapping.read_file(project_id, "app/main.py")

    result = validate(project_id)

    assert "## Comece por aqui" not in result["report"]
    assert "**ORM**" not in result["report"]
    assert any("glossary, start_here, recipes" in w for w in result["warnings"])


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (
            lambda d: d["start_here"]["files"][0].update(path="app"),
            "start_here.files[0]: arquivo não existe: app",
        ),
        (
            lambda d: d["recipes"][0]["steps"][0].update(path="web/x.ts"),
            "recipes[0].steps[0]: não existe no mapa: web/x.ts",
        ),
        (
            lambda d: d["recipes"][0]["steps"][0].update(line=99),
            "recipes[0].steps[0].line: linhas 99-99 inválidas em app/main.py",
        ),
        (
            lambda d: d["start_here"].update(explain=["a API", "o banco"]),
            "start_here.explain tem 2 itens e run, 1: escreva um por comando",
        ),
        (
            lambda d: d.update(
                defaults=[{"name": "Cor", "value": "azul", "path": "x.ts", "line": 1}]
            ),
            "defaults[0]: arquivo não existe no mapa: x.ts",
        ),
    ],
)
def test_guide_only_points_to_real_files(project_id, change, message):
    mapping.read_file(project_id, "app/main.py")

    def broken(data):
        data.update(copy.deepcopy(GUIDE))
        change(data)

    assert message in validate(project_id, broken)["errors"]


def test_recipe_about_an_unread_file_is_warned(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["recipes"][0]["steps"][0]["path"] = "app/db.py"

    assert any(
        "não abriu: app/db.py" in w for w in validate(project_id, add)["warnings"]
    )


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


def with_recipe(*steps, **more):
    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["recipes"][0].update(steps=list(steps), **more)

    return add


def test_recipe_shows_the_code_as_it_is_and_as_it_gets(project_id):
    mapping.read_file(project_id, "app/main.py")
    step = {
        "path": "app/main.py",
        "change": "Some o nome novo",
        "before": ['os.getenv("DB_URL")  '],
        "after": ['os.getenv("DATABASE")'],
    }

    result = validate(project_id, with_recipe(step, similar="Busque getenv"))

    text = result["report"]
    assert "app/main.py#L3): Acrescente o nome novo\n" in text
    assert (
        '```antes\nos.getenv("DB_URL")\n```\n\n```depois\nos.getenv("DATABASE")\n```'
    ) in text
    assert "**Para fazer outra parecida:** Busque getenv" in text
    assert not any("before" in w for w in result["warnings"] if "[0].steps" in w)


@pytest.mark.parametrize(
    ("before", "after", "message"),
    [
        (["inventado = 1"], ["x = 2"], "before não está em app/main.py"),
        (["import os"], [], "falta after"),
        (["import os"], ["import os"], "after repete"),
    ],
)
def test_wrong_code_in_a_recipe_is_warned(project_id, before, after, message):
    mapping.read_file(project_id, "app/main.py")
    step = {
        "path": "app/main.py",
        "change": "Mude isto",
        "before": before,
        "after": after,
    }

    result = validate(project_id, with_recipe(step))

    assert result["valid"]
    assert any(message in w for w in result["warnings"])
    assert "inventado" not in result["report"]


def test_code_in_a_recipe_must_have_been_read(project_id):
    mapping.read_file(project_id, "app/main.py")
    step = {"path": "app/db.py", "change": "Mude", "before": ["    pass"]}

    result = validate(project_id, with_recipe(step))

    assert any(".before: app/db.py:2-2 não foi lido" in e for e in result["errors"])


def test_code_in_a_recipe_cannot_close_the_block(project_id):
    mapping.read_file(project_id, "app/main.py")
    step = {"path": "app/main.py", "change": "Mude", "after": ["  ```", "# título"]}

    result = validate(project_id, with_recipe(step))

    assert any("sem as cercas" in e for e in result["errors"])


KEY = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"
SECRETS = f"""password = "hunter2secret"
KEY = \"\"\"-----BEGIN PRIVATE KEY-----
{KEY}
-----END PRIVATE KEY-----\"\"\"
"""


def test_secrets_do_not_leave_in_the_code_of_a_recipe(project_id, monkeypatch):
    project = repository.get_project(project_id)
    (project.path / "app/main.py").write_text(SECRETS)
    (project.path / "app/config.yml").write_text("db_password: hunter3secret\n")
    project.cache.clear()
    mapping.read_file(project_id, "app/main.py")
    mapping.read_file(project_id, "app/config.yml")

    def add(data):
        with_recipe(
            {
                "path": "app/main.py",
                "change": "Troque a senha",
                "before": ['password = "hunter2secret"'],
                "after": ['password = "hunter4secret"'],
            },
            # o meio da chave, sozinho, não parece uma
            {
                "path": "app/main.py",
                "change": "Troque a chave",
                "before": [KEY],
                "after": [KEY, "outra"],
            },
            {
                "path": "app/config.yml",
                "change": "Troque a senha",
                "before": ["db_password: hunter3secret"],
                "after": ["db_password: hunter5secret"],
            },
        )(data)

    result = validate(project_id, add)

    page = Path(result["saved_to"]).read_text(encoding="utf-8")
    assert "```depois\n••••••\noutra\n```" in result["report"]
    assert 'password = "••••••"' in result["report"]
    for secret in ("hunter", KEY):
        assert secret not in page
        assert secret not in str(project.cache["analysis"])


def test_the_address_the_account_and_the_warning_stay_by_their_command(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["start_here"].update(
            run=[" ", "git clone x", "docker compose up", "pytest"],
            explain=["nada", "Baixa o código", "Liga tudo", "Testa"],
            result="Em http://localhost:8000, o login",
            result_after=3,
            account="ADMIN_EMAIL, no .env",
            cautions=[{"command": 4, "text": "apaga as contas"}],
        )

    text = validate(project_id, add)["report"]

    start = text.split("## Comece por aqui")[1].split("## Quero mudar")[0]
    pieces = [
        "- Docker,",
        "- Git,",
        "abra o Docker",
        "docker compose up\n```\n\n**O que você deve ver:** Em http",
        "**Conta inicial:** ADMIN_EMAIL",
        "**3.** Testa\n\n> **Cuidado:** apaga as contas\n\n```bash\npytest",
    ]
    assert [start.index(p) for p in pieces] == sorted(start.index(p) for p in pieces)


def test_a_caution_about_a_missing_command_is_rejected(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data.update(copy.deepcopy(GUIDE))
        data["start_here"]["cautions"] = [{"command": 5, "text": "apaga tudo"}]

    assert any("não tem o comando 5" in e for e in validate(project_id, add)["errors"])


def test_risks_of_going_live_are_in_sight_and_without_a_stray_dot(project_id):
    mapping.read_file(project_id, "app/main.py")

    def add(data):
        data["failures"] = [
            {"trigger": "O banco cai.", "effect": FACT},
            {"trigger": "Sem backup", "effect": UNKNOWN, "production": True},
        ]

    text = validate(project_id, add)["report"].split("## Para consulta")[0]

    assert "### Riscos de quem põe no ar\n\n- **Sem backup:**" in text
    assert "- **O banco cai:** está" in text


def test_secrets_do_not_leave_in_an_initial_value(project_id):
    project = repository.get_project(project_id)
    (project.path / "app/config.yml").write_text("db_password: Xk9!abcdef\n")
    project.cache.clear()
    mapping.read_file(project_id, "app/main.py")
    mapping.read_file(project_id, "app/config.yml")

    def add(data):
        data["defaults"] = [
            {
                "name": "Banco",
                "value": "Xk9!abcdef",
                "path": "app/config.yml",
                "line": 1,
            }
        ]

    result = validate(project_id, add)

    assert result["errors"] == []
    assert "Xk9" not in result["report"]
