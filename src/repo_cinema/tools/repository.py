from mcp.server.mcpserver.exceptions import ToolError

from repo_cinema.infra.git import GitError
from repo_cinema.services import mapping as mapping_service
from repo_cinema.services import repository as repo_service


def open_repository(url: str) -> dict[str, str]:
    """Clona um repositório Git em uma pasta temporária.

    Devolve o project_id, que as próximas tools usam.
    """
    try:
        project = repo_service.open_repository(url)
    except (ValueError, GitError) as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        # sem str(exc): a mensagem do sistema traz caminhos locais
        raise ToolError("Falha ao preparar a pasta temporária.") from exc

    return {
        "project_id": project.project_id,
        "name": project.name,
    }


def close_repository(project_id: str) -> dict[str, str]:
    """Fecha o projeto, apaga o workspace temporário do disco e libera os recursos."""
    try:
        repo_service.close_repository(project_id)
    except ValueError as exc:
        raise ToolError(str(exc)) from exc
    except OSError as exc:
        raise ToolError(
            "Não foi possível apagar a pasta temporária. "
            "Feche os programas que a usam e tente close_repository de novo."
        ) from exc

    mapping_service.forget_project(project_id)

    return {
        "status": "closed",
        "project_id": project_id,
    }
