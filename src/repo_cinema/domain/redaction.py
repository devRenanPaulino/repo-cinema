"""Esconde segredos escritos no código e nos textos antes de irem para o usuário.

É uma heurística por padrões: pega os formatos comuns, não qualquer segredo.
"""

import re

MASK = "••••••"

_NAMES = (
    r"(?:password|passwd|pwd|senha|secret|token|api[_-]?key|access[_-]?key"
    r"|private[_-]?key|connection[_-]?string)"
)
# nome que sugere segredo, seguido de um valor entre aspas, até a mesma aspa
_ASSIGNED = re.compile(
    rf"(?i)({_NAMES}[\w-]*)([\"']?\s*(?::\s*[\w\[\] |]+)?[=:]\s*)([\"'])"
    r"((?:(?!\3).){6,})(\3)"
)
# o nome diz que o valor é um endereço ou o nome de um campo, não o segredo
_NOT_SECRET = re.compile(r"(?i)(?:url|uri|field|name|header|path|file|endpoint)$")
# sem aspas só em arquivo de configuração: no código seria o nome de uma variável
_CONFIG_FILE = re.compile(
    r"(?i)(?:^|/)\.env[^/]*$|\.(?:env|ya?ml|ini|cfg|conf|toml|properties)$"
)
_UNQUOTED = re.compile(
    rf"(?i)^(\s*(?:-\s+|export\s+)?[\w.-]*{_NAMES}[\w.-]*)(\s*[=:]\s*)"
    r"([^\s\"'#${<\[!][^\s#]{5,})"
)
_CONNECTION = re.compile(
    r"(?i)([;\"']\s*(?:password|pwd)\s*=)([^;\"'\n{$%]+)(?=;|[\"']|$)"
)
# formatos reconhecíveis em qualquer lugar da linha
_SHAPES = re.compile(
    r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}"
    r"|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}"
)
_BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}")
_URL_PASSWORD = re.compile(r"(://[^/\s:@\"']*:)([^@/\s\"'${}]+)(@)")

_KEY_BEGIN = re.compile(r"BEGIN [A-Z ]*PRIVATE KEY-----")
_KEY_END = re.compile(r"END [A-Z ]*PRIVATE KEY-----")
# corpo de uma chave: base64, linha vazia ou os cabeçalhos do formato PEM
_KEY_BODY = re.compile(
    r"\s*(?:(?:Proc-Type|DEK-Info):.*|[\"']?[A-Za-z0-9+/=]*(?:\\n)?[\"']?\s*\+?)\s*"
)


def redact(lines: list[str], path: str = "") -> list[str]:
    """A quantidade de linhas não muda: a numeração continua valendo.

    Passe o arquivo inteiro e recorte depois: um trecho do meio de uma chave
    privada não tem como ser reconhecido.
    """
    config = bool(_CONFIG_FILE.search(path))
    shown = []
    in_key = False
    for line in lines:
        if (
            in_key
            and (_KEY_END.search(line) or _KEY_BODY.fullmatch(line))
            or _KEY_BEGIN.search(line)
        ):
            in_key = not _KEY_END.search(line)
            shown.append(MASK)
        else:
            in_key = False
            shown.append(_redact_line(line, config))
    return shown


def _redact_line(line: str, config: bool) -> str:
    line = _ASSIGNED.sub(_mask_assigned, line)
    if config:
        line = _UNQUOTED.sub(_mask_unquoted, line)
    line = _CONNECTION.sub(rf"\g<1>{MASK}", line)
    line = _URL_PASSWORD.sub(rf"\g<1>{MASK}\g<3>", line)
    line = _BEARER.sub(rf"\g<1>{MASK}", line)
    return _SHAPES.sub(MASK, line)


def _mask_assigned(found: re.Match) -> str:
    name, separator, quote = found.group(1, 2, 3)
    if _NOT_SECRET.search(name):
        return found[0]
    return f"{name}{separator}{quote}{MASK}{quote}"


def _mask_unquoted(found: re.Match) -> str:
    name, separator = found.group(1, 2)
    if _NOT_SECRET.search(name):
        return found[0]
    return f"{name}{separator}{MASK}"
