"""Monta o player.html: uma página só, sem rede, que toca o storyboard."""

import json
import re
from importlib import resources

from repo_cinema.domain import redaction

_PLACEHOLDER = "__STORYBOARD__"
_PARTS = {"__DIAGRAM_CSS__": "diagram.css", "__DIAGRAM_JS__": "diagram.js"}


def render(board: dict) -> str:
    folder = resources.files(__package__)
    page = folder.joinpath("player.html").read_text(encoding="utf-8")
    for mark, name in _PARTS.items():
        page = page.replace(mark, folder.joinpath(name).read_text(encoding="utf-8"), 1)
    # o roteiro traz texto do repositório analisado: "<" escapado não fecha o <script>
    # tudo que entra na página passa pela máscara, venha do código ou da LLM
    # menos as imagens: são bytes do repositório, e mascarar um pedaço as estragaria
    pictures = board.get("pictures", {})
    safe = _redacted({k: v for k, v in board.items() if k != "pictures"})
    if pictures:
        safe["pictures"] = {
            key: {"src": item["src"], "alt": _redacted(item["alt"])}
            for key, item in pictures.items()
        }
    data = json.dumps(safe, ensure_ascii=False).replace("<", "\\u003c")
    return page.replace(_PLACEHOLDER, data, 1)


def _redacted(value, path=""):
    if isinstance(value, str):
        return "\n".join(redaction.redact(value.split("\n"), path))
    if isinstance(value, list):
        if all(isinstance(item, str) for item in value):
            # juntas: uma chave privada pode estar partida em várias linhas
            value = redaction.redact(value, path)
        return [_redacted(item, path) for item in value]
    if isinstance(value, dict):
        # num terminal ou pedido, o valor vem sem aspas: vale a regra de configuração
        if value.get("type") in ("terminal", "request"):
            path = "painel.sh"
        return {key: _redacted(item, path) for key, item in value.items()}
    return value


def extract(page: str) -> dict:
    """Lê de volta o storyboard que está dentro de um player.html."""
    found = re.search(r'id="data">(.*?)</script>', page, re.DOTALL)
    if not found:
        raise ValueError("Este HTML não é um player do Repo Cinema.")
    return json.loads(found.group(1))
