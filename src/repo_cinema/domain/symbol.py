"""O que extraímos do código: símbolos (classes, funções) e rotas."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Symbol:
    kind: str  # class, interface, function ou method
    name: str
    line: int
    end_line: int


@dataclass(frozen=True)
class Route:
    method: str  # GET, POST... ou ANY quando o código não diz
    path: str
    line: int
