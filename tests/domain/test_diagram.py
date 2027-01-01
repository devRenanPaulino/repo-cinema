import pytest

from repo_cinema.domain import diagram, report, repository_map
from repo_cinema.domain.analysis import Analysis

EVIDENCE = [{"path": "README.md", "start_line": 1, "end_line": 1}]
FACT = {"text": "texto", "kind": "fact", "evidence": EVIDENCE}
FILES = ["api/a.py", "api/b.py", "db/c.py", "web/d.ts", "README.md"]
GRAPH = {"api/a.py": {"db/c.py"}, "api/b.py": {"db/c.py"}, "web/d.ts": {"web/e.ts"}}


def piece(key, paths, kind="service"):
    return {
        "id": key,
        "name": key.upper(),
        "kind": kind,
        "responsibility": "faz algo",
        "paths": paths,
        "evidence": EVIDENCE,
    }


def link(source, target, protocol="chamada"):
    return {
        "source": source,
        "target": target,
        "protocol": protocol,
        "data": "texto",
        "evidence": EVIDENCE,
    }


def analysis(connections, components=None):
    step = {"component": "api", "action": "recebe", "evidence": EVIDENCE}
    decision = {"choice": "texto", "gain": "texto", "cost": "texto", "reason": FACT}
    groups = ("configuration", "deploy", "ci", "observability", "tests")
    return Analysis.model_validate(
        {
            "summary": "Um sistema que recebe pedidos.",
            "audience": "texto",
            "uses": [FACT],
            "folders": [{"path": ".", "purpose": "texto"}],
            "components": components
            or [
                piece("api", ["api"]),
                piece("db", ["db"]),
                piece("web", ["web"]),
                piece("mail", [], "external"),
            ],
            "connections": connections,
            "flows": [{"name": "texto", "steps": [step] * 2, "on_error": FACT}],
            "data": [FACT],
            "decisions": [decision] * 2,
            "failures": [{"trigger": "texto", "effect": FACT}] * 2,
            "operations": {key: [FACT] for key in groups},
            "how_to_change": [FACT],
            "unknowns": [{"question": "texto", "reason": "texto"}],
        }
    )


def check(connections, graph=GRAPH, components=None):
    lines = dict.fromkeys(FILES[:-1], 50)
    return diagram.check(
        analysis(connections, components),
        graph,
        FILES,
        repository_map.build(lines, graph),
    )


def test_arrow_that_the_code_shows_is_solid():
    assert check([link("api", "db")]).unseen == frozenset()


def test_reversed_arrow_is_told():
    found = check([link("db", "api")])

    assert found.unseen == {0}
    assert "no código é API que usa DB" in found.warnings[0]


def test_arrow_that_the_code_does_not_show_is_dashed():
    graph = {"api/a.py": {"api/b.py"}, "db/c.py": {"db/z.py"}}

    found = check([link("api", "db")], graph)

    assert found.unseen == {0}
    assert "nenhum arquivo de API usa DB" in found.warnings[0]


@pytest.mark.parametrize(
    "connection",
    [
        # HTTP não aparece em import; Python e TypeScript não se importam
        link("api", "db", "HTTP"),
        link("web", "api"),
        # o que é de fora não tem arquivo
        link("api", "mail"),
    ],
)
def test_nothing_is_said_when_imports_cannot_tell(connection):
    assert check([connection], {"api/a.py": {"api/b.py"}}).unseen == frozenset()


@pytest.mark.parametrize(("arrows", "told"), [(31, True), (32, False)])
def test_missing_arrow_is_suggested_until_the_diagram_is_full(arrows, told):
    graph = {"api/a.py": {"db/c.py", "db/x.py", "db/y.py"}}
    files = [*FILES, "db/x.py", "db/y.py"]

    found = diagram.check(
        analysis([link("web", "api", "HTTP")] * arrows),
        graph,
        files,
        repository_map.build(dict.fromkeys(files, 5), graph),
    )

    warned = [w for w in found.warnings if "API -> DB (3 usos)" in w]
    assert bool(warned) == told
    assert all("import de um tipo" in w for w in warned)


def test_piece_without_arrow_and_place_without_piece_are_told():
    only_mail = [piece("api", ["api"]), piece("mail", [], "external")]

    warnings = check([link("api", "api")], components=only_mail).warnings

    assert any("Peças sem nenhuma seta: MAIL" in w for w in warnings)
    assert any("não estão em paths" in w and "db/c.py" in w for w in warnings)


def test_big_diagram_asks_for_groups():
    pieces = [piece("api", ["api"])] + [piece(f"p{n}", ["db"]) for n in range(7)]

    warnings = check([link("api", "p1")], components=pieces).warnings

    assert any("Peças sem group" in w for w in warnings)


def test_page_gets_the_files_and_the_dashes():
    data = diagram.describe(analysis([link("api", "db")]), frozenset({0}))

    assert data["components"][0]["files"] == [
        {"path": "api", "line": None},
        {"path": "README.md", "line": 1},
    ]
    assert data["connections"][0]["dashed"] is True
    assert data["flows"][0]["steps"][0] == {"component": "api", "action": "recebe"}


def test_callback_link_is_not_expected_in_the_imports():
    assert diagram._WIRE.search("callback onChange")


def test_old_analysis_is_still_valid():
    data = diagram.describe(analysis([link("api", "db")]), frozenset())

    assert data["components"][0]["place"] == ""
    assert data["connections"][0]["async"] is False


@pytest.mark.parametrize(
    ("mode", "asynchronous"), [("", True), ("async", True), ("sync", False)]
)
def test_talking_to_a_queue_is_a_message_unless_told(mode, asynchronous):
    pieces = [piece("api", ["api"]), piece("jobs", ["db"], "queue")]
    talk = {**link("api", "jobs", "AMQP"), "mode": mode}

    data = diagram.describe(analysis([talk], pieces), frozenset())

    assert data["connections"][0]["async"] is asynchronous


def test_queue_needs_both_sides():
    pieces = [
        piece("api", ["api"]),
        piece("jobs", ["db"], "queue"),
        piece("worker", ["web"], "job"),
    ]
    send, take = link("api", "jobs", "fila"), link("worker", "jobs", "fila")

    half = check([send], components=pieces).warnings
    both = check([send, take], components=pieces).warnings

    assert any("Filas com um lado só: JOBS" in w for w in half)
    assert not any("Filas com um lado" in w for w in both)


@pytest.mark.parametrize(("kind", "told"), [("database", True), ("screen", False)])
def test_people_do_not_talk_to_internal_pieces(kind, told):
    pieces = [piece("ana", [], "person"), piece("web", ["web"], kind)]

    warnings = check([link("ana", "web", "HTTP")], components=pieces).warnings

    assert any("Pessoa ligada direto" in w for w in warnings) is told


def test_big_diagram_asks_where_each_piece_runs():
    pieces = [{**piece("api", ["api"]), "place": "server"}]
    pieces += [piece(f"p{n}", ["db"]) for n in range(7)]

    [warning] = [
        w
        for w in check([link("api", "p1")], components=pieces).warnings
        if "sem place" in w
    ]

    assert "P0" in warning
    assert "API" not in warning


def test_report_tells_messages_and_technology():
    pieces = [
        {**piece("api", ["api"]), "technology": "FastAPI"},
        piece("jobs", ["db"], "queue"),
    ]
    found = analysis([link("api", "jobs", "AMQP")], pieces)

    text = report.render("x", found, report.Coverage())

    assert "serviço, FastAPI" in text
    assert "AMQP (assíncrono)" in text


@pytest.mark.parametrize(
    ("target", "size", "told"),
    [("mail", 46, True), ("mail", 45, False), ("db", 46, False)],
)
def test_long_text_is_told_where_the_overview_shows_it(target, size, told):
    talk = {**link("api", target, "HTTP"), "data": "a" * size}

    warnings = check([talk]).warnings

    assert any("data longo" in w and "connections[0]" in w for w in warnings) is told


def test_a_shared_folder_does_not_have_to_be_a_piece():
    lines = {"common/src/a.ts": 900, "web/d.ts": 50}
    places = repository_map.build(lines, {})
    assert next(p for p in places.places if p.starred).path.startswith("common/")

    found = diagram.check(analysis([link("api", "db")]), {}, lines, places)

    assert not any("Lugares importantes" in w for w in found.warnings)
