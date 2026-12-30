"""Mede a leitura de imports contra o conjunto de referência em tests/golden.

uv run python scripts/measure_reading.py [pasta-de-cache] [-v]

Clona cada repositório no commit anotado (só na primeira vez) e diz quantas das
ligações conferidas à mão o motor encontrou. Não executa código dos repositórios.
"""

import argparse
import json
import subprocess
import tempfile
import time
from pathlib import Path

from repo_cinema.services import dependencies, repository

GOLDEN = Path(__file__).parent.parent / "tests" / "golden" / "repositories.json"


def fetch(entry: dict, cache: Path) -> Path:
    folder = cache / entry["name"]
    if folder.is_dir():
        return folder
    # clona ao lado e só dá o nome definitivo no fim: um download que falha não deixa
    # uma pasta vazia que passaria por clone pronto
    with tempfile.TemporaryDirectory(dir=cache, ignore_cleanup_errors=True) as partial:
        clone = Path(partial) / "clone"
        git = ["git", "-C", str(clone), "-c", "core.symlinks=false"]
        subprocess.run(["git", "init", "-q", str(clone)], check=True)
        subprocess.run(
            [*git, "fetch", "-q", "--depth", "1", entry["url"], entry["commit"]],
            check=True,
        )
        subprocess.run([*git, "checkout", "-q", "FETCH_HEAD"], check=True)
        clone.rename(folder)
    return folder


def main() -> None:
    parser = argparse.ArgumentParser(description="Mede a leitura de imports.")
    parser.add_argument(
        "cache",
        nargs="?",
        type=Path,
        default=Path(tempfile.gettempdir()) / "repo-cinema-golden",
        help="pasta onde os repositórios são clonados",
    )
    parser.add_argument("-v", action="store_true", help="mostra o que faltou")
    args = parser.parse_args()
    cache = args.cache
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
        if args.v:
            for source, target in missing:
                print(f"    faltou {source} -> {target}")

    print(f"encontradas {found_total} de {expected_total}")


if __name__ == "__main__":
    main()
