import pytest

from repo_cinema.infra.git import GitError
from repo_cinema.services import repository

URL = "https://github.com/dono/projeto"


@pytest.fixture
def cloned(monkeypatch):
    # troca o clone real por um falso, para o teste não usar a internet
    calls = []

    def fake_clone(url, destination, timeout=120):
        calls.append((url, destination))

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    return calls


def test_open_repository_clones_into_a_workspace(cloned):
    project = repository.open_repository(URL)

    assert project.name == "projeto"
    assert project.path.is_dir()
    assert cloned == [("https://github.com/dono/projeto.git", project.path)]

    repository.close_repository(project.project_id)


def test_open_repository_removes_the_workspace_when_clone_fails(monkeypatch):
    destinations = []

    def failing_clone(url, destination, timeout=120):
        destinations.append(destination)
        raise GitError("falhou")

    monkeypatch.setattr(repository, "clone_repository", failing_clone)

    with pytest.raises(GitError):
        repository.open_repository(URL)

    assert not destinations[0].exists()


def test_close_repository_deletes_the_workspace(cloned):
    project = repository.open_repository(URL)

    repository.close_repository(project.project_id)

    assert not project.path.exists()


def test_close_repository_rejects_unknown_id():
    with pytest.raises(ValueError):
        repository.close_repository("nao-existe")
