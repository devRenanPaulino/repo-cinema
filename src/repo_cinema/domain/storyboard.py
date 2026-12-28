"""Transforma o roteiro no storyboard que o player vai tocar: tempos e legendas."""

import re

from repo_cinema.domain.analysis import Analysis
from repo_cinema.domain.script import Scene, Script

# fala calma em português; o áudio vai substituir esta estimativa
WORDS_PER_SECOND = 2.4
MIN_SCENE_SECONDS = 4.0
MAX_CAPTION_WORDS = 12


def build(
    name: str,
    analysis: Analysis,
    script: Script,
    code: dict[tuple[int, int], dict],
) -> dict:
    """code: (capítulo, cena) -> trecho real do arquivo."""
    start = 0.0
    chapters = []

    for c, chapter in enumerate(script.chapters):
        scenes = []
        for s, scene in enumerate(chapter.scenes):
            item = _scene(scene, start, code.get((c, s)))
            start = round(start + item["duration"], 1)
            scenes.append(item)
        chapters.append(
            {"topic": chapter.topic, "title": chapter.title, "scenes": scenes}
        )

    return {
        "name": name,
        "title": script.title,
        "duration": start,
        "components": [
            {"id": c.id, "name": c.name, "kind": c.kind} for c in analysis.components
        ],
        "connections": [
            {"source": c.source, "target": c.target, "protocol": c.protocol}
            for c in analysis.connections
        ],
        "chapters": chapters,
    }


def captions(narration: str) -> list[str]:
    """Quebra a fala em legendas curtas, sem juntar frases diferentes."""
    parts: list[str] = []

    for sentence in re.split(r"(?<=[.!?;:])\s+", " ".join(narration.split())):
        words = sentence.split()
        if not words:
            continue
        # pedaços de tamanho parecido: evita sobrar uma palavra sozinha
        count = -(-len(words) // MAX_CAPTION_WORDS)
        size = -(-len(words) // count)
        parts += [" ".join(words[i : i + size]) for i in range(0, len(words), size)]

    return parts


def _scene(scene: Scene, start: float, code: dict | None) -> dict:
    total_words = len(scene.narration.split())
    duration = round(max(MIN_SCENE_SECONDS, total_words / WORDS_PER_SECOND), 1)

    timed = []
    spoken = 0
    for text in captions(scene.narration):
        begin = start + duration * spoken / total_words
        spoken += len(text.split())
        end = start + duration * spoken / total_words
        timed.append({"text": text, "start": round(begin, 1), "end": round(end, 1)})

    return {
        "title": scene.title,
        "start": start,
        "duration": duration,
        "narration": scene.narration,
        "captions": timed,
        "highlight": scene.highlight,
        "arrows": [arrow.model_dump() for arrow in scene.arrows],
        "bullets": scene.bullets,
        "code": code,
    }
