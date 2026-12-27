from mcp.server.mcpserver import MCPServer

from repo_cinema.services.repository import close_all_repositories
from repo_cinema.tools.mapping import map_repository, read_file
from repo_cinema.tools.repository import close_repository, open_repository

mcp = MCPServer("repo-cinema")
mcp.tool()(open_repository)
mcp.tool()(close_repository)
mcp.tool()(map_repository)
mcp.tool()(read_file)


def main() -> None:
    try:
        mcp.run()
    finally:
        close_all_repositories()


if __name__ == "__main__":
    main()
