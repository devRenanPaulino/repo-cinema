"""O que um arquivo de código declara, importa e usa, sem depender da linguagem."""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Import:
    # nome ou caminho como foi escrito, com as partes separadas por "."
    target: str
    # apelido dado no arquivo; vazio quando não há
    alias: str = ""
    # "using X;" ou "import x.*": traz tudo o que houver dentro
    wildcard: bool = False
    # itens pedidos pelo nome: (nome aqui, nome na origem)
    names: tuple[tuple[str, str], ...] = ()
    # o arquivo repassa o que importa ("export ... from", "pub use")
    exported: bool = False


@dataclass
class ParsedFile:
    # "js", "go", "cs", "jvm", "php", "rust", "ruby", "dart" ou "swift"
    family: str
    package: str = ""
    # C#: um arquivo pode ter vários; lá "declares" já vem com o namespace
    namespaces: set[str] = field(default_factory=set)
    declares: set[str] = field(default_factory=set)
    imports: list[Import] = field(default_factory=list)
    # nomes usados sem qualificador
    names: set[str] = field(default_factory=set)
    # usos com qualificador, como ("adapters", "NewTrainerGrpc") ou ("", "a.b.C")
    qualified: set[tuple[str, str]] = field(default_factory=set)
    # métodos que outro arquivo pode chamar num valor (Go, extensões do C#)
    members: set[str] = field(default_factory=set)
    # nomes de métodos chamados em um valor
    calls: set[str] = field(default_factory=set)
