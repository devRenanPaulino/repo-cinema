""" usa o Tree-sitter: monta a árvore do código, sem executá-lo."""

from collections.abc import Iterator

import tree_sitter_c_sharp
import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_python
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from repo_cinema.domain.symbol import Route, Symbol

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


def supports(suffix: str) -> bool:
    return suffix.lower() in _GRAMMARS


def parse(suffix: str, source: str) -> tuple[list[Symbol], list[Route]]:
    """Extrai símbolos e rotas. O suffix precisa ser aceito por supports()."""
    language = _GRAMMARS[suffix.lower()]
    # um Parser por chamada: as tools rodam em threads diferentes
    tree = Parser(language).parse(source.encode("utf-8"))

    symbols: list[Symbol] = []
    routes: list[Route] = []

    for node, in_class in _walk(tree.root_node):
        symbol = _symbol_of(node, in_class)
        if symbol is not None:
            symbols.append(symbol)

        route = _route_of(node, language)
        if route is not None:
            routes.append(route)

    return symbols, routes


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
    path = _first_string(arguments)
    if path is None or (path and not path.startswith("/")):
        return None

    if name in _VERBS or name == "websocket":
        method = name.upper()
    elif name in ("route", "api_route"):
        method = _python_methods(arguments) or "GET"
    else:
        return None

    return Route(method, path, node.start_point.row + 1)


def _python_methods(arguments: Node) -> str:
    for argument in arguments.named_children:
        if argument.type != "keyword_argument":
            continue
        if _text(argument.child_by_field_name("name")) != "methods":
            continue

        value = argument.child_by_field_name("value")
        return ",".join(
            _unquote(item).upper()
            for item in value.named_children
            if item.type in _STRING_TYPES
        )

    return ""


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

    name = _text(function.child_by_field_name("property"))
    owner = _text(function.child_by_field_name("object")).split(".")[-1].lower()
    if name not in _VERBS | {"all"} or owner not in _ROUTER_NAMES:
        return None

    values = arguments.named_children
    if len(values) < 2 or values[0].type not in _STRING_TYPES:
        return None

    path = _unquote(values[0])
    if not path.startswith("/"):
        return None

    method = "ANY" if name == "all" else name.upper()
    return Route(method, path, node.start_point.row + 1)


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

    return Route(method, _deep_string(node), node.start_point.row + 1)


def _csharp_route(node: Node) -> Route | None:
    # [HttpGet("x")]
    if node.type == "attribute":
        method = _CSHARP_ROUTES.get(_text(node.child_by_field_name("name")))
        if method is None:
            return None
        return Route(method, _deep_string(node), node.start_point.row + 1)

    # app.MapGet("/x", handler)
    if node.type != "invocation_expression":
        return None

    function = node.child_by_field_name("function")
    if function is None or function.type != "member_access_expression":
        return None

    name = _text(function.child_by_field_name("name"))
    if not name.startswith("Map") or name[3:].lower() not in _VERBS:
        return None

    path = _deep_string(node.child_by_field_name("arguments"))
    return Route(name[3:].upper(), path, node.start_point.row + 1)


def _first_string(arguments: Node) -> str | None:
    values = arguments.named_children
    if not values or values[0].type not in _STRING_TYPES:
        return None

    return _unquote(values[0])


def _deep_string(node: Node | None) -> str:
    """Primeiro texto entre aspas dentro do nó, ou vazio."""
    if node is None:
        return ""

    for child, _ in _walk(node):
        if child.type in _STRING_TYPES:
            return _unquote(child)

    return ""


def _unquote(node: Node) -> str:
    return _text(node).lstrip("rRbBfFuU@$").strip("\"'`")


def _text(node: Node | None) -> str:
    if node is None or node.text is None:
        return ""

    return node.text.decode("utf-8", errors="replace")
