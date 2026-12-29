"""Esconde segredos escritos no código e nos textos antes de irem para o usuário.

Duas camadas: o detect-secrets reconhece os formatos de chave de cada serviço, e as
regras daqui pegam o que depende do nome (senha, token) e de onde está escrito.
As duas são por padrões: cobrem os formatos comuns, não qualquer segredo.
"""

import re

from detect_secrets.plugins.artifactory import ArtifactoryDetector
from detect_secrets.plugins.aws import AWSKeyDetector
from detect_secrets.plugins.azure_storage_key import AzureStorageKeyDetector
from detect_secrets.plugins.discord import DiscordBotTokenDetector
from detect_secrets.plugins.github_token import GitHubTokenDetector
from detect_secrets.plugins.gitlab_token import GitLabTokenDetector
from detect_secrets.plugins.jwt import JwtTokenDetector
from detect_secrets.plugins.mailchimp import MailchimpDetector
from detect_secrets.plugins.npm import NpmDetector
from detect_secrets.plugins.openai import OpenAIDetector
from detect_secrets.plugins.pypi_token import PypiTokenDetector
from detect_secrets.plugins.sendgrid import SendGridDetector
from detect_secrets.plugins.slack import SlackDetector
from detect_secrets.plugins.square_oauth import SquareOAuthDetector
from detect_secrets.plugins.stripe import StripeDetector
from detect_secrets.plugins.telegram_token import TelegramBotTokenDetector
from detect_secrets.plugins.twilio import TwilioKeyDetector

MASK = "••••••"
# o texto vem de repositórios não confiáveis, e há padrões (inclusive os da
# biblioteca) que travam em linha enorme: acima disto, a linha sai inteira
MAX_LINE = 5_000

_NAMES = (
    r"(?:password|passwd|pwd|senha|secret|token|api[_-]?key|access[_-]?key"
    r"|private[_-]?key|connection[_-]?string)"
)
# nome que sugere segredo, seguido de um valor entre aspas, até a mesma aspa
_ASSIGNED = re.compile(
    rf"(?i)({_NAMES}[\w-]{{0,80}})([\"']?\s{{0,20}}(?::\s{{0,20}}[\w\[\] |]{{1,80}})?[=:]\s{{0,20}})([\"'])"
    r"((?:(?!\3).){6,})(\3)"
)
# o nome diz que o valor é outra coisa: um endereço, um campo, um limite, um aviso
_NOT_SECRET = re.compile(
    r"(?i)(?:url|uri|field|name|header|path|file|endpoint"
    r"|error|message|type)$"
)
# o nome indica um limite ou uma lista: número e versão ficam; texto ainda é segredo
_NUMBER = re.compile(r"[\^~<>=v ]{0,3}[\d.*x]+[,;]*")
_LIMIT = re.compile(r"(?i)(?:tokens|length|seconds|timeout|expiration|ttl)$")
# sem aspas só em arquivo de configuração: no código seria o nome de uma variável
_CONFIG_FILE = re.compile(
    r"(?i)(?:^|/)(?:\.env|Dockerfile)[^/]*$"
    r"|\.(?:env|ya?ml|ini|cfg|conf|toml|properties|sh)$"
)
_UNQUOTED = re.compile(
    rf"(?i)^(\s*(?:-\s+|export\s+|ENV\s+|ARG\s+)?[\w.-]{{0,80}}{_NAMES}[\w.-]{{0,80}})(\s{{0,20}}[=:]\s{{0,20}})"
    # "#" colado faz parte da senha: comentário só vem depois de um espaço
    r"([^\s\"'`${<\[]\S{5,})"
)
# logo depois de uma aspa é começo de uma string de conexão, mesmo partida em linhas
_CONNECTION_START = re.compile(
    r"(?i)([\"']\s*(?:password|pwd)\s*=)(?=[^\s;\"'])([^;\"'\n{$%]+)"
)
# depois de ";" só com outra chave na linha: "; password =" sozinho é código comum
_CONNECTION_NEXT = re.compile(r"(?i)(;\s*(?:password|pwd)\s*=)([^;\"'\n{$%]+)")
_CONNECTION_LINE = re.compile(r"(?i)\b(?:server|host|data source|user id|uid)\s*=")
# ENV do Dockerfile também aceita espaço no lugar do "="
_ENV_SPACE = re.compile(
    rf"(?i)^(\s*ENV\s+[\w.-]{{0,80}}{_NAMES}[\w.-]{{0,80}}\s+)([^\s\"'$]\S{{5,}})(\s*)$"
)
# formatos reconhecíveis em qualquer lugar da linha
_SHAPES = re.compile(
    r"AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}"
    r"|eyJ[\w-]{10,}\.[\w-]{10,}\.[\w-]{10,}"
)
# chaves com formato próprio de cada serviço
_SERVICES = tuple(
    plugin()
    for plugin in (
        ArtifactoryDetector,
        AWSKeyDetector,
        AzureStorageKeyDetector,
        DiscordBotTokenDetector,
        GitHubTokenDetector,
        GitLabTokenDetector,
        JwtTokenDetector,
        MailchimpDetector,
        NpmDetector,
        OpenAIDetector,
        PypiTokenDetector,
        SendGridDetector,
        SlackDetector,
        SquareOAuthDetector,
        StripeDetector,
        TelegramBotTokenDetector,
        TwilioKeyDetector,
    )
)
_BEARER = re.compile(r"(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}")
_URL_PASSWORD = re.compile(r"(://[^/\s:@\"']*:)([^@/\s\"'${}]+)(@)")

# abre um bloco só se o marcador encerra a linha ou vem com o corpo da chave:
# citado no meio de um código ou de uma frase, ele não é segredo
_KEY_BEGIN = re.compile(
    r"BEGIN [A-Z ]*PRIVATE KEY-----(?=[\"'\s+,;)\\]*$|\\[rn]|[A-Za-z0-9+/]{20})"
)
_KEY_END = re.compile(r"END [A-Z ]*PRIVATE KEY-----")
# corpo de uma chave: base64, linha vazia ou os cabeçalhos do formato PEM, mesmo
# dentro de aspas ou de uma chamada como sb.append("...");
_KEY_BODY = re.compile(
    r"(?:(?:Proc-Type|DEK-Info):.*"
    r"|(?:[\w.]+\()?[\"']?[A-Za-z0-9+/=]*(?:\\[rn])*[\"']?[\s+,;)\\]*)"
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
            and (_KEY_END.search(line) or _KEY_BODY.fullmatch(line.strip()))
            or _KEY_BEGIN.search(line)
        ):
            in_key = not _KEY_END.search(line)
            shown.append(MASK)
        else:
            in_key = False
            shown.append(_redact_line(line, config))
    return shown


def _redact_line(line: str, config: bool) -> str:
    if len(line) > MAX_LINE:
        return MASK
    line = _ASSIGNED.sub(_mask_assigned, line)
    if config:
        line = _UNQUOTED.sub(_mask_unquoted, line)
        line = _ENV_SPACE.sub(rf"\g<1>{MASK}\g<3>", line)
    line = _CONNECTION_START.sub(rf"\g<1>{MASK}", line)
    if _CONNECTION_LINE.search(line):
        line = _CONNECTION_NEXT.sub(rf"\g<1>{MASK}", line)
    line = _URL_PASSWORD.sub(rf"\g<1>{MASK}\g<3>", line)
    line = _BEARER.sub(rf"\g<1>{MASK}", line)
    line = _SHAPES.sub(MASK, line)
    for plugin in _SERVICES:
        for secret in plugin.analyze_string(line):
            # um achado vazio faria a troca espalhar a máscara pela linha toda
            if secret:
                line = line.replace(secret, MASK)
    return line


def _mask_assigned(found: re.Match) -> str:
    name, separator, quote = found.group(1, 2, 3)
    value = found[4]
    # começa e termina como pedaço de código: é o que ficou entre duas strings
    between = value.lstrip().startswith((",", ")", "+")) and value.rstrip().endswith(
        (",", "+", "(")
    )
    if between or _is_not_secret(name, value):
        return found[0]
    return f"{name}{separator}{quote}{MASK}{quote}"


def _mask_unquoted(found: re.Match) -> str:
    name, separator, value = found.group(1, 2, 3)
    if _is_not_secret(name, value):
        return found[0]
    return f"{name}{separator}{MASK}"


def _is_not_secret(name: str, value: str) -> bool:
    if _NOT_SECRET.search(name):
        return True
    return bool(_LIMIT.search(name) and _NUMBER.fullmatch(value))
