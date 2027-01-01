# Regras do diagrama

O diagrama mostra o que o código mostra. As práticas abaixo dizem como desenhar o que existe, nunca o que o projeto deveria ter.

## Níveis

| Vista | O que tem |
|---|---|
| Arquitetura completa | Todas as peças e ligações. É a que abre, com o primeiro fluxo aceso. Um botão ao lado leva à visão geral |
| Visão geral | Quem usa, o sistema como uma peça só, com o que há dentro dele, e os serviços de fora. Cada um diz o que faz; as setas dizem tudo o que passa, não o protocolo |
| Fluxo | A mesma arquitetura completa, com outro caminho aceso e numerado. Nada muda de lugar. A escolha fica no seletor |

A visão geral é montada da mesma análise. Sem pessoa nem serviço externo, ela não aparece.

## Desenho

- Um tema só, claro. A cor diz o tipo da peça; o vermelho diz qual é o caminho aceso; o amarelo leva o número do passo.
- A leitura vai da esquerda para a direita: pessoas, grupos, serviços externos. Um grupo é um bloco; se for grande, ocupa colunas vizinhas. Um lugar pequeno pode ficar embaixo do anterior, para a arquitetura caber.
- O cálculo testa várias divisões em colunas e, nas melhores, troca peças de lugar enquanto caem, nesta ordem: cruzamentos, dobras e comprimento. O caminho principal pesa mais. A mesma análise dá sempre o mesmo desenho.
- As setas andam só pelos vãos e corredores, nunca por cima de uma peça. As que saem da mesma peça dividem o tronco.
- A seta acesa aponta no sentido dos passos; as outras saem de quem chama. A legenda diz as duas coisas. Se o fluxo vai e volta pela mesma ligação, é uma linha só, com uma ponta e um número em cada lado; entre duas peças coladas, são duas linhas.
- O número de um passo fica na seta, no trecho que é só dela, e nunca cobre um nome nem outro número. Passos que chegam pela mesma seta dividem uma pílula: "3 · 5". Sem ligação entre dois passos, a seta sai da peça acesa que chama a atual, e não do banco, da pessoa ou do serviço externo que só respondeu; se for preciso passar por outras peças, elas acendem sem número. A pessoa que volta a agir leva o número na própria caixa. Sem caminho, a ligação é vermelha e tracejada.
- Uma peça citada pelo nome no texto de um passo também acende, sem número.
- Duas peças com o mesmo nome de arquivo mostram também a pasta.
- As outras ligações e peças ficam discretas; "Todas as ligações" as mostra com força.
- A caixa mostra o arquivo principal, e cresce para o nome caber sem corte. Código no navegador ou no aparelho tem ícone próprio.
- Os passos ficam ao lado do desenho. Clicar numa peça troca os passos pelo painel dela: arquivo com link, o que faz e com quem fala.
- Com o mouse ou o foco do teclado numa peça, as vizinhas acendem e cada uma diz o que passa entre as duas.
- Ao abrir e ao trocar de fluxo, a arquitetura inteira aparece se a menor letra ficar com 11 px ou mais; se não, a vista enquadra o fluxo. Fluxos muito espalhados podem abrir com letra um pouco menor.
- PNG, SVG, draw.io, Excalidraw e Mermaid levam o caminho aceso. No draw.io, o texto de cada ligação aparece ao passar o mouse.

## Regras

| Regra | Onde | Base |
|---|---|---|
| Cada peça diz o tipo e, se o repositório mostrar, a tecnologia | `technology` | C4 |
| Cada seta tem um sentido só e diz como as peças falam; na visão geral, diz o que passa | `protocol`, `data` | C4 |
| A imagem exportada leva título e legenda | `diagram.js` | C4 |
| Cada fila ou tópico é uma peça, entre quem envia e quem recebe; com um lado só, há aviso | `diagram.py` | C4 |
| Mensagem se distingue de chamada direta pela ponta aberta e, com todas as ligações à mostra, pela cor. O tracejado continua sendo "o código lido não mostra a ligação" | `mode` | C4, Kleppmann |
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
