import os

import pytest

from repo_cinema.infra.file_system import read_text, walk_files


def test_walk_files_skips_folders(tmp_path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x")
    (tmp_path / "skip").mkdir()
    (tmp_path / "skip" / "b.py").write_text("x")

    found = [p.as_posix() for p in walk_files(tmp_path, lambda name: name == "skip")]

    assert found == ["src/a.py"]


@pytest.mark.skipif(os.name == "nt", reason="criar link no Windows exige permissão")
def test_walk_files_does_not_follow_links(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("x")
    root = tmp_path / "repo"
    root.mkdir()
    (root / "link_dir").symlink_to(outside)
    (root / "link_file").symlink_to(outside / "secret.txt")

    assert list(walk_files(root, lambda name: False)) == []


@pytest.mark.parametrize("data", [b"a\0b", b"x" * 11])
def test_read_text_refuses_binary_and_large_files(tmp_path, data):
    path = tmp_path / "file"
    path.write_bytes(data)

    assert read_text(path, max_bytes=10) is None
