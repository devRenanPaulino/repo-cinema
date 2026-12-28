import pytest


@pytest.fixture(autouse=True)
def output_folder(monkeypatch, tmp_path):
    """Nenhum teste grava na pasta pessoal de quem o roda."""
    folder = tmp_path / "saida"
    monkeypatch.setenv("REPO_CINEMA_OUTPUT", str(folder))
    return folder
