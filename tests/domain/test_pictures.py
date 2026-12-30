import struct
import time

import pytest

from repo_cinema.domain import pictures


def paths(readme, folder=""):
    return [c.path for c in pictures.candidates(readme, folder, "dono/nome")]


@pytest.mark.parametrize(
    ("readme", "expected"),
    [
        ("![Tela](img/tela.png)", ["img/tela.png"]),
        ('![Tela](./img/tela.png "título")', ["img/tela.png"]),
        ('<img width="600" src="docs/tela.jpg" alt="x">', ["docs/tela.jpg"]),
        ("![x](/img/uma%20tela.webp)", ["img/uma tela.webp"]),
        ("![x](https://github.com/dono/nome/raw/main/a.png)", ["a.png"]),
        ("![x](https://github.com/dono/nome/blob/main/i/a.png?raw=true)", ["i/a.png"]),
        ("![x](https://raw.githubusercontent.com/dono/nome/main/a.png)", ["a.png"]),
        (
            "![x](https://raw.githubusercontent.com/dono/nome/refs/heads/main/i/a.png)",
            ["i/a.png"],
        ),
        ("![x](a.png) ![y](a.png)", ["a.png"]),
        # de outro lugar, selo, logotipo, vetor ou sem endereço
        ("![x](https://github.com/outro/nome/raw/main/a.png)", []),
        ("![x](https://exemplo.com/a.png)", []),
        ("![x](docs/badge.png) ![Logo](a.png) ![x](logo.png)", []),
        ("![x](a.svg) <img alt='só texto'> ![x](http://[)", []),
    ],
)
def test_only_pictures_of_the_repository_count(readme, expected):
    assert paths(readme) == expected


def test_path_is_relative_to_the_readme():
    assert paths("![x](../img/a.png)", "docs") == ["img/a.png"]


def test_strange_readme_does_not_hang_the_search():
    start = time.perf_counter()
    for piece in ("![", "![a](", "<img ", '![a](b "', "<img src='"):
        paths(piece * 20_000)

    assert time.perf_counter() - start < 3


def test_size_comes_from_the_bytes():
    png = b"\x89PNG\r\n\x1a\n" + b"\0\0\0\rIHDR" + struct.pack(">II", 640, 480)
    jpeg = (
        b"\xff\xd8\xff\xe0\x00\x04ab\xff\xc0\x00\x11\x08"
        + struct.pack(">HH", 480, 640)
        + b"\0" * 9
    )
    sizes = (639).to_bytes(3, "little") + (479).to_bytes(3, "little")
    webp = b"RIFF\0\0\0\0WEBPVP8X" + b"\0" * 8 + sizes

    assert pictures.probe(png) == ("image/png", 640, 480)
    assert pictures.probe(jpeg) == ("image/jpeg", 640, 480)
    assert pictures.probe(webp) == ("image/webp", 640, 480)


@pytest.mark.parametrize("data", [b"", b"\x89PNG\r\n\x1a\n", b"\xff\xd8", b"GIF89a"])
def test_broken_picture_is_ignored(data):
    assert pictures.probe(data) is None


@pytest.mark.parametrize(
    ("size", "useful"),
    [((1280, 720), True), ((390, 844), True), ((64, 64), False), ((2000, 200), False)],
)
def test_strips_and_icons_are_not_screens(size, useful):
    assert pictures.is_useful(*size) == useful


@pytest.mark.parametrize("target", [r"\\outro\pasta\a.png", "/%5C%5Coutro%5Cp%5Ca.png"])
def test_picture_path_never_leads_to_another_machine(target):
    assert pictures.candidates(f"![a]({target})", "", "dono/projeto") == []


def test_a_banner_can_be_a_screenshot_of_the_product():
    # quem escreve o roteiro olha a imagem antes de usar; o nome não decide
    readme = "![Tela do editor](.github/assets/banner-light.png)"

    [found] = pictures.candidates(readme, "", "dono/nome")

    assert found.path == ".github/assets/banner-light.png"
