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
    ],
)
def test_ordinary_code_is_kept(line):
    assert redact([line]) == [line]


def test_private_key_hides_the_whole_cut():
    lines = ["-----BEGIN RSA PRIVATE KEY-----", "MIIEow", "more"]

    assert redact(lines) == [MASK] * 3
