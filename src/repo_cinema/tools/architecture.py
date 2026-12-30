from mcp.server.mcpserver.exceptions import ToolError

from repo_cinema.domain.analysis import Analysis
from repo_cinema.services import architecture as architecture_service


def analyze_architecture(project_id: str) -> dict:
    """Fatos sobre a arquitetura, sem IA: file_map (os lugares mais importantes,
    numerados, e quem usa quem), dependências entre pastas, arquivos mais importados, tabelas, serviços do compose, variáveis de ambiente, bibliotecas,
    CI e testes. São pistas: confirme com read_file.
    """
    try:
        return architecture_service.analyze_architecture(project_id)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        # sem str(exc): a mensagem do sistema traz caminhos locais
        raise ToolError("Falha ao analisar o projeto.") from exc


def validate_analysis(project_id: str, analysis: Analysis) -> dict:
    """Confere a análise e grava em saved_to um player.html com o diagrama completo
    e o relatório. O vídeo entra no mesmo arquivo depois, com validate_script.

    Toda evidência precisa apontar para linhas que você já leu com read_file. As setas
    são comparadas com os imports: warnings diz quais o código não mostra.
    Se valid vier falso, corrija os errors e envie de novo. O campo report só vem
    preenchido quando não foi possível gravar o arquivo.
    """
    try:
        return architecture_service.validate_analysis(project_id, analysis)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        raise ToolError("Falha ao validar a análise.") from exc
