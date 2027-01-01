"use strict";
/* Diagrama completo da arquitetura: posições, desenho, navegação e exportação.
   Tudo é calculado aqui, sem biblioteca e sem rede. */
const Diagram = (() => {
// medidas em múltiplos de 4: pontas e trilhos de seta caem na mesma grade e as retas ficam retas
const NH = 56, GAP = 24, PAD = 12, TITLE = 24, GRID = 4, LANE = 12;
const MIN_W = 140, MAX_W = 200, MIN_GUTTER = 40, ICON = 28;
// letras da caixa: nome e linha de baixo
const NAME = 15, SUB = 14;
const FONT = '"Segoe UI",system-ui,-apple-system,Roboto,sans-serif';
const T = {back: "#ffffff", group: "#f4f5f4", border: "#d5d8d6", ink: "#16181d", dim: "#555b66", quiet: "#d0d4d6", faint: "#8d949a", line: "#555b66", message: "#b0307a", live: "#d5232f", mark: "#ffc629"};
const measure = document.createElement("canvas").getContext("2d");
function textWidth(text, size, weight = 400) {
  measure.font = `${weight} ${size}px ${FONT}`;
  return measure.measureText(text).width;
}
function clip(text, size, weight, max) {
  if (textWidth(text, size, weight) <= max) return text;
  // por caractere inteiro: meio emoji faria a exportação falhar
  const chars = [...text];
  while (chars.length > 1 && textWidth(chars.join("") + "…", size, weight) > max) chars.pop();
  return chars.join("").trimEnd() + "…";
}
// quebra entre palavras; a que não cabe sozinha (nome de arquivo, de pacote) quebra num sinal ou numa maiúscula
function wrap(text, size, weight, max) {
  const lines = [], fits = line => textWidth(line, size, weight) <= max;
  for (const word of text.split(" ")) {
    const parts = fits(word) ? [word] : word.split(/(?<=[-_./])|(?<=\p{Ll})(?=\p{Lu})/u);
    parts.forEach((part, i) => {
      const longer = lines.length ? lines.at(-1) + (i ? "" : " ") + part : part;
      if (lines.length && fits(longer)) lines[lines.length - 1] = longer;
      else lines.push(part);
    });
  }
  return lines.map(line => clip(line, size, weight, max));
}
// mistura a cor do tipo com o fundo, em hexadecimal: os programas de fora não leem color-mix
function mix(color, back, amount) {
  const part = i => Math.round(parseInt(color.slice(i, i + 2), 16) * amount + parseInt(back.slice(i, i + 2), 16) * (1 - amount));
  return "#" + [1, 3, 5].map(i => part(i).toString(16).padStart(2, "0")).join("");
}

/* ---------- dados ---------- */
// onde a peça roda, de quem usa para dentro; as sem lugar ficam no meio, sem moldura
const SYSTEM = "_system"; // o id de uma peça nunca começa com _
const PLACES = {browser: "No navegador", device: "No aparelho", "": "", server: "No servidor", outside: "Fora do sistema"};
const RANK = Object.keys(PLACES);
const GENERIC = /^chamada( (de|da) (fun[cç][aã]o|m[eé]todo))?$/i;
const baseOf = path => path.replace(/\/$/, "").split("/").at(-1);
// várias ligações entre as mesmas peças, no mesmo sentido, viram uma seta só;
// chamada direta e mensagem não se misturam
function prepare(board) {
  const ids = new Set(board.components.map(c => c.id));
  const pairs = new Map();
  for (const c of board.connections) {
    if (c.source === c.target || !ids.has(c.source) || !ids.has(c.target)) continue;
    const key = `${c.source} ${c.target} ${!!c.async}`;
    const pair = pairs.get(key) ?? {from: c.source, to: c.target, labels: [], details: [], dashed: true, async: !!c.async};
    // "chamada de função" repetido em toda seta só atrapalha: seta sem texto é isso
    if (!GENERIC.test(c.protocol.trim()) && !pair.labels.includes(c.protocol)) pair.labels.push(c.protocol);
    if (c.data) pair.details.push(c.data);
    pair.dashed &&= !!c.dashed;
    pairs.set(key, pair);
  }
  const edges = [...pairs.values()].map((e, i) => ({...e, i, label: e.labels.join(" / ")}));
  // o mesmo nome de arquivo em duas peças: nelas a pasta vai junto
  const files = new Map();
  for (const c of board.components) { const file = mainFile(c)?.path; if (file) files.set(baseOf(file), (files.get(baseOf(file)) ?? new Set()).add(file)); }
  const nodes = board.components.map(c => ({...c, twin: files.get(baseOf(mainFile(c)?.path ?? ""))?.size > 1}));
  const data = {nodes, edges, bands: bandsOf(nodes)};
  addGhosts(data, board.flows ?? []);
  // as posições favorecem o caminho principal, seja qual for o que está aceso
  const paths = (board.flows ?? []).map(flow => path(data, flow)).filter(Boolean);
  data.main = paths[0]?.wires ?? new Map();
  // a seta que algum fluxo percorre ao contrário não divide o tronco com as outras: os sentidos se confundiriam
  data.turned = new Set(data.edges.filter(e => paths.some(p => p.heads.get(e.i)?.has(e.from) && !p.heads.get(e.i).has(e.to))).map(e => e.i));
  return data;
}

// a visão geral, nível de contexto do C4: quem usa, o sistema como uma peça só e o que é de fora
function context(board) {
  const around = board.components.filter(c => c.kind === "person" || c.kind === "external");
  if (!around.length || around.length === board.components.length) return null;
  const ids = new Set(around.map(c => c.id)), end = id => ids.has(id) ? id : SYSTEM;
  const known = new Set(board.components.map(c => c.id));
  // aqui importa o que passa, não o protocolo
  const connections = board.connections.filter(c => known.has(c.source) && known.has(c.target))
    .map(c => ({...c, source: end(c.source), target: end(c.target), protocol: c.data || c.protocol, data: ""}));
  const inside = bandsOf(board.components.filter(c => !ids.has(c.id))), names = new Map(board.components.map(c => [c.id, c]));
  const parts = inside.map(({name, ids: own}) => ({name, kind: kindOf(names.get(own[0])), items: own.map(id => names.get(id).name)}));
  const system = {id: SYSTEM, name: board.name, kind: "system", responsibility: board.summary ?? "", parts};
  const found = prepare({components: [...around, system], connections});
  for (const e of found.edges) e.label = e.labels.map(capital).join(", ");
  return {...found, around: true};
}
const capital = text => text[0].toUpperCase() + text.slice(1);
// as primeiras frases, sempre inteiras: ao menos uma, e mais enquanto couberem
function opening(text, most) {
  const [first, ...rest] = text.trim().split(/(?<=[.!?])\s+/);
  let found = first;
  for (const next of rest) { if (found.length + next.length + 1 > most) break; found += ` ${next}`; }
  return found;
}

// blocos: pessoas, grupos na ordem escrita (cada lugar junto) e externos
function bandsOf(nodes) {
  const people = [], outside = [], groups = new Map();
  for (const node of nodes) {
    if (node.kind === "person") people.push(node.id);
    else if (node.kind === "external") outside.push(node.id);
    else {
      const place = PLACES[node.place] ? node.place : "", key = JSON.stringify([place, node.group || ""]);
      if (!groups.has(key)) groups.set(key, {name: node.group || "", place, ids: []});
      groups.get(key).ids.push(node.id);
    }
  }
  const inner = [...groups.values()].sort((a, b) => RANK.indexOf(a.place) - RANK.indexOf(b.place));
  const framed = inner.some(band => band.place);
  return [
    ...(people.length ? [{name: "", place: "", ids: people, open: true, zone: "people"}] : []),
    ...inner.map(band => ({...band, open: !band.name, zone: band.place})),
    ...(outside.length ? [{name: framed ? "" : "Serviços externos", place: framed ? "outside" : "", ids: outside, open: true, zone: "outside"}] : []),
  ];
}

// quem só responde ou espera: não sai daqui a seta de um passo novo se outra peça acesa pode pedir
const PASSIVE = new Set(["person", "external", "database", "cache", "storage"]);
const plain = text => ` ${text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim()} `;
// o caminho de um fluxo: que setas ligam um passo ao outro e que número vai em cada uma.
// segue quem chama: cada peça lembra quem a acionou, e a resposta volta por ali;
// heads guarda para que peças a seta aponta quando acesa: o sentido dos passos
function path(data, flow) {
  if (!flow?.steps.length) return null;
  const known = new Map(data.nodes.map(n => [n.id, n])), near = new Map(data.nodes.map(n => [n.id, []]));
  const steps = flow.steps.filter(s => known.has(s.component)), own = new Set(steps.map(s => s.component));
  const wires = new Map(), heads = new Map(), cards = new Map(), marks = [], ids = new Set(), through = [], caller = new Map();
  for (const e of data.edges) { near.get(e.from).push([e, e.to]); near.get(e.to).push([e, e.from]); }
  const passive = id => PASSIVE.has(known.get(id).kind);
  // a peça e quem a acionou, da mais recente para a primeira
  const chain = id => { const list = []; for (; id && !list.includes(id); id = caller.get(id)) list.push(id); return list; };
  // o caminho mais barato até a peça, a partir de qualquer uma das que podem pedir
  const way = (sources, to, active, allowed) => {
    const came = new Map(sources), open = [...came.keys()];
    while (open.length) {
      const id = open.splice(open.reduce((best, _, i) => came.get(open[i]).cost < came.get(open[best]).cost ? i : best, 0), 1)[0];
      if (id === to) break;
      for (const [edge, other] of near.get(id)) {
        // no empate, passa por peças do fluxo; a que já respondeu fica por último
        const cost = came.get(id).cost + (active.includes(other) ? 1 : ids.has(other) ? 1.05 : own.has(other) ? 1 : 1.01) + (edge.ghost ? 99 : 0);
        if (!allowed(edge, other) || cost >= (came.get(other)?.cost ?? Infinity)) continue;
        came.set(other, {cost, edge, id});
        open.push(other);
      }
    }
    const found = [];
    for (let id = to; came.get(id)?.edge; id = came.get(id).id) found.push({edge: came.get(id).edge, head: id, from: came.get(id).id});
    return found;
  };
  const route = (last, id) => {
    const link = (from, to) => near.get(from).filter(([e, o]) => o === to && !e.ghost).map(([edge]) => ({edge, head: to, from}));
    const calls = link(last, id).find(f => f.edge.to === id), back = link(last, id).find(f => f.edge.from === id);
    if (calls) return [calls];
    const active = chain(last), at = active.indexOf(id);
    // a pessoa age de novo por conta própria: nenhuma peça chama uma pessoa
    if (known.get(id).kind === "person" && !near.get(last).some(([, other]) => other === id)) return [];
    // já está no caminho: a resposta volta de quem ela acionou
    if (at > 0) { const returned = back ?? link(active[at - 1], id)[0]; if (returned) return [returned]; }
    const price = other => active.includes(other) ? active.indexOf(other) * .001 : 3;
    const all = [...ids].reverse(), busy = all.filter(other => !passive(other)), from = (busy.length ? busy : all).filter(other => other !== id).map(other => [other, {cost: price(other)}]);
    const called = way(from, id, active, (e, to) => e.to === to);
    if (back && (!called.length || called.slice(1).some(f => !own.has(f.head) && !ids.has(f.head)))) return [back];
    if (called.length) return called;
    for (const [sources, allowed] of [[[[last, {cost: 0}]], (e, to) => e.from === to], [from, () => true], [[[last, {cost: 0}]], () => true]]) {
      const found = way(sources, id, active, allowed);
      if (found.length) return found;
    }
    return [];
  };
  let last = null;
  steps.forEach(({component: id}, i) => {
    const from = last, returning = i && chain(from).includes(id), found = i && from !== id ? route(from, id) : [];
    last = id;
    if (!found.length) {
      cards.set(id, [...(cards.get(id) ?? []), i + 1]);
      if (from !== id) caller.delete(id);
      ids.delete(id);
      ids.add(id);
      return;
    }
    for (const {edge, head, from: source} of found.toReversed()) {
      wires.set(edge.i, wires.get(edge.i) ?? []);
      heads.set(edge.i, (heads.get(edge.i) ?? new Set()).add(head));
      if (head !== id && !own.has(head)) through[i] = [...(through[i] ?? []), head];
      if (!returning && !chain(source).includes(head)) caller.set(head, source);
      ids.delete(head);
      ids.add(head);
    }
    wires.get(found[0].edge.i).push(i + 1);
    marks.push({edge: found[0].edge, id, n: i + 1});
  });
  // a peça que o texto cita pelo nome também acende, sem número
  const told = steps.map(s => plain(s.action ?? "")).join("|");
  for (const {id, name, kind} of data.nodes) if (!ids.has(id) && kind !== "person" && plain(name).trim() && told.includes(plain(name))) ids.add(id);
  return {flow, steps, wires, heads, cards, marks, ids, through};
}
// dois passos seguidos que nenhuma seta liga ganham uma ligação só deles, que aparece com o fluxo aceso
function addGhosts(data, flows) {
  const group = new Map(data.nodes.map(n => [n.id, n.id])), top = id => group.get(id) === id ? id : top(group.get(id));
  for (const e of data.edges) group.set(top(e.from), top(e.to));
  for (const {steps} of flows) steps.filter(s => group.has(s.component)).forEach(({component: to}, i, list) => {
    const from = list[i - 1]?.component;
    if (!i || top(from) === top(to)) return;
    data.edges.push({from, to, labels: [], details: [], label: "", dashed: true, async: false, ghost: true, i: data.edges.length});
    group.set(top(from), top(to));
  });
}
const shown = (edges, lit) => edges.filter(e => !(e.edge ?? e).ghost || lit?.wires.has((e.edge ?? e).i));

/* ---------- posições: colunas da esquerda para a direita, um bloco por grupo ---------- */
const sum = list => list.reduce((a, b) => a + b, 0);
// uma lista de escolhas por posição: todas as combinações ou, se forem demais, uma amostra sempre igual
function* combos(sizes, most) {
  const total = sizes.reduce((a, b) => a * b, 1), count = Math.min(total, most);
  for (let n = 0; n < count; n++) {
    let code = total > most ? Math.floor((n * .6180339887498949 % 1) * total) : n;
    yield sizes.map(size => { const digit = code % size; code = Math.floor(code / size); return digit; });
  }
}
const heightOf = (data, count) => count * data.tall + (count - 1) * GAP;
// a caixa cresce até o nome mais comprido caber: em largura até certo ponto, depois em altura
const nameLines = (node, w) => wrap(node.name, NAME, 650, w - ICON - 14);
function measured(data) {
  const longest = Math.max(...data.nodes.flatMap(n => n.name.split(" ").map(word => textWidth(word, NAME, 650) + ICON + 15)), ...data.bands.map(b => textWidth(b.name, 14, 700) + 2));
  const most = w => Math.max(...data.nodes.map(n => nameLines(n, w).length));
  data.slim = Math.max(MIN_W, Math.min(MAX_W, Math.ceil(longest / GRID) * GRID));
  // a pasta do arquivo repetido ocupa uma linha: o nome precisa caber em outra
  for (const n of data.nodes) if (cardLines(n, data.slim).tight) data.slim = Math.max(data.slim, Math.min(160, Math.ceil((textWidth(n.name, SMALL, 650) + ICON + 12) / GRID) * GRID));
  while (data.slim < 172 && most(data.slim) > 2) data.slim += GRID;
  data.tall = NH + Math.max(0, most(data.slim) - 2) * 16;
  return data;
}
const topOf = band => band.name ? TITLE + 4 : band.open ? 0 : PAD;
const lowOf = band => band.open ? 0 : PAD;
// seta para a coluna seguinte é o ideal; para trás é o pior
const stretch = delta => delta === 1 ? 0 : delta > 1 ? (delta - 1) * .9 : delta === 0 ? 1.2 : 2.2 - delta * .8;
const weigh = (data, e) => data.main.has(e.i) ? 2.5 : 1;

// reparte as peças de um grupo em colunas vizinhas, conforme quem chama quem
function split(data, ids, columns) {
  const at = new Map(ids.map((id, i) => [id, i]));
  const links = data.edges.filter(e => at.has(e.from) || at.has(e.to)).map(e => [at.get(e.from), at.get(e.to), weigh(data, e)]);
  let best = null, lowest = Infinity;
  for (const spot of combos(ids.map(() => columns), 4000)) {
    const sizes = Array(columns).fill(0);
    for (const c of spot) sizes[c]++;
    if (sizes.includes(0)) continue;
    let cost = Math.max(...sizes) * .9;
    for (const [a, b, w] of links) cost += w * (a === undefined ? spot[b] * .3 : b === undefined ? (columns - 1 - spot[a]) * .3 : stretch(spot[b] - spot[a]));
    if (cost < lowest) [best, lowest] = [spot, cost];
  }
  return Array.from({length: columns}, (_, c) => ids.filter((_, i) => best[i] === c));
}

// as melhores formas de arrumar os blocos de um lugar em certo número de colunas
function arrangements(data, bands, columns, height, rank) {
  const choices = bands.map(band => {
    const list = [], most = Math.min(columns, band.ids.length, band.ids.length > 8 ? 3 : band.ids.length > 3 ? 2 : 1);
    for (let w = Math.max(1, Math.ceil(band.ids.length / 8)); w <= Math.max(most, Math.ceil(band.ids.length / 8)); w++) {
      const cells = w === 1 ? [band.ids] : split(data, band.ids, w);
      for (let c = 0; c + w <= columns; c++) list.push({band, c, cells});
    }
    return list;
  });
  if (choices.some(list => !list.length)) return [];
  const mine = new Set(bands.flatMap(b => b.ids)), at = new Map(), found = [];
  const links = data.edges.filter(e => mine.has(e.from) || mine.has(e.to)).map(e => [e, weigh(data, e)]);
  for (const picked of combos(choices.map(list => list.length), 20000)) {
    const blocks = picked.map((n, i) => choices[i][n]), tall = Array(columns).fill(0);
    // um bloco de várias colunas começa embaixo da mais alta delas, como no desenho
    for (const {band, c, cells} of blocks) {
      const low = Math.max(...tall.slice(c, c + cells.length)) + topOf(band) + lowOf(band) + heightOf(data, Math.max(...cells.map(ids => ids.length))) + GAP;
      cells.forEach((ids, k) => { tall[c + k] = low; for (const id of ids) at.set(id, c + k); });
    }
    if (tall.includes(0)) continue;
    let cost = Math.max(0, Math.max(...tall) - height) / 5 + Math.max(...tall) / 400;
    for (const [e, w] of links) {
      const a = at.get(e.from), b = at.get(e.to), other = a === undefined ? e.from : e.to;
      if (a !== undefined && b !== undefined) cost += w * stretch(b - a);
      // o que fala com um lugar mais à direita fica perto dele
      else cost += w * .6 * (rank(other) > 0 ? columns - 1 - (a ?? b) : (a ?? b));
    }
    if (found.length < 10 || cost < found.at(-1).cost) {
      found.push({cost, blocks, columns, tall: Math.max(...tall)});
      found.sort((x, y) => x.cost - y.cost).splice(10);
    }
  }
  return found;
}

function candidates(data, width, height) {
  const zones = [...new Set(data.bands.map(b => b.zone))].map(zone => ({zone, bands: data.bands.filter(b => b.zone === zone)}));
  const zoneOf = new Map(data.bands.flatMap(b => b.ids.map(id => [id, zones.findIndex(z => z.zone === b.zone)])));
  const fits = Math.max(3, Math.floor((width + MIN_GUTTER) / (data.slim + MIN_GUTTER + 6)));
  const options = zones.map(({zone, bands}, i) => {
    const count = sum(bands.map(b => b.ids.length)), edge = zone === "people" || zone === "outside";
    const most = edge ? Math.ceil(count / 8) : Math.min(5, count), list = [];
    for (let w = edge ? most : 1; w <= most; w++) list.push(...arrangements(data, bands, w, height - 40, id => zoneOf.get(id) - i));
    return list;
  });
  const found = [];
  for (const picked of combos(options.map(list => list.length), 20000)) {
    const parts = picked.map((n, i) => options[i][n]);
    // um lugar pode ficar embaixo do anterior, encostado de um lado ou do outro: a largura rende mais
    const pairs = parts.flatMap((p, i) => i && zones[i - 1].zone !== "people" ? [[i, 0], [i, 1]] : []);
    for (const [under, side] of [[-1, 0], ...pairs]) {
      let c = 0, before = 0, cost = sum(parts.map(p => p.cost));
      const blocks = [];
      parts.forEach((part, i) => {
        const above = i === under ? parts[i - 1].columns : 0, start = above ? before + (side ? Math.max(0, above - part.columns) : 0) : c;
        blocks.push(...part.blocks.map(b => ({...b, c: b.c + start})));
        c = Math.max(c, start + part.columns);
        before = start;
      });
      if (side && parts[under].columns >= parts[under - 1].columns) continue;
      const tall = under > 0 ? parts[under].tall + parts[under - 1].tall + 50 : 0;
      cost += Math.max(0, c - fits) * 12 + Math.max(0, tall - height + 40) / 5 + c * .7;
      found.push({cost, blocks, columns: c});
    }
  }
  return found.sort((a, b) => a.cost - b.cost).slice(0, 60);
}

// a altura de cada peça: a ordem é fixa, e cada bloco desliza para as setas ficarem retas
function settle(data, plan) {
  const {blocks, columns} = plan, y = new Map(), home = new Map();
  const framed = data.bands.some(b => b.place), head = framed ? TITLE + 8 : 0, foot = framed ? PAD : 0;
  for (const b of blocks) {
    b.inner = heightOf(data, Math.max(...b.cells.map(ids => ids.length)));
    b.h = topOf(b.band) + b.inner + lowOf(b.band);
    b.shift = b.cells.map(ids => (b.inner - heightOf(data, ids.length)) / 2);
    b.cells.forEach((ids, k) => ids.forEach((id, i) => home.set(id, {b, k, i, c: b.c + k})));
  }
  const inside = (b, c) => b.c <= c && c < b.c + b.cells.length;
  const stacks = Array.from({length: columns}, (_, c) => blocks.filter(b => inside(b, c)));
  const space = (a, b) => a.band.zone === b.band.zone ? GAP - 4 : GAP + head + foot;
  // cada lugar é uma moldura só: quem fica embaixo dela espera por todos os blocos dela
  const span = new Map();
  for (const b of blocks) {
    const [from, to] = span.get(b.band.zone) ?? [Infinity, 0];
    span.set(b.band.zone, [Math.min(from, b.c), Math.max(to, b.c + b.cells.length)]);
  }
  const share = (a, b) => {
    if (a.band.zone === b.band.zone) return a.c < b.c + b.cells.length && b.c < a.c + a.cells.length;
    const [p, q] = [span.get(a.band.zone), span.get(b.band.zone)];
    return p[0] < q[1] && q[0] < p[1];
  };
  const over = new Map(blocks.map((b, i) => [b, blocks.slice(0, i).filter(a => share(a, b))]));
  const under = new Map(blocks.map((b, i) => [b, blocks.slice(i + 1).filter(a => share(b, a))]));
  let low = 0;
  for (const b of blocks) {
    b.y = Math.max(head, ...over.get(b).map(a => a.y + a.h + space(a, b)));
    low = Math.max(low, b.y + b.h);
  }
  const put = () => home.forEach(({b, k, i}, id) => y.set(id, b.y + topOf(b.band) + b.shift[k] + i * (data.tall + GAP)));
  put();
  const links = new Map(data.nodes.map(n => [n.id, []]));
  for (const e of data.edges) {
    if (home.get(e.from).c === home.get(e.to).c) continue;
    const w = data.main.has(e.i) ? 6 : 1;
    links.get(e.from).push([e.to, w]);
    links.get(e.to).push([e.from, w]);
  }
  // quanto descer para a maior parte das setas ficar reta (mediana com peso)
  const pull = (ids, own) => {
    const wants = ids.flatMap(id => links.get(id).filter(([other]) => !own(other)).map(([other, w]) => [y.get(other) - y.get(id), w])).sort((p, q) => p[0] - q[0]);
    let half = sum(wants.map(w => w[1])) / 2;
    for (const [gap, w] of wants) if ((half -= w) <= 0) return gap;
    return 0;
  };
  for (let pass = 0; pass < 6; pass++) {
    for (const b of pass % 2 ? blocks : [...blocks].reverse()) {
      const top = Math.max(head, ...over.get(b).map(a => a.y + a.h + space(a, b)));
      const bottom = Math.min(low - b.h, ...under.get(b).map(a => a.y - space(b, a) - b.h));
      const ids = b.cells.flat(), snap = v => Math.round(v / GRID) * GRID;
      b.y = Math.max(top, Math.min(bottom, snap(b.y + pull(ids, id => home.get(id).b === b))));
      put();
      b.cells.forEach((cell, k) => {
        const room = b.inner - heightOf(data, cell.length);
        if (!room) return;
        b.shift[k] = Math.max(0, Math.min(room, snap(b.shift[k] + pull(cell, () => false))));
        put();
      });
    }
  }
  // a moldura abraça o que tem dentro, em vez de descer até o fim do desenho
  const extent = new Map();
  for (const b of blocks) {
    const [from, to] = extent.get(b.band.zone) ?? [Infinity, 0];
    extent.set(b.band.zone, [Math.min(from, b.y - head), Math.max(to, b.y + b.h + foot)]);
  }
  return {y, home, stacks, low: low + foot, head, foot, extent, span};
}

// chegar a cada altura: seguir reto é de graça, mudar custa uma dobra e a distância
const BEND = 22;
function relax(list, best, from) {
  const last = list.length - 1;
  let value = Infinity, at = 0;
  for (let i = 0; i <= last; i++) {
    value += GRID;
    if (list[i] + BEND < value) { value = list[i] + BEND; at = i; }
    if (list[i] <= value) { best[i] = list[i]; from[i] = i; } else { best[i] = value; from[i] = at; }
  }
  value = Infinity;
  for (let i = last; i >= 0; i--) {
    value += GRID;
    if (list[i] + BEND < value) { value = list[i] + BEND; at = i; }
    if (value < best[i]) { best[i] = value; from[i] = at; }
  }
}

/* ---------- caminhos: trechos verticais só nos vãos entre colunas ---------- */
// setas da mesma origem saem por uma ponta só e dividem o tronco: o vão fica com poucas linhas
function wire(data, plan, spots) {
  const {y, home, stacks, low, head} = spots, {columns} = plan;
  const important = e => data.main.has(e.i);
  const paths = new Map(), ports = new Map();
  const port = (id, side, toward, e, out) => {
    const key = `${id}|${side}|${out}|${e.async}|${data.turned.has(e.i)}`;
    if (!ports.has(key)) ports.set(key, {id, side, wants: [], main: false});
    const p = ports.get(key);
    p.wants.push(y.get(toward));
    p.main ||= important(e);
    return p;
  };
  const crowd = Array(columns + 1).fill(0);
  for (const e of data.edges) {
    const a = home.get(e.from), b = home.get(e.to);
    if (a.c === b.c && a.b === b.b && Math.abs(a.i - b.i) === 1) { paths.set(e, {direct: Math.sign(b.i - a.i)}); continue; }
    const same = a.c === b.c, back = b.c < a.c;
    if (!same) crowd[Math.max(a.c, b.c)]++;
    const right = same ? a.c < columns - 1 : !back;
    paths.set(e, {same, back, start: port(e.from, right ? "R" : "L", e.to, e, true), end: port(e.to, same ? (right ? "R" : "L") : back ? "R" : "L", e.from, e, false), right});
  }
  // pontas espalhadas no lado da peça, na ordem de quem está mais acima
  const sides = new Map();
  for (const p of ports.values()) {
    const key = `${p.id}|${p.side}`;
    sides.set(key, [...(sides.get(key) ?? []), p]);
  }
  for (const list of sides.values()) {
    for (const p of list) p.want = sum(p.wants) / p.wants.length;
    list.sort((p, q) => p.want - q.want);
    const step = list.length < 4 ? 16 : 12;
    list.forEach((p, i) => { p.y = y.get(p.id) + data.tall / 2 + Math.round((i - (list.length - 1) / 2) * step / GRID) * GRID; });
  }
  const slide = (p, to) => {
    const at = to - y.get(p.id);
    if (p.fixed || at < 8 || at > data.tall - 8 || sides.get(`${p.id}|${p.side}`).some(o => o !== p && (Math.abs(o.y - to) < 10 || (o.y - p.y) * (o.y - to) < 0))) return false;
    p.y = to;
    return true;
  };
  const sorted = data.edges.filter(e => !paths.get(e).direct).sort((p, q) => important(q) - important(p) || Math.abs(home.get(p.from).c - home.get(p.to).c) - Math.abs(home.get(q.from).c - home.get(q.to).c) || p.i - q.i);
  for (const e of sorted) {
    const {start, end} = paths.get(e);
    if (start.y === end.y || slide(end, start.y) || slide(start, end.y)) start.fixed = end.fixed = true;
  }

  // corredores: por que alturas dá para atravessar cada coluna
  const TOP = -40, rows = (low + 80) / GRID + 1, level = v => Math.round((v - TOP) / GRID);
  const lanes = stacks.map((stack, c) => {
    const cost = new Float64Array(rows), used = Array(rows).fill(null);
    const block = (from, to, price = Infinity) => { for (let i = Math.max(0, level(from)); i <= Math.min(rows - 1, level(to)); i++) cost[i] += price; };
    block(TOP, -8, 24);
    block(low + 8, low + 40, 24);
    for (const [zone, [from, to]] of head ? spots.extent : []) {
      const [first, last] = spots.span.get(zone);
      if (c < first || c >= last || !PLACES[zone]) continue;
      block(from - 4, from + TITLE + 4);
      block(to - 4, to + 4);
    }
    stack.forEach(b => {
      block(b.y - 4, b.y + topOf(b.band));
      if (!b.band.open) block(b.y + b.h - 4, b.y + b.h + 4);
      block(b.y, b.y + b.h, 10);
      for (const id of b.cells[c - b.c]) block(y.get(id) - 4, y.get(id) + data.tall + 4);
    });
    // atravessar aqui é cruzar a seta entre duas peças vizinhas
    const down = new Map();
    for (const [e, p] of paths) if (p.direct && home.get(e.from).c === c) {
      const from = Math.min(y.get(e.from), y.get(e.to)) + data.tall;
      block(from, from + GAP, important(e) ? 160 : 60);
      for (let v = from; v <= from + GAP; v += GRID) down.set(level(v), important(e));
    }
    return {cost, used, down};
  });
  const gutters = Array.from({length: columns + 1}, () => new Map());
  // cruzar o caminho principal pesa mais; ele cruzar a si mesmo, mais ainda
  const heavy = (p, q) => p && q ? 6 : p || q ? 2.5 : 1;
  let crossings = 0, bends = 0, length = 0, lost = 0;
  for (const e of sorted) {
    const p = paths.get(e), a = home.get(e.from).c, b = home.get(e.to).c, net = `${e.from}|${e.async}|${data.turned.has(e.i) ? e.i : ""}`;
    p.legs = [];
    if (p.same) p.legs.push({g: p.right ? a + 1 : a, from: p.start.y, to: p.end.y});
    else {
      const step = p.back ? -1 : 1, through = [];
      for (let c = a + step; c !== b; c += step) through.push(c);
      // o caminho mais barato por todas as colunas do meio, altura por altura
      const came = [], hops = [];
      let score = null;
      for (const c of through) {
        const {cost, used} = lanes[c], next = new Float64Array(rows), from = new Int32Array(rows), start = level(p.start.y);
        if (score) relax(score, next, from);
        else for (let i = 0; i < rows; i++) { next[i] = i === start ? 0 : BEND + Math.abs(i - start) * GRID; from[i] = start; }
        for (let i = 0; i < rows; i++) {
          if (used[i] === net) { next[i] -= 30; continue; }
          next[i] += cost[i];
          if ((used[i] ?? net) !== net || (used[i - 1] ?? net) !== net || (used[i + 1] ?? net) !== net) next[i] += 200;
        }
        came.push(from);
        score = next;
      }
      if (score) {
        const goal = level(p.end.y);
        let at = 0, lowest = Infinity;
        for (let i = 0; i < rows; i++) {
          const value = score[i] + (i === goal ? 0 : BEND + Math.abs(i - goal) * GRID);
          if (value < lowest) [at, lowest] = [i, value];
        }
        if (lowest >= 200) lost++;
        for (let k = through.length - 1; k >= 0; k--) {
          const {used, down} = lanes[through[k]];
          if (down.has(at) && used[at] !== net) crossings += heavy(important(e), down.get(at));
          hops.unshift(at);
          used[at] = net;
          at = came[k][at];
        }
      }
      const stops = [p.start.y, ...hops.map(i => i * GRID + TOP), p.end.y];
      for (let k = 0; k + 1 < stops.length; k++) p.legs.push({g: p.back ? a - k : a + 1 + k, from: stops[k], to: stops[k + 1]});
    }
    for (const leg of p.legs) {
      const trunks = gutters[leg.g];
      if (!trunks.has(net)) trunks.set(net, {L: new Set(), R: new Set(), low: Infinity, high: -Infinity, main: false});
      const t = leg.trunk = trunks.get(net), outer = p.same && !p.right ? "R" : "L";
      t[p.same ? outer : p.back ? "R" : "L"].add(leg.from);
      t[p.same ? outer : p.back ? "L" : "R"].add(leg.to);
      t.low = Math.min(t.low, leg.from, leg.to);
      t.high = Math.max(t.high, leg.from, leg.to);
      t.main ||= important(e);
      if (leg.from !== leg.to) { bends += important(e) ? 2 : 1; length += Math.abs(leg.from - leg.to); }
    }
  }

  // a ordem dos troncos em cada vão: a que menos cruza
  const tracks = gutters.map(trunks => {
    const list = [...trunks.values()], price = new Map();
    const hits = (ys, t) => { let n = 0; for (const v of ys) if (v > t.low && v < t.high) n++; return n; };
    const cost = (p, q) => { // p à esquerda de q
      let n = hits(p.R, q) + hits(q.L, p), over = 0;
      for (const v of p.R) if (q.L.has(v)) over += 6;
      return n * heavy(p.main, q.main) + over;
    };
    for (const p of list) price.set(p, new Map(list.filter(q => q !== p).map(q => [q, cost(p, q)])));
    let order = [];
    const total = o => { let n = 0; for (let i = 0; i < o.length; i++) for (let j = i + 1; j < o.length; j++) n += price.get(o[i]).get(o[j]); return n; };
    // cada tronco entra, e depois é movido, para onde custa menos
    const insert = t => {
      let best = 0, lowest = 0, value = 0;
      for (let i = 0; i < order.length; i++) {
        value += price.get(order[i]).get(t) - price.get(t).get(order[i]);
        if (value < lowest) [best, lowest] = [i + 1, value];
      }
      order.splice(best, 0, t);
    };
    list.forEach(insert);
    for (let pass = 0; pass < 3; pass++) for (const t of list) { order.splice(order.indexOf(t), 1); insert(t); }
    crossings += total(order);
    // troncos que não se encontram dividem o mesmo trilho
    const bent = order.filter(t => t.low < t.high);
    let count = 0;
    bent.forEach((t, i) => {
      t.track = 0;
      for (const o of bent.slice(0, i)) if (o.low < t.high + 8 && t.low < o.high + 8) t.track = Math.max(t.track, o.track + 1);
      count = Math.max(count, t.track + 1);
    });
    return count;
  });
  const price = crossings * 10 + bends * 3 + length / 60 + lost * 60 + sum(tracks) * 1.5;
  return {paths, tracks, lanes, price, crossings};
}

// a folga que as bordas de grupo e de lugar pedem em cada vão
function margins(data, plan, spots) {
  const {stacks, foot} = spots, left = [], right = [];
  for (let g = 0; g <= plan.columns; g++) {
    const near = c => stacks[c] ?? [], split = near(g - 1)[0]?.band.zone !== near(g)[0]?.band.zone;
    const passes = near(g - 1).filter(b => near(g).includes(b)).length;
    const side = list => list.some(b => !b.band.open && !(passes && near(g - 1).includes(b) && near(g).includes(b))) ? PAD : 0;
    left[g] = side(near(g - 1)) + (split && near(g - 1).some(b => b.band.place) ? foot : 0);
    right[g] = side(near(g)) + (split && near(g).some(b => b.band.place) ? foot : 0);
  }
  return {left, right};
}

function evaluate(data, plan, width, height) {
  const spots = settle(data, plan), wires = wire(data, plan, spots), {left, right} = margins(data, plan, spots);
  const gutters = wires.tracks.map((n, g) => {
    const edge = g === 0 || g === plan.columns;
    return left[g] + right[g] + (n ? (n - 1) * LANE + (edge ? 14 : 20) : left[g] && right[g] ? 14 : 0);
  }).map((w, g) => g && g < plan.columns ? Math.max(w, MIN_GUTTER) : w);
  const wide = sum(gutters) + plan.columns * data.slim + 16, tall = spots.low + 16;
  const scale = Math.min(1, width / wide, height / tall);
  // abaixo de 12 px na tela, letra maior vale mais que menos cruzamentos
  return {plan, spots, wires, gutters, left, right, scale, price: wires.price + (1 - scale) * 1300 + Math.max(0, .92 - scale) * 6000};
}

// troca peças e blocos de lugar enquanto o desenho melhora
function improve(data, found, width, height, tries) {
  let best = found;
  const {blocks} = found.plan;
  const attempt = change => {
    const next = best.plan.blocks.map(b => ({...b, cells: b.cells.map(ids => [...ids])}));
    if (change(next) === false || tries-- <= 0) return false;
    const value = evaluate(data, {...best.plan, blocks: next}, width, height);
    if (value.price >= best.price - .01) return false;
    best = value;
    return true;
  };
  for (let better = true; better && tries > 0;) {
    better = false;
    for (let i = 0; i < blocks.length; i++) {
      for (let j = i + 1; j < blocks.length; j++) better = attempt(next => {
        const a = next[i], b = next[j];
        if (a.c >= b.c + b.cells.length || b.c >= a.c + a.cells.length || a.band.zone !== b.band.zone) return false;
        [next[i], next[j]] = [b, a];
      }) || better;
      const cells = best.plan.blocks[i].cells;
      cells.forEach((ids, k) => {
        for (let p = 0; p < ids.length; p++) for (let q = p + 1; q < ids.length; q++) better = attempt(next => {
          const list = next[i].cells[k];
          [list[p], list[q]] = [list[q], list[p]];
        }) || better;
      });
    }
  }
  return best;
}

function build(data, found, width) {
  const {plan, spots, wires, gutters, left, right} = found, {columns, blocks} = plan, {y, home, stacks, low} = spots;
  // o que sobra da largura vai para as caixas e depois para os vãos
  const spare = Math.max(0, width - 16 - sum(gutters) - columns * data.slim);
  const w = Math.floor(Math.min(MAX_W, data.slim + spare * .35 / columns));
  const extra = columns > 1 ? Math.min(44, Math.max(0, width - 16 - sum(gutters) - columns * w) / (columns - 1)) : 0;
  const wide = gutters.map((g, i) => Math.round(g + (i && i < columns ? extra : 0)));
  const x = [], used = wires.lanes.flatMap(l => l.used.map((u, i) => u ? i * GRID - 40 : 0));
  const up = 8 + Math.max(0, -Math.min(0, ...used) + 6), down = Math.max(low, ...used.map(v => v + 6));
  let at = 8;
  for (let c = 0; c <= columns; c++) { at += wide[c]; x[c] = at; at += w; }
  const total = x[columns] + 8;
  // a folga do vão fica do lado em que as setas chegam: ali vão a ponta e o número
  const lean = wide.map(() => 0);
  for (const p of wires.paths.values()) if (p.legs?.length) lean[p.legs.at(-1).g] += p.same ? (p.right ? -1 : 1) : p.back ? -1 : 1;
  const trackX = (g, track) => {
    const from = (g ? x[g - 1] + w : 8) + left[g], room = wide[g] - left[g] - right[g], n = wires.tracks[g];
    const step = Math.min(14, room / (n + 1)), shift = Math.max(0, (room - (n - 1) * step) / 2 - 12) * Math.sign(lean[g]);
    return Math.round((from + room / 2 - shift + (track - (n - 1) / 2) * step) * 2) / 2;
  };
  const nodes = data.nodes.map(node => ({node, x: x[home.get(node.id).c], y: y.get(node.id) + up, w, h: data.tall}));
  const edges = data.edges.map(edge => {
    const p = wires.paths.get(edge), a = home.get(edge.from), b = home.get(edge.to);
    let points;
    if (p.direct) {
      const pair = data.edges.filter(e => (e.from === edge.from && e.to === edge.to) || (e.from === edge.to && e.to === edge.from));
      const cx = x[a.c] + w / 2 + (pair.indexOf(edge) - (pair.length - 1) / 2) * 24, down = p.direct > 0;
      points = [[cx, y.get(edge.from) + (down ? data.tall : 0)], [cx, y.get(edge.to) + (down ? 0 : data.tall)]];
    } else {
      const leaves = p.right ? x[a.c] + w : x[a.c], enters = p.same ? (p.right ? x[b.c] + w : x[b.c]) : p.back ? x[b.c] + w : x[b.c];
      points = [[leaves, p.start.y]];
      for (const {g, from, to, trunk} of p.legs) if (from !== to) points.push([trackX(g, trunk.track), from], [trackX(g, trunk.track), to]);
      points.push([enters, p.end.y]);
    }
    return {edge, label: "", lines: [], labelWidth: 0, points: points.map(([px, py]) => [px, py + up])};
  });
  const groups = blocks.filter(b => b.band.name || !b.band.open).map(b => {
    const pad = lowOf(b.band), last = b.c + b.cells.length - 1;
    return {name: b.band.name, open: b.band.open, x: x[b.c] - pad, y: b.y + up, w: x[last] + w - x[b.c] + 2 * pad, h: b.h};
  });
  const frames = [];
  for (const place of new Set(blocks.map(b => b.band.place).filter(Boolean))) {
    const mine = blocks.filter(b => b.band.place === place), from = Math.min(...mine.map(b => b.c)), to = Math.max(...mine.map(b => b.c + b.cells.length - 1));
    const boxed = c => stacks[c].some(b => b.band.place === place && !b.band.open) ? PAD : 0;
    const fx = x[from] - boxed(from) - PAD, [top, bottom] = spots.extent.get(mine[0].band.zone);
    frames.push({name: PLACES[place], place, x: fx, y: top + up, w: x[to] + w + boxed(to) + PAD - fx, h: bottom - top});
  }
  return {nodes, edges, frames, groups, width: total, height: down + up + 8, crossings: wires.crossings, scale: found.scale};
}

// o mesmo desenho na tela, no arquivo e no relatório: calculado uma vez para cada formato
function layout(data, width = 1150, height = 680) {
  if (data.around) return data.plan ??= surround(data);
  if (!data.tall) measured(data);
  const plans = data.plans ??= new Map(), key = `${width} ${height}`;
  if (!plans.has(key)) {
    // o alvo folgado e o apertado: a conta de cima é grossa, e o melhor dos dois só aparece depois das setas
    const tested = [[width, height], [width * .92, height * .9]].flatMap(([w, h]) => candidates(data, w, h)).map(({blocks, columns}) => evaluate(data, {blocks, columns}, width, height));
    // um retoque curto em muitos; o longo, só nos que ficaram melhores
    const best = (list, count, tries) => list.sort((a, b) => a.price - b.price).slice(0, count).map(found => improve(data, found, width, height, tries));
    const tuned = best(best(tested, 16, 60), 4, 500);
    plans.set(key, build(data, tuned.reduce((a, b) => b.price < a.price ? b : a), width));
  }
  return plans.get(key);
}

// o sistema por dentro, na visão geral: nome, para que serve e as partes
const HEAD = 26, BODY = 13, ROW = 17;
function poster(node, w) {
  const title = wrap(node.name, HEAD, 700, w - 36), about = node.responsibility ? wrap(opening(node.responsibility, 190), 14, 400, w - 36) : [];
  let y = 28 + title.length * 30 + 12;
  const top = y;
  y += about.length ? about.length * 19 + 24 : 12;
  const parts = node.parts.map(({name, kind, items}) => {
    const part = {name, kind, y, lines: wrap(items.join(", "), BODY, 400, w - 68)};
    y += (name ? 19 : 2) + part.lines.length * ROW + 9;
    return part;
  });
  return {title, about, top, parts, h: y + 6};
}
// a visão geral: pessoas à esquerda, o sistema no meio e os serviços à direita.
// cada seta tem uma faixa só dela, então nenhum texto fica sobre outra seta
function surround(data) {
  const SPACE = 26, STRIP = 16, SIDE = 196, CENTER = 336;
  // tudo o que passa entre as duas pontas, uma coisa por parágrafo
  const wires = data.edges.map(edge => {
    const lines = edge.labels.flatMap(text => wrap(capital(text), BODY, 500, 140));
    return {edge, label: edge.label, lines, labelWidth: Math.max(0, ...lines.map(line => textWidth(line, BODY, 500) + 14)), tall: Math.max(34, lines.length * 16 + 18)};
  });
  const direct = wires.filter(w => w.edge.from === SYSTEM || w.edge.to === SYSTEM), detours = wires.filter(w => !direct.includes(w));
  const column = kind => {
    let y = 0;
    const items = data.nodes.filter(n => n.id !== SYSTEM && (n.kind === "person") === (kind === "person")).map(node => {
      const own = wires.filter(w => w.edge.from === node.id || w.edge.to === node.id), sum = own.reduce((s, w) => s + w.tall, 0);
      const title = wrap(node.name, 15, 700, SIDE - ICON - 20), text = wrap(node.responsibility ? opening(node.responsibility, 110) : typeOf(node), BODY, 400, SIDE - ICON - 20);
      const item = {node, title, text, own, y, h: Math.max(NH, sum, title.length * 18 + text.length * ROW + 20), sum};
      y += item.h + SPACE;
      return item;
    });
    const mine = direct.filter(w => items.some(i => i.own.includes(w)));
    return {items, h: Math.max(0, y - SPACE), gap: Math.max(110, ...mine.map(w => w.labelWidth + 48))};
  };
  const people = column("person"), outside = column("external");
  const strips = detours.length ? detours.length * STRIP + 8 : 0;
  const system = data.nodes.find(n => n.id === SYSTEM), inside = poster(system, CENTER), h = Math.max(inside.h, people.h, outside.h);
  // sobra de altura vira respiro entre as partes
  inside.parts.forEach((part, i) => { part.y += Math.min(22, (h - inside.h) / inside.parts.length) * (i + .5); });
  const middle = PAD + (people.items.length ? SIDE + strips + people.gap : 0), right = middle + CENTER + outside.gap + strips;
  const nodes = [{node: system, x: middle, y: PAD, w: CENTER, h, inside}], ends = new Map();
  for (const [side, x, edge] of [[people, PAD, PAD + SIDE], [outside, right, right]]) for (const item of side.items) {
    const top = PAD + (h - side.h) / 2 + item.y;
    nodes.push({node: item.node, x, y: top, w: SIDE, h: item.h, title: item.title, text: item.text});
    let y = top + (item.h - item.sum) / 2;
    for (const w of item.own) {
      ends.set(`${w.edge.i} ${item.node.id}`, [edge, y + w.tall / 2]);
      y += w.tall;
    }
  }
  let low = PAD + h + 8;
  const edges = wires.map(w => {
    const at = id => ends.get(`${w.edge.i} ${id}`), {from, to} = w.edge, n = detours.indexOf(w);
    if (n < 0) {
      const [x, y] = at(from === SYSTEM ? to : from), wall = [x < middle ? middle : middle + CENTER, y];
      const inner = x < middle ? [x + strips, middle] : [middle + CENTER, x - strips];
      return {...w, points: from === SYSTEM ? [wall, [x, y]] : [[x, y], wall], at: [(inner[0] + inner[1]) / 2, y]};
    }
    // não passa pelo sistema: dá a volta por baixo
    const y = low + w.tall / 2, a = at(from), b = at(to);
    low += w.tall;
    const turn = ([x], shift) => x < middle ? x + 12 + n * STRIP + shift : x - 12 - n * STRIP - shift;
    const p = turn(a, 0), q = turn(b, a[0] === b[0] ? STRIP / 2 : 0);
    return {...w, points: [a, [p, a[1]], [p, y], [q, y], [q, b[1]], b], at: [(p + q) / 2, y]};
  });
  return {nodes, edges, frames: [], groups: [], width: (outside.items.length ? right + SIDE : middle + CENTER) + PAD, height: (detours.length ? low : PAD + h) + PAD};
}


/* ---------- título e legenda: no arquivo, o desenho precisa se explicar sozinho ---------- */
function key(edges) {
  return [
    ...(edges.some(e => e.async) ? ["Ponta aberta: mensagem, sem esperar resposta."] : []),
    ...(edges.some(e => e.dashed) ? ["Tracejada: ligação que o código lido não mostra."] : []),
  ];
}
// a seta cinza e a acesa contam coisas diferentes: a legenda diz as duas
const reading = lit => lit ? "Vermelho: ordem dos passos. Outras setas: quem chama quem." : "A seta sai de quem chama.";
function captioned(plan, title, lit) {
  const max = Math.max(plan.width, 420) - 32, names = new Map(plan.nodes.map(n => [n.node.id, n.node.name]));
  const told = lit ? [`Em vermelho, o caminho "${lit.flow.name}":`, ...lit.steps.map((s, i) => `${i + 1}. ${names.get(s.component)}: ${s.action}`)] : [];
  const lines = [...told, [reading(lit), ...key(shown(plan.edges, lit).map(e => e.edge))].join(" ")].flatMap(line => wrap(line, 13, 400, max));
  const caption = {title: clip(title, 18, 700, max), lines, x: 16, y: plan.height + 10};
  return {...plan, caption, width: max + 32, height: caption.y + 38 + lines.length * 18};
}

/* ---------- desenho: atributos no próprio elemento, para o arquivo exportado se bastar ---------- */
function rounded(points, radius = 6) {
  const clean = points.filter((p, i) => !i || Math.hypot(p[0] - points[i - 1][0], p[1] - points[i - 1][1]) > .5);
  let d = `M${clean[0]}`;
  for (let i = 1; i < clean.length - 1; i++) {
    const [p, c, n] = [clean[i - 1], clean[i], clean[i + 1]];
    const step = other => {
      const length = Math.hypot(other[0] - c[0], other[1] - c[1]), r = Math.min(radius, length / 2);
      return [c[0] + (other[0] - c[0]) / length * r, c[1] + (other[1] - c[1]) / length * r];
    };
    d += `L${step(p)}Q${c} ${step(n)}`;
  }
  return `${d}L${clean.at(-1)}`;
}
const typeOf = node => [kindOf(node)[0], node.technology].filter(Boolean).join(" · ");
// o primeiro com linha conferida é por onde começar a ler
const mainFile = node => (node.files ?? []).find(f => f.line) ?? node.files?.[0];
// abaixo do nome, o arquivo por onde começar a ler; quem está fora do código mostra a tecnologia.
// o ícone e a cor já dizem o tipo, então o que não cabe inteiro não aparece
const FULL = /^(index|main|mod|__init__|app|page|route)\.\w+$/i;
function subtitle(node, max) {
  const inside = !["person", "external", "system"].includes(node.kind), parts = inside ? mainFile(node)?.path.replace(/\/$/, "").split("/") ?? [] : [], name = parts.at(-1);
  // "index.ts" sozinho não diz nada: a pasta vai junto
  const file = parts.length > 1 && (node.twin || FULL.test(name)) ? [parts.slice(-2).join("/"), name] : [name];
  return [...file, typeOf(node), node.technology, kindOf(node)[0]].filter(Boolean).find(text => textWidth(text, SUB) <= max) ?? "";
}
// as linhas da caixa. Duas peças com o mesmo nome de arquivo precisam da pasta: ela ganha uma linha,
// e o nome da peça, se preciso, diminui um pouco para caber em uma só
const SMALL = 13;
function cardLines(node, w) {
  const max = w - ICON - 14, outside = node.kind === "external" || node.kind === "person", names = nameLines(node, w), sub = subtitle(node, max), usual = {names, size: NAME, subs: sub ? [sub] : []};
  if (!node.twin || outside || sub.includes("/")) return usual;
  const subs = mainFile(node).path.replace(/\/$/, "").split("/").slice(-2), size = [NAME, 14, SMALL].find(size => textWidth(node.name, size, 650) <= max + 2);
  if (subs.length < 2 || textWidth(`${subs[0]}/`, SUB) > max || !size) return {...usual, tight: true};
  return {names: [node.name], size, subs: [`${subs[0]}/`, subs[1]]};
}
// como cada seta aparece: o caminho aceso em vermelho e o resto discreto, a não ser que se peçam todas
function look(edge, lit) {
  if (lit?.wires.has(edge.i)) return {color: T.live, width: 2.6};
  if (lit && !lit.all) return {color: T.quiet, width: 1};
  return {color: edge.async ? T.message : T.line, width: 1.5};
}

// a seta acesa aponta para onde o passo vai; as outras, para quem é chamado
const tipAt = (edge, lit, end) => lit?.heads.get(edge.i)?.has(edge[end]) ?? end === "to";
const short = points => points.length === 2 && Math.abs(points[0][1] - points[1][1]) <= GAP && points[0][0] === points[1][0];
// as linhas de cada seta: uma só, com ponta nos dois lados quando o fluxo vai e volta por ela.
// entre duas peças coladas não cabe um número em cada ponta: ali são duas linhas, uma por sentido
function strands(plan, lit) {
  return shown(plan.edges, lit).flatMap(e => {
    const id = `e${e.edge.i}`, tips = {from: tipAt(e.edge, lit, "from"), to: tipAt(e.edge, lit, "to")}, marks = lit?.marks.filter(m => m.edge.i === e.edge.i) ?? [];
    const ends = [e.edge.from, e.edge.to], alone = plan.edges.every(o => o === e || !ends.includes(o.edge.from) || !ends.includes(o.edge.to));
    if (!tips.from || !tips.to || !short(e.points) || !alone) return [{...e, id, tips, marks}];
    const beside = gap => e.points.map(([x, y]) => [x + gap, y]), down = Math.sign(e.points[1][1] - e.points[0][1]);
    return [
      {...e, id, points: beside(-down * 14), tips: {to: true}, marks: marks.filter(m => m.id === e.edge.to)},
      {...e, id: `${id}b`, label: "", lines: [], points: beside(down * 14), tips: {from: true}, marks: marks.filter(m => m.id === e.edge.from)},
    ];
  });
}

// cada passo tem o seu número, no trecho que é só da sua seta, perto da chegada e sem cobrir nada
const DOT = 22, dotWidth = text => Math.max(DOT, Math.ceil(textWidth(text, 14, 700)) + 12);
function badges(plan, lit) {
  if (!lit) return [];
  const all = strands(plan, lit).filter(o => lit.wires.has(o.edge.i)), found = [];
  const cards = plan.nodes.map(n => [n.x - 2, n.y - 2, n.x + n.w + 5, n.y + n.h + 5]);
  const titles = [...plan.frames.map(f => [f.x + 12, f.y + 7, f.x + 12 + textWidth(f.name, 14, 700), f.y + 24]), ...plan.groups.filter(g => g.name).map(g => { const x = g.x + (g.open ? 0 : 12); return [x, g.y + 5, x + textWidth(g.name, 14, 700), g.y + 22]; })];
  const meet = (p, q, gap = 0) => p[0] < q[2] + gap && q[0] < p[2] + gap && p[1] < q[3] + gap && q[1] < p[3] + gap;
  const bits = o => o.points.slice(1).map((p, i) => [Math.min(o.points[i][0], p[0]), Math.min(o.points[i][1], p[1]), Math.max(o.points[i][0], p[0]), Math.max(o.points[i][1], p[1])]);
  // o passo que não chega por seta fica no canto da peça, metade para fora: não cobre o nome
  for (const n of plan.nodes) {
    const text = (lit.cards.get(n.node.id) ?? []).join(" · "), w = dotWidth(text), x = n.x + n.w + 8 - w / 2, y = Math.max(12, n.y - 8);
    if (text) found.push({x, y, w, text, box: [x - w / 2, y - 11, x + w / 2, y + 11]});
  }
  // os lugares possíveis de um número ao longo da sua linha, com o preço de cada um
  const spotsOf = (strand, points, text) => {
    const others = all.filter(o => o !== strand).flatMap(bits), w = dotWidth(text), spots = [], tight = short(points);
    const add = (x, y, price) => {
      const box = [x - w / 2, y - 11, x + w / 2, y + 11];
      if ((tight ? titles : [...cards, ...titles]).some(o => meet(box, o))) return;
      if (box[0] < 1 || box[1] < 1 || box[2] > plan.width - 1 || box[3] > plan.height - 1) return;
      // sobre outra seta acesa, o número ficaria sem dono
      spots.push({x, y, w, text, strand: strand.id, at: [x, y], box, price: price + others.filter(o => meet(box, o, 1)).length * 300});
    };
    let far = 0;
    for (let i = points.length - 1; i > 0; i--) {
      const [a, b] = [points[i - 1], points[i]], size = Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, flat = a[1] === b[1];
      for (let s = 0; s <= size; s += 3) {
        const x = b[0] + (a[0] - b[0]) * s / size, y = b[1] + (a[1] - b[1]) * s / size, price = Math.abs(tight ? s - size / 2 : far + s - w / 2 - 14) / 4;
        // em cima da linha; se não couber, encostado nela
        if (!tight) add(x, y, price);
        const shift = flat ? 15 : w / 2 + (tight ? 8 : 4);
        for (const side of [1, -1]) add(x + (flat ? 0 : side * shift), y + (flat ? side * shift : 0), price + (tight ? 0 : 60) + (side < 0 ? 1 : 0));
      }
      far += size;
    }
    return spots.sort((p, q) => p.price - q.price);
  };
  // os números que chegam à mesma peça pela mesma seta andam juntos: "3 · 5"
  const wants = all.flatMap(strand => ["to", "from"].filter(end => strand.tips[end]).map(end => {
    const text = strand.marks.filter(m => m.id === strand.edge[end]).map(m => m.n).join(" · ");
    return text && {strand, spots: spotsOf(strand, end === "to" ? strand.points : strand.points.toReversed(), text), text};
  })).filter(Boolean);
  const pick = (want, taken) => want.spots.find(s => !taken.some(o => meet(s.box, o.box, 3)));
  // quem tem menos lugares livres escolhe primeiro; depois cada um tenta melhorar
  const free = want => want.spots.filter(s => s.price < 60).length;
  const spot = new Map(), taken = but => [...found, ...[...spot].filter(([w]) => w !== but).map(([, s]) => s)];
  for (const want of [...wants].sort((p, q) => free(p) - free(q))) spot.set(want, pick(want, taken(want).filter(s => s.box)) ?? {});
  for (let pass = 0; pass < 3; pass++) for (const want of wants) spot.set(want, pick(want, taken(want).filter(s => s.box)) ?? {});
  // ida e volta sem lugar para dois números, ou com um deles longe da ponta: uma pílula só, na mesma linha
  for (const strand of all) {
    const pair = wants.filter(w => w.strand === strand);
    if (pair.length < 2 || pair.every(w => spot.get(w).price < 60)) continue;
    const text = strand.marks.map(m => m.n).join(" · "), want = {strand, spots: spotsOf(strand, strand.points, text), text}, rest = taken().filter(s => s.box && !pair.some(w => spot.get(w) === s)), best = pick(want, rest);
    // sem lugar nem para a pílula, ela fica no meio da linha: um número nunca cobre o outro
    if (!best && pair.every(w => spot.get(w).box)) continue;
    pair.forEach(w => spot.delete(w));
    spot.set(want, best ?? {});
  }
  return [...found, ...[...spot].map(([{strand, text}, s]) => {
    if (s.box) return s;
    const [a, b] = strand.points.slice(-2), x = (a[0] + b[0]) / 2, y = (a[1] + b[1]) / 2, w = dotWidth(text);
    return {x, y, w, text, strand: strand.id, at: [x, y], box: [x - w / 2, y - 11, x + w / 2, y + 11]};
  })];
}

function paint(plan, lit = null) {
  const root = svg("svg", {xmlns: SVG, viewBox: `0 0 ${plan.width} ${plan.height}`, width: plan.width, height: plan.height, "font-family": FONT});
  svg("rect", {class: "back", width: plan.width, height: plan.height, fill: T.back}, root);
  for (const f of plan.frames) svg("rect", {class: "frame", x: f.x, y: f.y, width: f.w, height: f.h, rx: 6, fill: "none", stroke: T.dim, "stroke-width": 1.2, ...(f.place === "outside" ? {"stroke-dasharray": "2 5"} : {})}, root);
  for (const g of plan.groups) if (!g.open) svg("rect", {x: g.x, y: g.y, width: g.w, height: g.h, rx: 5, fill: T.group, stroke: T.border}, root);
  const wires = svg("g", {class: "wires"}, root), titles = svg("g", {}, root), cards = svg("g", {}, root), labels = svg("g", {class: "labels"}, root);
  const heading = (name, x, y, max, size, fill) => { svg("text", {x, y, fill, "font-size": size, "font-weight": 700}, titles).textContent = clip(name, size, 700, max); };
  for (const f of plan.frames) heading(f.name, f.x + 12, f.y + 20, f.w - 24, 14, T.ink);
  for (const g of plan.groups) if (g.name) heading(g.name, g.x + (g.open ? 0 : 12), g.y + 18, g.w - (g.open ? 0 : 24), 14, T.dim);
  // o caminho aceso por cima; entre as outras, a tracejada por baixo da inteira
  const rank = e => (lit?.wires.has(e.edge.i) ? 2 : 0) + (e.edge.dashed ? 0 : 1);
  for (const e of strands(plan, lit).sort((p, q) => rank(p) - rank(q))) {
    const {color, width} = look(e.edge, lit), g = svg("g", {class: "wire-of", "data-edge": e.edge.i}, wires);
    svg("path", {class: "line", d: rounded(e.points), fill: "none", stroke: color, "stroke-width": width, ...(e.edge.dashed ? {"stroke-dasharray": "6 5"} : {})}, g);
    for (const points of [...(e.tips.to ? [e.points] : []), ...(e.tips.from ? [e.points.toReversed()] : [])]) {
      const [x, y] = points.at(-1), before = points.findLast(p => Math.hypot(p[0] - x, p[1] - y) > .5);
      const angle = Math.atan2(y - before[1], x - before[0]) * 180 / Math.PI;
      // a ponta também muda: a cor sozinha some na impressão e para quem não a distingue
      svg("path", {...(e.edge.async ? {class: "open", d: "M-9 -5.5L0 0L-9 5.5", fill: "none", stroke: color, "stroke-width": Math.max(1.6, width)} : {class: "tip", d: "M-9 -5L0 0L-9 5z", fill: color}), transform: `translate(${x} ${y}) rotate(${angle})`}, g);
    }
    if (!e.label) continue;
    const tag = svg("g", {class: "tag-of", "data-edge": e.edge.i}, labels), tall = e.lines.length * 16 + 4;
    svg("rect", {x: e.at[0] - e.labelWidth / 2, y: e.at[1] - tall / 2, width: e.labelWidth, height: tall, fill: T.back}, tag);
    e.lines.forEach((line, i) => {
      svg("text", {x: e.at[0], y: e.at[1] + 4 + (i - (e.lines.length - 1) / 2) * 16, fill: T.ink, "font-size": BODY, "font-weight": 500, "text-anchor": "middle"}, tag).textContent = line;
    });
  }
  const write = (g, text, x, y, size, weight, fill, more) => { svg("text", {x, y, fill, "font-size": size, "font-weight": weight, ...more}, g).textContent = text; };
  const glyph = (g, icon, x, y, scale) => svg("path", {d: icon, fill: "none", stroke: T.ink, "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round", transform: `translate(${x} ${y}) scale(${scale})`}, g);
  for (const {node, x, y, w, h, inside, title, text} of plan.nodes) {
    // fora do caminho aceso, a peça continua legível, mas não disputa a atenção
    const [, color, icon] = kindOf(node), on = lit?.ids.has(node.id), calm = lit && !lit.all && !on;
    const g = svg("g", {class: "card", "data-id": node.id, transform: `translate(${x} ${y})`}, cards);
    if (on || inside) svg("rect", {x: 4, y: 4, width: w, height: h, rx: 5, fill: T.ink}, g);
    svg("rect", {class: "box", width: w, height: h, rx: 5, fill: inside ? "#ffffff" : mix(color, "#ffffff", calm ? .07 : .14), stroke: calm ? T.faint : T.ink, "stroke-width": on || inside ? 2 : calm ? 1.2 : 1.5, ...(node.kind === "external" ? {"stroke-dasharray": "5 4"} : {})}, g);
    if (inside) { cover(g, inside, w); continue; }
    svg("path", {d: `M5 1H${ICON}V${h - 1}H5a4 4 0 0 1 -4 -4V5a4 4 0 0 1 4 -4z`, fill: mix(color, "#ffffff", calm ? .28 : .5)}, g);
    glyph(g, icon, 5, h / 2 - 9.5, .79);
    if (title) {
      const top = (h - title.length * 18 - text.length * ROW) / 2 + 14;
      title.forEach((line, i) => write(g, line, ICON + 10, top + i * 18, 15, 700, T.ink));
      text.forEach((line, i) => write(g, line, ICON + 10, top + title.length * 18 + i * ROW, BODY, 400, T.dim));
      continue;
    }
    const {names, size, subs} = cardLines(node, w), top = h / 2 + 5 - (names.length + subs.length - 1) * 8;
    names.forEach((line, i) => write(g, line, ICON + 8, top + i * 16, size, 650, T.ink));
    subs.forEach((line, i) => write(g, line, ICON + 8, top + (names.length + i) * 16, SUB, 400, T.dim, {class: "sub"}));
  }
  // o sistema na visão geral: claquete com o nome, para que serve e o que há dentro
  function cover(g, {title, about, top, parts}, w) {
    svg("path", {d: `M1 ${top - 8}V6a5 5 0 0 1 5 -5H${w - 6}a5 5 0 0 1 5 5V${top - 8}z`, fill: T.live}, g);
    svg("path", {d: `M1 12V6a5 5 0 0 1 5 -5H${w - 6}a5 5 0 0 1 5 5V12z`, fill: T.ink}, g);
    for (let at = 16; at + 22 < w; at += 40) svg("path", {d: `M${at + 8} 1h14l-8 11h-14z`, fill: "#ffffff"}, g);
    title.forEach((line, i) => write(g, line, 18, 46 + i * 30, HEAD, 700, "#ffffff", {class: "headline"}));
    about.forEach((line, i) => write(g, line, 18, top + 15 + i * 19, 14, 400, T.ink));
    if (about.length && parts.length) svg("path", {d: `M18 ${top + about.length * 19 + 9}H${w - 18}`, stroke: T.faint, "stroke-width": 1.5, "stroke-dasharray": "2 5", fill: "none"}, g);
    for (const {name, kind, y, lines} of parts) {
      svg("rect", {x: 18, y: y + 1, width: 22, height: 22, rx: 3, fill: mix(kind[1], "#ffffff", .5)}, g);
      glyph(g, kind[2], 21, y + 4, .67);
      if (name) write(g, name, 50, y + 14, 14, 700, T.ink);
      lines.forEach((line, i) => write(g, line, 50, y + (name ? 32 : 16) + i * ROW, BODY, 400, T.dim));
    }
  }
  for (const {x, y, w, text} of badges(plan, lit)) {
    const g = svg("g", {class: "step"}, labels);
    svg("rect", {x: x - w / 2, y: y - 11, width: w, height: 22, rx: 11, fill: T.mark, stroke: T.ink, "stroke-width": 1.5}, g);
    svg("text", {x, y: y + 5, fill: T.ink, "font-size": 14, "font-weight": 700, "text-anchor": "middle"}, g).textContent = text;
  }
  if (plan.caption) {
    const {title, lines, x, y} = plan.caption;
    svg("text", {x, y: y + 16, fill: T.ink, "font-size": 18, "font-weight": 700}, root).textContent = title;
    lines.forEach((line, i) => { svg("text", {x, y: y + 38 + i * 18, fill: T.dim, "font-size": 13}, root).textContent = line; });
  }
  return root;
}

/* ---------- levar para outros programas ---------- */
const xml = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").replace(/\n/g, "&#10;");

function toMermaid(data, lit) {
  const safe = text => text.replace(/[\[\]{}()|"<>`\n\r;#]/g, " ").replace(/\s+/g, " ").trim();
  const shape = node => ({database: ["[(", ")]"], cache: ["[(", ")]"], storage: ["[(", ")]"], person: ["([", "])"], queue: ["[[", "]]"], external: ["{{", "}}"]})[node.kind] ?? ["[", "]"];
  const byId = new Map(data.nodes.map(n => [n.id, n]));
  const lines = ["flowchart LR"];
  let place = "";
  const enter = next => {
    if (next === place) return;
    if (place) lines.push("  end");
    if (next) lines.push(`  subgraph p_${next}["${PLACES[next]}"]`);
    place = next;
  };
  data.bands.forEach((band, i) => {
    enter(band.place ?? "");
    const inside = !band.open && band.name;
    if (inside) lines.push(`  subgraph g${i}["${safe(band.name)}"]`);
    for (const id of band.ids) {
      const [open, close] = shape(byId.get(id));
      lines.push(`  ${inside ? "  " : ""}n_${id}${open}"${safe(byId.get(id).name)}<br/>${safe(typeOf(byId.get(id)))}"${close}`);
    }
    if (inside) lines.push("  end");
  });
  enter("");
  // o Mermaid não tem ponta aberta: a mensagem é dita no texto
  for (const e of shown(data.edges, lit)) {
    const label = [lit?.wires.get(e.i)?.join(" e "), safe(e.label), e.async ? "assíncrono" : ""].filter(Boolean).join(", ");
    const back = tipAt(e, lit, "from"), both = back && tipAt(e, lit, "to"), [from, to] = back && !both ? [e.to, e.from] : [e.from, e.to];
    lines.push(`  n_${from} ${both ? "<" : ""}${e.dashed ? "-.->" : "-->"}${label ? `|"${label}"|` : ""} n_${to}`);
  }
  const on = shown(data.edges, lit).flatMap((e, i) => lit?.wires.has(e.i) ? [i] : []);
  if (on.length) lines.push(`  linkStyle ${on.join(",")} stroke:${T.live},stroke-width:3px`);
  return lines.join("\n");
}

function toDrawio(plan, lit) {
  const cells = [];
  const parent = new Map();
  const words = (id, value, x, y, w, h, style) => cells.push(`<mxCell id="${id}" value="${xml(value)}" style="text;html=0;whiteSpace=wrap;align=left;verticalAlign=top;${style}" vertex="1" parent="1"><mxGeometry x="${x}" y="${y}" width="${w}" height="${h}" as="geometry"/></mxCell>`);
  plan.frames.forEach((f, i) => {
    cells.push(`<mxCell id="f${i}" value="${xml(f.name)}" style="rounded=1;absoluteArcSize=1;arcSize=6;html=0;verticalAlign=top;align=left;spacingLeft=10;fontStyle=1;fontSize=13;fillColor=none;strokeColor=${T.dim};fontColor=${T.ink};${f.place === "outside" ? "dashed=1;" : ""}" vertex="1" parent="1"><mxGeometry x="${f.x}" y="${f.y}" width="${f.w}" height="${f.h}" as="geometry"/></mxCell>`);
  });
  plan.groups.filter(g => !g.open).forEach((g, i) => {
    cells.push(`<mxCell id="g${i}" value="${xml(g.name)}" style="rounded=1;arcSize=4;container=1;collapsible=0;html=0;verticalAlign=top;align=left;spacingLeft=10;fontStyle=1;fontSize=13;fillColor=${T.group};strokeColor=${T.border};fontColor=${T.dim};" vertex="1" parent="1"><mxGeometry x="${g.x}" y="${g.y}" width="${g.w}" height="${g.h}" as="geometry"/></mxCell>`);
    for (const n of plan.nodes) if (n.x >= g.x && n.x + n.w <= g.x + g.w && n.y >= g.y && n.y + n.h <= g.y + g.h) parent.set(n.node.id, [`g${i}`, g]);
  });
  const drum = "shape=cylinder3;boundedLbl=1;size=9;";
  const looks = {database: drum, cache: drum, storage: drum, person: "rounded=1;arcSize=50;", external: "rounded=1;dashed=1;"};
  for (const {node, x, y, w, h} of plan.nodes) {
    const [, color] = kindOf(node), [id, g] = parent.get(node.id) ?? ["1", {x: 0, y: 0}];
    const look = looks[node.kind] ?? "rounded=1;";
    cells.push(`<mxCell id="n_${xml(node.id)}" value="${xml(node.name)}&#10;[${xml(typeOf(node))}]" tooltip="${xml(node.responsibility ?? "")}" style="${look}whiteSpace=wrap;html=0;fontStyle=1;fontSize=13;fillColor=${mix(color, "#ffffff", .22)};strokeColor=${T.ink};strokeWidth=${lit?.ids.has(node.id) ? 2.5 : 1.5};fontColor=${T.ink};" vertex="1" parent="${id}"><mxGeometry x="${x - g.x}" y="${y - g.y}" width="${w}" height="${h}" as="geometry"/></mxCell>`);
  }
  const boxes = new Map(plan.nodes.map(n => [n.node.id, n]));
  const spot = (id, [x, y], name) => {
    const b = boxes.get(id);
    return `${name}X=${((x - b.x) / b.w).toFixed(3)};${name}Y=${((y - b.y) / b.h).toFixed(3)};${name}Dx=0;${name}Dy=0;`;
  };
  // o rótulo é medido ao longo da linha: -1 no começo, 1 no fim
  const along = ({points, at}) => {
    let total = 0, best = Infinity, place = 0;
    for (let i = 1; i < points.length; i++) {
      const [ax, ay] = points[i - 1], [bx, by] = points[i], size = Math.hypot(bx - ax, by - ay);
      const part = size ? Math.max(0, Math.min(1, ((at[0] - ax) * (bx - ax) + (at[1] - ay) * (by - ay)) / size ** 2)) : 0;
      const gap = Math.hypot(ax + (bx - ax) * part - at[0], ay + (by - ay) * part - at[1]);
      if (gap < best) [best, place] = [gap, total + size * part];
      total += size;
    }
    return (total ? place / total * 2 - 1 : 0).toFixed(3);
  };
  const marks = badges(plan, lit);
  for (const e of strands(plan, lit)) {
    const spotted = marks.find(m => m.strand === e.id), inner = e.points.slice(1, -1).map(p => `<mxPoint x="${p[0]}" y="${p[1]}"/>`).join("");
    cells.push(`<UserObject id="${e.id}" label="${xml(e.lines.join("\n") || e.marks.map(m => m.n).join(" · "))}" tooltip="${xml([e.edge.label, ...e.edge.details].filter(Boolean).join(": "))}"><mxCell style="edgeStyle=orthogonalEdgeStyle;rounded=1;html=0;fontSize=12;${["from", "to"].map(end => `${end === "to" ? "end" : "start"}Arrow=${!e.tips[end] ? "none" : e.edge.async ? "open" : "classic"};`).join("")}${e.edge.async ? "endSize=9;startSize=9;" : ""}strokeColor=${look(e.edge, lit).color};strokeWidth=${look(e.edge, lit).width};fontColor=${T.ink};labelBackgroundColor=${e.label ? "#ffffff" : T.mark};${e.label ? "" : "fontStyle=1;"}${e.edge.dashed ? "dashed=1;" : ""}${spot(e.edge.from, e.points[0], "exit")}${spot(e.edge.to, e.points.at(-1), "entry")}" edge="1" parent="1" source="n_${xml(e.edge.from)}" target="n_${xml(e.edge.to)}"><mxGeometry x="${along({points: e.points, at: e.at ?? spotted?.at ?? e.points[0]})}" relative="1" as="geometry"><Array as="points">${inner}</Array></mxGeometry></mxCell></UserObject>`);
  }
  if (plan.caption) {
    const {title, lines, x, y} = plan.caption, width = plan.width - 32;
    words("title", title, x, y - 6, width, 26, `fontSize=18;fontStyle=1;fontColor=${T.ink};`);
    words("key", lines.join("\n"), x, y + 20, width, lines.length * 18 + 8, `fontSize=13;fontColor=${T.dim};`);
  }
  return `<mxfile host="repo-cinema"><diagram name="Arquitetura" id="arquitetura"><mxGraphModel grid="1" gridSize="10" page="0" background="#ffffff"><root><mxCell id="0"/><mxCell id="1" parent="0"/>${cells.join("")}</root></mxGraphModel></diagram></mxfile>`;
}

// o desenho vai dentro do endereço, depois do #: essa parte não é enviada ao site
async function drawioLink(plan, lit) {
  const packed = new Blob([encodeURIComponent(toDrawio(plan, lit))]).stream().pipeThrough(new CompressionStream("deflate-raw"));
  const bytes = new Uint8Array(await new Response(packed).arrayBuffer());
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  // título fixo: o que vem antes do # chega ao site, e o nome do repositório pode ser sigiloso
  return `https://app.diagrams.net/?title=arquitetura.drawio#R${encodeURIComponent(btoa(text))}`;
}

function toExcalidraw(plan, lit) {
  const elements = [];
  let seed = 1;
  const base = (id, type, x, y, width, height, more) => {
    const element = {id, type, x, y, width, height, angle: 0, strokeColor: T.ink, backgroundColor: "transparent", fillStyle: "solid", strokeWidth: 1, strokeStyle: "solid", roughness: 0, opacity: 100, groupIds: [], frameId: null, roundness: null, seed: seed++, version: 1, versionNonce: seed, isDeleted: false, boundElements: [], updated: 1, link: null, locked: false, ...more};
    elements.push(element);
    return element;
  };
  const write = (id, content, x, y, width, height, size, more) => base(id, "text", x, y, width, height,
    {text: content, originalText: content, fontSize: size, fontFamily: 2, textAlign: "center", verticalAlign: "middle", containerId: null, autoResize: true, lineHeight: 1.25, ...more});
  const aside = {textAlign: "left", verticalAlign: "top"};
  for (const [i, f] of plan.frames.entries()) {
    base(`f${i}`, "rectangle", f.x, f.y, f.w, f.h, {strokeColor: T.dim, roundness: {type: 3}, strokeStyle: f.place === "outside" ? "dotted" : "solid"});
    write(`ft${i}`, f.name, f.x + 16, f.y + 8, textWidth(f.name, 14, 700), 18, 14, aside);
  }
  for (const [i, g] of plan.groups.entries()) {
    if (!g.open) base(`g${i}`, "rectangle", g.x, g.y, g.w, g.h, {strokeColor: T.border, backgroundColor: T.group, roundness: {type: 3}});
    if (g.name) write(`gt${i}`, g.name, g.x + 16, g.y + 8, textWidth(g.name, 14, 700), 18, 14, {...aside, strokeColor: T.dim});
  }
  const cards = new Map();
  for (const {node, x, y, w, h} of plan.nodes) {
    const [, color] = kindOf(node), id = `n_${node.id}`;
    const card = base(id, node.kind === "person" ? "ellipse" : "rectangle", x, y, w, h, {strokeColor: T.ink, strokeWidth: lit?.ids.has(node.id) ? 2 : 1, backgroundColor: mix(color, "#ffffff", .22), roundness: node.kind === "person" ? {type: 2} : {type: 3}, strokeStyle: node.kind === "external" ? "dashed" : "solid"});
    const type = `[${typeOf(node)}]`, lines = [...wrap(node.name, 14.5, 650, w - 16), ...(textWidth(type, 14.5, 650) < w - 16 ? [type] : [`[${kindOf(node)[0]}]`])], tall = lines.length * 18.75;
    write(`${id}_t`, lines.join("\n"), x + 5, y + (h - tall) / 2, w - 10, tall, 15, {containerId: id, originalText: `${node.name}\n${type}`});
    card.boundElements.push({type: "text", id: `${id}_t`});
    cards.set(node.id, card);
  }
  for (const e of strands(plan, lit)) {
    const {id} = e, [ox, oy] = e.points[0], points = e.points.map(p => [p[0] - ox, p[1] - oy]);
    const tip = e.edge.async ? "arrow" : "triangle", xs = points.map(p => p[0]), ys = points.map(p => p[1]);
    base(id, "arrow", ox, oy, Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), {
      strokeColor: look(e.edge, lit).color, strokeWidth: lit?.wires.has(e.edge.i) ? 2 : 1, strokeStyle: e.edge.dashed ? "dashed" : "solid", points, lastCommittedPoint: null, startArrowhead: e.tips.from ? tip : null, endArrowhead: e.tips.to ? tip : null, elbowed: false,
      startBinding: {elementId: `n_${e.edge.from}`, focus: 0, gap: 1}, endBinding: {elementId: `n_${e.edge.to}`, focus: 0, gap: 1}});
    cards.get(e.edge.from).boundElements.push({type: "arrow", id});
    cards.get(e.edge.to).boundElements.push({type: "arrow", id});
    if (!e.label) continue;
    // solto, e não preso à seta: preso, o Excalidraw o moveria para o meio do caminho
    const tall = e.lines.length * 16;
    const back = base(`${id}_b`, "rectangle", e.at[0] - e.labelWidth / 2, e.at[1] - tall / 2 - 1, e.labelWidth, tall + 2, {strokeColor: "transparent", backgroundColor: "#ffffff"});
    write(`${id}_t`, e.lines.join("\n"), e.at[0] - e.labelWidth / 2 + 5, e.at[1] - tall / 2, e.labelWidth - 10, tall, 13, {strokeColor: T.ink});
    back.groupIds = elements.at(-1).groupIds = [`${id}_l`];
  }
  for (const [i, {x, y, w, text}] of badges(plan, lit).entries()) {
    const id = `s${i}`, dot = base(id, "ellipse", x - w / 2, y - 11, w, 22, {strokeColor: T.ink, backgroundColor: T.mark});
    write(`${id}_t`, text, x - w / 2, y - 8, w, 16.25, 13, {containerId: id});
    dot.boundElements.push({type: "text", id: `${id}_t`});
  }
  if (plan.caption) {
    const {title, lines, x, y} = plan.caption;
    write("title", title, x, y - 4, textWidth(title, 18, 700), 23, 18, aside);
    write("key", lines.join("\n"), x, y + 20, plan.width - 32, lines.length * 16.25, 13, {...aside, strokeColor: T.dim});
  }
  return elements;
}

async function toPng(plan, lit) {
  const image = new Image();
  // 2x, sem passar do que o navegador aceita numa tela
  const scale = Math.min(2, 8000 / Math.max(plan.width, plan.height));
  image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(paint(plan, lit)));
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = plan.width * scale;
  canvas.height = plan.height * scale;
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise((done, fail) => canvas.toBlob(blob => blob ? done(blob) : fail(new Error("png")), "image/png"));
}

return {T, mix, SYSTEM, strands, badges, nameLines, subtitle, cardLines, textWidth, clip, wrap, mainFile, shown, prepare, context, path, layout, captioned, key, reading, typeOf, paint, toMermaid, toDrawio, drawioLink, toExcalidraw, toPng};
})();

/* ---------- a aba: navegar, ver detalhes, acender um fluxo e exportar ---------- */
function setupDiagram(board) {
  const full = Diagram.prepare(board), context = Diagram.context(board), canvas = $("canvas"), flows = board.flows ?? [];
  const byId = new Map([...full.nodes, ...(context?.nodes ?? [])].map(n => [n.id, n]));
  // data: a arquitetura completa ou a visão geral; flow: o fluxo aceso; aimed: a peça sob o mouse ou o foco
  let data = full, flow = flows[0], everything = false, plan = null, drawing = null, chosen = null, aimed = null;
  let view = {x: 0, y: 0, k: 1}, touched = false;

  // o que a página ainda não tem: as duas vistas, o botão das ligações, os passos ao lado e a legenda embaixo
  const all = el("button", "Todas as ligações"), views = el("span"), foot = el("div"), side = el("aside");
  all.id = "all";
  foot.id = "dfoot";
  side.id = "dside";
  views.id = "views";
  views.hidden = !context;
  views.setAttribute("role", "group");
  views.setAttribute("aria-label", "Vista do diagrama");
  const viewOf = {"": el("button", "Arquitetura completa", views), context: el("button", "Visão geral", views)};
  for (const what in viewOf) viewOf[what].onclick = () => follow(what);
  $("flow").before(views);
  $("flow").after(all, $("zoom"));
  foot.append($("legend"));
  $("dbody").after(foot);
  canvas.after(side);
  // a dica das palavras mora no relatório, que fica escondido enquanto o diagrama aparece
  if ($("meaning")) document.body.append($("meaning"));

  let saying = 0;
  const say = text => {
    $("note").textContent = text;
    clearTimeout(saying);
    saying = setTimeout(() => { if ($("note").textContent === text) $("note").textContent = ""; }, 7000);
  };
  const lit = () => {
    const path = data === full && Diagram.path(data, flow);
    return path ? {...path, all: everything} : null;
  };
  const place = () => { drawing.style.transform = `translate(${view.x}px,${view.y}px) scale(${view.k})`; };
  // o menor zoom em que a menor letra ainda se lê (11 px)
  const LEGIBLE = 11 / 14;
  function fitView(whole) {
    const w = canvas.clientWidth, h = canvas.clientHeight, fit = Math.min(w / plan.width, h / plan.height, 1.3), path = lit();
    const center = (k, [x, y, right, low]) => {
      // o que sobra em volta mostra mais desenho, e não vazio
      const slide = (room, size, from, to) => size * k <= room ? (room - size * k) / 2 : Math.max(room - size * k, Math.min(0, room / 2 - (from + to) / 2 * k));
      view = {k, x: slide(w, plan.width, x, right), y: slide(h, plan.height, y, low)};
    };
    const everywhere = [0, 0, plan.width, plan.height];
    if (whole === true || fit >= LEGIBLE - .005) center(fit, everywhere);
    else {
      // não cabe legível: enquadra o caminho aceso; se nem ele couber, começa pelo primeiro passo
      const mine = plan.nodes.filter(n => path?.ids.has(n.node.id)), first = path && mine.find(n => n.node.id === path.steps[0].component);
      const box = mine.length ? [Math.min(...mine.map(n => n.x)) - 24, Math.min(...mine.map(n => n.y)) - 24, Math.max(...mine.map(n => n.x + n.w)) + 24, Math.max(...mine.map(n => n.y + n.h)) + 24] : everywhere;
      const k = Math.min(1, w / (box[2] - box[0]), h / (box[3] - box[1]));
      if (k >= .75) center(k, box);
      else if (first) center(.94, [first.x, first.y, first.x + first.w, first.y + first.h]);
      else { view = {k: Math.max(fit, LEGIBLE), x: 0, y: 0}; }
    }
    touched = false;
    place();
  }
  function zoom(factor, x = canvas.clientWidth / 2, y = canvas.clientHeight / 2) {
    const k = Math.max(.15, Math.min(4, view.k * factor));
    view = {k, x: x - (x - view.x) * k / view.k, y: y - (y - view.y) * k / view.k};
    touched = true;
    place();
  }
  function render() {
    const held = drawing?.contains(document.activeElement) && document.activeElement.dataset.id;
    drawing?.remove();
    drawing = Diagram.paint(plan, lit());
    canvas.prepend(drawing);
    for (const card of drawing.querySelectorAll(".card")) {
      const node = byId.get(card.dataset.id);
      card.setAttribute("tabindex", 0);
      card.setAttribute("role", "button");
      card.setAttribute("aria-label", `${node.name}, ${Diagram.typeOf(node)}`);
      card.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(card.dataset.id); } };
      card.onfocus = () => { if (card.matches(":focus-visible")) aim(card.dataset.id); };
      card.onblur = () => aim(null);
    }
    mark();
    place();
    if (held) drawing.querySelector(`[data-id="${held}"]`)?.focus();
  }
  // a planta nasce para o tamanho da janela, e depois disso as peças não mudam de lugar
  const drawn = () => Diagram.layout(data, Math.max(960, Math.min(1300, Math.round(canvas.clientWidth / 20) * 20)), Math.max(540, Math.min(860, Math.round(canvas.clientHeight / 20) * 20)));
  function relayout() {
    const box = $("diagram").getBoundingClientRect();
    if (!box.width) return;
    // em janela baixa a página rola: o desenho inteiro e legível vale mais que caber tudo
    $("diagram").style.height = `${Math.max(480 + $("dbar").offsetHeight + foot.offsetHeight, innerHeight - box.top - scrollY - 8)}px`;
    if (!plan) {
      plan = drawn();
      render();
    }
    if (!touched) fitView();
  }

  const {mainFile} = Diagram, edges = () => Diagram.shown(data.edges);
  // acende a peça e as vizinhas; cada vizinha diz o que passa entre as duas, e a peça, o arquivo principal
  function mark() {
    const id = aimed ?? chosen, near = new Map(), wires = new Set();
    if (id) for (const e of edges()) {
      if (e.from !== id && e.to !== id) continue;
      const other = e.from === id ? e.to : e.from;
      wires.add(e.i);
      near.set(other, [...(near.get(other) ?? []), e.details[0] || e.label || "chamada de função"]);
    }
    drawing.classList.toggle("focused", !!id);
    for (const hint of drawing.querySelectorAll(".hint")) hint.remove();
    for (const card of drawing.querySelectorAll(".card")) {
      const texts = near.get(card.dataset.id);
      card.classList.remove("hinted");
      card.classList.toggle("near", !!texts || card.dataset.id === id);
      card.classList.toggle("chosen", card.dataset.id === chosen);
      // na visão geral, o texto já está na seta
      if (!texts || data !== full) continue;
      card.classList.add("hinted");
      const {w, h} = plan.nodes.find(n => n.node.id === card.dataset.id), hint = svg("g", {class: "hint"}, card);
      // o texto inteiro, em até duas linhas: a caixa da dica cresce para o vão, sem chegar na peça de baixo
      const told = [...new Set(texts)].join(" / "), wide = Math.max(w, Math.min(w + 28, Diagram.textWidth(told, 13, 600) + 12)), lines = Diagram.wrap(told, 13, 600, wide - 10), more = Math.min(3, lines.length) - 1;
      if (lines.length > 3) lines.splice(2, lines.length, Diagram.clip(lines.slice(2).join(" "), 13, 600, wide - 10));
      const y = h - 17 - Math.max(0, more * 16 - 16);
      svg("rect", {x: (w - wide) / 2, y, width: wide, height: 21 + more * 16, rx: 3, fill: Diagram.T.mark, stroke: Diagram.T.ink, "stroke-width": 1.5}, hint);
      lines.forEach((line, i) => { svg("text", {x: w / 2, y: y + 15 + i * 16, fill: Diagram.T.ink, "font-size": 13, "font-weight": 600, "text-anchor": "middle"}, hint).textContent = line; });
    }
    const file = id && mainFile(byId.get(id));
    if (file) {
      const {x, y, w, h} = plan.nodes.find(n => n.node.id === id), short = file.path.replace(/\/$/, "").split("/").slice(-2).join("/");
      const text = Diagram.clip(short, 13, 600, 380), wide = Math.max(w, Diagram.textWidth(text, 13, 600) + 20);
      const at = Math.max(4, Math.min(plan.width - wide - 4, x + (w - wide) / 2)), hint = svg("g", {class: "hint"}, drawing);
      svg("rect", {x: at, y: y + h + 1, width: wide, height: 22, rx: 3, fill: Diagram.T.ink}, hint);
      svg("text", {x: at + wide / 2, y: y + h + 16.5, fill: "#ffffff", "font-size": 13, "font-weight": 600, "text-anchor": "middle"}, hint).textContent = text;
    }
    for (const wire of drawing.querySelectorAll("[data-edge]")) wire.classList.toggle("near", wires.has(Number(wire.dataset.edge)));
  }
  function aim(id) {
    if (id === aimed || (id && canvas.classList.contains("moving"))) return;
    aimed = id;
    mark();
  }

  function fileLink(file, parent) {
    // só endereço montado pelo servidor e com https
    if (!/^https:\/\//.test(board.file_url ?? "")) return el("code", file.path, parent);
    const link = el("a", file.path, parent), path = file.path.split("/").map(encodeURIComponent).join("/");
    let url = board.file_url.replace("{path}", () => path).replaceAll("{line}", String(file.line ?? 1));
    if (!file.line) url = url.replace(/#(?:L|lines-)1$/, "");
    link.href = url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
  }
  function section(title, tag = "ul") {
    el("h3", title, $("details"));
    return el(tag, undefined, $("details"));
  }
  function goTo(id, text, parent) {
    el("button", text, parent).onclick = () => choose(id);
  }
  function details() {
    const box = $("details"), node = byId.get(chosen);
    box.replaceChildren();
    box.hidden = !node;
    if (!node) return;
    const shut = el("button", lit() ? "← Voltar aos passos" : "← Voltar", box);
    shut.id = "shut";
    shut.onclick = () => choose(null);
    el("h2", node.name, box);
    el("div", [Diagram.typeOf(node), node.group].filter(Boolean).join(" · "), box).className = "what";
    const files = node.files ?? [], main = mainFile(node), outside = node.kind === "external" || node.kind === "person";
    if (main) {
      const top = el("div", undefined, box);
      top.className = "main-file";
      el("small", outside ? "Onde aparece no código" : "Arquivo principal", top);
      fileLink(main, top);
    }
    if (node.responsibility) { el("h3", "O que faz", box); el("p", node.responsibility, box); }
    const told = lit()?.steps.map((s, i) => [i + 1, s]).filter(([, s]) => s.component === chosen) ?? [];
    if (told.length) {
      const list = section("No caminho aceso");
      for (const [n, step] of told) el("li", `Passo ${n}: ${step.action}`, list);
    }
    if (chosen === Diagram.SYSTEM) el("button", "Ver a arquitetura completa", box).onclick = () => follow();
    for (const [title, mine, other] of data === full ? [["Chama", "from", "to"], ["É chamada por", "to", "from"]] : [["Envia para", "from", "to"], ["Recebe de", "to", "from"]]) {
      const near = edges().filter(e => e[mine] === chosen);
      if (!near.length) continue;
      const list = section(title);
      for (const e of near) {
        const item = el("li", undefined, list);
        goTo(e[other], byId.get(e[other]).name, item);
        item.append(`: ${[e.label, ...e.details].filter(Boolean).join(", ") || "chamada de função"}${e.async ? " (mensagem)" : ""}`);
      }
    }
    const mine = flows.filter(f => f.steps.some(s => s.component === chosen));
    if (mine.length) {
      const list = section("Participa de");
      for (const f of mine) el("button", f.name, el("li", undefined, list)).onclick = () => follow(flows.indexOf(f));
    }
    if (files.length > 1) {
      const list = section("Outros arquivos");
      for (const file of files) if (file !== main) fileLink(file, el("li", undefined, list));
    }
  }
  function choose(id) {
    chosen = id === chosen ? null : id;
    aimed = null;
    details();
    mark();
    if (!chosen) return;
    $("details").scrollTop = 0;
    // em janela estreita o painel cobre o desenho: a peça escolhida sobe para continuar à vista
    const own = plan.nodes.find(n => n.node.id === chosen), room = canvas.clientHeight - (matchMedia("(max-width:1000px)").matches ? $("details").offsetHeight : 0);
    if (view.y + (own.y + own.h) * view.k > room) view.y = 16 - own.y * view.k;
    place();
  }
  // os passos do fluxo ao lado do desenho; na visão geral, os caminhos que dá para acompanhar
  const lists = new Map();
  function list(path) {
    const box = el("div"), ol = el(path ? "ol" : "ul");
    el("h2", path ? path.flow.name : flows.length ? "Acompanhe um caminho" : board.name, box);
    if (!path) el("p", flows.length ? "Cada um mostra, passo a passo, quais peças trabalham." : board.summary ?? "", box);
    box.append(ol);
    path?.steps.forEach((step, i) => {
      const li = el("li", undefined, ol), text = el("div");
      el("b", String(i + 1), li);
      li.append(text);
      el("button", byId.get(step.component).name, text);
      el("span", ` ${step.action}`, text);
      if (path.through[i]) el("small", `Passa por: ${path.through[i].map(id => byId.get(id).name).join(", ")}`, text);
      // a linha inteira responde ao clique; o botão serve ao teclado
      li.onclick = e => { if (!e.target.closest(".gloss-of") && chosen !== step.component) choose(step.component); };
      li.onpointerenter = e => { if (e.pointerType === "mouse") aim(step.component); };
      li.onpointerleave = () => aim(null);
    });
    if (!path) flows.forEach((f, i) => {
      const li = el("li", undefined, ol), text = el("div");
      el("b", "▸", li);
      li.append(text);
      el("button", f.name, text);
      el("span", ` ${f.steps.length} passos`, text);
      li.onclick = () => follow(i);
    });
    if (typeof explain === "function") explain(box, board.glossary ?? []);
    return box;
  }
  function describe() {
    const path = lit(), legend = $("legend");
    all.hidden = data !== full || !flow;
    all.setAttribute("aria-pressed", everything);
    viewOf[""].setAttribute("aria-pressed", data === full);
    viewOf.context.setAttribute("aria-pressed", data === context);
    const what = path ? flow : null;
    if (!lists.has(what)) lists.set(what, list(path));
    side.replaceChildren(lists.get(what), el("small", [Diagram.reading(path), ...Diagram.key(Diagram.shown(data.edges, path))].join(" ")), further);
    side.scrollTop = 0;
    tail();
    legend.replaceChildren();
    for (const [name, color, shape] of new Set(data.nodes.filter(n => n.id !== Diagram.SYSTEM).map(kindOf))) {
      const item = el("span", undefined, legend), icon = svg("svg", {viewBox: "0 0 24 24", "aria-hidden": "true"}, item);
      icon.style.background = Diagram.mix(color, "#ffffff", .5);
      svg("path", {d: shape, fill: "none", stroke: Diagram.T.ink, "stroke-width": 2}, icon);
      item.append(name);
    }
  }
  // a lista cortada embaixo avisa que continua
  const further = el("button");
  further.id = "further";
  further.tabIndex = -1;
  further.onclick = () => side.scrollBy({top: side.clientHeight * .8, behavior: matchMedia("(prefers-reduced-motion:reduce)").matches ? "auto" : "smooth"});
  const tail = () => {
    const last = side.querySelector("li:last-child"), cut = last && last.getBoundingClientRect().bottom > side.getBoundingClientRect().bottom + 2;
    further.hidden = side.scrollHeight - side.clientHeight - side.scrollTop < 6;
    further.textContent = cut && lit() ? "↓ Há mais passos" : "↓ Continua";
  };
  side.onscroll = tail;
  new ResizeObserver(tail).observe(side);
  // o número de um fluxo, "context" para a visão geral ou nada para voltar à arquitetura completa
  function follow(what = "") {
    const next = what === "context" ? context : full;
    flow = flows[what] ?? flow;
    everything = false;
    chosen = aimed = null;
    $("flow").value = next === context ? "context" : flows.indexOf(flow);
    if (next !== data) {
      data = next;
      plan = drawn();
    }
    // cada caminho abre inteiro à vista
    touched = false;
    details();
    describe();
    if (plan) render();
    relayout();
  }

  $("flow").replaceChildren(new Option("Escolha um fluxo…", "context"), ...flows.map((f, i) => new Option(`Fluxo: ${f.name}`, i)));
  // só aparece na visão geral, que não tem fluxo aceso
  $("flow").options[0].hidden = true;
  $("flow").hidden = !flows.length;
  $("flow").value = flows.length ? 0 : "context";
  $("flow").onchange = e => follow(e.target.value);
  all.onclick = () => {
    everything = !everything;
    describe();
    render();
    relayout();
  };
  describe();

  /* arrastar, rolar e pinçar */
  const pointers = new Map();
  let moved = 0;
  canvas.onpointerdown = e => {
    pointers.set(e.pointerId, e);
    if (pointers.size === 1) moved = 0;
  };
  canvas.onpointermove = e => {
    const before = pointers.get(e.pointerId);
    if (!before) return;
    const others = [...pointers.values()].filter(p => p.pointerId !== e.pointerId);
    pointers.set(e.pointerId, e);
    if (others.length) {
      const [o] = others, box = canvas.getBoundingClientRect(), gap = p => Math.hypot(p.clientX - o.clientX, p.clientY - o.clientY);
      zoom(gap(e) / Math.max(1, gap(before)), (e.clientX + o.clientX) / 2 - box.left, (e.clientY + o.clientY) / 2 - box.top);
      moved = 99;
      return;
    }
    const dx = e.clientX - before.clientX, dy = e.clientY - before.clientY;
    moved += Math.abs(dx) + Math.abs(dy);
    if (moved < 5) return;
    // só agora: capturar no clique tiraria o alvo da peça
    if (!canvas.hasPointerCapture(e.pointerId)) canvas.setPointerCapture(e.pointerId);
    canvas.classList.add("moving");
    aim(null);
    view.x += dx;
    view.y += dy;
    touched = true;
    place();
  };
  canvas.onpointerup = canvas.onpointercancel = e => { pointers.delete(e.pointerId); canvas.classList.remove("moving"); };
  canvas.onpointerleave = e => { if (!canvas.hasPointerCapture(e.pointerId)) pointers.delete(e.pointerId); };
  canvas.onclick = e => {
    if (moved >= 5) return;
    const id = e.target.closest(".card")?.dataset.id;
    if (id) choose(id);
    else if (chosen) choose(chosen);
  };
  canvas.addEventListener("wheel", e => {
    e.preventDefault();
    const box = canvas.getBoundingClientRect();
    zoom(Math.exp(-Math.max(-60, Math.min(60, e.deltaY * (e.deltaMode ? 20 : 1))) / 260), e.clientX - box.left, e.clientY - box.top);
  }, {passive: false});
  $("closer").onclick = () => zoom(1.25);
  $("farther").onclick = () => zoom(.8);
  $("whole").onclick = () => fitView(true);
  canvas.addEventListener("pointerover", e => { if (e.pointerType === "mouse") aim(e.target.closest(".card")?.dataset.id ?? null); });
  canvas.addEventListener("pointerleave", () => aim(null));

  /* exportar */
  const file = extension => `${board.name}-${data === context ? "visao-geral" : "arquitetura"}${data === full && flow ? `-fluxo-${flows.indexOf(flow) + 1}` : ""}.${extension}`;
  // o arquivo leva o que está na tela, com título, passos e legenda
  const sheet = () => Diagram.captioned(plan, `${board.name}: ${data === context ? "visão geral" : "arquitetura completa"}`, lit());
  async function copy(content, done) {
    try {
      await navigator.clipboard.write([new ClipboardItem(content)]);
      say(done);
      return true;
    } catch {
      say("O navegador não deixou copiar. Use a opção de baixar.");
      return false;
    }
  }
  const save = (content, type, extension) => {
    download(new Blob([content], {type}), file(extension));
    say("Arquivo salvo na pasta de downloads.");
  };
  const act = (id, action) => { $(id).onclick = async () => {
    $("menu").hidePopover?.();
    try { await action(); } catch { say("Não foi possível exportar neste navegador. Tente no Chrome ou no Edge."); }
  }; };
  act("png", async () => { download(await Diagram.toPng(sheet(), lit()), file("png")); say("Imagem salva na pasta de downloads."); });
  act("copy", () => copy({"image/png": Diagram.toPng(sheet(), lit())}, "Imagem copiada. Cole onde quiser."));
  act("mermaid", () => copy({"text/plain": new Blob([Diagram.toMermaid(data, lit())], {type: "text/plain"})}, "Mermaid copiado. Cole no README, no Notion ou no GitHub."));
  act("svg", () => save(new XMLSerializer().serializeToString(Diagram.paint(sheet(), lit())), "image/svg+xml", "svg"));
  function visit(url, done) {
    const page = open(url, "_blank");
    if (page) page.opener = null;
    say(page ? done : "O navegador bloqueou a janela nova. Permita pop-ups para este arquivo ou use a opção de baixar.");
  }
  act("drawio", async () => visit(await Diagram.drawioLink(sheet(), lit()),
    "O draw.io abre com o diagrama editável. O desenho vai no próprio endereço, sem envio a servidor."));
  act("drawiofile", () => save(Diagram.toDrawio(sheet(), lit()), "application/xml", "drawio"));
  act("excalidraw", async () => {
    const text = JSON.stringify({type: "excalidraw/clipboard", elements: Diagram.toExcalidraw(sheet(), lit())});
    const done = "Diagrama copiado. No Excalidraw, clique na tela e aperte Ctrl+V.";
    if (await copy({"text/plain": new Blob([text], {type: "text/plain"})}, done)) visit("https://excalidraw.com/", done);
  });
  act("excalidrawfile", () => save(JSON.stringify({type: "excalidraw", version: 2, source: "repo-cinema", elements: Diagram.toExcalidraw(sheet(), lit()), appState: {viewBackgroundColor: "#ffffff"}, files: {}}), "application/json", "excalidraw"));
  $("menu").addEventListener("beforetoggle", e => {
    if (e.newState !== "open") return;
    const box = $("more").getBoundingClientRect();
    $("menu").style.left = `${Math.max(8, Math.min(box.right - 320, innerWidth - 328))}px`;
    $("menu").style.top = `${box.bottom + 6}px`;
  });

  addEventListener("keydown", e => {
    if (e.key === "Escape" && !$("diagram").hidden && !$("menu").matches(":popover-open")) $("shut")?.click();
  });
  new ResizeObserver(relayout).observe(canvas);
  addEventListener("resize", relayout);
  // no relatório a coluna é estreita: o mesmo desenho em formato de página.
  // ele só é calculado quando aparece, para a página abrir rápido
  function figure() {
    const box = svg("svg", {viewBox: "0 0 860 700"});
    const draw = () => { if (box.isConnected) box.replaceWith(Diagram.paint(Diagram.layout(full, 860, 840), Diagram.path(full, flows[0]))); };
    new IntersectionObserver((seen, self) => { if (seen.some(s => s.isIntersecting)) { self.disconnect(); draw(); } }).observe(box);
    addEventListener("beforeprint", draw);
    return box;
  }
  return {figure};
}
