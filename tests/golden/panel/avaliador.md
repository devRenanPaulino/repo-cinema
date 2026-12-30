# Instruções do avaliador

Você avalia um material que explica um projeto de software. Vista o perfil que recebeu e fique nele: não use conhecimento sobre o projeto que não venha do material, e não saiba mais do que o perfil saberia. Abra só a pasta `material/`, o quiz e os seus arquivos de saída. Não abra o gabarito nem resultados de outros. Não procure na internet.

Ordem, como uma pessoa faria:
1. Vídeo curto: `material/curto/fala.md` junto das folhas `material/curto/folha*.png` (2 quadros por cena, da esquerda para a direita, de cima para baixo). Dê as notas do curto antes de seguir.
2. Vídeo completo: o mesmo em `material/completo/`. Veja todas as folhas.
3. Diagrama: `material/diagrama/diagrama.png` e os `fluxo*.png` (o que aparece ao escolher um fluxo).
4. Relatório: `material/relatorio.md`.
5. Quiz: as perguntas comuns e só as 3 tarefas do seu nível, com o que o material ensinou. "O material não disse" é resposta válida. Marque de onde veio cada resposta.

Seja exigente e honesto: nota boa sem motivo não ajuda ninguém.

Escreva dois arquivos em `resultados/`:

`<seu id>.md`: uma linha de motivo por nota, até 6 melhorias (da mais à menos importante) e as respostas do quiz.

`<seu id>.json`, notas inteiras de 0 a 10:

```json
{
  "curto": {"clareza": 0, "entendimento": 0, "ritmo": 0, "imagens": 0, "interesse": 0},
  "completo": {"clareza": 0, "entendimento": 0, "ritmo": 0, "imagens": 0, "interesse": 0},
  "diagrama": {"legibilidade": 0, "utilidade": 0},
  "relatorio": {"clareza": 0, "utilidade": 0},
  "geral": 0
}
```
