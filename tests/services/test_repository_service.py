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


def test_open_repository_rejects_when_the_limit_is_reached(cloned):
    try:
        for _ in range(repository.MAX_OPEN_PROJECTS):
            repository.open_repository(URL)

        with pytest.raises(ValueError, match="Limite") as error:
            repository.open_repository(URL)
        # os ids vêm junto, para dar como liberar uma vaga
        assert all(key in str(error.value) for key in repository._projects)
    finally:
        repository.close_all_repositories()


def test_failed_clone_does_not_use_a_slot(monkeypatch):
    def failing_clone(url, destination, timeout=120):
        raise GitError("falhou")

    monkeypatch.setattr(repository, "clone_repository", failing_clone)

    for _ in range(repository.MAX_OPEN_PROJECTS + 1):
        with pytest.raises(GitError):
            repository.open_repository(URL)


def test_close_all_repositories_deletes_every_workspace(cloned):
    paths = [repository.open_repository(URL).path for _ in range(2)]

    repository.close_all_repositories()

    assert not any(path.exists() for path in paths)


def test_close_repository_can_be_retried_when_removal_fails(cloned, monkeypatch):
    project = repository.open_repository(URL)

    def locked(path):
        raise PermissionError("arquivo em uso")

    with monkeypatch.context() as patch:
        patch.setattr(repository.workspace, "remove_workspace", locked)
        with pytest.raises(OSError):
            repository.close_repository(project.project_id)

    repository.close_repository(project.project_id)

    assert not project.path.exists()


def test_repositories_with_similar_names_get_different_folders(cloned):
    first = repository.open_repository("https://github.com/a-b/c")
    second = repository.open_repository("https://github.com/a/b-c")

    assert first.slug != second.slug

    repository.close_repository(first.project_id)
    repository.close_repository(second.project_id)
