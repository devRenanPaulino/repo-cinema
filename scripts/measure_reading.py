"""Mede a leitura de imports contra o conjunto de referência em tests/golden.

uv run python scripts/measure_reading.py [pasta-de-cache]

Clona cada repositório no commit anotado (só na primeira vez) e diz quantas das
ligações conferidas à mão o motor encontrou. Não executa código dos repositórios.
"""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from repo_cinema.services import dependencies, repository

GOLDEN = Path(__file__).parent.parent / "tests" / "golden" / "repositories.json"


def fetch(entry: dict, cache: Path) -> Path:
    folder = cache / entry["name"]
    if not folder.is_dir():
        git = ["git", "-C", str(folder), "-c", "core.symlinks=false"]
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
        subprocess.run(
            [*git, "fetch", "-q", "--depth", "1", entry["url"], entry["commit"]],
            check=True,
        )
        subprocess.run([*git, "checkout", "-q", "FETCH_HEAD"], check=True)
    return folder


def main() -> None:
    default = Path(tempfile.gettempdir()) / "repo-cinema-golden"
    cache = Path(sys.argv[1]) if len(sys.argv) > 1 else default
    cache.mkdir(parents=True, exist_ok=True)

    found_total = expected_total = 0
    for entry in json.loads(GOLDEN.read_text(encoding="utf-8"))["repositories"]:
        project = repository.Project(
            project_id=entry["name"],
            name=entry["name"],
            slug=entry["name"],
            path=fetch(entry, cache),
        )
        started = time.monotonic()
        graph = dependencies.graph_of(project)
        seconds = time.monotonic() - started

        missing = [(a, b) for a, b in entry["expected"] if b not in graph.get(a, ())]
        found = len(entry["expected"]) - len(missing)
        found_total += found
        expected_total += len(entry["expected"])
        edges = sum(len(targets) for targets in graph.values())
        print(
            f"{entry['language']:<11}{entry['name']:<32}{found:>3}/"
            f"{len(entry['expected']):<3} ligações no total: {edges:<6}{seconds:.1f} s"
        )
        if "-v" in sys.argv:
            for source, target in missing:
                print(f"    faltou {source} -> {target}")

    print(f"encontradas {found_total} de {expected_total}")


if __name__ == "__main__":
    main()
