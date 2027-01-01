"""Contrato do roteiro do vídeo: capítulos, cenas, narração e o que aparece na tela."""

from dataclasses import dataclass
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_WORDS_PER_SCENE = 60
MAX_CODE_LINES = 14
MAX_DIFF_LINES = 6
# vale para os dois lados: a linha vizinha que não muda é repetida em after
MAX_DIFF_LETTERS = 90
# medidos na página, com a menor letra que ela usa (14 px em 1280x720)
SCREEN_LETTERS = 125
SCREEN_LINES = 15
# uma seta pode resumir este tanto de ligações seguidas da análise
MAX_LINKS_PER_ARROW = 3
# a marca precisa de fala depois dela, para dar tempo de ver o item
MIN_WORDS_AFTER_MARK = 3
MAX_STILL_SECONDS = 8
# número e termo entram inteiros e não têm marca: dá para ler enquanto a fala segue
MAX_STILL_CARD_SECONDS = 12
# o completo só chega aqui com três fluxos que façam falta
MAX_FULL_SECONDS = 8 * 60
# o que dá para assistir sem os capítulos opcionais
MAX_CORE_SECONDS = 4 * 60
# capítulos que ficam no fim e podem ser pulados: falhas e publicação
OPTIONAL_TOPICS = ("risk", "release")
# uma tabela a cada tantas cenas; mais que isso, a tela só repete a fala
SCENES_PER_TABLE = 4

# no completo, quanto se espera até ver o sistema funcionando
MAX_SECONDS_BEFORE_FLOW = 40
# o curto conta uma ideia só: mais peças que isso ninguém guarda
MAX_SHORT_PIECES = 5
# o mesmo tipo de tela em cenas seguidas cansa
MAX_SAME_SCREEN = 2
# mais que isso de uma vez, quem assiste se perde
MAX_NEW_PIECES = 3
# mais comandos que isto em uma cena só com tempo para ler cada um
MAX_QUICK_COMMANDS = 2
MIN_COMMAND_SECONDS = 8
# a tela do produto é dividida nesta grade
MOCK_COLUMNS = 12
MOCK_ROWS = 8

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
    # em quantas cenas se vê o produto em uso, no mínimo, e cartões numerados, no máximo
    min_mocks: int
    max_steps: int


FORMATS: dict[Mode, Format] = {
    "short": Format(("project", "overview", "flow", "decision"), 1, 0, 100, 2, 2),
    "full": Format(
        ("project", "overview", "flow", "data", "change", "risk", "release"),
        3,
        3 * 60,
        6 * 60,
        3,
        4,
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
    notes: list[Annotated[str, Field(min_length=3, max_length=60)]] = Field(
        default_factory=list,
        max_length=3,
        description="Uma por linha de focus: o que ela faz, em português",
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


class StepCard(_Model):
    title: str = Field(min_length=1, max_length=28)
    detail: str = Field(min_length=1, max_length=70)


class Steps(_Model):
    """Cartões numerados, ligados em sequência: etapas, usos ou resumo."""

    type: Literal["steps"]
    items: list[StepCard] = Field(min_length=2, max_length=4)


class Term(_Model):
    """Explica um nome técnico na hora em que ele aparece."""

    type: Literal["term"]
    name: str = Field(min_length=1, max_length=28)
    meaning: str = Field(min_length=3, max_length=110)
    example: str = Field(default="", max_length=70)


class Diff(_Model):
    """Um exemplo de mudança: o servidor copia as linhas atuais do arquivo."""

    type: Literal["diff"]
    path: str
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)
    after: list[Annotated[str, Field(max_length=MAX_DIFF_LETTERS)]] = Field(
        min_length=1, max_length=6, description="Como essas mesmas linhas ficam"
    )
    note: str = Field(default="", max_length=70)


class MockBlock(_Model):
    """Uma parte da tela, em uma grade de 12 colunas por 8 linhas."""

    shape: Literal[
        "text",
        "button",
        "input",
        "box",
        "card",
        "list",
        "alert",
        "avatar",
        "cursor",
        "grid",
        "toggle",
        "image",
        "bar",
    ]
    text: str = Field(
        default="", max_length=36, description='Em grid, o tamanho da malha: "20"'
    )
    x: int = Field(ge=0)
    y: int = Field(ge=0)
    w: int = Field(ge=1)
    h: int = Field(ge=1)
    step: int = Field(
        default=0, ge=0, le=8, description="Marca em que entra. 0: já está na tela"
    )
    until: int | None = Field(
        default=None, ge=1, le=8, description="Marca em que sai. Vazio: fica até o fim"
    )
    tone: Literal["white", "blue", "yellow", "red", "green"] = Field(
        default="white", description="Cor de box e card"
    )


class MockScreen(_Model):
    kind: Literal["browser", "phone", "desktop"]
    title: str = Field(
        min_length=1, max_length=40, description="Endereço ou nome da tela"
    )
    who: str = Field(default="", max_length=18, description="De quem é a tela")
    blocks: list[MockBlock] = Field(min_length=1, max_length=10)


class Mock(_Model):
    """Ilustração simples da tela do produto em uso."""

    type: Literal["mock"]
    screens: list[MockScreen] = Field(min_length=1, max_length=2)
    note: str = Field(default="", max_length=70)

    def marks(self) -> set[int]:
        """As marcas em que algo entra ou sai."""
        blocks = [block for screen in self.screens for block in screen.blocks]
        return {n for b in blocks for n in (b.step, b.until) if n}


Panel = Annotated[
    Request | Terminal | Table | Tree | Number | Picture | Steps | Term | Diff | Mock,
    Field(discriminator="type"),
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
            case Diff():
                return 2  # como é e como fica
            case Mock():
                return max(self.panel.marks(), default=0)
            case (
                Terminal(lines=items)
                | Table(rows=items)
                | Tree(paths=items)
                | Steps(items=items)
            ):
                return len(items)
        # número, imagem e termo entram inteiros
        return 0


class Chapter(_Model):
    topic: Topic
    title: str = Field(min_length=3, max_length=60)
    recap: str = Field(
        default="",
        max_length=70,
        description="O que ficou do capítulo: aparece na passagem para o seguinte",
    )
    scenes: list[Scene] = Field(min_length=1, max_length=8)


class Script(_Model):
    mode: Mode = Field(description="O mesmo pedido em prepare_script")
    title: str = Field(min_length=3, max_length=80)
    chapters: list[Chapter] = Field(min_length=4, max_length=12)
