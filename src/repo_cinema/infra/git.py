import os
import re
import subprocess
from pathlib import Path


class GitError(Exception):
    """Erro levantado quando uma operação do Git falha ou excede o tempo limite."""


def clone_repository(url: str, destination: Path, timeout: int = 120) -> None:
    command = [
        "git",
        "-c",
        "core.symlinks=false",
        # no Windows, sem isto o clone de pastas muito fundas falha
        "-c",
        "core.longpaths=true",
        "clone",
        "--depth",
        "1",
        "--",
        url,
        str(destination),
    ]

    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_LFS_SKIP_SMUDGE": "1",
    }

    try:
        result = subprocess.run(
            command,
            env=env,
            # o stdin do servidor é o canal do MCP: o git não pode herdar
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as error:
        raise GitError(f"Tempo limite de {timeout}s excedido ao clonar.") from error
    except FileNotFoundError as error:
        raise GitError("Git não encontrado. Instale o Git e tente de novo.") from error

    if result.returncode != 0:
        raise GitError(
            result.stderr.strip() or "Falha desconhecida ao executar git clone."
        )


def head_commit(repository: Path) -> str:
    """Commit clonado, lido dos arquivos do Git, ou "HEAD" se não der para saber.

    Não executa o Git: a configuração do clone poderia mandar rodar outro programa.
    """
    folder = repository / ".git"
    try:
        head = (folder / "HEAD").read_text(encoding="utf-8").strip()
        if head.startswith("ref: "):
            name = head.removeprefix("ref: ")
            loose = folder / name
            if loose.is_file():
                head = loose.read_text(encoding="utf-8").strip()
            else:
                packed = (folder / "packed-refs").read_text(encoding="utf-8")
                rows = [row.split(" ", 1) for row in packed.splitlines() if " " in row]
                head = next((sha for sha, ref in rows if ref == name), "")
    except (OSError, UnicodeDecodeError):
        return "HEAD"
    return head if re.fullmatch(r"[0-9a-f]{40,64}", head) else "HEAD"
