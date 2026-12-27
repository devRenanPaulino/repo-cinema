import pytest

from repo_cinema.services import repository, symbols

URL = "https://github.com/dono/projeto"
FILES = {
    "src/api/orders.py": '@app.get("/orders")\ndef list_orders():\n    pass\n',
    "src/users.js": '\rrouter.post("/users", save)\n',
    "src/job.go": "package main\n",
    "tests/test_api.py": '@app.get("/fake")\ndef fake():\n    pass\n',
    "README.md": "# x\n",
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


def test_list_symbols_of_a_file(project_id):
    result = symbols.list_symbols(project_id, "src/api/orders.py")

    assert result["symbols"] == [
        {"kind": "function", "name": "list_orders", "line": 2, "end_line": 3}
    ]
    assert result["routes"][0]["path"] == "/orders"


@pytest.mark.parametrize("path", ["README.md", "src/job.go", "../x.py"])
def test_list_symbols_rejects_what_it_cannot_read(project_id, path):
    with pytest.raises(ValueError):
        symbols.list_symbols(project_id, path)


def test_list_routes_skips_tests_and_reports_gaps(project_id):
    result = symbols.list_routes(project_id)

    assert [(r["method"], r["route"], r["path"]) for r in result["routes"]] == [
        ("GET", "/orders", "src/api/orders.py"),
        ("POST", "/users", "src/users.js"),
    ]
    # a mesma contagem de linhas do read_file, mesmo com "\r" sozinho
    assert result["routes"][1]["line"] == 2
    assert result["files_not_analyzed"] == {"Go": 1}


def test_list_routes_filters_by_folder_and_paginates(project_id, monkeypatch):
    assert symbols.list_routes(project_id, "src/api")["total"] == 1

    monkeypatch.setattr(symbols, "ROUTES_PAGE_SIZE", 1)
    first = symbols.list_routes(project_id)

    assert first["next_offset"] == 1
    assert symbols.list_routes(project_id, offset=1)["next_offset"] is None
