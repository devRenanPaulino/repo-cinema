"""Contrato da análise de arquitetura: o que a LLM precisa responder, e com qual prova."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Model):
    path: str = Field(description="Caminho devolvido por map_repository")
    start_line: int = Field(ge=1)
    end_line: int = Field(ge=1)


class Claim(_Model):
    """Uma afirmação, separando o que está no código do que foi deduzido."""

    text: str = Field(min_length=3, max_length=400)
    kind: Literal["fact", "inference", "unknown"] = Field(
        description="fact: está no código. inference: dedução. unknown: não achei"
    )
    evidence: list[Evidence] = Field(default_factory=list, max_length=8)


class Folder(_Model):
    path: str
    purpose: str = Field(min_length=3, max_length=200)


class Component(_Model):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str = Field(min_length=1, max_length=40)
    kind: Literal[
        "person",
        "screen",
        "service",
        "database",
        "cache",
        "storage",
        "queue",
        "job",
        "gateway",
        "cdn",
        "external",
    ]
    group: str = Field(
        default="",
        max_length=30,
        description="Parte do produto a que pertence. Vazio para pessoa e externo",
    )
    technology: str = Field(
        default="", max_length=30, description='Com o que é feita: "React", "Redis"'
    )
    place: Literal["", "browser", "device", "server"] = Field(
        default="",
        description="Onde roda. device: app instalado ou linha de comando",
    )
    responsibility: str = Field(min_length=3, max_length=200)
    paths: list[str] = Field(
        default_factory=list,
        max_length=12,
        description="Arquivos ou pastas do file_map que a peça representa",
    )
    evidence: list[Evidence] = Field(min_length=1, max_length=8)


class Connection(_Model):
    source: str = Field(description="id do componente de origem")
    target: str = Field(description="id do componente de destino")
    protocol: str = Field(min_length=1, max_length=40)
    data: str = Field(min_length=1, max_length=120, description="O que trafega")
    mode: Literal["", "sync", "async"] = Field(
        default="",
        description="sync: quem chama espera a resposta. async: deixa a mensagem e segue",
    )
    evidence: list[Evidence] = Field(min_length=1, max_length=8)


class Step(_Model):
    component: str = Field(description="id do componente")
    action: str = Field(min_length=3, max_length=200)
    evidence: list[Evidence] = Field(min_length=1, max_length=8)


class Flow(_Model):
    name: str = Field(min_length=3, max_length=80)
    steps: list[Step] = Field(min_length=2, max_length=15)
    on_error: Claim


class Decision(_Model):
    choice: str = Field(min_length=3, max_length=200)
    gain: str = Field(min_length=3, max_length=200)
    cost: str = Field(min_length=3, max_length=200)
    reason: Claim = Field(description="O porquê. Sem registro no código, use unknown")
    alternative: str = Field(
        default="",
        max_length=160,
        description="O que foi deixado de lado e o que custaria. Se o código ou os "
        'documentos não dizem, comece com "Dedução:"',
    )


class Failure(_Model):
    trigger: str = Field(min_length=3, max_length=200, description="O que quebra")
    effect: Claim
    production: bool = Field(
        default=False,
        description="Risco de quem publica: serviço exposto, sem backup, rota aberta",
    )


class Unknown(_Model):
    question: str = Field(min_length=3, max_length=300, description="O que não sei")
    reason: str = Field(min_length=3, max_length=300, description="Por que não sei")


class Operations(_Model):
    configuration: list[Claim] = Field(min_length=1, max_length=10)
    deploy: list[Claim] = Field(min_length=1, max_length=10)
    ci: list[Claim] = Field(min_length=1, max_length=10)
    observability: list[Claim] = Field(min_length=1, max_length=10)
    tests: list[Claim] = Field(min_length=1, max_length=10)


class Term(_Model):
    term: str = Field(min_length=1, max_length=40)
    meaning: str = Field(
        min_length=3, max_length=160, description="Para que serve, em palavras simples"
    )


class StartFile(_Model):
    path: str
    why: str = Field(min_length=3, max_length=120, description="O que se aprende nele")


Command = Annotated[str, Field(min_length=1, max_length=120)]
Need = Annotated[str, Field(min_length=3, max_length=100)]
Explanation = Annotated[str, Field(min_length=3, max_length=80)]
CodeLine = Annotated[str, Field(max_length=160)]


class Caution(_Model):
    command: int = Field(ge=1, description="Número do item de run, a partir de 1")
    text: str = Field(
        min_length=3, max_length=140, description="O que ele apaga ou muda sem volta"
    )


class StartHere(_Model):
    needs: list[Need] = Field(
        default_factory=list,
        max_length=5,
        description="O que instalar antes, com a versão que o projeto pede e para quê",
    )
    run: list[Command] = Field(
        default_factory=list,
        max_length=6,
        description="Comandos do projeto, na ordem: instalar, rodar, testar",
    )
    explain: list[Explanation] = Field(
        default_factory=list,
        max_length=6,
        description="Um por item de run: o que o comando faz",
    )
    result: str = Field(
        default="", max_length=140, description="O endereço a abrir e o que se vê"
    )
    result_after: int | None = Field(
        default=None,
        ge=1,
        description="Número do comando de run depois do qual o endereço abre",
    )
    account: str = Field(
        default="",
        max_length=140,
        description="Como entrar na primeira vez: o arquivo e o nome das variáveis da "
        "conta inicial, nunca o valor",
    )
    cautions: list[Caution] = Field(
        default_factory=list,
        max_length=4,
        description="Comandos que apagam ou trocam dados",
    )
    pull_request: list[Claim] = Field(
        default_factory=list,
        max_length=4,
        description="O que se exige antes do PR: testes, padrão do código, título",
    )
    files: list[StartFile] = Field(default_factory=list, max_length=4)


class RecipeStep(_Model):
    path: str = Field(description="Arquivo ou pasta que se edita")
    line: int | None = Field(
        default=None, ge=1, description="A linha a mudar, já lida com read_file"
    )
    change: str = Field(min_length=3, max_length=160)
    before: list[CodeLine] = Field(
        default_factory=list,
        max_length=8,
        description="As linhas atuais, inteiras, como estão no arquivo",
    )
    after: list[CodeLine] = Field(
        default_factory=list,
        max_length=8,
        description="Como elas ficam. Sozinho, é código novo",
    )


class Recipe(_Model):
    """Uma mudança comum, do arquivo ao teste."""

    goal: str = Field(
        min_length=3, max_length=80, description='Completa "Quero...": "mudar um texto"'
    )
    level: Literal["", "small", "medium", "deep"] = Field(
        default="",
        description="small: poucos lugares. medium: de ponta a ponta. deep: muda dado, "
        "protocolo ou regra e exige compatibilidade",
    )
    steps: list[RecipeStep] = Field(min_length=1, max_length=8)
    check: str = Field(
        min_length=3,
        max_length=160,
        description="Como ver o resultado e o comando de teste completo, entre `, com "
        "a pasta ou o contêiner onde roda",
    )
    similar: str = Field(
        default="",
        max_length=200,
        description="Como fazer outra do mesmo tipo: onde achar a peça irmã",
    )
    risk: str = Field(default="", max_length=160, description="O que mais ela afeta")


class Default(_Model):
    """Um valor com que o produto começa."""

    name: str = Field(min_length=2, max_length=60, description='"Cor do traço"')
    value: str = Field(min_length=1, max_length=60)
    path: str
    line: int = Field(ge=1, description="Onde o valor é definido")


class Analysis(_Model):
    summary: str = Field(
        min_length=20, max_length=600, description="O que é e o que resolve"
    )
    audience: str = Field(
        min_length=3, max_length=200, description="Para quem é, em palavras simples"
    )
    uses: list[Claim] = Field(
        min_length=1, max_length=5, description="O que as pessoas fazem com ele"
    )
    folders: list[Folder] = Field(min_length=1, max_length=30)
    components: list[Component] = Field(min_length=2, max_length=30)
    connections: list[Connection] = Field(min_length=1, max_length=50)
    flows: list[Flow] = Field(min_length=1, max_length=5)
    data: list[Claim] = Field(min_length=1, max_length=20)
    decisions: list[Decision] = Field(min_length=2, max_length=10)
    failures: list[Failure] = Field(min_length=2, max_length=14)
    operations: Operations
    how_to_change: list[Claim] = Field(min_length=1, max_length=10)
    unknowns: list[Unknown] = Field(min_length=1, max_length=20)
    # opcionais: uma análise antiga continua valendo sem eles
    glossary: list[Term] = Field(
        default_factory=list,
        max_length=20,
        description="Nomes técnicos e do projeto que o vídeo e o relatório usam",
    )
    start_here: StartHere | None = None
    recipes: list[Recipe] = Field(default_factory=list, max_length=8)
    defaults: list[Default] = Field(
        default_factory=list,
        max_length=12,
        description="Valores iniciais que quem usa o produto percebe",
    )
