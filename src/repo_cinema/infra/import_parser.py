"""Lê com o Tree-sitter as declarações e os usos de um arquivo de código."""

import re
from collections.abc import Iterator
from itertools import islice

import tree_sitter_c_sharp
import tree_sitter_dart
import tree_sitter_go
import tree_sitter_java
import tree_sitter_javascript
import tree_sitter_kotlin
import tree_sitter_php
import tree_sitter_ruby
import tree_sitter_rust
import tree_sitter_swift
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from repo_cinema.domain.source_file import Import, ParsedFile

_GRAMMARS = {
    ".ts": ("js", Language(tree_sitter_typescript.language_typescript())),
    ".tsx": ("js", Language(tree_sitter_typescript.language_tsx())),
    ".js": ("js", Language(tree_sitter_javascript.language())),
    ".jsx": ("js", Language(tree_sitter_javascript.language())),
    ".dart": ("dart", Language(tree_sitter_dart.language())),
    ".swift": ("swift", Language(tree_sitter_swift.language())),
    ".go": ("go", Language(tree_sitter_go.language())),
    ".cs": ("cs", Language(tree_sitter_c_sharp.language())),
    ".java": ("jvm", Language(tree_sitter_java.language())),
    ".kt": ("jvm", Language(tree_sitter_kotlin.language())),
    ".php": ("php", Language(tree_sitter_php.language_php())),
    ".rs": ("rust", Language(tree_sitter_rust.language())),
    ".rb": ("ruby", Language(tree_sitter_ruby.language())),
}
SUFFIXES = frozenset(_GRAMMARS)
# código de verdade fica muito abaixo disto
MAX_DEPTH = 300
# nome maior que isto não é de um módulo de verdade
MAX_NAME = 500


def parse(suffix: str, text: str) -> ParsedFile | None:
    grammar = _GRAMMARS.get(suffix)
    if grammar is None:
        return None

    family, language = grammar
    tree = Parser(language).parse(text.encode("utf-8"))
    parsed = ParsedFile(family)
    reader = _READERS[suffix]
    reader(tree.root_node, parsed)
    return parsed


def _walk(root: Node) -> Iterator[tuple[Node, list[str], str]]:
    """Cada nó, com os tipos dos que o contêm e o campo que ele ocupa no pai.

    Anda com o cursor porque Node.parent desce a árvore desde a raiz a cada chamada:
    num arquivo muito aninhado isso travava o servidor.
    """
    cursor = root.walk()
    ancestors: list[str] = []
    while True:
        node = cursor.node
        yield node, ancestors, cursor.field_name or ""

        if len(ancestors) < MAX_DEPTH and cursor.goto_first_child():
            ancestors.append(node.type)
            continue
        while not cursor.goto_next_sibling():
            if not cursor.goto_parent():
                return
            ancestors.pop()


def _text(node: Node | None) -> str:
    return "" if node is None else node.text.decode("utf-8", errors="replace")


def _child(node: Node, *types: str) -> Node | None:
    return next((c for c in node.named_children if c.type in types), None)


# Go

_GO_DECLARATIONS = frozenset(
    {"function_declaration", "type_spec", "type_alias", "const_spec", "var_spec"}
)


GROUPS = ("_declaration", "_list")


def _go(root: Node, parsed: ParsedFile) -> None:
    packages: set[str] = set()
    for node, ancestors, field in _walk(root):
        kind = node.type
        if kind == "package_clause":
            parsed.package = _text(_child(node, "package_identifier"))
        elif kind == "import_spec":
            target = _text(node.child_by_field_name("path")).strip('"`')
            alias = _text(node.child_by_field_name("name"))
            parsed.imports.append(Import(target, alias))
            # os imports vêm antes do código: dá para saber o que é pacote
            packages.add(alias or target.rsplit("/", 1)[-1])
        elif kind == "method_declaration":
            parsed.members.add(_text(node.child_by_field_name("name")))
        elif kind == "call_expression":
            function = node.child_by_field_name("function")
            if function is not None and function.type == "selector_expression":
                # "log.Info()" é função de um pacote, não método de um valor
                if _text(function.child_by_field_name("operand")) not in packages:
                    parsed.calls.add(_text(function.child_by_field_name("field")))
            elif function is not None and function.type == "identifier":
                parsed.names.add(_text(function))
        elif kind in _GO_DECLARATIONS:
            # só o que está no nível do pacote pode ser usado por outro arquivo
            outside = [a for a in ancestors[1:] if not a.endswith(GROUPS)]
            if not outside:
                # "var A, B = 1, 2" tem vários nomes (e as vírgulas no mesmo campo)
                parsed.declares.update(
                    _text(name)
                    for name in node.children_by_field_name("name")
                    if name.is_named
                )
        elif kind == "selector_expression":
            operand = node.child_by_field_name("operand")
            if operand is not None and operand.type == "identifier":
                name = _text(node.child_by_field_name("field"))
                parsed.qualified.add((_text(operand), name))
        elif kind == "qualified_type":
            qualifier = _text(node.child_by_field_name("package"))
            parsed.qualified.add((qualifier, _text(node.child_by_field_name("name"))))
        elif (
            kind == "type_identifier"
            and field != "name"
            and ancestors[-1] != "qualified_type"
        ):
            parsed.names.add(_text(node))


# C#

_CS_TYPES = frozenset(
    {
        "class_declaration",
        "interface_declaration",
        "record_declaration",
        "struct_declaration",
        "enum_declaration",
        "delegate_declaration",
    }
)
_CS_NAMESPACES = frozenset(
    {"namespace_declaration", "file_scoped_namespace_declaration"}
)


def _csharp(root: Node, parsed: ParsedFile) -> None:
    # namespaces abertos no ponto atual: (profundidade, nome completo)
    scopes: list[tuple[int, str]] = []
    for node, ancestors, field in _walk(root):
        kind = node.type
        while scopes and scopes[-1][0] >= len(ancestors):
            scopes.pop()
        scope = scopes[-1][1] if scopes else ""
        if kind in _CS_NAMESPACES:
            name = _text(node.child_by_field_name("name"))
            name = f"{scope}.{name}" if scope else name
            if len(name) <= MAX_NAME:
                parsed.namespaces.add(name)
                # "namespace X;" vale para o resto do arquivo
                file_wide = kind == "file_scoped_namespace_declaration"
                scopes.append((-1 if file_wide else len(ancestors), name))
        elif kind == "using_directive":
            names = [
                c
                for c in node.named_children
                if c.type in ("identifier", "qualified_name")
            ]
            if not names:
                continue
            alias = _text(node.child_by_field_name("name"))
            # "global using" vale para o projeto inteiro
            if any(c.type == "global" for c in node.children):
                alias = "global"
            is_alias = alias not in ("", "global")
            parsed.imports.append(
                Import(_text(names[-1]), alias, wildcard=not is_alias)
            )
        # tipo dentro de outro ("Create.Command") só se alcança pelo de fora
        elif kind in _CS_TYPES and not _CS_TYPES.intersection(ancestors):
            name = _text(node.child_by_field_name("name"))
            parsed.declares.add(f"{scope}.{name}" if scope else name)
        elif kind == "method_declaration" and _is_extension(node):
            parsed.members.add(_text(node.child_by_field_name("name")))
        elif kind == "invocation_expression":
            function = node.child_by_field_name("function")
            if function is not None and function.type in (
                "member_access_expression",
                "member_binding_expression",
            ):
                name = function.child_by_field_name("name")
                if name is not None and name.type == "generic_name":
                    name = _child(name, "identifier")
                parsed.calls.add(_text(name))
        elif kind == "identifier" and _is_cs_reference(ancestors, field):
            parsed.names.add(_text(node))
        elif kind == "generic_name":
            parsed.names.add(_text(_child(node, "identifier")))


def _is_extension(node: Node) -> bool:
    parameters = node.child_by_field_name("parameters")
    first = None if parameters is None else _child(parameters, "parameter")
    return first is not None and any(_text(c) == "this" for c in first.children)


def _is_cs_reference(ancestors: list[str], field: str) -> bool:
    parent = ancestors[-1] if ancestors else ""
    if parent in ("", "using_directive", "qualified_name"):
        return False
    # o nome do que está sendo declarado, ou o membro depois do ponto, não é um tipo
    if parent == "member_access_expression":
        return field == "expression"
    if parent.endswith("_declaration") and field == "name":
        return False
    return parent not in _CS_NAMESPACES


# Java e Kotlin dividem os mesmos pacotes

_JAVA_TYPES = frozenset(
    {
        "class_declaration",
        "interface_declaration",
        "enum_declaration",
        "record_declaration",
        "annotation_type_declaration",
    }
)


def _java(root: Node, parsed: ParsedFile) -> None:
    for node, ancestors, field in _walk(root):
        kind = node.type
        if kind == "package_declaration":
            parsed.package = _text(_child(node, "scoped_identifier", "identifier"))
        elif kind == "import_declaration":
            name = _text(_child(node, "scoped_identifier", "identifier"))
            # "import static a.B.*" traz os membros de B: a ligação é com B
            static = any(c.type == "static" for c in node.children)
            wildcard = not static and _child(node, "asterisk") is not None
            parsed.imports.append(Import(name, wildcard=wildcard))
        elif kind in _JAVA_TYPES and not _JAVA_TYPES.intersection(ancestors):
            parsed.declares.add(_text(node.child_by_field_name("name")))
        elif (
            kind == "type_identifier"
            or kind == "identifier"
            and (field == "object" or ancestors[-1].endswith("annotation"))
        ):
            parsed.names.add(_text(node))


def _kotlin(root: Node, parsed: ParsedFile) -> None:
    for node, ancestors, _ in _walk(root):
        kind = node.type
        if kind == "package_header":
            parsed.package = _text(_child(node, "qualified_identifier", "identifier"))
        elif kind == "import":
            parts = node.named_children
            if not parts:
                continue
            alias = _text(parts[1]) if len(parts) > 1 else ""
            wildcard = any(c.type == "*" for c in node.children)
            parsed.imports.append(Import(_text(parts[0]), alias, wildcard))
        elif kind in ("class_declaration", "object_declaration", "type_alias"):
            name = node.child_by_field_name("name") or _child(node, "identifier")
            parsed.declares.add(_text(name))
        elif kind == "function_declaration" and ancestors[-1] == "source_file":
            parsed.declares.add(_text(node.child_by_field_name("name")))
        elif kind == "property_declaration" and ancestors[-1] == "source_file":
            for child in node.named_children:
                if child.type == "variable_declaration":
                    parsed.declares.add(_text(_child(child, "identifier")))
                elif child.type == "multi_variable_declaration":
                    for item in child.named_children:
                        parsed.declares.add(_text(_child(item, "identifier")))
        elif kind == "identifier" and ancestors[-1] in (
            "user_type",
            "call_expression",
            "navigation_expression",
        ):
            parsed.names.add(_text(node))


# PHP

_PHP_TYPES = frozenset(
    {
        "class_declaration",
        "interface_declaration",
        "trait_declaration",
        "enum_declaration",
    }
)


_PHP_NOT_TYPES = frozenset(
    {
        "qualified_name",
        "namespace_name",
        "variable_name",
        "method_declaration",
        "function_definition",
    }
)
_PHP_INCLUDES = frozenset(
    {
        "require_expression",
        "require_once_expression",
        "include_expression",
        "include_once_expression",
    }
)


_PHP_ROUTE = re.compile(r"^\\?((?:\w+\\)*\w+Controller)(?:@\w+)?$")


# um trecho só antes das aspas: vários "\s*" seguidos custariam tempo cúbico
_PHP_PATH = re.compile(r"^(?:require|include)(?:_once)?([^'\"]*)['\"]([^'\"]*)['\"]")
_PHP_HERE = re.compile(r"^((?:dirname\()*)(__DIR__|__FILE__)(?:,(\d))?\)*\.$")


def _php_include(expression: str) -> tuple[str, str] | None:
    """(tipo, caminho) de um require, conforme o que vem antes do texto.

    "file": texto solto. "dir": a partir da pasta do arquivo, com certeza.
    "suffix": começa numa variável ou constante de valor desconhecido.
    """
    found = _PHP_PATH.match(expression)
    if not found:
        return None
    before, path = "".join(found[1].split()).removeprefix("("), found[2]
    before = before.replace("DIRECTORY_SEPARATOR.", "")
    if not before:
        return "file", path

    here = _PHP_HERE.match(before)
    if not here or (here[2] == "__FILE__" and not here[1]):
        return "suffix", path
    levels = here[1].count("dirname(") + (int(here[3]) - 1 if here[3] else 0)
    if here[2] == "__FILE__":
        levels -= 1  # o primeiro dirname só leva à pasta atual
    return "dir", "../" * levels + path.lstrip("/")


def _dotted(name: str) -> str:
    return name.strip().lstrip("\\").replace("\\", ".")


def _php(root: Node, parsed: ParsedFile) -> None:
    for node, ancestors, field in _walk(root):
        kind = node.type
        parent = ancestors[-1] if ancestors else ""
        if "namespace_use_declaration" in ancestors:
            continue
        if kind == "namespace_use_declaration":
            _php_use(node, parsed)
        elif kind == "namespace_definition":
            parsed.package = _dotted(_text(node.child_by_field_name("name")))
        elif kind in _PHP_TYPES:
            parsed.declares.add(_text(node.child_by_field_name("name")))
        elif kind == "qualified_name" and parent != "namespace_definition":
            parsed.qualified.add(("", _dotted(_text(node))))
        elif kind == "name" and parent not in _PHP_NOT_TYPES:
            if not (parent in _PHP_TYPES and field == "name"):
                parsed.names.add(_text(node))
        elif kind == "string_content":
            # rota do Laravel escrita como texto: 'ArticleController@index'
            found = _PHP_ROUTE.match(_text(node)[:MAX_NAME])
            if found:
                parsed.qualified.add(("route", _dotted(found[1])))
        elif kind in _PHP_INCLUDES and (
            include := _php_include(_text(node)[:MAX_NAME])
        ):
            parsed.qualified.add(include)


def _php_use(node: Node, parsed: ParsedFile) -> None:
    group = node.child_by_field_name("body")
    prefix = "" if group is None else _dotted(_text(_child(node, "namespace_name")))
    holder = node if group is None else group

    for clause in holder.named_children:
        if clause.type != "namespace_use_clause":
            continue
        target = _child(clause, "qualified_name", "name")
        name = _dotted(_text(target))
        if prefix:
            name = f"{prefix}.{name}"
        alias = _text(clause.child_by_field_name("alias"))
        parsed.imports.append(Import(name, alias))


# Rust


def _rust(root: Node, parsed: ParsedFile) -> None:
    # "#[cfg(test)] mod tests" mora dentro do arquivo: o que ele usa não conta
    test_depth: int | None = None
    # profundidade do atributo que marcou o próximo item como teste
    marked_at: int | None = None

    for node, ancestors, _ in _walk(root):
        kind = node.type
        depth = len(ancestors)
        if test_depth is not None:
            if depth > test_depth:
                continue
            test_depth = None

        if kind == "attribute_item":
            if _text(node) in ("#[cfg(test)]", "#[test]"):
                marked_at = depth
            continue
        if marked_at is not None:
            # os filhos do próprio atributo vêm antes do item marcado
            if depth > marked_at:
                continue
            if kind not in ("line_comment", "block_comment"):
                marked_at, test_depth = None, depth
                continue

        if kind == "mod_item" and node.child_by_field_name("body") is None:
            name = _text(node.child_by_field_name("name"))
            parsed.imports.append(Import(name, "mod"))
        elif kind in _RUST_ITEMS:
            parsed.declares.add(_text(node.child_by_field_name("name")))
        elif kind == "extern_crate_declaration":
            name = _text(node.child_by_field_name("name"))
            alias = _text(node.child_by_field_name("alias")) or name
            parsed.imports.append(
                Import(name, names=((alias, ""),), exported=_is_public(node))
            )
        elif kind == "use_declaration":
            public = _is_public(node)
            for path, name in _rust_use(node.child_by_field_name("argument"), ""):
                last = path.rsplit(".", 1)[-1]
                parsed.imports.append(
                    Import(
                        path,
                        wildcard=name == "*",
                        names=() if name == "*" else ((name or last, last),),
                        exported=public,
                    )
                )
        elif (
            kind in ("scoped_identifier", "scoped_type_identifier")
            and ancestors[-1] not in _RUST_PATH_PARENTS
        ):
            parsed.qualified.add(("", _text(node).replace("::", ".")))


def _is_public(node: Node) -> bool:
    return _child(node, "visibility_modifier") is not None


_RUST_ITEMS = frozenset(
    {
        "struct_item",
        "enum_item",
        "trait_item",
        "function_item",
        "type_item",
        "const_item",
        "static_item",
        "macro_definition",
    }
)
_RUST_PATH_PARENTS = frozenset(
    {
        "scoped_identifier",
        "scoped_type_identifier",
        "use_declaration",
        "use_list",
        "scoped_use_list",
        "use_as_clause",
        "use_wildcard",
    }
)


def _rust_use(
    node: Node | None, prefix: str, depth: int = 0
) -> Iterator[tuple[str, str]]:
    """Abre "a::{b, c::d}" em (caminho, apelido); apelido "*" é o "use a::*"."""
    if node is None or depth > 20 or len(prefix) > MAX_NAME:
        return

    if node.type == "scoped_use_list":
        path = _text(node.child_by_field_name("path")).replace("::", ".")
        inner = ".".join(p for p in (prefix, path) if p)
        yield from _rust_use(node.child_by_field_name("list"), inner, depth + 1)
    elif node.type == "use_list":
        for child in node.named_children:
            yield from _rust_use(child, prefix, depth + 1)
    elif node.type == "use_as_clause":
        alias = _text(node.child_by_field_name("alias"))
        for path, _ in _rust_use(node.child_by_field_name("path"), prefix, depth + 1):
            yield path, alias
    else:
        written = _text(node).replace("::", ".")
        path = written.removesuffix("*").rstrip(".")
        joined = ".".join(p for p in (prefix, path) if p and p != "self")
        yield joined, "*" if written.endswith("*") else ""


# Ruby

_RAILS_LINKS = frozenset(
    {"belongs_to", "has_one", "has_many", "has_and_belongs_to_many"}
)


def _ruby(root: Node, parsed: ParsedFile) -> None:
    # módulos e classes abertos no ponto atual: (profundidade, nome completo)
    scopes: list[tuple[int, str]] = []
    skip_depth: int | None = None

    for node, ancestors, field in _walk(root):
        depth = len(ancestors)
        if skip_depth is not None:
            if depth > skip_depth:
                continue
            skip_depth = None
        while scopes and scopes[-1][0] >= depth:
            scopes.pop()
        scope = scopes[-1][1] if scopes else ""
        kind = node.type

        if kind in ("class", "module") and node.is_named:
            name = _text(node.child_by_field_name("name")).replace("::", ".")
            name = f"{scope}.{name}" if scope else name
            body = node.child_by_field_name("body")
            # "module App" que só agrupa outras classes aparece em muitos arquivos
            only_groups = body is not None and all(
                c.type in ("class", "module", "comment") for c in body.named_children
            )
            if not (kind == "module" and only_groups):
                parsed.declares.add(name)
            if name.count(".") < 20 and len(name) <= MAX_NAME:
                scopes.append((depth, name))
        elif kind in ("constant", "scope_resolution"):
            parent = ancestors[-1] if ancestors else ""
            # o nome que está sendo declarado não é um uso
            if not (field == "name" and parent in ("class", "module")):
                parsed.qualified.add((scope, _text(node).replace("::", ".")))
            if kind == "scope_resolution":
                skip_depth = depth
        elif kind == "call":
            _ruby_call(node, scope, parsed)


def _ruby_call(node: Node, scope: str, parsed: ParsedFile) -> None:
    method = _text(node.child_by_field_name("method"))
    arguments = node.child_by_field_name("arguments")
    if arguments is None or not arguments.named_children:
        return
    if method in _RAILS_ROUTES:
        _rails_route(method, arguments, parsed)
        return

    first = arguments.named_children[0]
    if method in ("require", "require_relative") and first.type == "string":
        content = _text(_child(first, "string_content"))
        parsed.imports.append(Import(content, method))
    elif method in _RAILS_LINKS and first.type == "simple_symbol":
        # "has_many :comments" liga o modelo a Comment
        word = _text(first).lstrip(":")
        if method.endswith("many"):
            word = _singular(word)
        name = "".join(part.capitalize() for part in word.split("_"))
        parsed.qualified.add((scope, name))


_RAILS_ROUTES = frozenset(
    {"resources", "resource", "get", "post", "put", "patch", "delete", "root", "match"}
)
_RAILS_ACTION = re.compile(r"^((?:\w+/)*\w+)#\w+$")


def _rails_route(method: str, arguments: Node, parsed: ParsedFile) -> None:
    """Rota do Rails -> nome do controller. Só vale dentro de um routes.rb."""
    controllers = []
    if method in ("resources", "resource"):
        for argument in arguments.named_children:
            if argument.type == "simple_symbol":
                word = _text(argument).lstrip(":")
                # "resource :user" é atendido por UsersController
                controllers.append(_plural(word) if method == "resource" else word)
    else:
        for node, _, _ in islice(_walk(arguments), 40):
            if node.type == "string_content":
                found = _RAILS_ACTION.match(_text(node)[:MAX_NAME])
                if found:
                    controllers.append(found[1])

    for name in controllers:
        parsed.imports.append(Import(f"{name}_controller.rb", "route"))


def _plural(word: str) -> str:
    if word.endswith("y") and word[-2:-1] not in "aeiou":
        return word[:-1] + "ies"
    if word.endswith(("s", "x", "ch", "sh")):
        return word + "es"
    return word + "s"


def _singular(word: str) -> str:
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("ses", "xes")):
        return word[:-2]
    return word.removesuffix("s")


# JavaScript e TypeScript

_JS_DECLARATIONS = frozenset(
    {
        "function_declaration",
        "generator_function_declaration",
        "class_declaration",
        "abstract_class_declaration",
        "interface_declaration",
        "type_alias_declaration",
        "enum_declaration",
    }
)


def _javascript(root: Node, parsed: ParsedFile) -> None:
    # nome local -> (módulo, nome na origem), para "import x; export { x }"
    imported: dict[str, tuple[str, str]] = {}
    exported_locals: list[tuple[str, str]] = []

    for node, ancestors, _ in _walk(root):
        kind = node.type
        if kind == "import_statement":
            _js_import(node, parsed, imported)
        elif kind == "export_statement":
            _js_export(node, parsed, exported_locals)
        elif kind == "call_expression":
            function = node.child_by_field_name("function")
            if function is None or (
                function.type != "import" and _text(function) != "require"
            ):
                continue
            arguments = node.child_by_field_name("arguments")
            first = None if arguments is None else _child(arguments, "string")
            if first is not None:
                parsed.imports.append(Import(_js_string(first), wildcard=True))
        elif kind in _JS_DECLARATIONS or kind == "variable_declarator":
            top = [a for a in ancestors[1:] if not a.endswith("_declaration")]
            if top in ([], ["export_statement"]):
                parsed.declares.add(_text(node.child_by_field_name("name")))

    for name, original in exported_locals:
        if original in imported:
            module, source = imported[original]
            parsed.imports.append(
                Import(module, names=((name, source),), exported=True)
            )
        else:
            parsed.declares.add(name)


def _js_string(node: Node) -> str:
    return _text(node).strip("\"'`")


def _js_import(
    node: Node, parsed: ParsedFile, imported: dict[str, tuple[str, str]]
) -> None:
    source = node.child_by_field_name("source")
    if source is None:
        # "import b = require('./b')", do TypeScript
        required = _child(node, "import_require_clause")
        text = None if required is None else _child(required, "string")
        if text is not None:
            parsed.imports.append(Import(_js_string(text), wildcard=True))
        return
    module = _js_string(source)
    clause = _child(node, "import_clause")
    names: list[tuple[str, str]] = []
    whole = clause is None

    for part in [] if clause is None else clause.named_children:
        if part.type == "identifier":
            names.append((_text(part), "default"))
        elif part.type == "namespace_import":
            whole = True
        elif part.type == "named_imports":
            for item in part.named_children:
                if item.type != "import_specifier":
                    continue
                original = _text(item.child_by_field_name("name"))
                local = _text(item.child_by_field_name("alias")) or original
                names.append((local, original))

    for local, original in names:
        imported[local] = (module, original)
    parsed.imports.append(Import(module, wildcard=whole, names=tuple(names)))


def _js_export(
    node: Node, parsed: ParsedFile, exported_locals: list[tuple[str, str]]
) -> None:
    source = node.child_by_field_name("source")
    clause = _child(node, "export_clause")
    pairs = []
    for item in [] if clause is None else clause.named_children:
        if item.type == "export_specifier":
            original = _text(item.child_by_field_name("name"))
            alias = _text(item.child_by_field_name("alias"))
            pairs.append((alias or original, original))

    if source is not None:
        parsed.imports.append(
            Import(
                _js_string(source),
                wildcard=clause is None,
                names=tuple(pairs),
                exported=True,
            )
        )
        return
    exported_locals.extend(pairs)
    if any(c.type == "default" for c in node.children):
        parsed.declares.add("default")


# Dart

_DART_TYPES = frozenset(
    {
        "class_definition",
        "mixin_declaration",
        "enum_declaration",
        "extension_declaration",
        "extension_type_declaration",
        "type_alias",
        "function_signature",
    }
)


def _dart(root: Node, parsed: ParsedFile) -> None:
    for node, ancestors, _ in _walk(root):
        kind = node.type
        if kind in ("library_import", "library_export", "part_directive"):
            uri = next(
                (n for n, _, _ in islice(_walk(node), 30) if n.type == "uri"), None
            )
            if uri is not None:
                role = {"library_import": "", "library_export": "export"}
                parsed.imports.append(
                    Import(
                        _js_string(uri),
                        role.get(kind, "part"),
                        exported=kind != "library_import",
                    )
                )
        elif kind in _DART_TYPES:
            if kind == "function_signature" and ancestors[-1] != "program":
                continue
            name = node.child_by_field_name("name") or _child(
                node, "identifier", "type_identifier"
            )
            parsed.declares.add(_text(name))
        elif kind == "getter_signature" and ancestors[-1] == "program":
            parsed.declares.add(_text(node.child_by_field_name("name")))
        elif kind in _DART_VARIABLES and ancestors == ["program"]:
            # variável solta no arquivo, como "final appLogic = AppLogic();"
            for item in node.named_children:
                name = _child(item, "identifier")
                parsed.declares.add(_text(name))
        elif (
            kind == "type_identifier"
            or kind == "identifier"
            and ancestors[-1] not in _DART_NOT_USES
        ):
            parsed.names.add(_text(node))


_DART_VARIABLES = frozenset(
    {"static_final_declaration_list", "initialized_identifier_list"}
)
# o nome depois do ponto é um membro, não algo importado
_DART_NOT_USES = frozenset(
    {
        "unconditional_assignable_selector",
        "conditional_assignable_selector",
        "formal_parameter",
        "label",
    }
)


# Swift


def _swift(root: Node, parsed: ParsedFile) -> None:
    # "struct Tags" dentro de outro tipo esconde o "Tags" de fora
    nested: set[str] = set()
    for node, ancestors, field in _walk(root):
        kind = node.type
        if kind == "import_declaration":
            parsed.imports.append(
                Import(_text(_child(node, "identifier")).split(".")[0])
            )
        elif kind in ("class_declaration", "protocol_declaration"):
            name = node.child_by_field_name("name")
            # extensão não declara o tipo; tipo aninhado só se usa pelo de fora
            extension = any(c.type == "extension" for c in node.children)
            if not extension and ancestors == ["source_file"]:
                parsed.declares.add(_text(name))
            elif not extension:
                nested.add(_text(name))
        elif kind == "typealias_declaration" and ancestors == ["source_file"]:
            parsed.declares.add(_text(node.child_by_field_name("name")))
        elif kind == "type_identifier":
            if field != "name":
                parsed.names.add(_text(node))
        elif (
            kind == "simple_identifier"
            and _text(node)[:1].isupper()
            and ancestors[-1] in ("call_expression", "navigation_expression")
        ):
            parsed.names.add(_text(node))
    parsed.names -= nested


_READERS = {
    ".ts": _javascript,
    ".tsx": _javascript,
    ".js": _javascript,
    ".jsx": _javascript,
    ".dart": _dart,
    ".swift": _swift,
    ".go": _go,
    ".cs": _csharp,
    ".java": _java,
    ".kt": _kotlin,
    ".php": _php,
    ".rs": _rust,
    ".rb": _ruby,
}
