import asyncio

from mcp import Client

from repo_cinema.server import mcp


def call(tool, arguments):
    async def run():
        async with Client(mcp) as client:
            return await client.call_tool(tool, arguments)

    return asyncio.run(run())


def test_server_exposes_the_repository_tools():
    async def run():
        async with Client(mcp) as client:
            return await client.list_tools()

    names = {tool.name for tool in asyncio.run(run()).tools}

    assert names == {"open_repository", "close_repository"}


def test_open_repository_returns_an_error_for_an_invalid_url():
    result = call("open_repository", {"url": "http://github.com/dono/projeto"})

    assert result.is_error
    assert "https" in result.content[0].text


def test_close_repository_returns_an_error_for_an_unknown_id():
    result = call("close_repository", {"project_id": "nao-existe"})

    assert result.is_error
