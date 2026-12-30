"""As contas do painel: metas conferíveis sem avaliador e médias das notas."""

import importlib.util
from pathlib import Path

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
