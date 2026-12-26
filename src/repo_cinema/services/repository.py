from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from repo_cinema.domain.repo_url import RepoUrl
from repo_cinema.infra import workspace
from repo_cinema.infra.git import clone_repository


@dataclass(frozen=True)
class Project:
    project_id: str
    name: str
    path: Path


_projects: dict[str, Project] = {}


def open_repository(url: str) -> Project:
    repo = RepoUrl.parse(url)
    path = workspace.create_workspace()

    try:
        clone_repository(repo.clone_url, path)
    except Exception:
        workspace.remove_workspace(path)
        raise

    project = Project(
        project_id=uuid4().hex,
        name=repo.name,
        path=path,
    )
    _projects[project.project_id] = project
    return project


def close_repository(project_id: str) -> None:
    project = _projects.pop(project_id, None)
    if project is None:
        raise ValueError(f"Projeto não encontrado: {project_id}")

    workspace.remove_workspace(project.path)
