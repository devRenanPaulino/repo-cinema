"""Monta o player.html: uma página só, sem rede, que toca o storyboard."""

import json
import re
from importlib import resources

from repo_cinema.domain import redaction

_PLACEHOLDER = "__STORYBOARD__"


def render(board: dict) -> str:
    template = resources.files(__package__).joinpath("player.html")
    # o roteiro traz texto do repositório analisado: "<" escapado não fecha o <script>
    # tudo que entra na página passa pela máscara, venha do código ou da LLM
    data = json.dumps(_redacted(board), ensure_ascii=False).replace("<", "\\u003c")
    return template.read_text(encoding="utf-8").replace(_PLACEHOLDER, data, 1)


def _redacted(value):
    if isinstance(value, str):
        return "\n".join(redaction.redact(value.split("\n")))
    if isinstance(value, list):
        return [_redacted(item) for item in value]
    if isinstance(value, dict):
        return {key: _redacted(item) for key, item in value.items()}
    return value


def extract(page: str) -> dict:
    """Lê de volta o storyboard que está dentro de um player.html."""
    found = re.search(r'id="data">(.*?)</script>', page, re.DOTALL)
    if not found:
        raise ValueError("Este HTML não é um player do Repo Cinema.")
    return json.loads(found.group(1))
