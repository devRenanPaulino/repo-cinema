"""As contas do painel: metas conferíveis sem avaliador e médias das notas."""

import importlib.util
import json
from pathlib import Path

import pytest

PATH = Path(__file__).parent.parent / "scripts" / "panel.py"
SPEC = importlib.util.spec_from_file_location("panel", PATH)
panel = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(panel)


def scene(kind=None, duration=20):
    return {"panel": {"type": kind} if kind else None, "duration": duration}


def test_metrics_point_out_what_is_outside_the_goal():
    board = {
        "videos": [
            {
                "mode": "full",
                "duration": 300,
                "chapters": [
                    {"scenes": [scene("table")] * 3},
                    {"scenes": [scene(duration=240)]},
                    {"optional": True, "scenes": [scene()]},
                ],
            }
        ],
        "pictures": {},
    }

    found = {name: (value, ok) for name, value, ok in panel.metrics(board)}

    assert found["completo: duração (s)"] == ("300", True)
    assert found["completo: tabelas"] == ("3 de 5 cenas", False)
    # o capítulo opcional não conta
    assert found["completo: essencial (s)"] == ("300", False)
    assert found["mostra o produto (imagem do README)"] == ("não", False)


def test_averages_go_by_format_and_then_by_person():
    results = [
        {"curto": {"clareza": 9, "ritmo": 7}, "geral": 7, "comuns": 18},
        {"curto": {"clareza": 10, "ritmo": 10}, "geral": 8, "comuns": 20},
    ]

    assert panel.averages(results) == {"curto": 9.0, "geral": 7.5, "comuns": 19.0}


@pytest.mark.parametrize(("flows", "within"), [(2, False), (3, True)])
def test_only_three_flows_allow_a_longer_full_video(flows, within):
    chapters = [{"topic": "flow", "scenes": [scene()]}] * flows
    board = {"videos": [{"mode": "full", "duration": 470, "chapters": chapters}]}

    found = {name: ok for name, _, ok in panel.metrics(board)}

    assert found["completo: duração (s)"] is within


def test_an_average_just_above_the_goal_is_within_it(tmp_path, capsys):
    for n, grade in enumerate([8] * 24 + [9]):
        (tmp_path / f"{n}.json").write_text(json.dumps({"geral": grade}))

    assert panel.main(["score", str(tmp_path)]) == 0
    assert "geral: 8.04" in capsys.readouterr().out


def test_prepare_refuses_a_folder_with_an_earlier_round(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(panel, "prepare", lambda *args: calls.append(args))
    empty, used = tmp_path / "vazia", tmp_path / "usada"
    empty.mkdir()
    used.mkdir()
    (used / "antigo.json").write_text("{}")

    assert panel.main(["prepare", "player.html", str(used)]) == 1
    assert "não está vazia" in capsys.readouterr().out
    assert panel.main(["prepare", "player.html", str(empty)]) == 0
    assert [folder for _, folder in calls] == [empty]
