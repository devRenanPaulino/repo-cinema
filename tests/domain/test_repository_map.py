from repo_cinema.domain import repository_map
from repo_cinema.domain.repository_map import MAX_PLACES


def test_small_repository_shows_each_file_and_who_uses_whom():
    graph = {"app/main.py": {"app/db.py"}}

    found = repository_map.build({"app/main.py": 40, "app/db.py": 20}, graph)

    assert found.text().splitlines() == [
        "1 app/db.py (20 linhas)",
        "2* app/main.py (40 linhas) > 1",
    ]


def test_no_code_makes_an_empty_map():
    assert repository_map.build({}, {}).text() == ""


def test_huge_folder_does_not_take_the_whole_map():
    lines = {f"big/f{n:03}.py": 300 for n in range(400)}
    lines |= {"web/page.tsx": 30, "worker/job.py": 30}

    places = repository_map.build(lines, {}).places

    assert len(places) <= MAX_PLACES
    assert {"web/page.tsx", "worker/job.py"} <= {p.path for p in places}
    # nenhum arquivo some: o que não coube está no restante da pasta
    assert sorted(f for p in places for f in p.files) == sorted(lines)
    assert any(p.is_rest for p in places)


def test_what_everyone_uses_leaves_the_lines():
    lines = {f"m{n:02}/a.py": 50 for n in range(20)} | {"base/log.py": 50}
    graph = {path: {"base/log.py"} for path in lines if path != "base/log.py"}

    found = repository_map.build(lines, graph)

    [number] = found.common
    assert found.places[number - 1].path == "base/log.py"
    assert all(not p.uses for p in found.places)
    assert "base/log.py (50 linhas) < usado pela maioria" in found.text()


def test_generated_and_config_files_stay_out():
    lines = {"a.py": 1, "vite.config.ts": 9, "types.d.ts": 9, "routes.gen.ts": 900}

    places = repository_map.build(lines, {}).places

    assert [p.path for p in places] == ["a.py"]


def test_protocol_buffers_output_stays_out():
    lines = {
        "api/a.go": 50,
        "gen/a.pb.go": 5000,
        "gen/a.connect.go": 5000,
        "web/a_pb.ts": 5000,
        "x/a_pb2.py": 900,
        "x/a_pb2_grpc.py": 900,
    }

    assert [p.path for p in repository_map.build(lines, {}).places] == ["api/a.go"]


def test_very_deep_folders_do_not_break_the_map():
    lines = {"a/" * 1100 + name: 10 for name in ("x.py", "y.py")}

    assert len(repository_map.build(lines, {}).places) == 2


def test_entry_point_is_starred_over_an_equal_file():
    lines = {name: 50 for name in ("a.py", "b.py", "c.py")}

    places = repository_map.build(lines, {}, frozenset({"b.py"})).places

    assert [p.path for p in places if p.starred] == ["b.py"]
