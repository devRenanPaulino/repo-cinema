import asyncio
import base64
import struct

import pytest
from mcp import Client

from repo_cinema import prompts, server
from repo_cinema.server import mcp
from repo_cinema.services import repository


def call(tool, arguments):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(run())


def test_server_exposes_the_tools():
    async def run():
        async with Client(mcp) as client:
            return await client.list_tools()

    names = {tool.name for tool in asyncio.run(run()).tools}

    assert names == {
        "open_repository",
        "close_repository",
        "map_repository",
        "read_file",
        "list_symbols",
        "list_routes",
        "analyze_architecture",
        "validate_analysis",
        "prepare_script",
        "validate_script",
        "view_picture",
    }


def test_open_repository_returns_an_error_for_an_invalid_url():
    result = call("open_repository", {"url": "http://github.com/dono/projeto"})

    assert result.is_error
    assert "https" in result.content[0].text


def test_close_repository_returns_an_error_for_an_unknown_id():
    result = call("close_repository", {"project_id": "nao-existe"})

    assert result.is_error


def test_server_removes_open_workspaces_when_it_stops(monkeypatch):
    monkeypatch.setattr(repository, "clone_repository", lambda url, destination: None)
    opened = []

    def run_and_stop():
        opened.append(repository.open_repository("https://github.com/dono/projeto"))

    monkeypatch.setattr(server.mcp, "run", run_and_stop)

    server.main()

    assert not opened[0].path.exists()


def test_close_repository_error_does_not_leak_local_paths(monkeypatch):
    def locked(project_id):
        raise PermissionError(13, "em uso", "C:/Users/segredo/arquivo")

    monkeypatch.setattr(repository, "close_repository", locked)

    result = call("close_repository", {"project_id": "x"})

    assert result.is_error
    assert "segredo" not in result.content[0].text
    assert "tente close_repository de novo" in result.content[0].text


def test_map_and_read_a_cloned_repository(monkeypatch):
    def fake_clone(url, destination, timeout=120):
        (destination / "main.py").write_text("print('oi')\n", encoding="utf-8")

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project_id = call(
        "open_repository", {"url": "https://github.com/dono/projeto"}
    ).structured_content["project_id"]

    mapped = call("map_repository", {"project_id": project_id})
    read = call("read_file", {"project_id": project_id, "path": "main.py"})
    call("close_repository", {"project_id": project_id})

    assert "main.py" in mapped.content[0].text
    assert "1| print" in read.content[0].text
    assert call("map_repository", {"project_id": project_id}).is_error


def test_server_offers_the_architecture_prompt():
    async def run():
        async with Client(mcp) as client:
            return await client.get_prompt(
                "explain_architecture", {"url": "https://github.com/dono/projeto"}
            )

    text = asyncio.run(run()).messages[0].content.text

    assert "https://github.com/dono/projeto" in text
    assert "validate_analysis" in text
    assert "validate_script" in text
    assert "view_picture" in text


def test_view_picture_returns_the_image(monkeypatch):
    size = struct.pack(">II", 800, 600)
    data = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + size

    def fake_clone(url, destination, timeout=120):
        (destination / "README.md").write_text("![Tela](a.png)", encoding="utf-8")
        (destination / "a.png").write_bytes(data)

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project_id = call(
        "open_repository", {"url": "https://github.com/dono/projeto"}
    ).structured_content["project_id"]

    seen = call("view_picture", {"project_id": project_id, "picture_id": "img1"})
    missing = call("view_picture", {"project_id": project_id, "picture_id": "img2"})
    call("close_repository", {"project_id": project_id})

    assert seen.content[0].type == "image"
    assert base64.b64decode(seen.content[0].data) == data
    assert missing.is_error


@pytest.mark.parametrize(
    ("video", "short", "full"),
    [
        ("short", 1, 0),
        ("full", 0, 1),
        ("Completo", 0, 1),
        ("both", 1, 1),
        ("none", 0, 0),
        ("NONE", 0, 0),
    ],
)
def test_prompt_asks_only_for_the_wanted_videos(video, short, full):
    text = prompts.explain_architecture("https://github.com/dono/projeto", video)

    assert ('"short"' in text) == bool(short)
    assert ('"full"' in text) == bool(full)
