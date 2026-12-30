from mcp.server.mcpserver import MCPServer

from repo_cinema.prompts import explain_architecture
from repo_cinema.services.repository import close_all_repositories
from repo_cinema.tools.architecture import analyze_architecture, validate_analysis
from repo_cinema.tools.mapping import map_repository, read_file
from repo_cinema.tools.repository import close_repository, open_repository
from repo_cinema.tools.script import prepare_script, validate_script, view_picture
from repo_cinema.tools.symbols import list_routes, list_symbols

mcp = MCPServer("repo-cinema")
mcp.tool()(open_repository)
mcp.tool()(close_repository)
mcp.tool()(map_repository)
mcp.tool()(read_file)
mcp.tool()(list_symbols)
mcp.tool()(list_routes)
mcp.tool()(analyze_architecture)
mcp.tool()(validate_analysis)
mcp.tool()(prepare_script)
mcp.tool()(view_picture)
mcp.tool()(validate_script)
mcp.prompt()(explain_architecture)


def main() -> None:
    try:
        mcp.run()
    finally:
        close_all_repositories()


if __name__ == "__main__":
    main()
