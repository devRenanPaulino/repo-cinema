"""Monta o mapa do projeto e entrega o conteúdo dos arquivos, com linhas numeradas."""

from collections import Counter
from dataclasses import dataclass
from pathlib import PurePosixPath

from repo_cinema.domain import file_rules
from repo_cinema.infra import file_system
from repo_cinema.services.repository import Project, get_project

MAX_FILES = 20_000
MAX_FILE_BYTES = 2_000_000
PAGE_SIZE = 200
# mantém cada resposta dentro do que uma LLM aceita de uma tool
MAX_CHARS_PER_READ = 60_000


@dataclass(frozen=True)
class SourceFile:
    path: str
    language: str
    role: file_rules.Role
    # None quando o arquivo é grande demais para ser lido
    lines: int | None


@dataclass(frozen=True)
class Inventory:
    files: dict[str, SourceFile]
    truncated: bool
    # nomes dos arquivos que ficaram de fora por poderem guardar segredos
    hidden: tuple[str, ...] = ()


def map_repository(project_id: str, folder: str = "", offset: int = 0) -> dict:
    project = get_project(project_id)

    if offset < 0:
        raise ValueError("offset não pode ser negativo.")

    inventory = inventory_of(project)
    prefix = normalize_path(folder)
    prefix = f"{prefix}/" if prefix else ""

    files = [f for f in inventory.files.values() if f.path.startswith(prefix)]
    if prefix and not files:
        raise ValueError(f"Pasta não encontrada: {folder}")

    # primeiro o que mais importa; no empate, o que está mais perto da raiz
    files.sort(key=lambda f: (f.role, f.path.count("/"), f.path))

    languages: dict[str, dict[str, int]] = {}
    folders: Counter[str] = Counter()
    for file in files:
        total = languages.setdefault(file.language, {"files": 0, "lines": 0})
        total["files"] += 1
        total["lines"] += file.lines or 0

        rest = file.path.removeprefix(prefix)
        if "/" in rest:
            folders[prefix + rest.split("/")[0]] += 1

    page = files[offset : offset + PAGE_SIZE]
    next_offset = offset + len(page)

    return {
        "project_id": project.project_id,
        "name": project.name,
        "folder": prefix.rstrip("/"),
        "total_files": len(files),
        "total_lines": sum(f.lines or 0 for f in files),
        "important_files": sum(f.role in file_rules.IMPORTANT_ROLES for f in files),
        "languages": languages,
        "folders": dict(sorted(folders.items())),
        "files": [
            {
                "path": f.path,
                "role": f.role.name.lower(),
                "lines": f.lines,
            }
            for f in page
        ],
        "next_offset": next_offset if next_offset < len(files) else None,
        "truncated": inventory.truncated,
        # existem no repositório, mas o conteúdo nunca é entregue
        "hidden_for_security": list(inventory.hidden[:30]),
    }


def read_file(
    project_id: str,
    path: str,
    start_line: int = 1,
    end_line: int | None = None,
) -> dict:
    relative, text = load_text(project_id, path)
    lines = split_lines(text)

    if start_line < 1 or (end_line is not None and end_line < start_line):
        raise ValueError("Intervalo de linhas inválido.")
    if start_line > max(len(lines), 1):
        raise ValueError(f"O arquivo tem {len(lines)} linhas.")

    last = len(lines) if end_line is None else min(end_line, len(lines))
    numbered: list[str] = []
    cut_lines: list[int] = []
    size = 0

    for number in range(start_line, last + 1):
        row = f"{number}| {lines[number - 1]}"

        if size + len(row) > MAX_CHARS_PER_READ:
            if numbered:
                break
            # uma única linha maior que o limite (arquivo minificado)
            row = row[:MAX_CHARS_PER_READ]
            cut_lines.append(number)

        numbered.append(row)
        size += len(row) + 1

    returned_until = start_line + len(numbered) - 1
    _mark_as_read(project_id, relative, range(start_line, returned_until + 1))

    return {
        "path": relative,
        "total_lines": len(lines),
        "start_line": start_line if numbered else 0,
        "end_line": returned_until if numbered else 0,
        "content": "\n".join(numbered),
        "next_start_line": returned_until + 1 if returned_until < last else None,
        "cut_lines": cut_lines,
    }


def _mark_as_read(project_id: str, path: str, numbers: range) -> None:
    # o validador só aceita como prova o que foi lido
    read = get_project(project_id).cache.setdefault("read", {})
    read.setdefault(path, set()).update(numbers)


def load_text(project_id: str, path: str) -> tuple[str, str]:
    """Caminho normalizado e conteúdo de um arquivo que está no mapa."""
    project = get_project(project_id)
    relative = normalize_path(path)

    # só lê o que está no mapa: assim "../", caminhos absolutos e segredos
    # são recusados sem precisar tratar cada truque
    source = inventory_of(project).files.get(relative)
    if source is None:
        raise ValueError(
            f"Arquivo fora do mapa: {path}. Use um caminho devolvido por "
            "map_repository."
        )

    text = None
    if source.lines is not None:
        text = file_system.read_text(project.path / relative, MAX_FILE_BYTES)
    if text is None:
        raise ValueError(f"Arquivo grande demais para leitura: {path}")

    return relative, text


def inventory_of(project: Project) -> Inventory:
    # guardado no próprio projeto: fechar o projeto descarta o mapa em qualquer caminho
    cached = project.cache.get("inventory")
    if cached is not None:
        return cached

    files: dict[str, SourceFile] = {}
    truncated = False
    hidden: list[str] = []

    for path in file_system.walk_files(project.path, file_rules.is_ignored_dir):
        if file_rules.is_secret(path):
            hidden.append(path.as_posix())
        if not file_rules.should_include(path):
            continue

        if len(files) == MAX_FILES:
            truncated = True
            break

        try:
            source = _describe(project, path)
        except OSError:
            continue  # um arquivo ilegível não pode derrubar o mapa inteiro
        if source is not None:
            files[source.path] = source

    inventory = Inventory(files=files, truncated=truncated, hidden=tuple(hidden))
    project.cache["inventory"] = inventory
    return inventory


def _describe(project: Project, path: PurePosixPath) -> SourceFile | None:
    full_path = project.path / path
    lines = None

    if full_path.stat().st_size <= MAX_FILE_BYTES:
        text = file_system.read_text(full_path, MAX_FILE_BYTES)
        if text is None:
            return None  # binário
        lines = len(split_lines(text))

    return SourceFile(
        path=path.as_posix(),
        language=file_rules.language_of(path),
        role=file_rules.role_of(path),
        lines=lines,
    )


def split_lines(text: str) -> list[str]:
    # str.splitlines() quebraria em caracteres que os editores não contam
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")

    if lines[-1] == "":
        lines.pop()

    return lines


def normalize_path(path: str) -> str:
    # PurePosixPath resolve "./" e "src//x"; "." vira a raiz
    cleaned = PurePosixPath(path.strip().replace("\\", "/")).as_posix()
    return "" if cleaned == "." else cleaned.strip("/")
