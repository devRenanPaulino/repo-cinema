import os
import shutil
import stat
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any


def create_workspace() -> Path:
    raw_path = tempfile.mkdtemp(prefix="repo-cinema-")
    return Path(raw_path)


def _on_rm_error(func: Callable[..., Any], path: str, exc: BaseException) -> None:
    os.chmod(path, stat.S_IWRITE)
    func(path)


def remove_workspace(path: Path) -> None:
    if path.exists():
        shutil.rmtree(path, onexc=_on_rm_error)
