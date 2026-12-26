import pytest

from repo_cinema.domain.repo_url import RepoUrl


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/dono/projeto",
        "https://github.com/dono/projeto/",
        "https://github.com/dono/projeto.git",
    ],
)
def test_parse_accepts_valid_urls(url):
    assert RepoUrl.parse(url) == RepoUrl("github.com", "dono", "projeto")


def test_parse_accepts_azure_devops_url():
    repo = RepoUrl.parse("https://dev.azure.com/org/projeto/_git/repo")

    assert repo == RepoUrl("dev.azure.com", "org", "repo", project="projeto")
    assert repo.clone_url == "https://dev.azure.com/org/projeto/_git/repo"


@pytest.mark.parametrize(
    "url",
    [
        "",
        "--upload-pack=x",
        "http://github.com/dono/projeto",
        "https://outro.com/dono/projeto",
        "https://usuario:senha@github.com/dono/projeto",
        "https://github.com/dono",
        "https://github.com/dono/projeto/pull/1",
    ],
)
def test_parse_rejects_invalid_urls(url):
    with pytest.raises(ValueError):
        RepoUrl.parse(url)


def test_constructor_rejects_unknown_host():
    with pytest.raises(ValueError):
        RepoUrl("outro.com", "dono", "projeto")
