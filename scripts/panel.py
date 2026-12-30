"""Painel de avaliação do player.html: metas, material dos avaliadores e médias.

    python scripts/panel.py metrics player.html
    python scripts/panel.py prepare player.html pasta   (precisa de playwright e pillow)
    python scripts/panel.py score pasta/resultados

Ver tests/golden/panel/README.md.
"""

import json
import shutil
import sys
from pathlib import Path

from repo_cinema.domain import player
from repo_cinema.domain import script as contract

# a meta é ficar acima disto em todos os formatos
TARGET = 8
PANEL = Path(__file__).resolve().parent.parent / "tests" / "golden" / "panel"
MODES = {"short": "curto", "full": "completo"}


def metrics(board: dict) -> list[tuple[str, str, bool]]:
    """(medida, valor, dentro da meta): o que dá para conferir sem avaliador."""
    found = []
    for video in board.get("videos") or []:
        name = MODES[video["mode"]]
        scenes = [s for c in video["chapters"] for s in c["scenes"]]
        kinds = [s["panel"]["type"] for s in scenes if s["panel"]]
        allowed = max(2, len(scenes) // contract.SCENES_PER_TABLE)
        tables = kinds.count("table")
        longest = contract.FORMATS[video["mode"]].max_seconds
        flows = sum(c.get("topic") == "flow" for c in video["chapters"])
        # só três fluxos justificam passar do tamanho comum
        if video["mode"] == "full" and flows == contract.FORMATS["full"].max_flows:
            longest = contract.MAX_FULL_SECONDS
        found.append(
            (
                f"{name}: duração (s)",
                f"{video['duration']:.0f}",
                video["duration"] <= longest,
            )
        )
        found.append(
            (f"{name}: tabelas", f"{tables} de {len(scenes)} cenas", tables <= allowed)
        )
        if video["mode"] == "full":
            core = sum(
                s["duration"]
                for c in video["chapters"]
                if not c.get("optional")
                for s in c["scenes"]
            )
            found.append(
                (
                    f"{name}: essencial (s)",
                    f"{core:.0f}",
                    core <= contract.MAX_CORE_SECONDS,
                )
            )
    shown = bool(board.get("pictures"))
    found.append(
        ("mostra o produto (imagem do README)", "sim" if shown else "não", shown)
    )
    return found


def averages(results: list[dict]) -> dict[str, float]:
    """Cada formato é a média dos seus critérios; o resultado é a média das pessoas."""
    totals: dict[str, list[float]] = {}
    for result in results:
        for name, value in result.items():
            if isinstance(value, dict):
                value = sum(value.values()) / len(value)
            totals.setdefault(name, []).append(value)
    return {name: sum(v) / len(v) for name, v in totals.items()}


def prepare(page: Path, folder: Path) -> None:
    from PIL import Image
    from playwright.sync_api import sync_playwright

    board = player.extract(page.read_text(encoding="utf-8"))
    material = folder / "material"
    (material / "diagrama").mkdir(parents=True, exist_ok=True)
    (folder / "resultados").mkdir(exist_ok=True)
    (material / "relatorio.md").write_text(board.get("report", ""), encoding="utf-8")
    shutil.copy(PANEL / "avaliador.md", folder)
    shutil.copy(PANEL / "perfis.md", folder)
    shutil.copy(PANEL / "excalidraw" / "quiz.md", folder)

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        tab = browser.new_page(viewport={"width": 1280, "height": 860})
        address = page.resolve().as_uri()
        for video in board.get("videos") or []:
            target = material / MODES[video["mode"]]
            target.mkdir(exist_ok=True)
            (target / "fala.md").write_text(_speech(video), encoding="utf-8")
            tab.goto("about:blank")
            tab.goto(f"{address}#video-{video['mode']}")
            tab.click("#start")
            tab.keyboard.press("Space")
            shots = []
            for start, duration in tab.evaluate(
                "scenes.map(s => [s.start, s.duration])"
            ):
                # no meio e perto do fim, depois de os itens entrarem
                for part in (0.35, 0.9):
                    tab.evaluate("t => go(t)", start + duration * part)
                    tab.wait_for_timeout(800)
                    shot = target / f"_{len(shots):03}.png"
                    tab.locator("#frame").screenshot(path=shot)
                    shots.append(shot)
            _sheets(Image, shots, target)

        tab.set_viewport_size({"width": 1600, "height": 1000})
        tab.goto("about:blank")
        tab.goto(address)
        tab.click("#tab-diagram")
        tab.wait_for_timeout(800)
        tab.screenshot(path=material / "diagrama" / "diagrama.png")
        for n in range(len(board.get("flows") or [])):
            tab.select_option("#flow", str(n))
            tab.wait_for_timeout(700)
            tab.screenshot(path=material / "diagrama" / f"fluxo{n + 1}.png")
        browser.close()


def _speech(video: dict) -> str:
    lines = [f"# {video['title']} ({video['duration']:.0f} s)"]
    for chapter in video["chapters"]:
        extra = " (opcional)" if chapter.get("optional") else ""
        lines.append(f"\n## {chapter['title']}{extra}")
        lines += [
            f"[{s['start']:.0f}s] ({s['title']}) {s['narration']}"
            for s in chapter["scenes"]
        ]
    return "\n".join(lines)


def _sheets(image_module, shots: list[Path], folder: Path) -> None:
    """Junta os quadros em folhas de 2 x 3."""
    for n in range(0, len(shots), 6):
        frames = [image_module.open(shot) for shot in shots[n : n + 6]]
        height = frames[0].height * 800 // frames[0].width
        sheet = image_module.new("RGB", (1600, height * 3))
        for i, frame in enumerate(frames):
            sheet.paste(frame.resize((800, height)), (i % 2 * 800, i // 2 * height))
        sheet.save(folder / f"folha{n // 6:02}.png")
    for shot in shots:
        shot.unlink()


def main(args: list[str]) -> int:
    if len(args) >= 2 and args[0] == "metrics":
        board = player.extract(Path(args[1]).read_text(encoding="utf-8"))
        rows = metrics(board)
        for name, value, ok in rows:
            print(f"{'ok ' if ok else 'FORA'} {name}: {value}")
        return 0 if all(ok for _, _, ok in rows) else 1
    if len(args) == 3 and args[0] == "prepare":
        folder = Path(args[2])
        # sobras de outra rodada entrariam no material e na média
        if folder.exists() and (not folder.is_dir() or any(folder.iterdir())):
            print(f"A pasta {folder} já existe e não está vazia. Use uma pasta nova.")
            return 1
        prepare(Path(args[1]), folder)
        return 0
    if len(args) == 2 and args[0] == "score":
        files = sorted(Path(args[1]).glob("*.json"))
        if not files:
            print("Nenhum resultado .json na pasta.")
            return 1
        found = averages([json.loads(f.read_text(encoding="utf-8")) for f in files])
        below = []
        for name, value in found.items():
            quiz = name in ("comuns", "tarefas")
            if not quiz and value <= TARGET:
                below.append(name)
            print(f"{name}: {value:.2f}")
        print(f"{len(files)} avaliadores. Fora da meta: {', '.join(below) or 'nada'}")
        return 1 if below else 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
