"""Cada exemplo das revisões da máscara: o que precisa sumir e o que precisa ficar."""

import time

import pytest

from repo_cinema.domain.redaction import MASK, redact

HIDDEN = [
    ("a.py", 'SECRET_KEY = "s3cr3t-value"', "s3cr3t-value"),
    ("a.py", 'password: str = "hunter2222"', "hunter2222"),
    ("a.js", 'const apiKey = "abc123def456"', "abc123def456"),
    ("a.py", "url = 'postgres://app:pa55word@db/app'", "pa55word"),
    ("a.py", "key = AKIAABCDEFGHIJKLMNOP", "AKIAABCDEFGHIJKLMNOP"),
    ("a.py", 'password = "correct horse battery"', "horse"),
    ("a.py", 'pwd = "abc\'def123"', "def123"),
    ("a.json", '"ConnectionString": "Server=db;Password=Xy9abcd;"', "Xy9abcd"),
    ("a.cs", 'cs = "Server=db;Password=Xy9abcd;"', "Xy9abcd"),
    ("", "redis://:s3nhaforte@cache", "s3nhaforte"),
    ("a.py", 'DB_PWD = "hunter2222"', "hunter2222"),
    ("a.py", 'senha = "hunter2222"', "hunter2222"),
    ("a.py", 'Authorization: "Bearer abcdefghijklmnopqrst"', "abcdefghijklmnopqrst"),
    (".env", "SECRET_KEY=abcdef123456", "abcdef123456"),
    ("app.yml", "  password: hunter2222", "hunter2222"),
    (".env", "DB_PASSWORD=abc#def12345", "def12345"),
    (".env", "DB_PASSWORD=!Abc12345", "Abc12345"),
    (".env", "DB_PASSWORD=Pa55word#2024", "2024"),
    ("run.sh", "export API_TOKEN=abcdef123456", "abcdef123456"),
    ("Dockerfile", "ENV DB_PASSWORD=abcdef123456", "abcdef123456"),
    ("Dockerfile", "ENV DB_PASSWORD abcdef123456", "abcdef123456"),
    ("a.py", 'password = "+Abc12345!"', "Abc12345"),
    ("a.py", 'password = ")k9#Lm2pQ"', "Lm2pQ"),
    ("a.py", 'password = ",Zx81qwerty"', "Zx81qwerty"),
    (".env", "API_TOKENS=abc123def456,ghi789jkl012", "ghi789jkl012"),
    ("a.py", 'api_tokens = "abc123def456"', "abc123def456"),
    ("a.cs", '    "Password=Xy9abcd;";', "Xy9abcd"),
    ("a.py", 'token = "ghp_abcdefghijklmnopqrstuvwxyz0123456789"', "ghp_abcdefghij"),
    ("a.py", "hook = xoxb-1234567890-abcdefghij", "1234567890"),
    ("a.py", 'log("password: ", password="realsecret123")', "realsecret123"),
    ("a.py", '"""password = "abc123def" """', "abc123def"),
    ("", "it's the password = 'abc123def'", "abc123def"),
    ("a.py", "key = AKCp8abcdefghij", "AKCp8abcdefghij"),
]

KEPT = [
    ("a.py", "scheduler = APBackgroundScheduler"),
    ("a.py", 'input("Password: ").strip() or "x"'),
    ("a.py", "verify_password(password, db_user.hashed_password)"),
    ("a.py", "password = settings.SMTP_PASSWORD"),
    ("a.py", "url = f'postgres://app:${PASSWORD}@db/app'"),
    ("a.py", 'tokenUrl="/api/v1/login"'),
    ("a.py", 'PASSWORD_FIELD = "password"'),
    ("a.py", 'print("Enter password: ", user_input, "ok")'),
    ("a.py", 'token_error = "Token inválido ou expirado"'),
    ("a.py", 'if "-----BEGIN PRIVATE KEY-----" in data:'),
    ("a.py", 'print("password=" + pwd)'),
    ("a.js", 'localStorage.removeItem("access_token")'),
    ("a.js", "const a = 1; password = input.value;"),
    ("", "| Lê o formulário; password = campo do corpo | fato | 1 |"),
    ("", "| lê -----BEGIN PRIVATE KEY----- | fato |"),
    ("", "Lê linhas com PRIVATE KEY----- do disco."),
    ("app.yml", "max_tokens: 128000"),
    ("app.yml", "password_min_length: 100000"),
    ("app.yml", "token_expire_seconds: 3600000"),
    ("app.yml", "token_expiration: 3600000"),
    ("app.yml", "token_ttl: 8640000"),
    ("app.yml", "SECRET_KEY: ${SECRET_KEY}"),
    ("app.yml", "password_file: /run/secrets/db"),
]

# cabeçalho de chave privada seguido do corpo
KEY_BLOCKS = [
    ['"-----BEGIN PRIVATE KEY-----\\r\\n" +', '"MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"'],
    ['"-----BEGIN PRIVATE KEY-----" \\', '"MIIEvQIBADANBgkqhkiG9w0BAQEFAASC"'],
    [
        'sb.append("-----BEGIN PRIVATE KEY-----");',
        'sb.append("MIIEvQIBADANBgkqhkiG9w0BAQEFAASC");',
    ],
    [
        "-----BEGIN RSA PRIVATE KEY-----",
        "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC",
        "-----END RSA PRIVATE KEY-----",
    ],
]


@pytest.mark.parametrize(("path", "line", "secret"), HIDDEN)
def test_written_secrets_are_hidden(path, line, secret):
    [shown] = redact([line], path)

    assert secret not in shown
    assert MASK in shown


@pytest.mark.parametrize(("path", "line"), KEPT)
def test_ordinary_code_is_kept(path, line):
    assert redact([line], path) == [line]


@pytest.mark.parametrize("lines", KEY_BLOCKS)
def test_private_key_body_is_hidden(lines):
    assert not [shown for shown in redact(lines) if "MIIE" in shown]


def test_private_key_hides_only_its_block():
    lines = [
        "antes",
        "-----BEGIN RSA PRIVATE KEY-----",
        "MIIEow",
        "Ab3=",
        "-----END RSA PRIVATE KEY-----",
        "depois",
    ]

    assert redact(lines) == ["antes", *[MASK] * 4, "depois"]


def test_mentioning_a_key_marker_keeps_the_rest_of_the_report():
    lines = ["## Riscos", "Lê linhas com PRIVATE KEY----- do disco.", "## Fim"]

    assert redact(lines) == lines


def test_quoting_a_key_marker_keeps_the_next_lines():
    lines = ['if "-----BEGIN PRIVATE KEY-----" in data:', "    pass", "", "return"]

    assert redact(lines) == lines


@pytest.mark.parametrize(
    "line", ["pwd" * 30_000, "password" + " " * 100_000, 'token="' + "a" * 200_000]
)
def test_very_long_lines_do_not_hang(line):
    # o texto vem de repositórios não confiáveis
    started = time.monotonic()

    redact([line], ".env")

    assert time.monotonic() - started < 2


def test_huge_lines_are_masked_before_any_pattern_sees_them():
    lines = ["BEGIN " * 30_000, "-----BEGIN " + "A " * 40_000]
    started = time.monotonic()

    assert redact(lines) == [MASK, MASK]
    assert time.monotonic() - started < 1


# Cada senha é testada depois de cada contexto que já enganou a máscara. Um exemplo
# solto passa sozinho; é a combinação que costuma reabrir um vazamento.
_PASSWORDS = [
    "hunter2222",
    "+Abc12345!",
    ")k9#Lm2pQ",
    ",Zx81qwerty",
    ".env-Pass99",
    " lead-space9",
    "trail-comma9,",
    "trail-plus9+",
    "trail-paren9(",
    "correct horse battery",
]
_BEFORE = [
    "",
    's = s.replace(/"/g, ""); ',
    "# the users' ",
    "x = rb'abc'; ",
    "# it's the ",
    'log("password: ", ',
    'input("Password: ").strip(); ',
    'print("password=" + pwd); ',
    'msg = "say \\"hi\\""; ',
    '""" docstring """ ',
    '"""',
    "`template ${a}` ",
    '# 3" disk ',
]


@pytest.mark.parametrize("before", _BEFORE)
@pytest.mark.parametrize("secret", _PASSWORDS)
@pytest.mark.parametrize("quote", ["'", '"'])
def test_password_is_hidden_whatever_comes_before_it(before, secret, quote):
    line = f"{before}password = {quote}{secret}{quote}"

    [shown] = redact([line], "app.py")

    assert secret not in shown


@pytest.mark.parametrize(
    "text",
    [
        "SENHA=Xk9!abcdef",
        "(SENHA=Xk9!abcdef)",
        "**token=abc123def456**",
        "senha: Xk9!abcdef",
    ],
)
def test_prose_hides_a_secret_wherever_the_sentence_puts_it(text):
    shown = redact([text], prose=True)[0]

    assert "abc" not in shown


def test_prose_keeps_what_only_names_the_secret():
    lines = ["senha: a do administrador", "token: vale 8 dias", "secret: SECRET_KEY"]

    assert redact(lines, prose=True) == lines


def test_a_document_is_read_as_prose():
    assert redact(["SENHA=Xk9!abcdef"], "README.md") != ["SENHA=Xk9!abcdef"]
