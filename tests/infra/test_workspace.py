import stat
import tempfile
from pathlib import Path

from repo_cinema.infra.workspace import create_workspace, remove_workspace


def test_create_workspace_makes_a_new_folder_in_system_temp():
    first = create_workspace()
    second = create_workspace()
    try:
        assert first.is_dir()
        assert first.name.startswith("repo-cinema-")
        assert first.parent.resolve() == Path(tempfile.gettempdir()).resolve()
        assert first != second
    finally:
        first.rmdir()
        second.rmdir()


def test_remove_workspace_deletes_read_only_files():
    # o git cria arquivos somente leitura, e no Windows isso trava o rmtree
    workspace = create_workspace()
    locked = workspace / "locked.txt"
    locked.write_text("x")
    locked.chmod(stat.S_IREAD)

    remove_workspace(workspace)

    assert not workspace.exists()
