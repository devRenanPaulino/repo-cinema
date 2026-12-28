from mcp.server.mcpserver.exceptions import ToolError

from repo_cinema.services import symbols as symbols_service


def list_symbols(project_id: str, path: str) -> dict:
    """Lista classes, funções, métodos e rotas de um arquivo, com as linhas.

    Útil para se localizar em arquivos grandes antes de usar read_file.
    Analisa Python, JavaScript, TypeScript, Java e C#.
    """
    try:
        return symbols_service.list_symbols(project_id, path)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        # sem str(exc): a mensagem do sistema traz caminhos locais
        raise ToolError("Falha ao ler o arquivo.") from exc


def list_routes(project_id: str, folder: str = "", offset: int = 0) -> dict:
    """Lista as rotas HTTP do projeto, com método, arquivo e linha.

    É a melhor forma de ver por onde os pedidos entram. O caminho já vem com o
    prefixo do roteador ou da classe: não some de novo. Com incomplete_prefix,
    falta um trecho que o código não escreve como texto, e vale conferir com
    read_file. Com mounts_truncated, há mais montagens do que as listadas.
    A busca não é completa: veja files_not_analyzed.
    """
    try:
        return symbols_service.list_routes(project_id, folder, offset)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        raise ToolError("Falha ao percorrer o projeto.") from exc
