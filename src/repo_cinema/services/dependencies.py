"""Quem importa quem, arquivo a arquivo, dentro de um repositório aberto."""

from pathlib import PurePosixPath

from repo_cinema.domain import facts, file_rules, import_graph, js_modules
from repo_cinema.domain.source_file import ParsedFile
from repo_cinema.infra import file_system, import_parser
from repo_cinema.services import mapping
from repo_cinema.services.repository import Project


def graph_of(project: Project) -> dict[str, set[str]]:
    cached = project.cache.get("graph")
    if cached is not None:
        return cached

    inventory = mapping.inventory_of(project)
    # só o Python é guardado em texto, porque é relido; o resto é lido e descartado
    python: dict[str, str] = {}
    parsed: dict[str, ParsedFile] = {}

    def read(path: str) -> str | None:
        source = inventory.files.get(path)
        if source is None or source.lines is None:
            return None
        text = file_system.read_text(project.path / path, mapping.MAX_FILE_BYTES)
        return None if text is None else "\n".join(mapping.split_lines(text))

    configs: dict[str, dict] = {}
    packages: dict[str, tuple[str, dict[str, str], list]] = {}
    go_modules: dict[str, str] = {}
    crates: dict[str, str] = {}
    dart_packages: dict[str, str] = {}

    for path, source in sorted(inventory.files.items()):
        name = PurePosixPath(path).name.lower()
        folder = PurePosixPath(path).parent.as_posix()
        folder = "" if folder == "." else folder
        text = None
        if name in js_modules.CONFIG_NAMES or name.startswith("tsconfig."):
            if name.endswith(".json") and (text := read(path)) is not None:
                configs[path] = js_modules.load(text)
        elif name == "package.json" and (text := read(path)) is not None:
            entry = js_modules.package_entries(folder, js_modules.load(text))
            if entry:
                packages[entry[0]] = (folder, *entry[1:])
        elif name == "go.mod" and (text := read(path)) is not None:
            if module := facts.go_module(text):
                go_modules[module] = folder
        elif name == "pubspec.yaml" and (text := read(path)) is not None:
            if package := facts.dart_package(text):
                dart_packages[package] = folder
        elif name == "cargo.toml" and (text := read(path)) is not None:
            crates |= facts.rust_crates(folder, text, inventory.files)

        # testes não mostram a arquitetura do sistema
        if source.role == file_rules.Role.TEST:
            continue
        suffix = PurePosixPath(path).suffix.lower()
        supported = suffix == ".py" or suffix in import_parser.SUFFIXES
        if not supported or (text := read(path)) is None:
            continue
        if suffix == ".py":
            python[path] = text
        elif (found := import_parser.parse(suffix, text)) is not None:
            parsed[path] = found

    aliases = [
        alias
        for path in configs
        if PurePosixPath(path).name.lower() in js_modules.CONFIG_NAMES
        for alias in js_modules.aliases_of(path, configs)
    ]
    index = facts.FileIndex(inventory.files, aliases, packages)

    graph = facts.python_links(python, index)
    graph |= import_graph.resolve(
        parsed,
        go_modules,
        crates,
        lambda path, module: facts.javascript_target(path, module, index),
        dart_packages,
    )

    project.cache["graph"] = graph
    return graph
