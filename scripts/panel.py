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
# telas do relatório: um limite para a rolagem que nunca acaba
MAX_SCREENS = 60
MODES = {"short": "curto", "full": "completo"}


def metrics(board: dict) -> list[tuple[str, str, bool]]:
    """(medida, valor, dentro da meta): o que dá para conferir sem avaliador."""
    found = []
    for video in board.get("videos") or []:
        name = MODES[video["mode"]]
        scenes = [s for c in video["chapters"] for s in c["scenes"]]
        kinds = [s["panel"]["type"] for s in scenes if s["panel"]]
        allowed = contract.max_tables(len(scenes))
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
        wanted = contract.FORMATS[video["mode"]]
        mocks, steps = kinds.count("mock"), kinds.count("steps")
        found.append(
            (f"{name}: produto em uso (mock)", str(mocks), mocks >= wanted.min_mocks)
        )
        found.append((f"{name}: cartões steps", str(steps), steps <= wanted.max_steps))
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
    return found


def moments(start: float, duration: float, changes: list[float]) -> list[float]:
    """Quando fotografar a cena. changes: segundos em que a ilustração muda."""
    if not changes:
        # no meio e perto do fim, depois de os itens entrarem
        return [start + duration * part for part in (0.35, 0.9)]
    # um quadro por estado: o de abertura, cada um antes da mudança seguinte e o final
    ends = [*sorted(set(changes)), duration]
    states = [end - 0.1 for end in ends if end > 0.5]
    return [start + max(second, 0) for second in states]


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
            tab.wait_for_timeout(800)
            shots = [target / "_000.png"]
            tab.locator("#frame").screenshot(path=shots[0])
            tab.click("#start")
            tab.keyboard.press("Space")
            for scene in tab.evaluate(
                "scenes.map(s => [s.start, s.duration, s.panel?.type === 'mock'"
                " ? (s.cues?.screen ?? []).map(cue => cue[1]) : []])"
            ):
                for second in moments(*scene):
                    tab.evaluate("t => go(t)", second)
                    tab.wait_for_timeout(800)
                    shot = target / f"_{len(shots):03}.png"
                    tab.locator("#frame").screenshot(path=shot)
                    shots.append(shot)
            # deixa tocar o último instante: o cartão final também conta
            tab.evaluate("go(scenes.at(-1).start + scenes.at(-1).duration - 0.3)")
            tab.keyboard.press("Space")
            tab.locator("#end").wait_for(state="visible", timeout=15000)
            tab.wait_for_timeout(1200)
            shots.append(target / f"_{len(shots):03}.png")
            tab.locator("#frame").screenshot(path=shots[-1])
            _sheets(Image, shots, target)

        tab.set_viewport_size({"width": 1440, "height": 900})
        tab.goto("about:blank")
        tab.goto(address)
        tab.click("#tab-diagram")
        tab.wait_for_timeout(800)
        tab.screenshot(path=material / "diagrama" / "diagrama.png")
        # sem pessoa nem serviço externo, a visão geral não existe
        if tab.locator("#views").is_visible():
            tab.select_option("#flow", "context")
            tab.wait_for_timeout(700)
            tab.screenshot(path=material / "diagrama" / "visao-geral.png")
        for n in range(len(board.get("flows") or [])):
            tab.select_option("#flow", str(n))
            tab.wait_for_timeout(700)
            tab.screenshot(path=material / "diagrama" / f"fluxo{n + 1}.png")

        if board.get("report"):
            (material / "relatorio").mkdir()
            tab.click("#tab-report")
            # as receitas abrem com um clique: a pessoa abriria algumas
            tab.evaluate(
                "document.querySelectorAll('#doc details:has(>summary>h3)')"
                ".forEach((recipe, n) => { recipe.open = n < 4; })"
            )
            tab.wait_for_timeout(500)
            _sheets(
                Image,
                _scrolled(tab, material / "relatorio"),
                material / "relatorio",
                1,
                2,
            )
        browser.close()


def _scrolled(tab, folder: Path) -> list[Path]:
    """Uma foto por tela, rolando até o fim, como a pessoa lê."""
    shots: list[Path] = []
    tab.mouse.move(720, 500)
    while len(shots) < MAX_SCREENS:
        shot = folder / f"_{len(shots):03}.png"
        tab.screenshot(path=shot)
        # a tela não mudou: a rolagem chegou ao fim
        if shots and shot.read_bytes() == shots[-1].read_bytes():
            shot.unlink()
            break
        shots.append(shot)
        tab.mouse.wheel(0, 780)
        tab.wait_for_timeout(300)
    return shots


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


def _sheets(
    image_module, shots: list[Path], folder: Path, columns: int = 2, rows: int = 3
) -> None:
    """Junta os quadros em folhas de 1600 de largura."""
    size = columns * rows
    width = 1600 // columns
    for n in range(0, len(shots), size):
        frames = [image_module.open(shot) for shot in shots[n : n + size]]
        height = frames[0].height * width // frames[0].width
        lines = -(-len(frames) // columns)
        sheet = image_module.new("RGB", (1600, height * lines))
        for i, frame in enumerate(frames):
            place = (i % columns * width, i // columns * height)
            sheet.paste(frame.resize((width, height)), place)
        sheet.save(folder / f"folha{n // size:02}.png")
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
