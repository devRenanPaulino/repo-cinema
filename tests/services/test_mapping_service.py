import pytest

from repo_cinema.services import mapping, repository

URL = "https://github.com/dono/projeto"
FILES = {
    "README.md": "# Projeto\n",
    "src/main.py": "a\r\nb\r\nc\r\n",
    "src/routes/orders.py": "x\n",
    "src/util.py": "",
    ".env": "SENHA=123\n",
}


@pytest.fixture
def project_id(monkeypatch):
    def fake_clone(url, destination, timeout=120):
        for name, content in FILES.items():
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content.encode())

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)

    yield project.project_id

    repository.close_repository(project.project_id)


def test_map_lists_important_files_first_and_hides_secrets(project_id):
    result = mapping.map_repository(project_id)

    assert [f["path"] for f in result["files"]] == [
        "README.md",
        "src/main.py",
        "src/routes/orders.py",
        "src/util.py",
    ]
    assert result["total_lines"] == 5
    assert result["important_files"] == 3
    assert result["folders"] == {"src": 3}


def test_map_can_look_into_a_folder_and_paginate(project_id, monkeypatch):
    monkeypatch.setattr(mapping, "PAGE_SIZE", 2)

    first = mapping.map_repository(project_id, folder="src")
    second = mapping.map_repository(project_id, "src", first["next_offset"])

    assert first["folders"] == {"src/routes": 1}
    assert len(first["files"]) == 2
    assert [f["path"] for f in second["files"]] == ["src/util.py"]
    assert second["next_offset"] is None


def test_read_file_numbers_the_lines(project_id):
    result = mapping.read_file(project_id, "src\\main.py")

    assert result["content"] == "1| a\n2| b\n3| c"
    assert result["next_start_line"] is None


def test_read_file_accepts_a_range(project_id):
    result = mapping.read_file(project_id, "src/main.py", 2, 2)

    assert result["content"] == "2| b"
    assert result["next_start_line"] is None


def test_read_file_splits_long_files(project_id, monkeypatch):
    monkeypatch.setattr(mapping, "MAX_CHARS_PER_READ", 9)

    result = mapping.read_file(project_id, "src/main.py")

    assert result["content"] == "1| a\n2| b"
    assert result["next_start_line"] == 3


def test_read_file_cuts_a_single_huge_line(project_id, monkeypatch):
    monkeypatch.setattr(mapping, "MAX_CHARS_PER_READ", 2)

    result = mapping.read_file(project_id, "src/main.py")

    assert result["cut_lines"] == [1]
    assert result["next_start_line"] == 2


def test_read_file_handles_an_empty_file(project_id):
    result = mapping.read_file(project_id, "src/util.py")

    assert result["total_lines"] == 0
    assert result["content"] == ""


@pytest.mark.parametrize(
    "path",
    [".env", "../segredo.txt", "/etc/passwd", "src/../.env", ".env.", "nada.py"],
)
def test_read_file_only_serves_mapped_files(project_id, path):
    with pytest.raises(ValueError, match="fora do mapa"):
        mapping.read_file(project_id, path)


@pytest.mark.parametrize(("start", "end"), [(0, None), (3, 2), (9, None)])
def test_read_file_rejects_invalid_ranges(project_id, start, end):
    with pytest.raises(ValueError):
        mapping.read_file(project_id, "src/main.py", start, end)


def test_large_files_are_listed_but_not_read(project_id, monkeypatch):
    monkeypatch.setattr(mapping, "MAX_FILE_BYTES", 5)

    listed = {
        f["path"]: f["lines"] for f in mapping.map_repository(project_id)["files"]
    }

    assert listed["src/main.py"] is None
    with pytest.raises(ValueError, match="grande demais"):
        mapping.read_file(project_id, "src/main.py")


def test_unknown_project_is_rejected():
    with pytest.raises(ValueError, match="não encontrado"):
        mapping.map_repository("nao-existe")


def test_root_folder_can_be_asked_with_a_dot(project_id):
    result = mapping.map_repository(project_id, folder=".")

    assert result["folder"] == ""
    assert result["total_files"] == 4
