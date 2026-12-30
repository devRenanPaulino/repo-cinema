"""Contrato da análise de arquitetura: o que a LLM precisa responder, e com qual prova."""

from typing import Literal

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


class Failure(_Model):
    trigger: str = Field(min_length=3, max_length=200, description="O que quebra")
    effect: Claim


class Unknown(_Model):
    question: str = Field(min_length=3, max_length=300, description="O que não sei")
    reason: str = Field(min_length=3, max_length=300, description="Por que não sei")


class Operations(_Model):
    configuration: list[Claim] = Field(min_length=1, max_length=10)
    deploy: list[Claim] = Field(min_length=1, max_length=10)
    ci: list[Claim] = Field(min_length=1, max_length=10)
    observability: list[Claim] = Field(min_length=1, max_length=10)
    tests: list[Claim] = Field(min_length=1, max_length=10)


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
    failures: list[Failure] = Field(min_length=2, max_length=12)
    operations: Operations
    how_to_change: list[Claim] = Field(min_length=1, max_length=10)
    unknowns: list[Unknown] = Field(min_length=1, max_length=20)
