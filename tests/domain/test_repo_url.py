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


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/dono/..",
        "https://github.com/../projeto",
        "https://github.com/dono/.git",
        "https://github.com/dono/projeto?x=1",
        "https://github.com/dono/projeto#frag",
    ],
)
def test_parse_rejects_malicious_segments_query_and_fragment(url):
    with pytest.raises(ValueError):
        RepoUrl.parse(url)


def test_allowed_hosts_can_be_extended_by_environment(monkeypatch):
    monkeypatch.setenv("ALLOWED_GIT_HOSTS", " Git.Empresa.com , ,")

    repo = RepoUrl.parse("https://git.empresa.com/dono/projeto")

    assert repo.host == "git.empresa.com"
    # os hosts padrão continuam valendo
    assert RepoUrl.parse("https://github.com/dono/projeto")
    with pytest.raises(ValueError):
        RepoUrl.parse("https://outro.com/dono/projeto")


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://github.com/a/b", "https://github.com/a/b/blob/abc/{path}#L{line}"),
        ("https://gitlab.com/a/b", "https://gitlab.com/a/b/-/blob/abc/{path}#L{line}"),
        (
            "https://bitbucket.org/a/b",
            "https://bitbucket.org/a/b/src/abc/{path}#lines-{line}",
        ),
        (
            "https://dev.azure.com/a/p/_git/b",
            (
                "https://dev.azure.com/a/p/_git/b?path=/{path}&line={line}"
                "&lineEnd={line}&lineStartColumn=1&lineEndColumn=1&version=GCabc"
            ),
        ),
    ],
)
def test_file_url_follows_each_host(url, expected):
    assert RepoUrl.parse(url).file_url("abc") == expected


def test_azure_file_url_has_no_version_without_a_commit():
    url = RepoUrl.parse("https://dev.azure.com/a/p/_git/b").file_url("HEAD")

    assert "version=" not in url


def test_file_url_is_unknown_for_other_hosts(monkeypatch):
    monkeypatch.setenv("ALLOWED_GIT_HOSTS", "git.empresa.com")

    assert RepoUrl.parse("https://git.empresa.com/a/b").file_url("abc") is None
