"""O relatório em Markdown: o que quebraria a leitura na página."""

from repo_cinema.domain.analysis import Evidence
from repo_cinema.domain.report import _References

URL = "https://github.com/a/b/blob/c/{path}#L{line}"


def proof(path, start=1, end=1):
    return [Evidence(path=path, start_line=start, end_line=end)]


def test_brackets_and_spaces_in_a_path_do_not_break_the_link():
    refs = _References(URL)

    assert refs(proof("web/(site)/[id].tsx", 7, 9), "Tela") == (
        "[‹id›.tsx:7](https://github.com/a/b/blob/c/web/%28site%29/%5Bid%5D.tsx#L7)"
    )


def test_without_a_known_host_the_proof_is_plain_text():
    assert _References(None)(proof("a/b.py", 3), "x") == "`b.py:3`"


def test_each_excerpt_is_listed_once_with_what_it_proves():
    refs = _References(None)
    refs(proof("b.py") + proof("a.py", 2, 4), "Banco")
    refs(proof("b.py"), "Tela")

    assert list(refs.rows()) == [("`a.py:2-4`", "Banco"), ("`b.py:1`", "Banco; Tela")]
