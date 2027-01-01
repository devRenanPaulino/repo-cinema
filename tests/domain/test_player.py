import json
import re
import shutil
import subprocess
from importlib import resources

import pytest

from repo_cinema import player as command
from repo_cinema.domain import player, storyboard
from repo_cinema.domain import script as contract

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


def test_title_font_travels_inside_the_page():
    page = player.render({"name": "x"})

    # wOF2 em base64: a página não busca a letra na rede
    assert "url(data:font/woff2;base64,d09GMg" in page
    assert "__FONT__" not in page
    assert "font-src data:" in page


def test_page_has_one_theme_only():
    page = player.render({"name": "x"})

    assert 'id="theme"' not in page
    assert "prefers-color-scheme" not in page


def test_report_titles_cannot_take_the_id_of_a_control():
    page = player.render({"name": "x"})

    assert "node.id = `s-${id}`" in page
    assert "$(`s-${target.slice(1)}`)" in page


def test_product_screen_travels_whole_and_has_every_shape():
    shapes = [
        "text",
        "button",
        "input",
        "box",
        "card",
        "list",
        "alert",
        "avatar",
        "cursor",
        "grid",
        "toggle",
        "image",
        "bar",
    ]
    blocks = [
        {"shape": shape, "x": 0, "y": 0, "w": 1, "h": 1, "step": 0, "until": 0}
        for shape in shapes
    ]
    screens = [{"title": "loja.exemplo", "kind": "browser", "blocks": blocks}]
    panel = {"type": "mock", "screens": screens, "note": "a tela da loja"}

    page = player.render({"panel": panel})

    assert player.extract(page)["panel"] == panel
    drawn = page[page.index("const SHAPES = {") : page.index("function drawMock")]
    # o cursor anda por cima das outras e é desenhado à parte
    for shape in set(shapes) - {"cursor"}:
        assert f"\n  {shape}(skin" in drawn


needs_node = pytest.mark.skipif(not shutil.which("node"), reason="precisa do Node")


def run_page(names: list[str], code: str):
    """Roda no Node só as partes da página que não desenham nada."""
    # sem o diagram.js, que tem funções de mesmo nome
    page = (
        resources.files("repo_cinema.domain").joinpath("player.html").read_text("utf-8")
    )
    parts = []
    for name in names:
        found = re.search(
            rf"^(function {name}\(.*?^}}|const {name} = .*?;)$",
            page,
            re.MULTILINE | re.DOTALL,
        )
        assert found, name
        parts.append(found.group(1))
    source = "\n".join([*parts, f"console.log(JSON.stringify({code}))"])
    done = subprocess.run(
        ["node", "-e", source], capture_output=True, text=True, check=True
    )
    return json.loads(done.stdout)


@needs_node
def test_optional_chapter_says_extra_only_once():
    page = player.render({"name": "x"})
    start = page.index("const chapterName = c => {")
    source = page[start : page.index("\n};", start) + 3]
    chapters = [
        {"title": "Extra: o que pode dar errado", "optional": True},
        {"title": "Publicar", "optional": True},
        {"title": "Extrair dados"},
    ]
    code = f"const video={{chapters:{json.dumps(chapters)}}};{source}"
    code += "console.log(JSON.stringify([0,1,2].map(chapterName)))"
    done = subprocess.run(["node", "-e", code], capture_output=True, check=True)

    assert json.loads(done.stdout) == [
        "Extra: o que pode dar errado",
        "Extra: Publicar",
        "Extrair dados",
    ]


@needs_node
def test_code_that_runs_in_the_browser_has_its_own_icon():
    parts = [
        {"kind": "service", "place": "browser"},
        {"kind": "service", "place": "device"},
        {"kind": "service", "place": "server"},
        {"kind": "database", "place": "browser"},
    ]

    found = run_page(
        ["kindOf"],
        "(() => { globalThis.KINDS = {code: 1, service: 2, database: 3};"
        f"return {json.dumps(parts)}.map(kindOf) }})()",
    )

    assert found == [1, 1, 2, 3]


@needs_node
def test_arrow_label_never_splits_a_word():
    # cada letra mede 10: a palavra não caberia no vão de 60
    found = run_page(
        ["wrap", "tagsOf", "pointAt", "overlap", "crosses"],
        "(() => { globalThis.Diagram = {textWidth: text => text.length * 10};"
        "globalThis.STAGE_W = 1208; globalThis.STAGE_H = 482;"
        "return tagsOf({arrows: [{label: 'mudança embaralhada'}]},"
        "[{x1: 500, y1: 200, x2: 600, y2: 200}], [], 20) })()",
    )

    assert found["tags"][0]["text"] == ["mudança", "embaralhada"]
    # avisa que a letra precisa diminuir
    assert found["tight"]


@needs_node
def test_block_replaced_by_its_twin_is_the_same_block():
    def thing(shape, text, step, until, w=4, n=0):
        block = {"shape": shape, "text": text, "x": 1, "y": 1, "w": w, "h": 2}
        return {"block": block, "n": n, "step": step, "until": until}

    things = [
        thing("box", "Loja", 0, 1),
        thing("box", "Pagar", 0, 1),
        thing("box", "Pagar", 1, 0, w=9),
        thing("box", "Loja azul", 1, 0),
        thing("card", "Loja", 1, 0),
        thing("box", "Loja", 1, 0, n=1),
    ]

    found = run_page(
        ["successors"],
        f"(things => [...successors(things)].map(p => p.map(t => things.indexOf(t))))"
        f"({json.dumps(things)})",
    )

    # o texto igual vem antes do tamanho parecido; outra forma ou outra tela não conta
    assert sorted(found) == [[2, 1], [3, 0]]


@needs_node
def test_cursor_label_turns_inward_at_the_edges():
    found = run_page(
        ["tagSide"],
        "[tagSide(100, 100, 60, 28, 600, 400), tagSide(560, 380, 60, 28, 600, 400)]",
    )

    assert found == [{"flip": False, "rise": False}, {"flip": True, "rise": True}]


@needs_node
def test_screen_shrinks_empty_rows_and_grows_the_used_ones():
    # barra na linha 0 e conteúdo só nas linhas 2 e 5
    used = "[true, false, true, false, false, true, false, false]"
    sizes = "{bar: 50, pad: 20, gap: 20, cap: 70}"

    found = run_page(
        ["tracks"],
        f"[tracks({used}, 400, {sizes}),"
        f" tracks({used}, 400, {{...{sizes}, stretch: true}}),"
        f" tracks(Array(8).fill(true), 200, {sizes})]",
    )
    low, whole, crowded = found

    assert low["at"][3] - low["at"][2] == 70
    # a janela fica do tamanho do que tem dentro; esticada, usa tudo
    assert low["total"] == 50 + 20 + 70 + 20 + 70 + 20
    assert round(whole["total"]) == 400
    assert round(crowded["total"]) == 200


@needs_node
def test_only_an_address_goes_in_the_address_bar():
    titles = ["localhost:3000", "excalidraw.com", "/items", "Edit Item", "Items"]

    found = run_page(["isAddress"], f"{json.dumps(titles)}.map(isAddress)")

    assert found == [True, True, True, False, False]


@needs_node
def test_word_card_keeps_its_margins():
    # centrado, o texto grande demais sai pelos dois lados: a altura total não acusa
    code = (
        "((top, tall) => roomy({offsetTop: 0, offsetHeight: 400,"
        "firstElementChild: {offsetTop: top},"
        "lastElementChild: {offsetTop: top, offsetHeight: tall}}))"
    )

    found = run_page(["roomy"], f"[{code}(30, 340), {code}(5, 390), {code}(-20, 440)]")

    assert found == [True, False, False]


def test_table_row_not_spoken_yet_can_be_read():
    page = player.render({"name": "x"})
    rule = re.search(r"\.strips \.wait\{([^}]*)\}", page).group(1)

    assert "transparent" not in rule
    assert ".poster.wait p{visibility:hidden}" not in page


@needs_node
def test_wide_picture_gets_near_and_goes_from_side_to_side():
    code = """(() => {
      globalThis.calm = false;
      globalThis.clamp01 = v => Math.max(0, Math.min(1, v));
      globalThis.glide = v => v;
      globalThis.busiest = () => ({x: .5, y: .5});
      const image = {naturalWidth: 1600, naturalHeight: 800, style: {},
        decode: () => ({then: () => ({catch() {}})})};
      const view = {clientWidth: 1280, clientHeight: 470, firstChild: image};
      const move = approach({firstChild: view}, 10);
      return [0, 3.2, 10].map(t => { move(t); return image.style.transform; });
    })()"""

    begin, near, end = (
        [float(n) for n in re.findall(r"-?[\d.]+(?=px|\))", text)]
        for text in run_page(["approach"], code)
    )

    assert begin[2] == 1
    assert near[2] == end[2] == 1.8
    # do lado esquerdo ao direito, sem passar da borda
    assert near[0] > 150
    assert end[0] == -(940 * 1.8 - 1280) / 2


def test_every_tone_of_the_contract_has_a_color():
    page = player.render({"name": "x"})
    tones = contract.MockBlock.model_fields["tone"].annotation.__args__
    colors = page[page.index("const TONES = {") :].split("\n", 1)[0]

    assert contract.MockBlock(shape="box", x=0, y=0, w=1, h=1).tone == "white"
    assert all(f"{tone}: " in colors for tone in tones)


def test_recorded_video_ends_with_a_card_without_buttons():
    page = player.render({"name": "x"})

    assert "body.recording :is(#flash,#cover,#end nav){display:none}" in page
    assert '"Mudar algo agora"' in page
    assert '"Ver por dentro"' in page


def terminal_script(narration, lines):
    scene = contract.Scene(
        title="Rodar",
        narration=narration,
        panel={"type": "terminal", "lines": lines},
    )
    chapter = contract.Chapter(topic="change", title="Mudar", scenes=[scene])
    return contract.Script(mode="full", title="Vídeo", chapters=[chapter] * 4)


def test_many_quick_commands_give_a_warning():
    lines = ["$ git pull", "$ npm install", "$ npm start"]
    quick = "Abra o terminal. [1] Baixe tudo, [2] instale as peças e [3] ligue o site."
    slow = " ".join(f"[{n}] " + "fale com calma " * 7 for n in (1, 2, 3))

    found = storyboard.hurried_terminals(terminal_script(quick, lines))

    assert len(found) == 1
    assert "chapters[0].scenes[0] (3 comandos)" in found[0]
    assert storyboard.hurried_terminals(terminal_script(slow, lines)) == []
    assert storyboard.hurried_terminals(terminal_script(quick, lines[:2])) == []


def test_text_written_by_the_model_is_masked_but_code_is_not_read_as_prose():
    board = {
        "glossary": [{"term": "x", "meaning": "use SENHA=Xk9!abcdef"}],
        "lines": ["login(password=current_password)"],
    }

    shown = player._redacted(board)

    assert "Xk9" not in shown["glossary"][0]["meaning"]
    assert shown["lines"] == board["lines"]
