"""Grava o que o usuário leva embora, fora da pasta temporária do clone."""

import contextlib
import os
from pathlib import Path


def output_dir(name: str) -> Path:
    root = os.getenv("REPO_CINEMA_OUTPUT", "").strip()
    base = Path(root).expanduser() if root else Path.home() / "repo-cinema-output"
    # o Windows ignora ponto no fim do nome; no começo, a pasta fica escondida
    return base.resolve() / (name.strip(".") or "projeto")


def save(name: str, filename: str, content: str) -> Path:
    folder = output_dir(name)
    folder.mkdir(parents=True, exist_ok=True)

    path = folder / filename
    # grava ao lado e troca de uma vez: uma falha no meio não deixa arquivo cortado
    partial = folder / f"{filename}.parcial"
    try:
        partial.write_text(content, encoding="utf-8", newline="\n")
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
    return path


def remove(name: str, *filenames: str) -> None:
    """Apaga arquivos intermediários gravados por nós, sem falhar por causa deles."""
    for filename in filenames:
        with contextlib.suppress(OSError):
            (output_dir(name) / filename).unlink(missing_ok=True)
