"""As palavras comuns: só as que aparecem, e nunca por cima da análise."""

import pytest

from repo_cinema.domain.analysis import Term
from repo_cinema.domain.terms import common_in


def names(text, *known):
    return [
        t.term for t in common_in(text, [Term(term=k, meaning="x y") for k in known])
    ]


@pytest.mark.parametrize(
    ("text", "found"),
    [
        ("Rode `docker compose up`", ["Docker"]),
        ("Abra a porta 8000", ["porta 8000"]),
        ("A porta de entrada", []),
        ("Rotas protegidas", ["rotas"]),
        ("Um post e um get", []),
        ("Envia POST e recebe 403", ["POST", "403"]),
        ("Até 200 letras", []),
        ("[app.ts:3](https://github.com/a/git/404)", []),
        ("Os PRs passam", ["PRs"]),
        ("A cobertura da leitura", []),
    ],
)
def test_only_words_with_that_meaning_are_explained(text, found):
    assert names(text) == found


@pytest.mark.parametrize("known", ["Pull request", "PR", "PR (pull request)"])
def test_the_analysis_wins_over_the_common_words(known):
    assert names("Abra um pull request", known) == []
