import pytest

from repo_cinema.infra.code_parser import parse, supports


def names(symbols):
    return [(s.kind, s.name, s.line) for s in symbols]


def routes_of(suffix, source):
    return [(r.method, r.path, r.line) for r in parse(suffix, source)[1]]


def test_python_symbols():
    source = """class Order:
    def total(self):
        def helper():
            pass

async def main():
    pass
"""
    symbols, _ = parse(".py", source)

    assert names(symbols) == [
        ("class", "Order", 1),
        ("method", "total", 2),
        ("function", "helper", 3),
        ("function", "main", 6),
    ]
    assert symbols[0].end_line == 4


def test_typescript_symbols():
    source = """interface Item {}
export class Cart { add() {} }
const sum = () => 1
"""
    assert names(parse(".ts", source)[0]) == [
        ("interface", "Item", 1),
        ("class", "Cart", 2),
        ("method", "add", 2),
        ("function", "sum", 3),
    ]


@pytest.mark.parametrize(
    ("suffix", "source", "expected"),
    [
        (".py", '@app.get("/a")\ndef a(): pass\n', [("GET", "/a", 1)]),
        (
            ".py",
            '@bp.route("/b", methods=["POST", "PUT"])\ndef b(): pass\n',
            [("POST,PUT", "/b", 1)],
        ),
        (".js", 'router.post("/c", handler)\n', [("POST", "/c", 1)]),
        (".ts", 'class A { @Get("d") d() {} }\n', [("GET", "d", 1)]),
        (".java", 'class A { @GetMapping("/e") void e() {} }\n', [("GET", "/e", 1)]),
        (
            ".java",
            'class A { @RequestMapping(value = "/f") void f() {} }\n',
            [("ANY", "/f", 1)],
        ),
        (".cs", 'class A { [HttpPost("g")] void G() {} }\n', [("POST", "g", 1)]),
        (".cs", 'app.MapGet("/h", () => 1);\n', [("GET", "/h", 1)]),
    ],
)
def test_routes(suffix, source, expected):
    assert routes_of(suffix, source) == expected


@pytest.mark.parametrize(
    ("suffix", "source"),
    [
        (".js", 'cache.get("/a", fallback)\n'),
        (".js", 'app.get("title")\n'),
        (".py", '@mock.patch("os.path")\ndef t(): pass\n'),
    ],
)
def test_lookalikes_are_not_routes(suffix, source):
    assert routes_of(suffix, source) == []


def test_broken_code_does_not_raise():
    parse(".py", "def (:\n  class")


def test_supported_languages():
    assert supports(".PY")
    assert not supports(".go")


@pytest.mark.parametrize(
    ("suffix", "source", "expected"),
    [
        # só o argumento do caminho vale; outros textos não viram rota
        (".java", '@GetMapping(produces = "application/json")', ("GET", "")),
        (".java", '@GetMapping(produces = "text/csv", value = "/r")', ("GET", "/r")),
        (".java", '@GetMapping(path = {"/a", "/b"})', ("GET", "/a")),
        (".java", "@GetMapping(Routes.USERS)", ("GET", "")),
        (".cs", 'class A { [HttpGet(Name = "GetUser")] void G() {} }', ("GET", "")),
        (".cs", 'class A { [HttpGet("u", Name = "G")] void G() {} }', ("GET", "u")),
        (".cs", 'class A { [HttpGet(template: "t")] void G() {} }', ("GET", "t")),
        (".cs", 'app.MapGet(Routes.Users, () => "hello world");', ("GET", "")),
        (".py", '@app.get(path="/k")\ndef k(): pass', ("GET", "/k")),
        (
            ".py",
            '@r.api_route(path="/k", methods=["POST"])\ndef k(): pass',
            ("POST", "/k"),
        ),
        (".py", '@bp.route(rule="/k")\ndef k(): pass', ("GET", "/k")),
        (".py", '@bp.route("/m", methods=METHODS)\ndef m(): pass', ("ANY", "/m")),
    ],
)
def test_route_path_and_method_come_from_the_right_argument(suffix, source, expected):
    assert [(r.method, r.path) for r in parse(suffix, source)[1]] == [expected]


def test_chained_express_routes():
    source = 'router.route("/x")\n  .get(list)\n  .post(create)\n'

    assert routes_of(".js", source) == [("GET", "/x", 2), ("POST", "/x", 3)]


def test_chain_on_something_that_is_not_a_router_is_ignored():
    assert routes_of(".js", 'db.route("/x").get(list)\n') == []


@pytest.mark.parametrize(
    ("suffix", "source", "expected"),
    [
        (
            ".py",
            'router = APIRouter(prefix="/users")\n@router.get("/")\ndef a(): pass\n',
            "/users/",
        ),
        (
            ".py",
            (
                'bp = Blueprint("x", __name__, url_prefix="/b")\n'
                '@bp.route("/c")\ndef a(): pass\n'
            ),
            "/b/c",
        ),
        (
            ".java",
            '@RequestMapping("/orders")\nclass A { @GetMapping("/{id}") void a() {} }',
            "/orders/{id}",
        ),
        (
            ".cs",
            (
                '[Route("api/[controller]")]\n'
                'class UsersController { [HttpGet("me")] void A() {} }'
            ),
            "/api/users/me",
        ),
        (
            ".ts",
            '@Controller("cats")\nexport class C { @Get(":id") a() {} }',
            "/cats/:id",
        ),
    ],
)
def test_route_includes_the_prefix_from_the_same_file(suffix, source, expected):
    assert [r.path for r in parse(suffix, source)[1]] == [expected]
