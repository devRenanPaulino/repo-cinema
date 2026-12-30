import contextlib
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from repo_cinema.domain.repo_url import RepoUrl
from repo_cinema.infra import workspace
from repo_cinema.infra.git import clone_repository, head_commit


@dataclass(frozen=True)
class Project:
    project_id: str
    name: str
    # dono e nome: repositórios homônimos não podem usar a mesma pasta de saída
    slug: str
    path: Path
    # modelo do endereço de um arquivo no site do repositório; None se desconhecido
    file_url: str | None = None
    # dados calculados sobre o clone (ex.: o mapa); somem junto com o projeto
    cache: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)


MAX_OPEN_PROJECTS = 5

_projects: dict[str, Project] = {}
# as tools rodam em threads: cada vaga é reservada antes de clonar
_slots = threading.BoundedSemaphore(MAX_OPEN_PROJECTS)


def open_repository(url: str) -> Project:
    repo = RepoUrl.parse(url)

    if not _slots.acquire(blocking=False):
        # sem os ids, quem perdeu a conversa anterior não tem como liberar uma vaga
        opened = ", ".join(f"{p.name} ({p.project_id})" for p in _projects.values())
        raise ValueError(
            f"Limite de {MAX_OPEN_PROJECTS} projetos abertos. "
            f"Feche um com close_repository. Abertos: {opened}"
        )

    try:
        path = _clone_into_workspace(repo)
    except Exception:
        _slots.release()
        raise

    project = Project(
        project_id=uuid4().hex,
        name=repo.name,
        slug="+".join(part for part in (repo.owner, repo.project, repo.name) if part),
        path=path,
        file_url=repo.file_url(head_commit(path)),
    )
    _projects[project.project_id] = project
    return project


def get_project(project_id: str) -> Project:
    project = _projects.get(project_id)
    if project is None:
        raise ValueError(
            f"Projeto não encontrado: {project_id}. Abra de novo com open_repository"
        )

    return project


def close_repository(project_id: str) -> None:
    project = _projects.pop(project_id, None)
    if project is None:
        raise ValueError(
            f"Projeto não encontrado: {project_id}. Abra de novo com open_repository"
        )

    try:
        workspace.remove_workspace(project.path)
    except OSError:
        # devolve o registro para permitir nova tentativa; a vaga segue ocupada
        _projects[project_id] = project
        raise

    _slots.release()


def close_all_repositories() -> None:
    for project_id in list(_projects):
        # uma pasta travada não pode impedir a limpeza das outras
        with contextlib.suppress(OSError, ValueError):
            close_repository(project_id)


def _clone_into_workspace(repo: RepoUrl) -> Path:
    path = workspace.create_workspace()

    try:
        clone_repository(repo.clone_url, path)
    except Exception:
        # uma falha na limpeza não pode esconder o erro original do clone
        with contextlib.suppress(OSError):
            workspace.remove_workspace(path)
        raise

    return path
