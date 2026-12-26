# Repo Cinema

Transforma um repositório de código em um vídeo curto que explica a arquitetura do sistema.

> **Status:** em construção. O ambiente está sendo preparado e o motor ainda não foi implementado.

## A ideia

Entender um projeto novo costuma levar horas de leitura. O Repo Cinema resume esse primeiro contato em um vídeo animado, que serve para quem está começando e para quem já tem experiência.

Você informa a URL de um repositório ou uma pasta local e recebe um `player.html` interativo e, se quiser, um `.mp4`.

O vídeo tem quatro cenas:

| Cena | O que mostra |
|---|---|
| 1. Contexto e entrada | Quem usa o sistema e por onde os pedidos chegam |
| 2. Caminho feliz | O fluxo principal, passo a passo |
| 3. Estado e persistência | O que é gravado, onde e como |
| 4. Trade-off e ponto crítico | O que se ganha, o que se paga e onde pode quebrar |

Cada cena combina camadas na mesma tela:

- **Jornada do usuário:** os passos da pessoa, acompanhando o fluxo técnico.
- **Explicação simples:** o que cada bloco faz, sem jargão.
- **Detalhe técnico:** tecnologia, protocolo e dados que trafegam.
- **Código real:** trechos com arquivo e número de linha.

## Princípios

- **Nada inventado:** todo bloco e trecho de código aponta para um arquivo que existe.
- **Sem API paga obrigatória:** quem escreve o roteiro é a LLM que a pessoa já usa.
- **Local primeiro:** o código é lido na máquina de quem roda.
- **Somente leitura:** o código do repositório analisado nunca é executado.

## Como vai funcionar

```
URL ou pasta
  -> abrir o repositório (URL: clone em pasta temporária)
  -> mapear o código, sem IA
  -> a LLM lê trechos e escreve o storyboard.json
  -> validar o roteiro, sem IA
  -> gerar a voz e sincronizar
  -> conferir o visual
  -> gerar player.html e .mp4
  -> apagar a pasta temporária
```

O MCP é a porta de entrada. A lógica fica no motor, separada, para poder ser testada sem um chat e usada por outras interfaces no futuro.

## Tecnologias

| Parte | Escolha |
|---|---|
| Linguagem | Python 3.13 |
| Ambiente e dependências | uv |
| Porta para a LLM | SDK oficial de MCP |
| Contrato do roteiro | Pydantic |
| Testes e padronização | pytest e ruff |
| Leitura do código (planejado) | Tree-sitter |
| Player | HTML, CSS e JavaScript puros |
| Exportação em vídeo (planejado) | Playwright e FFmpeg |

## Preparando o ambiente

Requisitos: [Git](https://git-scm.com/) e [uv](https://docs.astral.sh/uv/getting-started/installation/). O uv cria a `.venv` e baixa o Python, se precisar.

No Windows, para instalar o uv:

```powershell
winget install --id=astral-sh.uv -e
```

Depois de clonar o repositório, dentro da pasta:

```bash
uv sync
uv run repo-cinema
```

Testes e padronização:

```bash
uv run pytest
uv run ruff check .
```

## Primeira configuração do projeto

Estes passos já terão sido feitos por quem clonar o repositório depois do primeiro commit.

```bash
uv init --package --python 3.13
uv add "mcp[cli]" pydantic
uv add --dev pytest ruff
```

Primeiro commit, em uma branch separada:

```bash
git checkout -b chore/setup
git add .
git commit -m "chore: configura projeto e PR review"
git push -u origin chore/setup
```

## Revisão de PRs

O projeto usa o [mcp-pr-review](https://github.com/devRenanPaulino/mcp-pr-review), que funciona em qualquer ferramenta com suporte a MCP. Cadastre o servidor no arquivo de configuração da sua. Ele precisa de um token do GitHub na variável de ambiente `GITHUB_TOKEN`. Nunca coloque o token em um arquivo do projeto.

No chat da sua ferramenta, envie o link da PR e peça a revisão. O servidor oferece o prompt `review_pr`:

```
Revise esta PR: <link da PR>
```