"""Transforma o roteiro no storyboard que o player vai tocar: tempos e legendas."""

import re

from repo_cinema.domain.script import (
    MAX_QUICK_COMMANDS,
    MIN_COMMAND_SECONDS,
    OPTIONAL_TOPICS,
    Scene,
    Script,
    Terminal,
)

# fala calma em português; o áudio vai substituir esta estimativa
WORDS_PER_SECOND = 2.4
MIN_SCENE_SECONDS = 4.0
MAX_CAPTION_WORDS = 12
MIN_CAPTION_WORDS = 4


def build(
    script: Script,
    code: dict[tuple[int, int], dict],
    diffs: dict[tuple[int, int], dict] | None = None,
) -> dict:
    """code e diffs: (capítulo, cena) -> trecho real do arquivo."""
    start = 0.0
    chapters = []

    for c, chapter in enumerate(script.chapters):
        scenes = []
        for s, scene in enumerate(chapter.scenes):
            item = _scene(scene, start, code.get((c, s)))
            item["panel"] = (diffs or {}).get((c, s), item["panel"])
            start = round(start + item["duration"], 1)
            scenes.append(item)
        entry = {"topic": chapter.topic, "title": chapter.title, "scenes": scenes}
        if chapter.recap:
            entry["recap"] = chapter.recap
        if chapter.topic in OPTIONAL_TOPICS:
            entry["optional"] = True
        chapters.append(entry)

    return {
        "mode": script.mode,
        "title": script.title,
        "duration": start,
        "chapters": chapters,
    }


def split_marks(narration: str) -> tuple[str, list[tuple[int, int]]]:
    """Separa a fala das marcas: cada uma vira (item, palavras faladas antes dela)."""
    # "pago [2], vira": a vírgula fica com a palavra
    text = re.sub(r"\s*((?:\[\d+\]\s*)+)([,.;:!?]+)(?!\w)", r"\2 \1", narration)
    # "([1] só": o que abre fica com a palavra seguinte
    text = re.sub(r"([\"'“‘(]+)((?:\[\d+\]\s*)+)(?=\w)", r"\2\1", text)
    words: list[str] = []
    marks = []
    for n, piece in enumerate(re.split(r"\[(\d+)\]", text)):
        if n % 2:
            marks.append((int(piece), len(words)))
        else:
            words += piece.split()
    return " ".join(words), marks


def seconds_of(words: int) -> float:
    return round(max(MIN_SCENE_SECONDS, words / WORDS_PER_SECOND), 1)


def captions(narration: str) -> list[str]:
    """Quebra a fala em legendas curtas, sem juntar frases diferentes."""
    parts: list[str] = []

    for sentence in re.split(r"(?<=[.!?;:])\s+", " ".join(narration.split())):
        words = sentence.split()
        if not words:
            continue
        while len(words) > MAX_CAPTION_WORDS:
            # pedaços de tamanho parecido: evita sobrar uma palavra sozinha
            size = -(-len(words) // -(-len(words) // MAX_CAPTION_WORDS))
            # na vírgula mais próxima, a voz faz a pausa no lugar certo
            last = min(MAX_CAPTION_WORDS, len(words) - MIN_CAPTION_WORDS)
            commas = [
                n
                for n in range(MIN_CAPTION_WORDS, last + 1)
                if words[n - 1].endswith(",")
            ]
            cut = min(commas, key=lambda n: abs(n - size), default=size)
            parts.append(" ".join(words[:cut]))
            words = words[cut:]
        parts.append(" ".join(words))

    return parts


def hurried_terminals(script: Script) -> list[str]:
    """Aviso: comandos demais entrando depressa demais para quem nunca os viu."""
    found = []
    for c, chapter in enumerate(script.chapters):
        for s, scene in enumerate(chapter.scenes):
            if not isinstance(scene.panel, Terminal):
                continue
            narration, marks = split_marks(scene.narration)
            words = len(narration.split())
            commands = {
                n
                for n, line in enumerate(scene.panel.lines, 1)
                if line.startswith("$ ")
            }
            # cada comando fica até o próximo; o último, até o fim da cena
            begins = sorted(before for item, before in marks if item in commands)
            pace = seconds_of(words) / words
            stays = [
                (end - begin) * pace
                for begin, end in zip(begins, [*begins[1:], words], strict=True)
            ]
            quick = sum(stay < MIN_COMMAND_SECONDS for stay in stays)
            if quick > MAX_QUICK_COMMANDS:
                found.append(f"chapters[{c}].scenes[{s}] ({quick} comandos)")
    if not found:
        return []
    return [
        (
            f"Terminal corrido: {', '.join(found)} com menos de {MIN_COMMAND_SECONDS} s "
            f"cada. Mostre até {MAX_QUICK_COMMANDS} por cena ou explique cada um"
        )
    ]


def _scene(scene: Scene, start: float, code: dict | None) -> dict:
    narration, marks = split_marks(scene.narration)
    total_words = len(narration.split())
    duration = seconds_of(total_words)

    timed = []
    spoken = 0
    for text in captions(narration):
        begin = start + duration * spoken / total_words
        spoken += len(text.split())
        end = start + duration * spoken / total_words
        timed.append({"text": text, "start": round(begin, 1), "end": round(end, 1)})

    # [posição na lista, segundo da cena]; os bullets são numerados depois da tela
    on_screen = scene.screen_items()
    cues: dict[str, list] = {"screen": [], "bullets": []}
    for item, before in marks:
        group, first = (
            ("screen", 1) if item <= on_screen else ("bullets", on_screen + 1)
        )
        cues[group].append([item - first, round(duration * before / total_words, 2)])

    return {
        "title": scene.title,
        "start": start,
        "duration": duration,
        "narration": narration,
        "captions": timed,
        "cues": cues,
        "highlight": scene.highlight,
        "arrows": [arrow.model_dump() for arrow in scene.arrows],
        "bullets": scene.bullets,
        "code": code,
        "panel": scene.panel.model_dump() if scene.panel else None,
    }
