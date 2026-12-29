from mcp.server.mcpserver.exceptions import ToolError

from repo_cinema.domain.script import Script
from repo_cinema.services import script as script_service


def prepare_script(project_id: str) -> dict:
    """Instruções e material para escrever o roteiro do vídeo. Só funciona depois
    de validate_analysis devolver valid verdadeiro.
    """
    try:
        return script_service.prepare_script(project_id)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc


def validate_script(project_id: str, script: Script) -> dict:
    """Confere o roteiro e grava o player.html, com o vídeo e o relatório.

    Se valid vier falso, corrija os errors e envie de novo. O caminho do arquivo
    vem em saved_to.
    """
    try:
        return script_service.validate_script(project_id, script)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        # sem str(exc): a mensagem do sistema traz caminhos locais
        raise ToolError("Falha ao gravar o vídeo.") from exc
