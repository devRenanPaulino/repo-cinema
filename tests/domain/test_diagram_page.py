"""O desenho: visão geral, mensagens, fronteiras e o que cada exportação leva."""

import itertools
import json
import re
import shutil
import subprocess
import typing
from importlib import resources
from pathlib import Path
from xml.etree import ElementTree

import pytest

from repo_cinema.domain import report
from repo_cinema.domain.analysis import Component

SOURCE = resources.files("repo_cinema.domain")
PAGE = SOURCE.joinpath("player.html").read_text(encoding="utf-8")
KINDS = dict(re.findall(r'^  (\w+): \["([^"]+)", "#', PAGE, re.MULTILINE))
NODE = shutil.which("node")
needs_node = pytest.mark.skipif(not NODE, reason="precisa do Node")


def piece(key, kind="service", place="", group="", technology=""):
    return {
        "id": key,
        "name": key.upper(),
        "kind": kind,
        "place": place,
        "group": group,
        "technology": technology,
        "responsibility": "faz algo",
    }


def arrow(source, target, protocol="HTTP", data="pedido", **more):
    return {
        "source": source,
        "target": target,
        "protocol": protocol,
        "data": data,
        "dashed": False,
        "async": False,
        **more,
    }


BOARD = {
    "name": "loja",
    "summary": "Vende produtos.",
    "components": [
        piece("ana", "person"),
        piece("db", "database", "server", "Dados", "PostgreSQL"),
        piece("web", "screen", "browser", "Site"),
        piece("api", "service", "server", "API"),
        piece("mail", "external"),
    ],
    "connections": [
        arrow("ana", "web", "navegador", "compra"),
        arrow("web", "api"),
        arrow("api", "db", "SQL"),
        arrow("api", "mail", "SMTP", "aviso", **{"async": True}),
    ],
}


def draw(tmp_path, board=BOARD, view="full"):
    path = tmp_path / "board.json"
    kinds = {key: [name, "#7aa2ff", ""] for key, name in KINDS.items()}
    path.write_text(json.dumps({"kinds": kinds, "board": board, "view": view}))
    done = subprocess.run(
        [
            NODE,
            str(Path(__file__).with_name("diagram_page.js")),
            str(SOURCE.joinpath("diagram.js")),
            str(path),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=30,
        check=True,
    )
    return json.loads(done.stdout)


def test_every_kind_has_a_look_and_a_name():
    kinds = set(typing.get_args(Component.model_fields["kind"].annotation))

    assert kinds <= KINDS.keys()
    assert kinds == report._KINDS.keys()
    assert all(KINDS[kind] == report._KINDS[kind] for kind in kinds)


@needs_node
def test_overview_joins_what_is_inside_in_one_piece(tmp_path):
    context = draw(tmp_path)["context"]

    assert context["nodes"] == ["ana", "mail", "_system"]
    ends = [(e["from"], e["to"], e["label"]) for e in context["edges"]]
    # diz o que passa, e não o protocolo; o que acontece por dentro não aparece
    assert ends == [("ana", "_system", "Compra"), ("_system", "mail", "Aviso")]


@needs_node
def test_overview_needs_someone_outside(tmp_path):
    board = {
        "name": "x",
        "components": [piece("api"), piece("db", "database")],
        "connections": [arrow("api", "db")],
    }

    assert draw(tmp_path, board)["context"] is None


@needs_node
def test_full_diagram_loses_nothing(tmp_path):
    found = draw(tmp_path)

    assert {n["id"] for n in found["nodes"]} == {c["id"] for c in BOARD["components"]}
    assert len(found["edges"]) == len(BOARD["connections"])


@needs_node
def test_direct_call_and_message_stay_apart(tmp_path):
    links = [arrow("web", "api"), arrow("web", "api", "evento", **{"async": True})]

    edges = draw(tmp_path, {**BOARD, "connections": links})["edges"]

    assert [(e["label"], e["async"]) for e in edges] == [
        ("HTTP", False),
        ("evento", True),
    ]


@needs_node
def test_each_place_is_one_frame_around_its_pieces(tmp_path):
    found = draw(tmp_path)

    frames = {f["place"]: f for f in found["frames"]}
    assert list(frames) == ["browser", "server", "outside"]
    inside = {
        "web": "browser",
        "api": "server",
        "db": "server",
        "mail": "outside",
        "ana": None,
    }
    for node in found["nodes"]:
        around = [
            place
            for place, f in frames.items()
            if f["x"] <= node["x"]
            and node["x"] + node["w"] <= f["x"] + f["w"]
            and f["y"] <= node["y"]
            and node["y"] + node["h"] <= f["y"] + f["h"]
        ]
        assert around == ([inside[node["id"]]] if inside[node["id"]] else [])


@needs_node
def test_old_page_has_no_frames(tmp_path):
    old = [
        {k: v for k, v in c.items() if k not in ("place", "technology")}
        for c in BOARD["components"]
    ]
    links = [{k: v for k, v in c.items() if k != "async"} for c in BOARD["connections"]]

    found = draw(tmp_path, {"name": "x", "components": old, "connections": links})

    assert found["frames"] == []
    assert "Serviços externos" in [g["name"] for g in found["groups"]]


@needs_node
@pytest.mark.parametrize("view", ["full", "context"])
def test_exports_carry_messages_frames_and_caption(tmp_path, view):
    found = draw(tmp_path, view=view)

    # o draw.io precisa abrir: XML bem formado, e uma ponta aberta por mensagem
    cells = ElementTree.fromstring(found["drawio"]).iter("mxCell")
    styles = [cell.get("style", "") for cell in cells]
    assert sum("endArrow=open" in style for style in styles) == 1
    heads = [e.get("endArrowhead") for e in found["excalidraw"] if e["type"] == "arrow"]
    assert heads.count("arrow") == 1
    assert found["mermaid"].count("assíncrono") == 1
    assert found["mermaid"].count("subgraph") == found["mermaid"].count("\n  end") + (
        found["mermaid"].count("\n    end")
    )
    assert "mensagem" in " ".join(found["caption"]["lines"])
    for text in ("Título", "mensagem"):
        assert text in found["drawio"]
        assert text in json.dumps(found["excalidraw"], ensure_ascii=False)
    if view == "full":
        for name in ("No navegador", "No servidor"):
            assert name in found["mermaid"]
            assert name in found["drawio"]
        assert "PostgreSQL" in found["mermaid"]


OUTSIDE = {
    **BOARD,
    "components": [
        *BOARD["components"],
        piece("bia", "person"),
        piece("sala", "external"),
        piece("nuvem", "external"),
    ],
    "connections": [
        arrow("ana", "web", data="desenho, textos e imagem do desenho em edição"),
        arrow("bia", "web", data="link da sala"),
        arrow("web", "ana", data="desenho atualizado das outras pessoas da sala"),
        arrow("web", "sala", data="mudanças cifradas e cursores de cada pessoa"),
        arrow("sala", "web", data="mudanças cifradas de quem está na sala"),
        arrow("web", "nuvem", data="desenho cifrado para continuar em outra hora"),
        arrow("web", "nuvem", data="imagens"),
        arrow("api", "mail", data="palavra " * 14 + "fim"),
    ],
}
AROUND = [
    arrow("ana", "mail", data="mensagem escrita direto pela pessoa no serviço"),
    arrow("nuvem", "bia", data="aviso que não passa pelo sistema"),
]


def boxes(found):
    for wire in found["wires"]:
        half, tall = wire["labelWidth"] / 2, (len(wire["lines"]) * 16 + 4) / 2
        x, y = wire["at"]
        yield wire["i"], (x - half, y - tall, x + half, y + tall)


def meet(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


@needs_node
@pytest.mark.parametrize("more", [[], AROUND])
def test_overview_arrows_show_the_whole_text_over_nothing(tmp_path, more):
    board = {**OUTSIDE, "connections": [*OUTSIDE["connections"], *more]}

    found = draw(tmp_path, board, "context")

    labels = {e["i"]: e["label"] for e in found["edges"]}
    # cada coisa que passa começa a própria linha, sem "e mais 1"
    assert {w["i"]: " ".join(w["lines"]) for w in found["wires"]} == {
        i: text.replace(", Imagens", " Imagens") for i, text in labels.items()
    }
    assert not any("…" in text for text in labels.values())
    assert "Desenho cifrado para continuar em outra hora, Imagens" in labels.values()

    cards = [(n["x"], n["y"], n["x"] + n["w"], n["y"] + n["h"]) for n in found["nodes"]]
    lines = [
        (w["i"], (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
        for w in found["wires"]
        for a, b in itertools.pairwise(w["points"])
    ]
    texts = list(boxes(found))
    for i, box in texts:
        assert not any(meet(box, card) for card in cards)
        assert not any(meet(box, line) for j, line in lines if j != i)
        assert not any(meet(box, other) for j, other in texts if j != i)
    width, height = found["size"]
    assert all(b[2] <= width and b[3] <= height for b in cards)


def dense():
    """24 peças e 40 setas, com ciclos, em grupos e lugares diferentes."""
    places = ["browser"] * 5 + ["server"] * 13
    pieces = [
        piece("ana", "person"),
        *(
            piece(f"p{n}", place=place, group=f"g{n // 4}")
            for n, place in enumerate(places)
        ),
        *(piece(f"x{n}", "external") for n in range(5)),
    ]
    ids = [p["id"] for p in pieces]
    links = [arrow(ids[n], ids[n + 1]) for n in range(23)]
    links += [arrow(ids[n], ids[(n * 7 + 5) % 24]) for n in range(17)]
    return {"name": "x", "components": pieces, "connections": links}


@needs_node
def test_dense_diagram_is_readable_and_crosses_no_piece(tmp_path):
    found = draw(tmp_path, dense())

    assert len(found["nodes"]) == 24
    assert len(found["wires"]) == 40
    # na tela de 1440x900 cabem 1400 pontos: a menor letra, de 13, fica com 12 ou mais
    plan_width = max(n["x"] + n["w"] for n in found["nodes"])
    assert plan_width * 12 / 13 <= 1436
    cards = [(n["x"], n["y"], n["x"] + n["w"], n["y"] + n["h"]) for n in found["nodes"]]
    assert not any(meet(a, b) for a, b in itertools.combinations(cards, 2))
    for wire in found["wires"]:
        for a, b in itertools.pairwise(wire["points"]):
            assert a[0] == b[0] or a[1] == b[1]
            line = (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
            assert not any(meet(line, card) for card in cards)


@needs_node
def test_same_board_is_always_drawn_the_same(tmp_path):
    assert draw(tmp_path, dense()) == draw(tmp_path, dense())


@needs_node
def test_main_flow_numbers_its_arrows_in_the_drawing_and_in_the_exports(tmp_path):
    steps = [
        {"component": key, "action": f"faz {key}"}
        for key in ("web", "api", "db", "mail", "web")
    ]
    board = {**BOARD, "flows": [{"name": "Comprar", "steps": steps}]}

    found = draw(tmp_path, board)

    # db e mail não se falam: o passo 4 sai da peça anterior que fala com mail
    assert found["lit"]["cards"] == [["web", [1]]]
    assert found["lit"]["wires"] == [[1, [2, 5]], [2, [3]], [3, [4]]]
    assert "ana" not in found["lit"]["ids"]
    assert "4. MAIL: faz mail" in found["caption"]["lines"]
    assert "linkStyle 1,2,3" in found["mermaid"]
    labels = {
        e.get("id"): e.get("label")
        for e in ElementTree.fromstring(found["drawio"]).iter("UserObject")
    }
    # a ida e a volta pela mesma ligação são uma linha só, com os dois números
    assert labels == {"e0": "", "e1": "2 · 5", "e2": "3", "e3": "4"}
    texts = [e["text"] for e in found["excalidraw"] if e["type"] == "text"]
    assert {"1", "2", "3", "4", "5"} <= set(texts)


@needs_node
def test_lit_arrow_points_where_the_steps_go(tmp_path):
    # a api chama o banco, mas o passo 2 é a resposta dele
    steps = [{"component": key, "action": "faz"} for key in ("db", "api", "web", "api")]
    board = {**BOARD, "flows": [{"name": "Ler", "steps": steps}]}

    found = draw(tmp_path, board)

    assert found["lit"]["heads"] == {"1": ["web", "api"], "2": ["api"]}
    styles = {
        e.get("id"): e.find("mxCell").get("style")
        for e in ElementTree.fromstring(found["drawio"]).iter("UserObject")
    }
    # fora do caminho, a seta sai de quem chama
    assert "startArrow=none;endArrow=classic;" in styles["e0"]
    assert "startArrow=classic;endArrow=classic;" in styles["e1"]
    assert "startArrow=classic;endArrow=none;" in styles["e2"]
    assert "n_db -->" in found["mermaid"]
    assert "n_web <-->" in found["mermaid"]
    ends = {
        e["id"]: (e["startArrowhead"], e["endArrowhead"])
        for e in found["excalidraw"]
        if e["type"] == "arrow"
    }
    assert ends["e2"] == ("triangle", None)
    assert any("ordem dos passos" in line for line in found["caption"]["lines"])


@needs_node
def test_flow_with_unknown_piece_or_no_arrow_does_not_break(tmp_path):
    steps = [{"component": key, "action": "faz"} for key in ("sumiu", "ana", "solta")]
    board = {
        **BOARD,
        "components": [*BOARD["components"], piece("solta")],
        "flows": [{"name": "x", "steps": steps}],
    }

    found = draw(tmp_path, board)

    # sem caminho nenhum: uma ligação vermelha tracejada, só deste fluxo
    assert found["lit"]["cards"] == [["ana", [1]]]
    ghost = next(e for e in found["edges"] if e.get("ghost"))
    assert (ghost["from"], ghost["to"], ghost["dashed"]) == ("ana", "solta", True)
    assert [s["marks"] for s in found["strands"] if s["id"] == f"e{ghost['i']}"] == [
        [2]
    ]
    assert "Tracejada" in " ".join(found["caption"]["lines"])


@needs_node
@pytest.mark.parametrize("group", ["", "Tudo"])
def test_thirty_pieces_in_one_block_are_drawn(tmp_path, group):
    parts = [piece(f"p{n}", group=group) for n in range(30)]
    links = [arrow(f"p{n}", f"p{n + 1}") for n in range(29)]
    board = {"name": "x", "components": parts, "connections": links}

    assert len(draw(tmp_path, board)["nodes"]) == 30


@needs_node
def test_piece_names_start_with_a_capital_only_when_they_are_common_words():
    line = re.search(r"^const titled = .*$", PAGE, re.MULTILINE).group()
    names = {
        "canal da sala": "Canal da sala",
        "índice": "Índice",
        "app móvel": "App móvel",
        "localStorage": "localStorage",
        "npm": "npm",
        "docker-compose": "docker-compose",
        "API de pedidos": "API de pedidos",
    }
    code = f"{line}\nconsole.log(JSON.stringify({json.dumps(list(names))}.map(titled)))"

    done = subprocess.run([NODE, "-e", code], capture_output=True, check=True)

    assert json.loads(done.stdout) == list(names.values())


def flow(*keys):
    steps = [{"component": key, "action": f"faz {key}"} for key in keys]
    return [{"name": "Fluxo", "steps": steps}]


@needs_node
def test_ghost_link_stays_out_of_the_other_views(tmp_path):
    board = {
        **BOARD,
        "components": [*BOARD["components"], piece("solta")],
        "flows": flow("ana", "web") + flow("ana", "solta"),
    }

    found = draw(tmp_path, board)

    assert len(found["strands"]) == len(BOARD["connections"])
    assert "n_solta\n" not in found["mermaid"] + "\n"
    assert 'target="n_solta"' not in found["drawio"]


@needs_node
def test_steps_far_apart_light_the_shortest_way(tmp_path):
    # tela -> cliente ... controle de acesso: dois caminhos iguais, e só um é do fluxo
    names = ("tela", "cliente", "proxy", "app", "contas", "itens", "acesso", "banco")
    ends = [
        *itertools.pairwise(("tela", "cliente", "proxy", "app", "contas", "acesso")),
        ("app", "itens"),
        ("itens", "acesso"),
        ("itens", "banco"),
    ]
    board = {
        "name": "x",
        "components": [piece(name) for name in names],
        "connections": [arrow(a, b) for a, b in ends],
        "flows": flow("tela", "cliente", "acesso", "itens", "banco", "tela"),
    }

    lit = draw(tmp_path, board)["lit"]

    assert set(lit["ids"]) == set(names) - {"contas"}
    # as peças do meio acendem sem número: 3 fica na chegada
    assert dict(lit["wires"]) == {
        0: [2, 6],
        1: [],
        2: [],
        5: [],
        6: [3, 4],
        7: [5],
    }
    assert lit["heads"]["1"] == ["proxy"]


def text_boxes(found):
    """As letras de cada peça e os títulos: nenhum número pode cobrir isso."""
    for node in found["nodes"]:
        x, y, w, h = (node[key] for key in "xywh")
        yield (x + 1, y + 4, x + w - 1, y + h - 4)
    for box in [*found["frames"], *(g for g in found["groups"] if g["name"])]:
        yield (box["x"] + 12, box["y"] + 8, box["x"] + 60, box["y"] + 22)


def check_numbers_and_lines(found):
    spots = [b["box"] for b in found["badges"]]
    assert not any(meet(a, b) for a, b in itertools.combinations(spots, 2))
    assert not any(meet(a, b) for a in spots for b in text_boxes(found))
    lit = {i for i, _ in found["lit"]["wires"]}
    parts = [
        (s["id"], a, b)
        for s in found["strands"]
        if int(re.search(r"\d+", s["id"]).group()) in lit
        for a, b in itertools.pairwise(s["points"])
    ]
    for (one, a, b), (two, c, d) in itertools.combinations(parts, 2):
        for along, across in ((0, 1), (1, 0)):
            if one == two or a[across] != b[across] or c[across] != d[across]:
                continue
            gap = abs(a[across] - c[across])
            both = min(max(a[along], b[along]), max(c[along], d[along])) - max(
                min(a[along], b[along]), min(c[along], d[along])
            )
            # o mesmo trecho é um tronco só; ao lado, precisa de espaço
            assert gap == 0 or gap >= 9 or both <= 6


@needs_node
def test_going_and_coming_back_share_one_line_with_a_tip_on_each_side(tmp_path):
    board = {**BOARD, "flows": flow("web", "api", "db", "api", "web")}

    found = draw(tmp_path, board)

    strand = next(s for s in found["strands"] if s["id"] == "e2")
    assert (strand["marks"], strand["tips"]) == ([3, 4], {"from": True, "to": True})
    assert "e2b" not in {s["id"] for s in found["strands"]}
    numbers = " · ".join(b["text"] for b in found["badges"])
    assert sorted(numbers.split(" · ")) == ["1", "2", "3", "4", "5"]
    check_numbers_and_lines(found)


# o caminho de um pedido no servidor, com peças que respondem e voltam a pedir
SERVER = {
    "name": "x",
    "components": [
        piece("pessoa", "person"),
        piece("tela", "screen", "browser", "Telas"),
        piece("cliente", "service", "browser", "Telas"),
        piece("app", "service", "server", "Servidor"),
        piece("rotas", "service", "server", "Servidor"),
        piece("acesso", "service", "server", "Servidor"),
        piece("contas", "service", "server", "Servidor"),
        piece("emails", "service", "server", "Servidor"),
        piece("banco", "database", "server", "Dados"),
        piece("smtp", "external"),
    ],
    "connections": [
        arrow(a, b)
        for a, b in (
            ("pessoa", "tela"),
            ("tela", "cliente"),
            ("cliente", "app"),
            ("app", "rotas"),
            ("rotas", "acesso"),
            ("rotas", "contas"),
            ("rotas", "emails"),
            ("acesso", "banco"),
            ("contas", "banco"),
            ("emails", "smtp"),
        )
    ],
}


def links(found):
    """As duas peças ligadas pela seta de cada número."""
    edges = found["edges"]
    return {
        n: {edges[i]["from"], edges[i]["to"]}
        for i, numbers in found["lit"]["wires"]
        for n in numbers
    }


@needs_node
def test_new_request_leaves_from_who_calls_and_not_from_the_database(tmp_path):
    steps = ("pessoa", "tela", "cliente", "app", "rotas", "contas", "banco", "acesso")
    board = {**SERVER, "flows": flow(*steps, "cliente")}

    found = draw(tmp_path, board)

    # o banco só respondeu: quem pede a verificação são as rotas
    assert links(found)[8] == {"rotas", "acesso"}
    # e a resposta chega ao cliente por quem ele chamou
    assert links(found)[9] == {"cliente", "app"}
    check_numbers_and_lines(found)


@needs_node
def test_piece_that_already_answered_is_not_the_way(tmp_path):
    steps = ("pessoa", "tela", "cliente", "acesso", "rotas", "banco", "emails", "tela")
    board = {**SERVER, "flows": flow(*steps)}

    found = draw(tmp_path, board)

    assert "contas" in found["lit"]["ids"]
    assert links(found)[6] == {"contas", "banco"}
    assert found["through"][5] == ["contas"]
    assert links(found)[7] == {"rotas", "emails"}
    check_numbers_and_lines(found)


@needs_node
def test_person_who_acts_again_starts_a_new_request(tmp_path):
    steps = ("pessoa", "tela", "cliente", "rotas", "emails", "smtp", "pessoa", "tela")
    board = {**SERVER, "flows": flow(*steps, "rotas")}

    found = draw(tmp_path, board)

    # nenhuma peça chama a pessoa: o 7 fica nela, sem seta inventada
    assert dict(found["lit"]["cards"]) == {"pessoa": [1, 7]}
    assert links(found)[8] == {"pessoa", "tela"}
    assert links(found)[9] == {"app", "rotas"}
    texts = {b["text"] for b in found["badges"]}
    assert {"1 · 7", "2 · 8", "4 · 9"} <= texts
    check_numbers_and_lines(found)


@needs_node
def test_piece_told_by_name_in_a_step_is_lit_without_a_number(tmp_path):
    steps = [
        {"component": "tela", "action": "Pede ao CLIENTE, que usa os Emails."},
        {"component": "cliente", "action": "Não fala de aplicativos nem de bancos."},
    ]
    board = {**SERVER, "flows": [{"name": "x", "steps": steps}]}

    found = draw(tmp_path, board)

    assert set(found["lit"]["ids"]) == {"tela", "cliente", "emails"}
    assert len(found["badges"]) == 2


@needs_node
def test_same_file_name_in_two_pieces_shows_the_folder(tmp_path):
    names = {
        "Site do Excalidraw": "excalidraw-app/App.tsx",
        "Editor": "packages/excalidraw/components/App.tsx",
        "Cena": "packages/element/src/Scene.ts",
    }
    parts = [
        {**piece(f"p{n}"), "name": name, "files": [{"path": path, "line": None}]}
        for n, (name, path) in enumerate(names.items())
    ]
    board = {"name": "x", "components": parts, "connections": [arrow("p0", "p1")]}

    cards = draw(tmp_path, board)["cards"]

    shown = {" ".join(c["names"]): "".join(c["subs"]) for c in cards}
    assert shown == {
        "Site do Excalidraw": "excalidraw-app/App.tsx",
        "Editor": "components/App.tsx",
        "Cena": "Scene.ts",
    }
    # nome e arquivo, em até três linhas, dentro da caixa
    assert all(len(c["names"]) + len(c["subs"]) <= 3 for c in cards)


def test_step_list_warns_when_there_is_more_below():
    script = SOURCE.joinpath("diagram.js").read_text(encoding="utf-8")
    style = SOURCE.joinpath("diagram.css").read_text(encoding="utf-8")

    assert "Há mais passos" in script
    assert "side.onscroll = tail" in script
    assert re.search(r"#dside #further\{position:sticky", style)
    sizes = re.findall(r"#dside[^{}]*\{[^}]*?font(?:-size)?:[^;}]*?(\d+)px", style)
    assert sizes
    assert min(map(int, sizes)) >= 13


@needs_node
def test_names_are_never_cut_and_say_everything(tmp_path):
    names = [
        "Armazenamento do navegador",
        "Links compartilhados",
        "Serviço de reconhecimento de documentos digitalizados",
        "full-stack-fastapi-template-with-a-long-name",
    ]
    parts = [
        {**piece(f"p{n}", technology="Firestore, Storage e Auth"), "name": name}
        for n, name in enumerate(names)
    ]
    board = {"name": "x", "components": parts, "connections": [arrow("p0", "p1")]}

    found = draw(tmp_path, board)

    joined = ["".join(lines).replace(" ", "") for lines in found["names"]]
    assert joined == [name.replace(" ", "") for name in names]
    assert not re.search(r"…| \+\d|e mais \d", " ".join(found["subtitles"]))


@needs_node
def test_piece_shows_its_main_file_and_browser_code_has_its_own_kind(tmp_path):
    files = [
        {"path": "src/a.ts", "line": None},
        {"path": "src/api/index.ts", "line": 3},
    ]
    parts = [
        {**piece("a", place="browser"), "files": files},
        {**piece("b", place="server"), "files": files[:1]},
        {**piece("c", "external", technology="SMTP"), "files": files},
    ]
    board = {"name": "x", "components": parts, "connections": [arrow("a", "b")]}

    found = draw(tmp_path, board)

    # "index.ts" sozinho não diz nada: a pasta vai junto
    assert found["subtitles"] == ["api/index.ts", "a.ts", "externo · SMTP"]
    assert found["types"] == ["código", "serviço", "externo · SMTP"]


@needs_node
def test_overview_tells_the_whole_name_and_what_is_inside(tmp_path):
    board = {**BOARD, "name": "full-stack-fastapi-template"}

    inside = draw(tmp_path, board, "context")["inside"]

    assert "".join(inside["title"]) == board["name"]
    assert " ".join(inside["about"]) == BOARD["summary"]
    parts = [(p["name"], p["lines"]) for p in inside["parts"]]
    assert parts == [("Site", ["WEB"]), ("Dados", ["DB"]), ("API", ["API"])]


@needs_node
def test_two_places_never_overlap(tmp_path):
    found = draw(tmp_path, dense())

    frames = [
        (f["x"], f["y"], f["x"] + f["w"], f["y"] + f["h"]) for f in found["frames"]
    ]
    assert len(frames) == 3
    assert not any(meet(a, b) for a, b in itertools.combinations(frames, 2))
