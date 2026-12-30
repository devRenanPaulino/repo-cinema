import struct

import pytest

from repo_cinema.services import mapping, pictures, repository

URL = "https://github.com/dono/projeto"


def png(width=800, height=600):
    size = struct.pack(">II", width, height)
    return b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + size + b"resto"


@pytest.fixture
def opened(monkeypatch):
    projects = []

    def open_with(files):
        def fake_clone(url, destination, timeout=120):
            for name, content in files.items():
                path = destination / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)

        monkeypatch.setattr(repository, "clone_repository", fake_clone)
        projects.append(repository.open_repository(URL))
        return projects[-1]

    yield open_with

    for project in projects:
        repository.close_repository(project.project_id)


@pytest.mark.parametrize(
    "files",
    [
        {"main.py": b"x = 1\n"},
        {"README.md": b"# Projeto\n\nSem imagem.\n"},
        {"README.md": b"![Build](https://img.shields.io/x.png)\n"},
        {"README.md": b"![Tela](img/apagada.png)\n"},
        {"README.md": b"![Tela](img/a.png)\n", "img/a.png": png(64, 64)},
        {"README.md": b"![Tela](img/a.png)\n", "img/a.png": b"nao e imagem"},
    ],
)
def test_most_repositories_have_no_useful_picture(opened, files):
    assert pictures.pictures_of(opened(files)) == []


def test_pictures_of_the_readme_come_from_the_clone(opened):
    project = opened({"README.md": b"![Painel](img/a.png)\n", "img/a.png": png()})

    [picture] = pictures.pictures_of(project)

    assert (picture.id, picture.path, picture.alt) == ("img1", "img/a.png", "Painel")
    assert picture.data_url.startswith("data:image/png;base64,")
    assert pictures.view_picture(project.project_id, "img1") == picture
    with pytest.raises(ValueError, match="img9"):
        pictures.view_picture(project.project_id, "img9")


def test_picture_cannot_come_from_outside_the_clone(opened, tmp_path):
    outside = tmp_path / "segredo.png"
    outside.write_bytes(png())
    project = opened({"README.md": b"![a](../../segredo.png) ![b](img/link.png)\n"})
    (project.path / "img").mkdir()
    try:
        (project.path / "img" / "link.png").symlink_to(outside)
    except OSError:
        pytest.skip("este sistema não deixa criar links")

    assert pictures.pictures_of(project) == []


def test_readme_too_big_to_read_is_skipped(opened, monkeypatch):
    monkeypatch.setattr(mapping, "MAX_FILE_BYTES", 20)
    project = opened({"README.md": b"![Painel](a.png)\n" * 9, "a.png": png()})

    assert pictures.pictures_of(project) == []


def test_heavy_picture_stays_out_of_the_page(opened, monkeypatch):
    monkeypatch.setattr(pictures, "MAX_BYTES", 10)
    project = opened({"README.md": b"![Painel](a.png)\n", "a.png": png()})

    assert mapping.inventory_of(project).files
    assert pictures.pictures_of(project) == []
