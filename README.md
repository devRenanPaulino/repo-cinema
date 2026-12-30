# Repo Cinema

Transforma um repositório de código em um vídeo curto que explica a arquitetura do sistema.

> **Status:** em construção. Já funcionam a validação da URL, a pasta temporária e o clone. O servidor MCP já analisa repositórios, gera o relatório, o roteiro e um `player.html` com o vídeo, o relatório e o download do vídeo.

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
  -> a LLM lê os arquivos importantes e escreve o storyboard.json
  -> validar o roteiro, sem IA
  -> gerar a voz e sincronizar
  -> conferir o visual
  -> gerar player.html e .mp4
  -> apagar a pasta temporária
```

O MCP é a porta de entrada. A lógica fica no motor, separada, para poder ser testada sem um chat e usada por outras interfaces no futuro.

## Arquitetura

O código é dividido em camadas. Cada uma só chama as que estão abaixo dela.

```
server.py  ->  tools  ->  services  ->  domain e infra
```

| Caminho em `src/repo_cinema/` | Responsabilidade | Situação |
|---|---|---|
| `server.py` | Cria o servidor MCP e registra as tools | pronto |
| `tools/repository.py` | Tools que a LLM chama para abrir o repositório | pronto |
| `services/repository.py` | Junta os passos: validar a URL, clonar e guardar o projeto em memória | pronto |
| `prompts.py` | Roteiro de investigação (`explain_architecture`) e instruções do vídeo | pronto |
| `tools/script.py` | Tools `prepare_script` e `validate_script` | pronto |
| `services/script.py` | Confere o roteiro e grava o storyboard | pronto |
| `domain/script.py` | O que um roteiro precisa ter | pronto |
| `domain/storyboard.py` | Tempos e legendas de cada cena | pronto |
| `domain/player.py` e `player.html` | O vídeo no navegador, em uma página sem rede | pronto |
| `domain/redaction.py` | Esconde segredos nos trechos de código do vídeo | pronto |
| `infra/output.py` | Grava os arquivos entregues ao usuário | pronto |
| `tools/architecture.py` | Tools `analyze_architecture` e `validate_analysis` | pronto |
| `services/architecture.py` | Reúne os fatos e valida a análise | pronto |
| `domain/facts.py` | Imports, tabelas, serviços e variáveis, sem IA | pronto |
| `services/dependencies.py` | Quem usa quem, arquivo a arquivo | pronto |
| `domain/import_graph.py` e `domain/source_file.py` | Liga nomes usados aos arquivos que os declaram | pronto |
| `domain/js_modules.py` | Apelidos do tsconfig e pacotes de monorepo | pronto |
| `infra/import_parser.py` | Lê declarações e usos com o Tree-sitter | pronto |
| `domain/analysis.py` | O que a análise precisa responder | pronto |
| `domain/report.py` | Gera o relatório com o diagrama | pronto |
| `tools/symbols.py` | Tools `list_symbols` e `list_routes` | pronto |
| `services/symbols.py` | Símbolos de um arquivo e rotas do projeto | pronto |
| `infra/code_parser.py` | Símbolos e rotas, com o Tree-sitter | pronto |
| `domain/symbol.py` | O que é um símbolo e uma rota | pronto |
| `tools/mapping.py` | Tools `map_repository` e `read_file` | pronto |
| `services/mapping.py` | Monta o mapa do projeto e numera as linhas | pronto |
| `domain/file_rules.py` | O que entra no mapa e a importância de cada arquivo | pronto |
| `infra/file_system.py` | Único módulo que lê os arquivos clonados | pronto |
| `domain/repo_url.py` | `RepoUrl`: só existe se a URL for válida | pronto |
| `infra/workspace.py` | Cria e remove a pasta temporária | pronto |
| `infra/git.py` | Único arquivo que executa o Git | pronto |

Os testes ficam em `tests/`, separados por camada. Para medir a leitura de dependências em repositórios reais, veja `tests/golden/README.md`.

## Segurança

- **URL:** só `https`, de hosts permitidos, sem usuário ou senha. A variável `ALLOWED_GIT_HOSTS` acrescenta outros hosts.
- **Comando:** o Git recebe uma lista de argumentos, sem shell, o que evita injeção de comandos.
- **Clone:** raso (`--depth 1`), sem links simbólicos, sem baixar arquivos do Git LFS e com tempo limite.
- **Leitura:** só arquivos que estão no mapa. Links, binários e arquivos que costumam guardar segredos (`.env`, chaves, certificados) ficam de fora.
- **Conteúdo:** o motor não executa nada do repositório analisado. Quem abrir a pasta e rodar o projeto por fora não está protegido.

## Limites atuais

- O vídeo pode mostrar trechos de código. Senhas e chaves em formatos comuns são mascaradas, mas não há garantia: revise antes de compartilhar o vídeo de um repositório privado.
- A voz do player usa uma voz em português instalada no sistema. Sem ela, ficam só as legendas.
- A análise fica em memória. Se o servidor reiniciar, é preciso analisar de novo.
- O diagrama do player foi pensado para até cerca de 12 peças. Com 20, fica apertado.
- Repositórios de mesmo dono e nome em hosts diferentes usam a mesma pasta de saída.
- No máximo 5 projetos abertos ao mesmo tempo. As pastas temporárias são apagadas quando o servidor encerra normalmente, mas podem sobrar se o processo for morto.
- O tamanho do repositório ainda não é limitado. Há apenas o clone raso e o tempo limite de 120 segundos.
- Símbolos e rotas só em Python, JavaScript, TypeScript, Java e C#. O prefixo da rota é somado quando está no mesmo arquivo, ou em um `include_router` do Python. Se for uma constante, a rota sai marcada com `incomplete_prefix`. Caminho escrito em constante fica vazio ou a rota não aparece.
- As dependências entre arquivos são calculadas em Python, JavaScript, TypeScript, Java, Kotlin, C#, Go, PHP, Rust, Ruby, Dart e Swift. São lidas do código sem compilar, então são aproximadas: não enxergam injeção por configuração, reflexão, nomes montados em tempo de execução nem, na maioria dos casos, o tipo de um valor. Rust e Dart são as mais incompletas. Os números estão em `tests/golden/README.md`. Os demais fatos vêm de padrões de texto.
- O validador confere se a prova existe e foi lida, não se ela sustenta a frase.
- A importância dos arquivos é estimada só pelo nome e pela pasta.
- O filtro de segredos olha o nome do arquivo. Uma senha escrita dentro do código ainda chega à LLM.
- O mapa vai até 20 mil arquivos, e arquivos acima de 2 MB são listados, mas não lidos.
- Subgrupos do GitLab (`grupo/subgrupo/projeto`) ainda não são aceitos.

## Tecnologias

| Parte | Escolha |
|---|---|
| Linguagem | Python 3.13 |
| Ambiente e dependências | uv |
| Porta para a LLM | SDK oficial de MCP |
| Contrato do roteiro | Pydantic |
| Testes e padronização | pytest e ruff |
| Leitura do código | Tree-sitter |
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

O último comando inicia o servidor MCP e fica esperando uma ferramenta se conectar. Use `Ctrl+C` para sair.

Tools disponíveis: `open_repository` (recebe a URL e devolve `project_id`), `map_repository` (lista os arquivos por importância), `read_file` (devolve um arquivo com linhas numeradas), `list_symbols` (classes e funções de um arquivo), `list_routes` (rotas HTTP do projeto), `analyze_architecture` (fatos do repositório), `validate_analysis` (confere a análise, monta o relatório e o grava), `prepare_script` (instruções e material do roteiro), `validate_script` (confere o roteiro e grava o player) e `close_repository` (apaga a pasta temporária).

O relatório segue sempre o mesmo modelo, montado pelo servidor: visão geral com diagrama, como as peças conversam, fluxos, dados, decisões, riscos, operação, por onde mudar, pastas, o que ficou de fora (com a cobertura da leitura) e a lista de onde conferir cada afirmação.

O resultado é um arquivo só, `repo-cinema-output/<dono>+<nome>/player.html`, na sua pasta de usuário, que continua lá depois que o clone é apagado. O diagrama e o relatório entram assim que a análise é aprovada, e o vídeo, quando o roteiro termina. A variável `REPO_CINEMA_OUTPUT` muda o local. Rodar de novo substitui o arquivo.

Para ver o vídeo, abra o `player.html` no Chrome ou no Edge. Um clique pausa, e o teclado segue o YouTube (espaço, setas, `F`). A aba Relatório mostra o documento e permite salvar em PDF. Quem recebe o arquivo recebe também o relatório. O botão de baixar grava o vídeo em MP4 pela própria aba, no Chrome ou no Edge, no tempo de duração dele, com a opção de gravar sua voz. Para gerar o player de novo com o molde atual, sem usar a LLM:

```bash
uv run python -m repo_cinema.player caminho/player.html
```

No cliente, use o prompt `explain_architecture` com a URL. No Claude Code:

```
/mcp__repo-cinema__explain_architecture https://github.com/dono/projeto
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