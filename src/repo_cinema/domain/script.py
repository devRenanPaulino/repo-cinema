"""Contrato do roteiro do vídeo: capítulos, cenas, narração e o que aparece na tela."""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_WORDS_PER_SCENE = 60
MAX_CODE_LINES = 14
# medidos na página, com a menor letra que ela usa (14 px em 1280x720)
SCREEN_LETTERS = 125
SCREEN_LINES = 15
# uma seta pode resumir este tanto de ligações seguidas da análise
MAX_LINKS_PER_ARROW = 3
# a marca precisa de fala depois dela, para dar tempo de ver o item
MIN_WORDS_AFTER_MARK = 3
MAX_STILL_SECONDS = 8
# o completo só chega aqui com três fluxos que façam falta
MAX_FULL_SECONDS = 8 * 60
# o que dá para assistir sem os capítulos opcionais
MAX_CORE_SECONDS = 4 * 60
# capítulos que ficam no fim e podem ser pulados: falhas e publicação
OPTIONAL_TOPICS = ("risk", "release")
# uma tabela a cada tantas cenas; mais que isso, a tela só repete a fala
SCENES_PER_TABLE = 4

Mode = Literal["short", "full"]
Topic = Literal[
    "project", "overview", "flow", "decision", "data", "change", "risk", "release"
]


@dataclass(frozen=True)
class Format:
    """O que cada modo de vídeo exige."""

    # a ordem em que a história é contada; todo tema precisa aparecer, menos "release",
    # que só existe quando o material mostra como o projeto é publicado
    topics: tuple[Topic, ...]
    # mais que isso dilui a história: os demais fluxos ficam no relatório
    max_flows: int
    # faixa que o vídeo deve buscar; fora dela há aviso, nunca erro
    min_seconds: int
    max_seconds: int


FORMATS: dict[Mode, Format] = {
    "short": Format(("project", "overview", "flow", "decision"), 1, 0, 100),
    "full": Format(
        ("project", "overview", "flow", "data", "change", "risk", "release"),
        3,
        3 * 60,
        6 * 60,
    ),
}


def max_tables(scenes: int) -> int:
    return max(2, scenes // SCENES_PER_TABLE)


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
    focus: list[int] = Field(
        min_length=1,
        max_length=3,
        description="Números das linhas do arquivo de que a fala trata, na ordem em "
        "que é dito: cada uma acende na sua marca",
    )


Line = Annotated[str, Field(max_length=64)]
Cell = Annotated[str, Field(max_length=32)]
Bullet = Annotated[str, Field(min_length=1, max_length=32)]


class Request(_Model):
    """Um pedido HTTP e a resposta."""

    type: Literal["request"]
    method: Literal["GET", "POST", "PUT", "PATCH", "DELETE"]
    path: str = Field(min_length=1, max_length=70)
    sent: list[Line] = Field(default_factory=list, max_length=5)
    status: int | None = Field(default=None, ge=100, le=599)
    received: list[Line] = Field(default_factory=list, max_length=5)


class Terminal(_Model):
    """Comandos começam com "$ "; as outras linhas são a saída."""

    type: Literal["terminal"]
    lines: list[Line] = Field(min_length=1, max_length=8)


class Table(_Model):
    """Dados gravados, com colunas do código, ou um resumo em palavras comuns."""

    type: Literal["table"]
    title: str = Field(min_length=1, max_length=40)
    columns: list[Cell] = Field(min_length=1, max_length=5)
    rows: list[list[Cell]] = Field(default_factory=list, max_length=5)


class Tree(_Model):
    """Arquivos e pastas reais. focus: os que ficam em destaque desde a entrada."""

    type: Literal["tree"]
    paths: list[Annotated[str, Field(max_length=120)]] = Field(
        min_length=1, max_length=9
    )
    focus: list[str] = Field(default_factory=list, max_length=3)


class Number(_Model):
    """Um número em destaque, tirado do material."""

    type: Literal["number"]
    value: str = Field(min_length=1, max_length=12)
    label: str = Field(min_length=3, max_length=50)


class Picture(_Model):
    """Uma imagem do README, pelo id que veio em pictures."""

    type: Literal["picture"]
    id: str
    label: str = Field(default="", max_length=60)


Panel = Annotated[
    Request | Terminal | Table | Tree | Number | Picture, Field(discriminator="type")
]


class Scene(_Model):
    title: str = Field(min_length=3, max_length=60)
    narration: str = Field(
        min_length=20,
        max_length=500,
        description=f"O que é falado, com no máximo {MAX_WORDS_PER_SCENE} palavras, "
        "e as marcas [1], [2] onde cada item da tela entra",
    )
    highlight: list[str] = Field(
        default_factory=list,
        max_length=8,
        description="ids das peças. No diagrama, só para uma peça sozinha: as outras "
        "entram com arrows. Com code ou panel, dizem em que parte a cena está",
    )
    arrows: list[Arrow] = Field(
        default_factory=list,
        max_length=4,
        description="Animadas nesta ordem, só no diagrama: sem code nem panel",
    )
    bullets: list[Bullet] = Field(default_factory=list, max_length=3)
    code: CodeCut | None = None
    panel: Panel | None = Field(
        default=None, description="Ocupa o lugar do diagrama, como o code"
    )

    def screen_items(self) -> int:
        """Quantos itens da tela esperam uma marca na fala, sem contar bullets."""
        if self.code:
            return len(self.code.focus)
        match self.panel:
            case None:
                return len(self.arrows)
            case Request(status=status, received=received):
                return 2 if status or received else 1
            case Terminal(lines=items) | Table(rows=items) | Tree(paths=items):
                return len(items)
        # número e imagem entram inteiros
        return 0


class Chapter(_Model):
    topic: Topic
    title: str = Field(min_length=3, max_length=60)
    scenes: list[Scene] = Field(min_length=1, max_length=8)


class Script(_Model):
    mode: Mode = Field(description="O mesmo pedido em prepare_script")
    title: str = Field(min_length=3, max_length=80)
    chapters: list[Chapter] = Field(min_length=4, max_length=12)
