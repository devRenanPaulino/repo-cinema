"""O desenho: visão geral, mensagens, fronteiras e o que cada exportação leva."""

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
    assert ends == [("ana", "_system", "compra"), ("_system", "mail", "aviso")]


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


@needs_node
def test_overview_arrow_stays_short_and_keeps_everything_in_the_panel(tmp_path):
    long = "pedido com endereço, itens, cupom e forma de pagamento escolhida"
    links = [arrow("web", "mail", data=text) for text in (long, "aviso", "recibo")]

    found = draw(tmp_path, {**BOARD, "connections": links}, "context")

    [edge] = found["edges"]
    assert edge["label"].endswith("… e mais 2")
    assert len(edge["label"]) < 30
    assert edge["full"] == f"{long}, aviso, recibo"
    assert long not in found["drawio"]
