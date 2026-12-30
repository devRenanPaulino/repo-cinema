# Gabarito: quiz Excalidraw

Base: https://github.com/excalidraw/excalidraw no commit `65d0ecd`. Caminhos relativos ao repositório. Onde texto e código divergem, vale o código.

## Como pontuar

- Cada item vale 0, 1 ou 2. Os critérios estão em cada item.
- Regra geral: 0 = errado, vazio ou genérico; 1 = ideia certa, mas incompleta ou com um erro menor; 2 = todos os pontos essenciais, sem erro grave.
- Uma afirmação grave e falsa (ex.: "o servidor lê os desenhos") limita o item a 1.
- Citar arquivo ou linha não é exigido nas comuns. Nas tarefas, apontar o lugar certo é exigido.
- Comuns: máximo 20. Tarefas do nível: máximo 6. Total por pessoa: 26.

## Comuns

### 1. O que é
**Esperado:** quadro branco virtual open source (MIT), estilo desenhado à mão, com colaboração e criptografia ponta a ponta. O repositório é um monorepo com o editor, publicado como componente React `@excalidraw/excalidraw` (`packages/`), e o app excalidraw.com (`excalidraw-app/`), que acrescenta colaboração, PWA, salvamento local e links.
**Evidência:** `README.md` (parágrafo de abertura, "Features" e "Excalidraw.com"); https://github.com/excalidraw/excalidraw
**Pontos:** 2 = quadro branco + distinção entre pacote e app; 1 = só "app de desenho/diagramas"; 0 = errado.

### 2. Para quem
**Esperado:** quem quer esboçar diagramas e wireframes, sozinho ou em grupo; devs que querem embutir o editor no próprio app. Times que querem workspace hospedado têm o Excalidraw+ (produto pago, à parte).
**Evidência:** `README.md` (abertura, "Quick start", "Excalidraw+" na linha 97 em diante)
**Pontos:** 2 = usuários finais e devs integradores; 1 = só um dos dois; 0 = nenhum.

### 3. Como usar
**Esperado:** (a) abrir excalidraw.com, sem instalar; escolher ferramenta e desenhar; compartilhar pelo botão de compartilhar/colaboração. (b) instalar `react react-dom @excalidraw/excalidraw`, importar `@excalidraw/excalidraw/index.css`, renderizar `<Excalidraw />` num contêiner com altura; em SSR (Next.js), carregar só no cliente.
**Evidência:** `packages/excalidraw/README.md:1-75`
**Pontos:** 2 = uso final + instalação com CSS e altura (ou SSR); 1 = só um lado, ou sem os dois cuidados; 0 = errado.

### 4. O que acontece ao desenhar
**Esperado:** pointerdown cria o elemento (`newElement`) e o insere na cena; ao arrastar, o elemento é mutado (dimensões; `version` sobe e `versionNonce` é sorteado de novo) e desenhado num canvas próprio para o elemento novo; no pointerup é finalizado (se ficou invisivelmente pequeno, é removido); o store registra para o histórico (undo) e `onChange` dispara. No app, `onChange` envia à sala (se colaborando) e salva localmente (se não estiver pausado). O desenho é em canvas, não em elementos DOM/SVG.
**Evidência:** `packages/excalidraw/components/App.tsx:9055-9130` (criação), `:2719` (`NewElementCanvas`), `:10001` e `:11273` (mutação/arrasto), `:10213-10230` (descarte), `:4639-4649` (`store.commit` e `onChange`); `packages/element/src/mutateElement.ts:145-146`; `excalidraw-app/App.tsx:723-735`
**Pontos:** 2 = cria, atualiza no arrasto, finaliza e onChange leva a salvar/sincronizar; 1 = só a parte visual ou só o salvamento; 0 = errado.

### 5. Onde é salvo
**Esperado:** sozinho: no próprio navegador. Elementos não apagados e appState em `localStorage` (chaves `excalidraw` e `excalidraw-state`, com debounce de 300 ms); imagens e biblioteca em IndexedDB. Nada vai ao servidor sem compartilhar. Em sala: o salvamento local é **pausado** e a cena cifrada vai para o Firestore (`scenes/{roomId}`, a cada 20 s no máximo e ao sair); imagens cifradas no Firebase Storage. Também pausa com a aba oculta.
**Evidência:** `excalidraw-app/data/LocalData.ts:49,73-108,125-173,236-262`; `excalidraw-app/collab/Collab.tsx:640,1357-1370`; `excalidraw-app/data/firebase.ts:190-250`
**Nota:** o post de 2020 diz que nada é guardado no servidor. Está desatualizado.
**Pontos:** 2 = localStorage + IndexedDB e Firebase cifrado na sala; 1 = só um dos cenários; 0 = "no servidor" para o uso solo.

### 6. Colaboração em tempo real
**Esperado:** cliente Socket.IO fala com um servidor de retransmissão (repositório separado, `excalidraw-room`) que repassa mensagens cifradas aos membros da sala sem interpretar o desenho. Enviam-se só os elementos que mudaram (e, no formato novo, patches), com sincronização completa periódica (20 s). Ponteiro, seleção e status vão junto, em parte como mensagens voláteis. Quem entra recebe a cena de um membro (eles se revezam); se ninguém enviar em 5 s, ou a conexão falhar, carrega do Firebase. Cada cliente reconcilia localmente. A sala é o link `#room=id,chave`.
**Evidência:** `excalidraw-app/collab/Portal.tsx:198-221,324-420`; `excalidraw-app/collab/joinAnswers.ts:1-41`; `excalidraw-app/collab/Collab.tsx:716-721,1312-1356`; `excalidraw-app/app_constants.ts:3,6`; `dev-docs/docs/introduction/development.mdx:35`; https://plus.excalidraw.com/blog/building-excalidraw-p2p-collaboration-feature (modelo "pseudo-P2P")
**Pontos:** 2 = relay sem lógica + envio de mudanças + merge no cliente + persistência/entrada na sala; 1 = "websocket sincroniza" sem papéis; 0 = P2P direto (WebRTC) ou servidor decide o merge.

### 7. Criptografia
**Esperado:** AES-GCM de 128 bits no navegador, chave gerada no cliente, IV aleatório por mensagem. A chave vai no fragmento da URL (`#room=...,chave` ou `#json=id,chave`), que o navegador não envia ao servidor. Relay, Firestore, Storage e backend de links recebem só o cifrado. O servidor ainda vê metadados: id da sala, conexões, tamanhos, horários, `sceneVersion`, e eventos de "seguir usuário" (sem cifra). Quem tem o link lê e edita.
**Evidência:** `packages/excalidraw/data/encryption.ts:5-9,11-30,50-78`; `packages/common/src/constants.ts:545`; `excalidraw-app/data/index.ts:41-46,173-178,296-300`; `excalidraw-app/data/firebase.ts:176-188`; `excalidraw-app/collab/Portal.tsx` (`broadcastUserFollowed` usa `socket.emit` direto); https://plus.excalidraw.com/blog/end-to-end-encryption
**Nota:** o post fala em IV fixo de zeros; hoje isso só sobrevive como leitura de links antigos (`excalidraw-app/data/index.ts:199-201`).
**Pontos:** 2 = cifra no cliente + chave no fragmento + servidor só vê cifrado (metadados ou risco do link são bônus, não exigidos); 1 = "é ponta a ponta" sem explicar a chave; 0 = HTTPS apenas, ou servidor tem a chave.

### 8. Conflito e exclusão
**Esperado:** resolução por elemento inteiro (não por propriedade), sem CRDT/OT. Vence a maior `version`; no empate, o **menor** `versionNonce`. Exceção: o elemento que você está redimensionando ou criando não é sobrescrito. Apagar é marcar `isDeleted` (lápide), o que é uma mudança de versão como outra qualquer: entre apagar e editar, vence pela mesma regra. A lápide é sincronizada por 24 h. A ordem das camadas usa índice fracionário.
**Evidência:** `packages/excalidraw/data/reconcile.ts:23-46,75-119`; `excalidraw-app/data/syncable.ts:13-23`; `excalidraw-app/app_constants.ts:8`; post de colaboração (versionNonce e tombstones)
**Pontos:** 2 = version, desempate por nonce, lápide e perda possível de uma das edições; 1 = "a última vence" ou só parte; 0 = "as duas são mescladas" ou trava de edição.

### 9. Se o servidor cair
**Esperado:** há servidores diferentes.
- Relay (WebSocket) fora: some o tempo real (cursores, mudanças ao vivo). Dá para continuar desenhando; o salvamento no Firebase continua. Na reconexão, o cliente relê o Firebase, reconcilia e salva. Se cair já na entrada, carrega do Firebase.
- Firebase fora: o tempo real segue, mas nada é persistido, imagens falham, aparece erro e há aviso ao fechar a aba. Como o salvamento local está pausado na sala, o trabalho fica em risco: exportar para arquivo.
- Backend de links fora: não cria nem abre links `#json`.
- Uso solo: nada quebra com o app já carregado (local-first, PWA). Estando offline, não dá para iniciar colaboração.

**Evidência:** `excalidraw-app/collab/Collab.tsx:365-406,640,651-687,1015-1039`; `excalidraw-app/data/index.ts:216-256,262-321`; `excalidraw-app/App.tsx:832-834`; `README.md` ("PWA support", "Local-first")
**Pontos:** 2 = separa relay de armazenamento e cita risco ou recuperação; 1 = "continua local, perde o tempo real"; 0 = "tudo para" ou "nada se perde nunca".

### 10. Exportação
**Esperado:** PNG, SVG, copiar para a área de transferência, arquivo `.excalidraw` (JSON) e link compartilhável somente leitura (cópia cifrada; quem abre edita a própria cópia). Reabrem para edição: `.excalidraw` e PNG/SVG com a cena embutida (opção "embed scene").
**Evidência:** `packages/excalidraw/data/index.ts:117-296`; `packages/excalidraw/data/json.ts:47-70`; `packages/excalidraw/components/ImageExportDialog.tsx:614-617`; `excalidraw-app/data/index.ts:262-321`; `README.md` ("Shareable links")
**Pontos:** 2 = ao menos PNG, SVG, `.excalidraw`, link, e sabe o que reabre; 1 = lista parcial; 0 = errado.

## Iniciante

### I1. Traço padrão mais grosso
**Esperado:** mudar `DEFAULT_ELEMENT_STROKE_WIDTH_KEY` (`"medium"` para `"bold"`), usado por `appState.currentItemStrokeWidthKey`. Ao testar: a preferência fica salva no navegador, então limpar o `localStorage` ou usar janela anônima; rodar os testes (snapshots podem mudar). Alterar os números de `STROKE_WIDTH` muda o significado de cada opção, não só o padrão.
**Evidência:** `packages/common/src/constants.ts:611-663`; `packages/excalidraw/appState.ts:106,265`
**Pontos:** 2 = lugar certo + armadilha do valor salvo; 1 = lugar certo sem a armadilha, ou mexe em `STROKE_WIDTH`; 0 = lugar errado.

### I2. Atalho do modo Zen
**Esperado:** três lugares: `keyTest` da ação, mapa de atalhos e diálogo de ajuda (texto fixo). Conferir conflito com outros atalhos.
**Evidência:** `packages/excalidraw/actions/actionToggleZenMode.tsx:34-35`; `packages/excalidraw/actions/shortcuts.ts:103`; `packages/excalidraw/components/HelpDialog.tsx:294-297`
**Pontos:** 2 = `keyTest` + pelo menos os dois textos; 1 = só `keyTest`, ou só os textos com noção do resto; 0 = lugar errado.

### I3. Renomear "Modo Zen"
**Esperado:** chave `buttons.zenMode` em `locales/en.json` (e, se o texto de saída também mudar, `exitZenMode`). Demais idiomas são traduzidos pela comunidade via Crowdin, não editados à mão. Não renomear a chave nem `zenModeEnabled`.
**Evidência:** `packages/excalidraw/locales/en.json:272-274`; `packages/excalidraw/locales/pt-BR.json:266`; `crowdin.yml`
**Pontos:** 2 = `en.json` + Crowdin; 1 = só `en.json` ou edita todos à mão; 0 = texto fixo em componente.

## Pleno

### P1. Imagem de 4 para 8 MiB
**Esperado:** dois limites: o do editor (`DEFAULT_IMAGE_OPTIONS.maxFileSizeBytes`, ou a prop `imageOptions`) e o do upload do app (`FILE_UPLOAD_MAX_BYTES`, usado na sala e nos links). Mudar só um quebra um dos caminhos. Verificar: limites do backend (as regras de Storage do repositório não limitam tamanho; produção pode diferir), memória e IndexedDB, banda e custo dos colaboradores, redimensionamento por `maxWidthOrHeight`, mensagens de erro.
**Evidência:** `packages/excalidraw/appState.ts:439`; `packages/excalidraw/components/App.tsx:10689-10705`; `excalidraw-app/app_constants.ts:10-11`; `excalidraw-app/collab/Collab.tsx:193-197`; `excalidraw-app/data/index.ts:284-288`; `excalidraw-app/data/FileManager.ts:255-261`; `firebase-project/storage.rules`
**Pontos:** 2 = os dois limites + uma verificação; 1 = só um limite; 0 = lugar errado.

### P2. Nova opção liga/desliga
**Esperado:** campo em `AppState` (tipo), valor padrão e regra de persistência em `appState.ts` (`browser: true`); ação com `register`, `perform`, `checked`, `keyTest`; exportar em `actions/index.ts`; nome no tipo de ação e em `shortcuts.ts`; menu ou paleta de comandos; ajuda; texto em `en.json`; o efeito em si; testes e snapshots. Modelo: modo Zen.
**Evidência:** `packages/excalidraw/actions/actionToggleZenMode.tsx`; `packages/excalidraw/actions/index.ts:81`; `packages/excalidraw/actions/shortcuts.ts:32,103`; `packages/excalidraw/appState.ts:246-265`; `packages/excalidraw/components/CommandPalette/CommandPalette.tsx:409`
**Pontos:** 2 = estado + persistência + ação registrada + UI/atalho; 1 = esquece persistência ou registro; 0 = `useState` isolado num componente.

### P3. Exportar em 4x
**Esperado:** acrescentar 4 em `EXPORT_SCALES` e conferir o diálogo que a consome. Riscos: canvas/imagem grande demais para o navegador, limite da área de transferência, memória e tempo; testar cenas grandes e mensagens de erro.
**Evidência:** `packages/common/src/constants.ts:537`; `packages/excalidraw/components/ImageExportDialog.tsx`; `packages/excalidraw/data/index.ts:202-230`; `packages/excalidraw/scene/tiledPng.ts`
**Pontos:** 2 = constante + risco de tamanho; 1 = só a constante; 0 = lugar errado.

## Sênior

### S1. Novo tipo de elemento
**Esperado:** tipo e union (`types.ts`), `typeChecks`, criação, forma (`shape.ts`), renderização em canvas e SVG, colisão, distância, limites, binding de setas e texto, restauração, conversões (`transform.ts`), ferramenta na barra, atalho, tradução, testes. Risco: `restoreElement` devolve `null` para tipo desconhecido, então cliente antigo **filtra** o elemento (não o vê, e pode gravar arquivo ou cena sem ele). Precisa de plano de compatibilidade (ex.: lançar a leitura antes da ferramenta).
**Evidência:** `packages/element/src/types.ts:265-276`; `packages/excalidraw/data/restore.ts:590,775-803`; `packages/element/src/shape.ts:324`; `packages/element/src/collision.ts:640`; `packages/element/src/distance.ts:38`; `packages/element/src/renderElement.ts:460`; `packages/excalidraw/renderer/staticSvgScene.ts:158`
**Pontos:** 2 = várias camadas (modelo, geometria, render, restore, UI) + risco de cliente antigo; 1 = só camadas ou só o risco; 0 = "adicionar um botão".

### S2. Encurtar a vida da lápide
**Esperado:** quem ficou desconectado e ainda tem o elemento vivo não recebe a lápide. A reconciliação mantém elementos locais ausentes no remoto, então ao reconectar o elemento **ressuscita** e é salvo de volta. Também afeta abas antigas e mensagens perdidas. Tratamento: manter prazo longo, guardar ids apagados de forma compacta, ou forçar recarga/descartar estado após o prazo; testar offline e reconexão. A janela atual de 24 h já tem o mesmo risco, só que menor.
**Evidência:** `excalidraw-app/data/syncable.ts:13-23`; `packages/excalidraw/data/reconcile.ts:104-110`; `excalidraw-app/collab/Collab.tsx:1015-1033`; `excalidraw-app/data/firebase.ts:221-230`
**Nota:** o cenário de ressurreição é inferência da leitura do código, não foi reproduzido.
**Pontos:** 2 = explica a ressurreição + mitigação viável; 1 = "pode dar inconsistência" sem mecanismo; 0 = "sem risco, só economiza espaço".

### S3. Merge por propriedade
**Esperado:** `version`/`versionNonce` são por elemento; precisaria de versão por campo, CRDT ou operações/patches com base. Os patches atuais só economizam banda e exigem a revisão base; o conflito continua por elemento. Mudar: reconciliação (também usada ao salvar no Firebase), formato de dados e migração, restore, undo/redo, invariantes entre campos (pontos de seta, texto ligado, bindings), convergência determinística e clientes antigos na mesma sala.
**Evidência:** `packages/excalidraw/data/reconcile.ts:23-46`; `excalidraw-app/data/firebase.ts:221-230`; `excalidraw-app/collab/Collab.tsx:752-766,1046-1060`; `excalidraw-app/collab/Portal.tsx:84-92` (negociação de formato); `packages/history/src/delta.ts`
**Pontos:** 2 = novo metadado/modelo + compatibilidade + pelo menos um invariante ou undo; 1 = "usar CRDT" sem impactos; 0 = "juntar os objetos".
