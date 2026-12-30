"""Lê símbolos e rotas com o Tree-sitter, sem executar o código.

As dependências entre arquivos são lidas em import_parser.py.
"""

from collections.abc import Iterator
from dataclasses import replace

import tree_sitter_c_sharp
import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from repo_cinema.domain.symbol import Route, RouterInclude, Symbol

_PYTHON = Language(tree_sitter_python.language())
_JAVASCRIPT = Language(tree_sitter_javascript.language())
_TYPESCRIPT = Language(tree_sitter_typescript.language_typescript())
_TSX = Language(tree_sitter_typescript.language_tsx())
_JAVA = Language(tree_sitter_java.language())
_CSHARP = Language(tree_sitter_c_sharp.language())

_GRAMMARS = {
    ".cs": _CSHARP,
    ".java": _JAVA,
    ".js": _JAVASCRIPT,
    ".jsx": _JAVASCRIPT,
    ".py": _PYTHON,
    ".ts": _TYPESCRIPT,
    ".tsx": _TSX,
}

# tipo do nó na árvore -> tipo do símbolo (os nomes mudam pouco entre linguagens)
_SYMBOL_KINDS = {
    "abstract_class_declaration": "class",
    "class_declaration": "class",
    "class_definition": "class",
    "enum_declaration": "class",
    "record_declaration": "class",
    "struct_declaration": "class",
    "interface_declaration": "interface",
    "function_declaration": "function",
    "function_definition": "function",
    "generator_function_declaration": "function",
    "local_function_statement": "function",
    "method_declaration": "method",
    "method_definition": "method",
}

_STRING_TYPES = frozenset(
    {"string", "string_literal", "template_string", "verbatim_string_literal"}
)
_VERBS = frozenset({"get", "post", "put", "delete", "patch", "options", "head"})
# sem isso, um simples mapa.get("/x") seria confundido com uma rota
_ROUTER_NAMES = frozenset(
    {"api", "app", "fastify", "route", "router", "routes", "server"}
)

_JAVA_ROUTES = {
    "DeleteMapping": "DELETE",
    "GetMapping": "GET",
    "PatchMapping": "PATCH",
    "PostMapping": "POST",
    "PutMapping": "PUT",
    "RequestMapping": "ANY",
}
_CSHARP_ROUTES = {
    "HttpDelete": "DELETE",
    "HttpGet": "GET",
    "HttpPatch": "PATCH",
    "HttpPost": "POST",
    "HttpPut": "PUT",
    "Route": "ANY",
}
_NEST_ROUTES = {
    "Delete": "DELETE",
    "Get": "GET",
    "Patch": "PATCH",
    "Post": "POST",
    "Put": "PUT",
}


MAX_CLASS_PREFIXES = 500


def supports(suffix: str) -> bool:
    return suffix.lower() in _GRAMMARS


def parse(suffix: str, source: str) -> tuple[list[Symbol], list[Route]]:
    """Extrai símbolos e rotas. O suffix precisa ser aceito por supports()."""
    language = _GRAMMARS[suffix.lower()]
    # um Parser por chamada: as tools rodam em threads diferentes
    tree = Parser(language).parse(source.encode("utf-8"))

    symbols: list[Symbol] = []
    routes: list[Route] = []

    # prefixo declarado no roteador (Python) ou na classe (Java, C#, NestJS)
    routers = _declared_prefixes(tree.root_node) if language is _PYTHON else {}
    classes: list[tuple[int, int, str]] = []
    class_markers: set[int] = set()

    for node, in_class in _walk(tree.root_node):
        if node.type == "class_declaration" and language is not _PYTHON:
            for marker, prefix in _class_markers(node, language):
                # cada rota é comparada com todas as classes: a lista tem limite
                if len(classes) >= MAX_CLASS_PREFIXES:
                    break
                classes.append((node.start_point.row, node.end_point.row, prefix))
                class_markers.add(marker.id)

        symbol = _symbol_of(node, in_class)
        if symbol is not None:
            symbols.append(symbol)

        route = None if node.id in class_markers else _route_of(node, language)
        if route is not None:
            if language is _PYTHON:
                routes.append(_with_router_prefix(route, node, routers))
                continue

            prefix = ""
            for first, last, class_prefix in classes:
                # em C#, um caminho com "/" na frente ignora o da classe
                absolute = language is _CSHARP and route.path.startswith(("/", "~/"))
                if first < route.line <= last + 1 and not absolute:
                    prefix = class_prefix
            routes.append(replace(route, path=join_path(prefix, route.path)))

    # numa rota encadeada a árvore é visitada de trás para frente
    routes.sort(key=lambda route: route.line)
    return symbols, routes


def router_prefixes(source: str) -> dict[str, str | None]:
    """Prefixo de cada roteador declarado no arquivo Python. None: não é literal."""
    tree = Parser(_PYTHON).parse(source.encode("utf-8"))
    return _declared_prefixes(tree.root_node)


def _declared_prefixes(root: Node) -> dict[str, str | None]:
    # router = APIRouter(prefix="/users") ou bp = Blueprint(..., url_prefix="/x")
    prefixes: dict[str, str | None] = {}

    for node, _ in _walk(root):
        if node.type != "assignment":
            continue

        value = node.child_by_field_name("right")
        if value is None or value.type != "call":
            continue

        arguments = value.child_by_field_name("arguments")
        if arguments is None:
            continue

        prefix = _keyword(arguments, "prefix") or _keyword(arguments, "url_prefix")
        if prefix is not None:
            prefixes[_text(node.child_by_field_name("left"))] = _plain_string(prefix)

    return prefixes


def _plain_string(node: Node) -> str | None:
    # f"{settings.API}/v1" é texto, mas o valor só existe quando o código roda
    if node.type not in _STRING_TYPES or any(
        child.type == "interpolation" for child in node.named_children
    ):
        return None

    return _unquote(node)


def _with_router_prefix(
    route: Route, node: Node, routers: dict[str, str | None]
) -> Route:
    owner = _decorator_owner(node)
    prefix = routers.get(owner, "")

    return replace(
        route,
        path=join_path(prefix or "", route.path),
        router=owner,
        local=route.path,
        incomplete=prefix is None,
    )


def _decorator_owner(node: Node) -> str:
    # em @router.get("/x"), o dono é "router"
    if node.type != "decorator" or not node.named_children:
        return ""

    function = node.named_children[0].child_by_field_name("function")
    if function is None:
        return ""

    return _text(function.child_by_field_name("object"))


def router_includes(source: str) -> list[RouterInclude]:
    """include_router (FastAPI) e register_blueprint (Flask) de um arquivo Python."""
    tree = Parser(_PYTHON).parse(source.encode("utf-8"))
    includes: list[RouterInclude] = []

    for node, _ in _walk(tree.root_node):
        if node.type != "call":
            continue

        function = node.child_by_field_name("function")
        arguments = node.child_by_field_name("arguments")
        if function is None or function.type != "attribute" or arguments is None:
            continue

        name = _text(function.child_by_field_name("attribute"))
        values = _arguments(arguments)
        if name not in ("include_router", "register_blueprint") or not values:
            continue

        value = _keyword(arguments, "prefix") or _keyword(arguments, "url_prefix")

        includes.append(
            RouterInclude(
                parent=_text(function.child_by_field_name("object")),
                child=_text(values[0]),
                prefix="" if value is None else _plain_string(value),
                replaces=name == "register_blueprint" and value is not None,
            )
        )

    return includes


def _class_markers(node: Node, language: Language) -> Iterator[tuple[Node, str]]:
    """Anotações da própria classe que definem o começo das rotas."""
    if language is _JAVA:
        for child in node.named_children:
            if child.type != "modifiers":
                continue
            for marker in child.named_children:
                if (
                    marker.type == "annotation"
                    and _text(marker.child_by_field_name("name")) == "RequestMapping"
                ):
                    yield marker, _java_path(marker)

    elif language is _CSHARP:
        name = _text(node.child_by_field_name("name")).removesuffix("Controller")
        for child in node.named_children:
            if child.type != "attribute_list":
                continue
            for marker in child.named_children:
                if _text(marker.child_by_field_name("name")) == "Route":
                    path = _attribute_path(marker)
                    yield marker, path.replace("[controller]", name.lower())

    else:
        siblings = list(node.named_children)
        if node.parent is not None and node.parent.type == "export_statement":
            siblings += node.parent.named_children
        for marker in siblings:
            if marker.type != "decorator" or not marker.named_children:
                continue
            call = marker.named_children[0]
            if (
                call.type == "call_expression"
                and _text(call.child_by_field_name("function")) == "Controller"
            ):
                arguments = call.child_by_field_name("arguments")
                yield marker, _first_string(arguments) or ""


def join_path(prefix: str, path: str) -> str:
    if not prefix.strip("/"):
        return path

    joined = "/" + prefix.strip("/")
    if path.strip("/"):
        joined += "/" + path.strip("/")

    # no FastAPI, "/users/" e "/users" são rotas diferentes
    return joined + "/" if path.endswith("/") else joined


def _walk(root: Node) -> Iterator[tuple[Node, bool]]:
    # com pilha em vez de recursão: código muito aninhado não estoura o limite
    stack = [(root, False)]

    while stack:
        node, in_class = stack.pop()
        yield node, in_class

        kind = _SYMBOL_KINDS.get(node.type)
        if kind in ("class", "interface"):
            in_class = True
        elif kind is not None:
            in_class = False

        stack.extend((child, in_class) for child in reversed(node.named_children))


def _symbol_of(node: Node, in_class: bool) -> Symbol | None:
    kind = _SYMBOL_KINDS.get(node.type)

    # const soma = () => {} também é uma função
    if node.type == "variable_declarator":
        value = node.child_by_field_name("value")
        if value is not None and value.type in (
            "arrow_function",
            "function_expression",
        ):
            kind = "function"

    name = node.child_by_field_name("name")
    if kind is None or name is None:
        return None

    if kind == "function" and in_class:
        kind = "method"

    return Symbol(
        kind=kind,
        name=_text(name),
        line=node.start_point.row + 1,
        end_line=node.end_point.row + 1,
    )


def _route_of(node: Node, language: Language) -> Route | None:
    if language is _PYTHON:
        return _python_route(node)
    if language is _JAVA:
        return _java_route(node)
    if language is _CSHARP:
        return _csharp_route(node)

    return _javascript_route(node)


def _python_route(node: Node) -> Route | None:
    # @app.get("/x") ou @app.route("/x", methods=["POST"])
    if node.type != "decorator" or not node.named_children:
        return None

    call = node.named_children[0]
    if call.type != "call":
        return None

    function = call.child_by_field_name("function")
    arguments = call.child_by_field_name("arguments")
    if function is None or function.type != "attribute" or arguments is None:
        return None

    name = _text(function.child_by_field_name("attribute"))
    path = _python_path(arguments)
    if path is None or (path and not path.startswith("/")):
        return None

    if name in _VERBS or name == "websocket":
        method = name.upper()
    elif name in ("route", "api_route"):
        method = _python_methods(arguments)
    else:
        return None

    return Route(method, path, node.start_point.row + 1)


def _python_path(arguments: Node) -> str | None:
    # @app.get("/x"), @app.get(path="/x") ou, no Flask, rule="/x"
    path = _first_string(arguments)
    if path is not None:
        return path

    value = _keyword(arguments, "path") or _keyword(arguments, "rule")
    return None if value is None else _literal(value)


def _python_methods(arguments: Node) -> str:
    value = _keyword(arguments, "methods")
    if value is None:
        return "GET"

    items = _arguments(value) if value.type in ("list", "set", "tuple") else []
    if not items or any(item.type not in _STRING_TYPES for item in items):
        return "ANY"  # o código não diz quais são

    return ",".join(_unquote(item).upper() for item in items)


def _keyword(arguments: Node, name: str) -> Node | None:
    for argument in arguments.named_children:
        if (
            argument.type == "keyword_argument"
            and _text(argument.child_by_field_name("name")) == name
        ):
            return argument.child_by_field_name("value")

    return None


def _javascript_route(node: Node) -> Route | None:
    if node.type == "decorator":
        return _nest_route(node)

    # router.post("/x", handler)
    if node.type != "call_expression":
        return None

    function = node.child_by_field_name("function")
    arguments = node.child_by_field_name("arguments")
    if function is None or function.type != "member_expression" or arguments is None:
        return None

    verb = function.child_by_field_name("property")
    name = _text(verb)
    if verb is None or name not in _VERBS | {"all"}:
        return None

    method = "ANY" if name == "all" else name.upper()
    owner = function.child_by_field_name("object")

    # router.route("/x").get(list).post(create)
    path = _chained_path(owner)
    if path is not None:
        return Route(method, path, verb.start_point.row + 1)

    values = _arguments(arguments)
    if not _is_router(owner) or len(values) < 2:
        return None

    path = _literal(values[0])
    if not path.startswith("/"):
        return None

    return Route(method, path, node.start_point.row + 1)


def _chained_path(node: Node | None) -> str | None:
    """Sobe a cadeia de chamadas até router.route("/x") e devolve o caminho."""
    while node is not None and node.type == "call_expression":
        function = node.child_by_field_name("function")
        arguments = node.child_by_field_name("arguments")
        if function is None or function.type != "member_expression":
            return None

        owner = function.child_by_field_name("object")
        if _text(function.child_by_field_name("property")) == "route":
            values = _arguments(arguments) if arguments is not None else []
            if not _is_router(owner) or not values:
                return None

            path = _literal(values[0])
            return path if path.startswith("/") else None

        node = owner

    return None


def _is_router(node: Node | None) -> bool:
    return _text(node).split(".")[-1].lower() in _ROUTER_NAMES


def _nest_route(node: Node) -> Route | None:
    # @Get("x") do NestJS
    call = node.named_children[0] if node.named_children else None
    if call is None or call.type != "call_expression":
        return None

    method = _NEST_ROUTES.get(_text(call.child_by_field_name("function")))
    arguments = call.child_by_field_name("arguments")
    if method is None or arguments is None:
        return None

    return Route(method, _first_string(arguments) or "", node.start_point.row + 1)


def _java_route(node: Node) -> Route | None:
    # @GetMapping("/x")
    if node.type not in ("annotation", "marker_annotation"):
        return None

    method = _JAVA_ROUTES.get(_text(node.child_by_field_name("name")))
    if method is None:
        return None

    return Route(method, _java_path(node), node.start_point.row + 1)


def _java_path(annotation: Node) -> str:
    # o caminho é o argumento sem nome, value ou path
    arguments = annotation.child_by_field_name("arguments")
    if arguments is None:
        return ""

    for argument in _arguments(arguments):
        if argument.type != "element_value_pair":
            return _literal(argument)
        if _text(argument.child_by_field_name("key")) in ("path", "value"):
            return _literal(argument.child_by_field_name("value"))

    return ""


def _csharp_route(node: Node) -> Route | None:
    # [HttpGet("x")]
    if node.type == "attribute":
        method = _CSHARP_ROUTES.get(_text(node.child_by_field_name("name")))
        if method is None:
            return None
        return Route(method, _attribute_path(node), node.start_point.row + 1)

    # app.MapGet("/x", handler)
    if node.type != "invocation_expression":
        return None

    function = node.child_by_field_name("function")
    if function is None or function.type != "member_access_expression":
        return None

    name = _text(function.child_by_field_name("name"))
    if not name.startswith("Map") or name[3:].lower() not in _VERBS:
        return None

    arguments = node.child_by_field_name("arguments")
    values = _arguments(arguments) if arguments is not None else []
    path = _argument_literal(values[0]) if values else ""
    return Route(name[3:].upper(), path, node.start_point.row + 1)


def _attribute_path(attribute: Node) -> str:
    # [HttpGet("x", Name = "y")]: o caminho é o argumento sem nome ou template
    for child in attribute.named_children:
        if child.type == "attribute_argument_list":
            for argument in _arguments(child):
                if _text(argument.child_by_field_name("name")) in ("", "template"):
                    return _argument_literal(argument)

    return ""


def _argument_literal(argument: Node) -> str:
    values = _arguments(argument)
    return _literal(values[-1]) if values else ""


def _first_string(arguments: Node) -> str | None:
    values = _arguments(arguments)
    if not values or values[0].type not in _STRING_TYPES:
        return None

    return _unquote(values[0])


def _arguments(node: Node) -> list[Node]:
    # comentários também aparecem como filhos na árvore
    return [child for child in node.named_children if "comment" not in child.type]


def _literal(node: Node | None) -> str:
    """O texto, se o nó for um texto literal (ou uma lista deles); senão, vazio."""
    if node is not None and node.type == "element_value_array_initializer":
        values = _arguments(node)
        node = values[0] if values else None

    if node is None or node.type not in _STRING_TYPES:
        return ""

    return _unquote(node)


def _unquote(node: Node) -> str:
    return _text(node).lstrip("rRbBfFuU@$").strip("\"'`")


def _text(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""

    return node.text.decode("utf-8", errors="replace")
