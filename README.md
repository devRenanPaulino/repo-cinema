# Repo Cinema

Transforma um repositório de código em um diagrama completo da arquitetura, um relatório e um vídeo que explica o projeto.

> **Status:** em construção. O servidor MCP já analisa repositórios e entrega um `player.html` com o vídeo, o diagrama e o relatório.

## A ideia

Entender um projeto novo costuma levar horas de leitura. O Repo Cinema resume esse primeiro contato em um vídeo animado, que serve para quem está começando e para quem já tem experiência.

Você informa a URL de um repositório e recebe um `player.html`, um arquivo só, com três abas:

| Aba | O que traz |
|---|---|
| Vídeo | Primeiro o produto em uso e para quem serve, depois como ele funciona por dentro |
| Diagrama | Todas as peças do sistema, em grupos, e quem fala com quem; e uma visão geral, com quem usa e os serviços de fora |
| Relatório | O projeto em 1 minuto, por onde começar (o que instalar, o que cada comando faz), receitas "Quero mudar..." da mais fácil à mais difícil, com o código antes e depois, e, no fim, a análise completa, com a prova de cada afirmação |

O vídeo tem dois modos, que podem ficar no mesmo arquivo:

| Modo | Duração | Para quem | Capítulos |
|---|---|---|---|
| Curto (padrão) | de 80 a 95 segundos | Quem quer saber se o projeto serve para si | projeto, partes, um fluxo, uma decisão |
| Completo | essencial em até 4 minutos; com os opcionais, até 6 (8 com três fluxos que façam falta) | Quem vai trabalhar no projeto | projeto, partes, até três fluxos, dados, como mudar; no fim, opcionais, riscos e publicação |

As cenas mostram o que ajuda a entender aquele ponto: uma ilustração da tela do produto em uso, peças do diagrama, etapas numeradas, um termo explicado, código real com arquivo, linha e o que cada uma faz, uma mudança de exemplo (como é e como fica), terminal, pedido e resposta HTTP, tabela, árvore de pastas, um número ou uma tela que o README mostra. Se o README não tiver imagem aproveitável, o vídeo segue sem ela.

## Princípios

- **Nada inventado:** todo bloco e trecho de código aponta para um arquivo que existe.
- **Sem API paga obrigatória:** quem escreve o roteiro é a LLM que a pessoa já usa.
- **Local primeiro:** o código é lido na máquina de quem roda.
- **Somente leitura:** o código do repositório analisado nunca é executado.

## Como funciona

```
URL
  -> abrir o repositório (clone em pasta temporária)
  -> mapear o código e quem usa quem, sem IA
  -> a LLM lê os arquivos importantes e escreve a análise
  -> conferir as provas e as setas do diagrama, sem IA
  -> a LLM escreve o roteiro, curto ou completo
  -> validar o roteiro, sem IA
  -> gravar o player.html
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
| `tools/script.py` | Tools `prepare_script`, `view_picture` e `validate_script` | pronto |
| `services/script.py` | Confere o roteiro e monta os tempos de cada cena | pronto |
| `domain/script.py` | O que um roteiro precisa ter | pronto |
| `domain/storyboard.py` | Tempos e legendas de cada cena | pronto |
| `services/page.py` | Junta diagrama, relatório e vídeos em um arquivo | pronto |
| `domain/player.py` e `player.html` | A página, que funciona sem rede | pronto |
| `domain/diagram.py` | Confere as setas contra o código | pronto |
| `domain/diagram.js` e `diagram.css` | Desenha o diagrama e o exporta | pronto |
| `domain/repository_map.py` | O repositório em até 46 lugares numerados, para a LLM não se perder | pronto |
| `domain/pictures.py` e `services/pictures.py` | Telas do README que estão no clone | pronto |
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
| `domain/terms.py` | Explica as palavras comuns da programação que a página usa | pronto |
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
- O diagrama vai até 30 peças e 50 setas. Um sistema maior precisa agrupar partes em uma peça.
- A conferência das setas só vale para o que aparece em imports. Uma seta que o código não mostra sai tracejada. As regras do desenho e de onde vêm estão em `docs/diagrama.md`. HTTP, fila e banco não aparecem em imports e não são conferidos.
- Só entram no vídeo imagens PNG, JPEG e WebP que estão no próprio repositório: até três, de até 1,5 MB cada. Nada é baixado de outro endereço.
- Repositórios de mesmo dono e nome em hosts diferentes usam a mesma pasta de saída.
- No máximo 5 projetos abertos ao mesmo tempo. As pastas temporárias são apagadas quando o servidor encerra normalmente, mas podem sobrar se o processo for morto.
- O tamanho do repositório ainda não é limitado. Há apenas o clone raso e o tempo limite de 120 segundos.
- Símbolos e rotas só em Python, JavaScript, TypeScript, Java e C#. O prefixo da rota é somado quando está no mesmo arquivo, ou em um `include_router` do Python. Se for uma constante, a rota sai marcada com `incomplete_prefix`. Caminho escrito em constante fica vazio ou a rota não aparece.
- As dependências entre arquivos são calculadas em Python, JavaScript, TypeScript, Java, Kotlin, C#, Go, PHP, Rust, Ruby, Dart e Swift. São lidas do código sem compilar, então são aproximadas: não enxergam injeção por configuração, reflexão, nomes montados em tempo de execução nem, na maioria dos casos, o tipo de um valor. Rust e Dart são as mais incompletas. Os números estão em `tests/golden/README.md`. Os demais fatos vêm de padrões de texto.
- O validador confere se a prova existe e foi lida, não se ela sustenta a frase. Ele também avisa quando dois trechos citam a mesma linha com medidas diferentes.
- A tela do produto no vídeo é uma ilustração escrita pela LLM, não uma captura.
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
| Exportação em vídeo | O gravador do próprio navegador |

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

Tools disponíveis: `open_repository` (recebe a URL e devolve `project_id`), `map_repository` (lista os arquivos por importância), `read_file` (devolve um arquivo com linhas numeradas), `list_symbols` (classes e funções de um arquivo), `list_routes` (rotas HTTP do projeto), `analyze_architecture` (fatos do repositório), `validate_analysis` (confere a análise, monta o diagrama e o relatório e grava a página), `prepare_script` (instruções e material do roteiro, no modo `short` ou `full`), `view_picture` (mostra uma imagem do README), `validate_script` (confere o roteiro e grava o vídeo na página) e `close_repository` (apaga a pasta temporária).

O relatório segue sempre o mesmo modelo, montado pelo servidor: em 1 minuto, comece por aqui, quero mudar (uma receita por mudança, em ordem de dificuldade, com o código como é e como fica, e os valores iniciais do produto), como funciona (diagrama e fluxos), dados, decisões e riscos, tabelas para consulta (com o glossário e a cobertura da leitura) e a lista de onde conferir cada afirmação.

O resultado é um arquivo só, `repo-cinema-output/<dono>+<nome>/player.html`, na sua pasta de usuário, que continua lá depois que o clone é apagado. O diagrama e o relatório entram assim que a análise é aprovada, e o vídeo, quando o roteiro termina. A variável `REPO_CINEMA_OUTPUT` muda o local. Rodar de novo substitui o arquivo.

Para ver o vídeo, abra o `player.html` no Chrome ou no Edge. Um clique pausa, e o teclado segue o YouTube (espaço, setas, `F`). A aba Relatório mostra o documento e permite salvar em PDF. Quem recebe o arquivo recebe também o diagrama e o relatório. O botão de baixar grava o vídeo em MP4 pela própria aba, no Chrome ou no Edge, no tempo de duração dele, com a opção de gravar sua voz. Na aba Diagrama, arraste para mover, role para aproximar e clique em uma peça para ver o que ela faz, com quem fala e o link dos arquivos dela no repositório. No seletor, escolha a arquitetura completa, a visão geral ou só um fluxo; também dá para trocar o fundo. Para usar em outro lugar:

| Opção | Resultado |
|---|---|
| Baixar PNG ou Copiar imagem | A imagem pronta, com título e legenda, do que estiver escolhido no seletor |
| Abrir no draw.io | Abre já com o diagrama editável. O desenho vai no próprio endereço e não é enviado ao servidor |
| Abrir no Excalidraw | Copia o diagrama e abre o site. Lá, cole com `Ctrl+V` |
| Copiar Mermaid | Texto para README, Notion e GitHub |
| Baixar SVG, `.drawio` ou `.excalidraw` | O arquivo, para guardar ou importar |

Para gerar o player de novo com o molde atual, sem usar a LLM:

```bash
uv run python -m repo_cinema.player caminho/player.html
```

No cliente, use o prompt `explain_architecture` com a URL. No Claude Code:

```
/mcp__repo-cinema__explain_architecture https://github.com/dono/projeto
```

O segundo valor escolhe o vídeo: `short` (padrão), `full`, `both` (os dois) ou `none` (só diagrama e relatório).

```
/mcp__repo-cinema__explain_architecture https://github.com/dono/projeto both
```

Testes e padronização:

```bash
uv run pytest
uv run ruff check .
```

## Créditos

O mapa numerado do repositório, a conferência das setas e parte das orientações do vídeo curto se inspiram no [GitDiagram](https://github.com/ahmedkhaleel2004/gitdiagram), de licença MIT.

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