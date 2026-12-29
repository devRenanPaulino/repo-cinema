import pytest

from repo_cinema.domain.redaction import MASK, redact


@pytest.mark.parametrize(
    ("line", "secret"),
    [
        ('SECRET_KEY = "s3cr3t-value"', "s3cr3t-value"),
        ('password: str = "hunter2222"', "hunter2222"),
        ('const apiKey = "abc123def456"', "abc123def456"),
        ("url = 'postgres://app:pa55word@db/app'", "pa55word"),
        ("key = AKIAABCDEFGHIJKLMNOP", "AKIAABCDEFGHIJKLMNOP"),
        ('password = "correct horse battery"', "horse"),
        ('pwd = "abc\'def123"', "def123"),
        ('"ConnectionString": "Server=db;Password=Xy9abcd;"', "Xy9abcd"),
        ('cs = "Server=db;Password=Xy9abcd;"', "Xy9abcd"),
        ("redis://:s3nhaforte@cache", "s3nhaforte"),
        ('DB_PWD = "hunter2222"', "hunter2222"),
        ('senha = "hunter2222"', "hunter2222"),
        ('Authorization: "Bearer abcdefghijklmnopqrst"', "abcdefghijklmnopqrst"),
    ],
)
def test_written_secrets_are_hidden(line, secret):
    [shown] = redact([line])

    assert secret not in shown
    assert MASK in shown


@pytest.mark.parametrize(
    "line",
    [
        "verify_password(password, db_user.hashed_password)",
        'localStorage.removeItem("access_token")',
        "password = settings.SMTP_PASSWORD",
        "url = f'postgres://app:${PASSWORD}@db/app'",
        'tokenUrl="/api/v1/login"',
        'PASSWORD_FIELD = "password"',
        "const a = 1; password = input.value;",
        "| Lê o formulário; password = campo do corpo | fato | 1 |",
        'print("Enter password: ", user_input, "ok")',
        'token_error = "Token inválido ou expirado"',
        'if "-----BEGIN PRIVATE KEY-----" in data:',
        "| lê -----BEGIN PRIVATE KEY----- | fato |",
    ],
)
def test_ordinary_code_is_kept(line):
    assert redact([line]) == [line]


@pytest.mark.parametrize(
    ("path", "line", "secret"),
    [
        (".env", "SECRET_KEY=abcdef123456", "abcdef123456"),
        ("deploy/app.yml", "  password: hunter2222", "hunter2222"),
        (".env", "DB_PASSWORD=abc#def12345", "def12345"),
        (".env", "DB_PASSWORD=!Abc12345", "Abc12345"),
        (".env", "DB_PASSWORD=Pa55word#2024", "2024"),
        ("run.sh", "export API_TOKEN=abcdef123456", "abcdef123456"),
        ("Dockerfile", "ENV DB_PASSWORD=abcdef123456", "abcdef123456"),
    ],
)
def test_unquoted_values_are_hidden_in_config_files(path, line, secret):
    [shown] = redact([line], path)

    assert secret not in shown


def test_references_in_config_files_are_kept():
    lines = ["SECRET_KEY=${SECRET_KEY}", "  password_file: /run/secrets/db"]

    assert redact(lines, "compose.yml") == lines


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


@pytest.mark.parametrize(
    "line",
    [
        "max_tokens: 128000",
        "password_min_length: 100000",
        "token_expire_seconds: 3600000",
    ],
)
def test_limits_in_config_files_are_kept(line):
    assert redact([line], "app.yml") == [line]


def test_quoting_a_key_marker_keeps_the_next_lines():
    lines = ['if "-----BEGIN PRIVATE KEY-----" in data:', "    pass", "", "return"]

    assert redact(lines) == lines
