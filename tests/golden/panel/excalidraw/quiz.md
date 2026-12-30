# Quiz: você entendeu o Excalidraw?

Responda com suas palavras. Cite arquivos ou funções quando souber. Responda a parte comum e as três tarefas do seu nível.

## Comuns a todos

1. O que é o Excalidraw? Que partes o repositório entrega?
2. Para quem ele é?
3. Como se usa: (a) como pessoa que quer desenhar e (b) como dev que quer colocar o editor no próprio app?
4. O que acontece, do clique ao soltar o mouse, quando você desenha um retângulo no excalidraw.com?
5. Onde o desenho é salvo quando você está sozinho? E numa sala colaborativa?
6. Como funciona a colaboração em tempo real? Que papel tem cada servidor?
7. Como funciona a criptografia? O que o servidor consegue e não consegue ver?
8. Duas pessoas editam o mesmo elemento ao mesmo tempo, ou uma apaga o que a outra edita. O que acontece?
9. O servidor cai no meio de uma sessão. O que continua funcionando e o que se perde ou fica em risco?
10. De que formas dá para exportar ou compartilhar um desenho? Qual delas permite reabrir e continuar editando?

## Tarefas: iniciante

- I1. Fazer com que os novos elementos nasçam com traço mais grosso. Onde você mexe e o que precisa observar ao testar?
- I2. Trocar o atalho do modo Zen (hoje Alt+Z) por outro. Onde você mexe?
- I3. Trocar o nome "Modo Zen" na interface. Onde você mexe, inclusive nos outros idiomas?

## Tarefas: pleno

- P1. Aumentar o limite de tamanho de imagem de 4 MiB para 8 MiB no excalidraw.com. O que precisa mudar e o que verificar?
- P2. Criar uma nova opção liga/desliga do canvas, com atalho e item de menu ou paleta de comandos, lembrada após recarregar. Que peças você cria ou altera?
- P3. Adicionar a escala de exportação 4x. Onde mexe e que riscos verifica?

## Tarefas: sênior

- S1. Adicionar um novo tipo de elemento (ex.: triângulo). Que camadas precisam mudar e qual o risco com clientes em versão antiga?
- S2. Hoje um elemento apagado há mais de 24 h deixa de ser sincronizado. Querem reduzir para 1 h (ou remover a lápide na hora). Qual o risco e como você o trataria?
- S3. Querem que edições simultâneas em propriedades diferentes do mesmo elemento (um muda a cor, outro move) sejam ambas preservadas. O que isso exige e o que pode quebrar?
