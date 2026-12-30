# Painel: notas de quem assiste

Mede o que os testes automáticos não medem: se o `player.html` ensina. Avaliadores simulados (ver [perfis.md](perfis.md)) assistem, dão notas e respondem um quiz sobre um repositório num commit fixo. Meta: todas as médias acima de 8.

Não é um teste do `pytest`: o motor não chama modelo nenhum. Quem roda o painel é o seu assistente de código.

## Como rodar

1. Gere o `player.html` pelo servidor MCP, com o repositório no commit indicado no gabarito e `video` em `both`.
2. Confira as metas que não dependem de opinião:

       uv run python scripts/panel.py metrics caminho/player.html

3. Prepare o material numa pasta nova ou vazia, uma por rodada (a primeira vez pede um navegador: `uv run --with playwright playwright install chromium`):

       uv run --with playwright --with pillow python scripts/panel.py prepare caminho/player.html pasta

4. Peça ao assistente: "Rode o painel de tests/golden/panel na pasta `pasta`, um agente separado por perfil, seguindo avaliador.md. Depois corrija o quiz com o gabarito e ponha em cada `.json` os campos `comuns` (soma de 0 a 20) e `tarefas` (0 a 6)."
5. Some:

       uv run python scripts/panel.py score pasta/resultados

Compare sempre com os mesmos perfis e o mesmo repositório, e anote a rodada em `excalidraw/historico.md`. Cada avaliador varia um pouco de uma rodada para outra: diferença de poucos décimos não é melhora.
