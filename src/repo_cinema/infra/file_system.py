import os
from collections.abc import Callable, Iterator
from pathlib import Path, PurePosixPath


def walk_files(root: Path, skip_dir: Callable[[str], bool]) -> Iterator[PurePosixPath]:
    """Percorre a pasta e devolve caminhos relativos, sem seguir links."""
    for current, dirs, files in os.walk(root, followlinks=False):
        folder = Path(current)
        dirs[:] = sorted(
            name for name in dirs if not skip_dir(name) and not _is_link(folder / name)
        )

        for name in sorted(files):
            path = folder / name

            if not _is_link(path) and path.is_file():
                yield PurePosixPath(path.relative_to(root).as_posix())


def read_text(path: Path, max_bytes: int) -> str | None:
    """Lê o arquivo como texto. Devolve None se for binário ou grande demais."""
    with path.open("rb") as file:
        data = file.read(max_bytes + 1)

    if len(data) > max_bytes or b"\0" in data:
        return None

    return data.decode("utf-8-sig", errors="replace")


def read_bytes(root: Path, relative: str, max_bytes: int) -> bytes | None:
    """Lê um arquivo de dentro de root. None se sair dela ou for grande demais."""
    try:
        # resolve() segue links: um que aponte para fora é recusado aqui
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            return None
        return path.read_bytes() if path.stat().st_size <= max_bytes else None
    except (OSError, ValueError):
        return None


def _is_link(path: Path) -> bool:
    # um link pode apontar para fora da pasta do projeto
    return path.is_symlink() or path.is_junction()
