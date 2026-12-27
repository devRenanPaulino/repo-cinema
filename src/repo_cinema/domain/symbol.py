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
    # variável do roteador que declarou a rota (Python), para achar o include_router
    router: str = ""


@dataclass(frozen=True)
class RouterInclude:
    """app.include_router(users.router, prefix="/x")."""

    parent: str
    child: str
    # None quando o prefixo é uma constante e não dá para saber o texto
    prefix: str | None
