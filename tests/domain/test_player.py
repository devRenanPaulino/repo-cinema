import json

import pytest

from repo_cinema import player as command
from repo_cinema.domain import player

BOARD = {"title": "</script><img src=x onerror=alert(1)>", "name": "x"}


def data_of(page):
    start = page.index('id="data">') + len('id="data">')
    return page[start : page.index("</script>", start)]


def test_repository_text_cannot_close_the_script_tag():
    data = data_of(player.render(BOARD))

    assert "<" not in data
    assert json.loads(data) == BOARD


def test_placeholder_inside_the_data_is_left_alone():
    board = {"title": "__STORYBOARD__"}

    assert json.loads(data_of(player.render(board))) == board


def test_player_is_rebuilt_from_a_saved_storyboard(tmp_path, monkeypatch, capsys):
    source = tmp_path / "storyboard.json"
    source.write_text(json.dumps(BOARD), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["player", str(source)])

    command.main()

    assert (tmp_path / "player.html").is_file()
    assert "player.html" in capsys.readouterr().out


def test_report_next_to_the_storyboard_goes_into_the_player(tmp_path, monkeypatch):
    source = tmp_path / "storyboard.json"
    source.write_text(json.dumps(BOARD), encoding="utf-8")
    (tmp_path / "relatorio.md").write_text("# Documento", encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["player", str(source)])

    command.main()

    page = (tmp_path / "player.html").read_text(encoding="utf-8")
    assert json.loads(data_of(page))["report"] == "# Documento"


def test_saved_player_is_rebuilt_from_itself(tmp_path, monkeypatch):
    source = tmp_path / "player.html"
    source.write_text(player.render(BOARD), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["player", str(source)])

    command.main()

    assert player.extract(source.read_text(encoding="utf-8")) == BOARD


def test_secrets_written_by_the_model_never_reach_the_page():
    board = {"report": 'token = "abc123def456"', "bullets": ['senha = "hunter2222"']}

    page = player.render(board)

    assert "abc123def456" not in page
    assert "hunter2222" not in page


@pytest.mark.parametrize(
    "line",
    [
        "DB_PASSWORD=q9w8e7r6t5",
        "$ export SECRET_KEY=q9w8e7r6t5",
        "$ docker run -e POSTGRES_PASSWORD=q9w8e7r6t5 postgres",
        "$ docker run --name=db -e DB_PASSWORD=q9w8e7r6t5 -e API_KEY=q9w8e7r6t5",
        "oi\nDB_PASSWORD=q9w8e7r6t5",
        "  -e DB_PASSWORD=q9w8e7r6t5 \\",
        "-e POSTGRES_PASSWORD=q9w8e7r6t5 postgres",
        '$ docker run -e "DB_PASSWORD=q9w8e7r6t5" postgres',
        "$ kubectl create secret generic db --from-literal=password=q9w8e7r6t5",
        '$ curl -d "user=a&password=q9w8e7r6t5" localhost',
        "$ curl localhost/login?token=q9w8e7r6t5",
        "/login?token=q9w8e7r6t5",
        "user=ana&password=q9w8e7r6t5",
        "docker run -e DB_PASSWORD=q9w8e7r6t5 postgres",
    ],
)
def test_unquoted_secret_in_a_panel_is_hidden(line):
    page = player.render({"panel": {"type": "terminal", "lines": [line]}})

    assert "q9w8e7r6t5" not in page


def test_private_key_split_in_lines_is_hidden():
    body = "MIIEpAIBAAKCAQEA7bq9"
    lines = [
        "-----BEGIN RSA PRIVATE KEY-----",
        body,
        "-----END RSA PRIVATE KEY-----",
    ]

    assert body not in player.render({"panel": {"type": "terminal", "lines": lines}})


@pytest.mark.parametrize(
    "line",
    [
        "$ uv run fastapi dev --port=8000",
        "$ docker build --secret=id=npm,src=.npmrc .",
        "$ app --tokenizer=cl100k_base --password-hasher=argon2 --token-expiry=30days",
        "password: string",
        "senha: incorreta",
        "password: obrigatório",
        "apiKeyId: string",
    ],
)
def test_common_text_in_a_panel_is_shown_as_it_is(line):
    panel = {"type": "terminal", "lines": [line]}

    assert player.extract(player.render({"panel": panel}))["panel"] == panel


def test_page_is_complete_and_loads_nothing_from_outside():
    page = player.render({"name": "x"})

    assert "__DIAGRAM" not in page
    assert "const Diagram" in page
    for outside in ("<script src", "<link", "@import", "url(http"):
        assert outside not in page


def test_picture_bytes_are_not_taken_for_a_secret():
    src = "data:image/png;base64," + "aB3dE5fG7hJ9kL1m" * 20
    board = {"pictures": {"img1": {"src": src, "alt": 'token = "abc123def456"'}}}

    page = player.render(board)

    assert src in page
    assert "abc123def456" not in page
