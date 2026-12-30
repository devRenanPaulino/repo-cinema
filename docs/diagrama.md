# Regras do diagrama

O diagrama mostra o que o código mostra. As práticas abaixo dizem como desenhar o que existe, nunca o que o projeto deveria ter.

## Níveis

| Vista | O que tem |
|---|---|
| Arquitetura completa | Todas as peças. É a que abre |
| Visão geral | Quem usa, o sistema como uma peça só e os serviços de fora. As setas dizem o que passa, não o protocolo, com o texto inteiro |
| Fluxo | Só as peças de um caminho |

A visão geral é montada da mesma análise. Sem pessoa nem serviço externo, ela não aparece.

## Regras

| Regra | Onde | Base |
|---|---|---|
| Cada peça diz o tipo e, se o repositório mostrar, a tecnologia | `technology` | C4 |
| Cada seta tem um sentido só e diz como as peças falam; na visão geral, diz o que passa | `protocol`, `data` | C4 |
| A imagem exportada leva título e legenda | `diagram.js` | C4 |
| Cada fila ou tópico é uma peça, entre quem envia e quem recebe; com um lado só, há aviso | `diagram.py` | C4 |
| Mensagem se distingue de chamada direta pela cor e pela ponta aberta. O tracejado continua sendo "o código lido não mostra a ligação" | `mode` | C4, Kleppmann |
| A peça diz se guarda o dado original ou uma cópia que pode ser refeita, e de onde ela vem | `responsibility` | Kleppmann |
| Cache, arquivos, porta de entrada (proxy ou balanceador) e CDN têm tipo próprio | `kind` | Xu |
| Pessoa não fala direto com banco, cache, fila ou tarefa: falta a tela, o comando ou o serviço | `diagram.py` | prática geral |
| Molduras separam o que roda no navegador, no aparelho, no servidor e fora do sistema | `place` | C4, adaptado |

Os campos novos são opcionais: uma análise antiga continua válida e sai sem molduras. As regras geram avisos, não erros.

## Fontes

- **Conferido em 30/12/2026, no site oficial do C4:** [notação](https://c4model.com/diagrams/notation), [contexto](https://c4model.com/diagrams/system-context), [contêineres](https://c4model.com/diagrams/container) e [filas e tópicos](https://c4model.com/abstractions/queues-and-topics). O C4 deixa balanceador e réplicas para o diagrama de implantação; aqui a porta de entrada aparece no completo se estiver no repositório.
- ***Designing Data-Intensive Applications*, Martin Kleppmann:** o sumário e notas de leitores confirmam os temas (serviços e mensagens, dado original e derivado). As regras partem de conhecimento geral, sem consulta ao texto do livro.
- ***System Design Interview*, Alex Xu:** só resumos públicos do primeiro capítulo. As regras partem de conhecimento geral.
- ***System Design Workbook 2026*, Matheus Fidelis:** só a [descrição](https://leanpub.com/system-design-workbook-2026) é pública (observabilidade, confiabilidade, escalabilidade, consistência, resiliência e padrões). Nenhuma regra acima vem dele.
