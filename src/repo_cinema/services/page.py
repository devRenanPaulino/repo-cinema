"""Junta o que já existe do projeto em um player.html: diagrama, relatório e vídeos."""

from pathlib import Path

from repo_cinema.domain import player, terms
from repo_cinema.infra import output
from repo_cinema.services import pictures
from repo_cinema.services.repository import Project

FILENAME = "player.html"


def save(project: Project) -> Path:
    videos = project.cache.get("videos", {})
    used = {
        scene["panel"]["id"]
        for video in videos.values()
        for chapter in video["chapters"]
        for scene in chapter["scenes"]
        if scene["panel"] and scene["panel"]["type"] == "picture"
    }
    analysis = project.cache.get("analysis")
    report = project.cache.get("report", "")
    known = analysis.glossary if analysis else []
    # a dica da página: a análise vence, e das comuns só vão as que aparecem
    seen = " ".join([report, *_told(videos)])
    board = {
        "name": project.name,
        "file_url": project.file_url,
        "report": report,
        **project.cache.get("diagram", {}),
        "glossary": [t.model_dump() for t in (*known, *terms.common_in(seen, known))],
        # o curto primeiro: é o que abre
        "videos": [videos[mode] for mode in ("short", "full") if mode in videos],
        "pictures": {
            item.id: {"src": item.data_url, "alt": item.alt}
            for item in pictures.pictures_of(project)
            if item.id in used
        },
    }
    path = output.save(project.slug, FILENAME, player.render(board))
    # arquivos que versões anteriores deixavam ao lado
    output.remove(project.slug, "relatorio.md", "storyboard.json")
    return path


def _told(videos: dict[str, dict]) -> list[str]:
    return [
        scene["narration"]
        for video in videos.values()
        for chapter in video["chapters"]
        for scene in chapter["scenes"]
    ]
