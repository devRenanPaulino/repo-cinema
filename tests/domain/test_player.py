import json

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
