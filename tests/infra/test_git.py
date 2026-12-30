import subprocess

import pytest

from repo_cinema.infra.git import GitError, clone_repository, head_commit


def run_git(folder, *args):
    identity = ["-c", "user.name=test", "-c", "user.email=test@test"]
    subprocess.run(
        ["git", *identity, *args], cwd=folder, check=True, capture_output=True
    )


@pytest.fixture
def source_repo(tmp_path):
    # repositório local, para o teste não depender da internet
    source = tmp_path / "source"
    source.mkdir()
    (source / "app.py").write_text("print('ok')\n")
    run_git(source, "init")
    run_git(source, "add", ".")
    run_git(source, "commit", "-m", "first")
    return source


def test_clone_repository_copies_the_files(source_repo, tmp_path):
    destination = tmp_path / "clone"

    clone_repository(source_repo.as_uri(), destination)

    assert (destination / "app.py").is_file()


def test_clone_repository_raises_git_error_for_missing_repo(tmp_path):
    missing = (tmp_path / "missing").as_uri()

    with pytest.raises(GitError):
        clone_repository(missing, tmp_path / "clone")


def test_head_commit_is_the_cloned_one(source_repo, tmp_path):
    destination = tmp_path / "clone"
    clone_repository(source_repo.as_uri(), destination)
    expected = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=source_repo,
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()

    assert head_commit(destination) == expected
    # o Git às vezes guarda as referências em um arquivo só
    run_git(destination, "pack-refs", "--all")
    assert head_commit(destination) == expected


@pytest.mark.parametrize("head", [None, "", "ref: refs/heads/main", "'><script>"])
def test_unknown_commit_becomes_head(tmp_path, head):
    if head is not None:
        (tmp_path / ".git").mkdir()
        (tmp_path / ".git" / "HEAD").write_text(head)

    assert head_commit(tmp_path) == "HEAD"
