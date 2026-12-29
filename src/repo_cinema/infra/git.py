import os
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
