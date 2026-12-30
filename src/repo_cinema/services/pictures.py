"""Imagens do README que estão no próprio clone. Nada é baixado."""

import base64
from dataclasses import dataclass
from pathlib import PurePosixPath

from repo_cinema.domain import pictures
from repo_cinema.infra import file_system
from repo_cinema.services import mapping
from repo_cinema.services.repository import Project, get_project

MAX_PICTURES = 3
# vão dentro do HTML, então pesam no arquivo final
MAX_BYTES = 1_500_000


@dataclass(frozen=True)
class Picture:
    id: str
    path: str
    alt: str
    media_type: str
    width: int
    height: int
    data: bytes

    @property
    def data_url(self) -> str:
        text = base64.b64encode(self.data).decode("ascii")
        return f"data:{self.media_type};base64,{text}"


def pictures_of(project: Project) -> list[Picture]:
    cached = project.cache.get("pictures")
    if cached is not None:
        return cached

    found: list[Picture] = []
    # o README da raiz fala do produto; os das subpastas, de uma parte
    readme = next(
        (
            path
            for path, source in mapping.inventory_of(project).files.items()
            if source.lines and _is_main_readme(path)
        ),
        None,
    )
    if readme:
        _, text = mapping.load_text(project.project_id, readme)
        folder = PurePosixPath(readme).parent.as_posix()
        # o slug pode ter o projeto no meio, no Azure: só importa dono e nome
        slug = f"{project.slug.split('+')[0]}/{project.name}"
        for item in pictures.candidates(text, "" if folder == "." else folder, slug):
            data = file_system.read_bytes(project.path, item.path, MAX_BYTES)
            shape = pictures.probe(data) if data else None
            if data and shape and pictures.is_useful(*shape[1:]):
                number = len(found) + 1
                found.append(Picture(f"img{number}", item.path, item.alt, *shape, data))
            if len(found) == MAX_PICTURES:
                break

    project.cache["pictures"] = found
    return found


def view_picture(project_id: str, picture_id: str) -> Picture:
    for item in pictures_of(get_project(project_id)):
        if item.id == picture_id:
            return item
    raise ValueError(f"Imagem não encontrada: {picture_id}")


def _is_main_readme(path: str) -> bool:
    folder, _, name = path.lower().rpartition("/")
    return folder in ("", "docs", ".github") and name in (
        "readme.md",
        "readme.markdown",
        "readme",
    )
