"""Contrato do roteiro do vídeo: capítulos, cenas, narração e o que aparece na tela."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# a ordem em que o vídeo conta a história; todo tema precisa aparecer
TOPICS = ("overview", "flow", "data", "risk", "change")
MAX_WORDS_PER_SCENE = 60
MAX_CODE_LINES = 14
# mais que isso dilui a história: os demais fluxos ficam no relatório
MAX_FLOW_CHAPTERS = 3


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Arrow(_Model):
    source: str = Field(description="id do componente de onde sai")
    target: str = Field(description="id do componente onde chega")
    label: str = Field(min_length=1, max_length=40, description="O que passa")


class CodeCut(_Model):
    """Só o endereço: quem copia o código para a tela é o servidor."""

    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class Scene(_Model):
    title: str = Field(min_length=3, max_length=60)
    narration: str = Field(
        min_length=20,
        max_length=500,
        description=f"O que é falado, com no máximo {MAX_WORDS_PER_SCENE} palavras",
    )
    highlight: list[str] = Field(
        default_factory=list, max_length=8, description="ids acesos no diagrama"
    )
    arrows: list[Arrow] = Field(
        default_factory=list, max_length=4, description="Animadas nesta ordem"
    )
    bullets: list[str] = Field(default_factory=list, max_length=3)
    code: CodeCut | None = None


class Chapter(_Model):
    topic: Literal["overview", "flow", "data", "risk", "change"]
    title: str = Field(min_length=3, max_length=60)
    scenes: list[Scene] = Field(min_length=1, max_length=8)


class Script(_Model):
    title: str = Field(min_length=3, max_length=80)
    chapters: list[Chapter] = Field(min_length=5, max_length=12)
