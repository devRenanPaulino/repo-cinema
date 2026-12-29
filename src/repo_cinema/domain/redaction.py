"""Esconde segredos escritos no código antes de ele aparecer no vídeo."""

import re

MASK = "••••••"

# nome que sugere segredo, seguido de um valor escrito entre aspas
_ASSIGNED = re.compile(
    r"(?i)((?:password|passwd|secret|token|api[_-]?key|access[_-]?key|private[_-]?key"
    r"|connection[_-]?string)[\w-]*[\"']?\s*(?::\s*[\w\[\] |]+)?[=:]\s*[\"'])"
    r"([^\"'\s]{6,})([\"'])"
)
# formatos reconhecíveis em qualquer lugar da linha
_SHAPES = re.compile(
    r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}"
    r"|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}"
)
_URL_PASSWORD = re.compile(r"(://[^/\s:@\"']+:)([^@\s\"'${}]+)(@)")


def redact(lines: list[str]) -> list[str]:
    """A quantidade de linhas não muda: a numeração continua valendo."""
    # uma chave privada ocupa várias linhas: melhor esconder o trecho todo
    if any("PRIVATE KEY-----" in line for line in lines):
        return [MASK for _ in lines]

    return [_redact_line(line) for line in lines]


def _redact_line(line: str) -> str:
    line = _ASSIGNED.sub(rf"\g<1>{MASK}\g<3>", line)
    line = _URL_PASSWORD.sub(rf"\g<1>{MASK}\g<3>", line)
    return _SHAPES.sub(MASK, line)
