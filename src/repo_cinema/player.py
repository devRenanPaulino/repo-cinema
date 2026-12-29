"""Gera de novo um player.html já gravado, com o molde atual e sem usar a LLM.

uv run python -m repo_cinema.player caminho/player.html

Também aceita um storyboard.json de uma versão anterior.
"""

import json
import sys
from pathlib import Path

from repo_cinema.domain import player


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("uso: python -m repo_cinema.player caminho/player.html")

    source = Path(sys.argv[1])
    content = source.read_text(encoding="utf-8")
    if source.suffix.lower() == ".html":
        board = player.extract(content)
    else:
        board = json.loads(content)
    # roteiros antigos não trazem o relatório: usa o que está ao lado
    report = source.with_name("relatorio.md")
    if not board.get("report") and report.is_file():
        board["report"] = report.read_text(encoding="utf-8")

    target = source.with_name("player.html")
    target.write_text(player.render(board), encoding="utf-8", newline="\n")
    print(target)


if __name__ == "__main__":
    main()
