"""Grava o que o usuário leva embora, fora da pasta temporária do clone."""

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
    path.write_text(content, encoding="utf-8", newline="\n")
    return path
