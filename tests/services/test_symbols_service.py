import time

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


def test_empty_folder_points_to_the_routes_elsewhere(project_id):
    assert "note" not in symbols.list_routes(project_id)
    note = symbols.list_routes(project_id, "docs")["note"]

    assert "há 2 no restante" in note
    # a pasta certa também pode ter rotas que não são lidas
    assert "Next.js" in note


def test_no_route_found_does_not_mean_there_is_none(monkeypatch):
    def fake_clone(url, destination, timeout=120):
        (destination / "README.md").write_text("# x\n", encoding="utf-8")

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)
    result = symbols.list_routes(project.project_id)
    repository.close_repository(project.project_id)

    assert "Next.js" in result["note"]


def test_list_routes_filters_by_folder_and_paginates(project_id, monkeypatch):
    assert symbols.list_routes(project_id, "src/api")["total"] == 1

    monkeypatch.setattr(symbols, "ROUTES_PAGE_SIZE", 1)
    first = symbols.list_routes(project_id)

    assert first["next_offset"] == 1
    assert symbols.list_routes(project_id, offset=1)["next_offset"] is None


def test_routes_get_the_prefix_from_include_router(monkeypatch):
    files = {
        "app/main.py": (
            'from app.api import api\napp.include_router(api, prefix="/v1")\n'
        ),
        "app/api.py": (
            "from app.routes import users\n"
            "from app.routes.items import router as items_router\n"
            "api = APIRouter()\n"
            'api.include_router(users.router, prefix="/users")\n'
            "api.include_router(items_router, prefix=settings.ITEMS)\n"
        ),
        "app/routes/users.py": '@router.get("/me")\ndef me(): pass\n',
        "app/routes/items.py": '@router.get("/all")\ndef all(): pass\n',
    }

    def fake_clone(url, destination, timeout=120):
        for name, content in files.items():
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)

    routes = {r["path"]: r for r in symbols.list_routes(project.project_id)["routes"]}
    repository.close_repository(project.project_id)

    assert routes["app/routes/users.py"]["route"] == "/v1/users/me"
    assert "incomplete_prefix" not in routes["app/routes/users.py"]
    assert routes["app/routes/items.py"]["route"] == "/v1/all"
    assert routes["app/routes/items.py"]["incomplete_prefix"]


def routes_of(monkeypatch, files):
    def fake_clone(url, destination, timeout=120):
        for name, content in files.items():
            (destination / name).write_text(content, encoding="utf-8")

    monkeypatch.setattr(repository, "clone_repository", fake_clone)
    project = repository.open_repository(URL)
    result = symbols.list_routes(project.project_id)["routes"]
    repository.close_repository(project.project_id)

    return [(r["route"], r.get("incomplete_prefix", False)) for r in result]


ME = 'from x import y\n@router.get("/me")\ndef me(): pass\n'


def test_prefix_of_an_intermediate_router_is_added(monkeypatch):
    files = {
        "api.py": (
            'import users\napi = APIRouter(prefix="/api")\n'
            "api.include_router(users.router)\n"
        ),
        "users.py": ME,
    }

    assert routes_of(monkeypatch, files) == [("/api/me", False)]


def test_router_mounted_twice_gives_two_routes(monkeypatch):
    files = {
        "main.py": (
            "import users\n"
            'app.include_router(users.router, prefix="/v1")\n'
            'app.include_router(users.router, prefix="/v2")\n'
        ),
        "users.py": ME,
    }

    assert routes_of(monkeypatch, files) == [("/v1/me", False), ("/v2/me", False)]


def test_flask_url_prefix_replaces_the_blueprint_one(monkeypatch):
    files = {
        "main.py": (
            'from users import bp\napp.register_blueprint(bp, url_prefix="/api")\n'
        ),
        "users.py": (
            'bp = Blueprint("u", __name__, url_prefix="/users")\n'
            '@bp.route("/me")\ndef me(): pass\n'
        ),
    }

    assert routes_of(monkeypatch, files) == [("/api/me", False)]


@pytest.mark.parametrize(
    "files",
    [
        {
            "users.py": "router = APIRouter(prefix=settings.PREFIX)\n" + ME,
        },
        {
            "main.py": (
                "import users\napp.include_router(users.router, "
                'prefix=f"{settings.API}/v1")\n'
            ),
            "users.py": ME,
        },
    ],
)
def test_unknown_prefix_is_flagged(monkeypatch, files):
    assert routes_of(monkeypatch, files) == [("/me", True)]


def test_parent_imported_from_another_file_keeps_its_prefix(monkeypatch):
    files = {
        "api.py": 'api = APIRouter(prefix="/api")\n',
        "extra.py": (
            "import users\nfrom api import api\napi.include_router(users.router)\n"
        ),
        "users.py": ME,
    }

    assert routes_of(monkeypatch, files) == [("/api/me", False)]


def test_hostile_router_graph_does_not_freeze(monkeypatch):
    lines = ["r0 = APIRouter()", '@r0.get("/x")', "def x(): pass"]
    for n in range(1, 2000):
        lines.append(f'r{n}.include_router(r{n - 1}, prefix="/a")')
        lines.append(f'r{n}.include_router(r{n - 1}, prefix="/b")')
    start = time.perf_counter()

    routes = routes_of(monkeypatch, {"main.py": "\n".join(lines)})

    assert time.perf_counter() - start < 5
    assert len(routes) == symbols.MAX_MOUNTS
    assert all(len(route) <= symbols.MAX_PREFIX_CHARS + 2 for route, _ in routes)


def test_include_cycle_ends(monkeypatch):
    files = {
        "main.py": (
            'a.include_router(b, prefix="/b")\nb.include_router(a, prefix="/a")\n'
            '@a.get("/x")\ndef x(): pass\n'
        )
    }

    assert len(routes_of(monkeypatch, files)) == 1
