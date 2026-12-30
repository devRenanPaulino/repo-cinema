"use strict";
/* Diagrama completo da arquitetura: posições, desenho, navegação e exportação.
   Tudo é calculado aqui, sem biblioteca e sem rede. */
const Diagram = (() => {
const NW = 204, NH = 64, GAPX = 96, TRACK = 25, PAD = 16, TITLE = 26, PORT = 20;
const FONT = '"Segoe UI",system-ui,-apple-system,Roboto,sans-serif';
const THEMES = {
  dark: {back: "#0a0f22", group: "#0f1732", border: "#2b3763", title: "#9fb0dc", node: "#161e3d", ink: "#f2f5ff", dim: "#9aa6c6", line: "#7f90c4", label: "#c9d4f5", message: "#ff8fc7", mix: .16},
  light: {back: "#ffffff", group: "#f5f7fc", border: "#cfd7ea", title: "#4a5880", node: "#ffffff", ink: "#131a33", dim: "#5b678a", line: "#6b7aa8", label: "#33406b", message: "#b0307a", mix: .12},
};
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
function wrapName(text, max) {
  const lines = [""];
  for (const word of text.split(" ")) {
    const last = lines.at(-1), longer = last ? `${last} ${word}` : word;
    if (last && textWidth(longer, 14.5, 650) > max && lines.length < 2) lines.push(word);
    else lines[lines.length - 1] = longer;
  }
  return lines.map(line => clip(line, 14.5, 650, max));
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
  return {nodes: board.components, edges, bands: bandsOf(board.components, edges)};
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
  const system = {id: SYSTEM, name: board.name, kind: "system", responsibility: board.summary ?? ""};
  const found = prepare({components: [...around, system], connections});
  for (const e of found.edges) {
    // muita coisa passa entre as mesmas pontas: a seta diz a primeira, e o painel diz todas
    e.full = e.labels.join(", ");
    e.label = (e.labels[0] ?? "") + (e.labels.length > 1 ? ` e mais ${e.labels.length - 1}` : "");
  }
  return {...found, around: true};
}

// o recorte de um fluxo: só as peças dele e as setas entre elas
function only(data, ids) {
  const nodes = data.nodes.filter(n => ids.has(n.id));
  const edges = data.edges.filter(e => ids.has(e.from) && ids.has(e.to));
  return {nodes, edges, bands: bandsOf(nodes, edges)};
}

// faixas de cima para baixo: pessoas, grupos na ordem do caminho principal, externos
function bandsOf(nodes, edges) {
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
  // cada lugar fica junto, para caber numa moldura só
  let inner = [...groups.values()].sort((a, b) => RANK.indexOf(a.place) - RANK.indexOf(b.place));
  const framed = inner.some(band => band.place);
  const place = new Map();
  inner.forEach((band, i) => band.ids.forEach(id => place.set(id, i)));
  const between = edges.filter(e => place.has(e.from) && place.has(e.to) && place.get(e.from) !== place.get(e.to))
    .map(e => [place.get(e.from), place.get(e.to)]);
  // a ordem escrita vale, a não ser que outra tenha bem menos setas subindo
  const cost = order => {
    const at = [];
    order.forEach((band, i) => { at[band] = i; });
    let sum = 0;
    for (const [a, b] of between) sum += at[b] > at[a] ? at[b] - at[a] - 1 : 3 + at[a] - at[b];
    for (let i = 0; i < order.length; i++) for (let j = i + 1; j < order.length; j++) if (order[i] > order[j]) sum += .6;
    return sum;
  };
  if (inner.length > 2 && inner.length <= 7) {
    let best = inner.map((_, i) => i), lowest = cost(best);
    const permute = (head, rest) => {
      const last = head.at(-1);
      // não volta para um lugar anterior
      if (head.length > 1 && RANK.indexOf(inner[last].place) < RANK.indexOf(inner[head.at(-2)].place)) return;
      if (!rest.length) {
        const value = cost(head);
        if (value < lowest) [best, lowest] = [head, value];
      }
      rest.forEach((item, i) => permute([...head, item], rest.toSpliced(i, 1)));
    };
    permute([], best);
    inner = best.map(i => inner[i]);
  }
  return [
    ...(people.length ? [{name: "", ids: people, open: true}] : []),
    ...inner.map(band => ({...band, open: !band.name})),
    ...(outside.length ? [{name: framed ? "" : "Serviços externos", place: framed ? "outside" : "", ids: outside, open: true, outside: true}] : []),
  ];
}

/* ---------- posições ---------- */
function arrange(data, columns) {
  const rows = [];
  data.bands.forEach((band, b) => {
    const count = Math.ceil(band.ids.length / columns), size = Math.ceil(band.ids.length / count);
    for (let i = 0; i < band.ids.length; i += size) rows.push({band: b, ids: band.ids.slice(i, i + size)});
  });
  const at = new Map();
  const settle = row => rows[row].ids.forEach((id, i) => at.set(id, {row, x: (i - (rows[row].ids.length - 1) / 2) * (NW + GAPX)}));
  rows.forEach((_, i) => settle(i));

  // distância na horizontal, cruzamentos e vizinhos lado a lado
  const cost = () => {
    let sum = 0;
    const lines = data.edges.map(e => {
      const a = at.get(e.from), b = at.get(e.to);
      const far = Math.abs(a.x - b.x) / (NW + GAPX);
      // na mesma linha, ao lado e da esquerda para a direita é o ideal
      sum += a.row === b.row ? (far < 1.1 ? (b.x > a.x ? 0 : .5) : 1.5 + far) : far + (Math.abs(a.row - b.row) - 1) * .5;
      return a.row <= b.row ? [a, b] : [b, a];
    });
    for (let i = 0; i < lines.length; i++) for (let j = i + 1; j < lines.length; j++) {
      const [a, b] = lines[i], [c, d] = lines[j];
      if (a.row === c.row && b.row === d.row && a.row !== b.row && (a.x - c.x) * (b.x - d.x) < 0) sum += 1.2;
    }
    return sum;
  };
  let lowest = cost();
  for (let pass = 0, better = true; better && pass < 12; pass++) {
    better = false;
    for (let r = 0; r < rows.length; r++) for (let s = r; s < rows.length && rows[s].band === rows[r].band; s++)
      for (let i = 0; i < rows[r].ids.length; i++) for (let j = r === s ? i + 1 : 0; j < rows[s].ids.length; j++) {
        const swap = () => {
          [rows[r].ids[i], rows[s].ids[j]] = [rows[s].ids[j], rows[r].ids[i]];
          settle(r);
          if (s !== r) settle(s);
        };
        swap();
        const value = cost();
        if (value < lowest - .001) { lowest = value; better = true; } else swap();
      }
  }
  return {rows, at};
}

function route(data, {rows, at}) {
  const width = row => rows[row].ids.length * (NW + GAPX) - GAPX;
  const outer = Math.max(...rows.map((_, r) => width(r))) / 2;
  const lanes = rows.map(() => []); // colunas livres já usadas em cada linha
  const channels = Array.from({length: rows.length + 1}, () => []);
  const ports = new Map(); // peça e lado -> pontas de seta
  const attach = (id, side, toward) => {
    const key = `${id} ${side}`, end = {id, toward, x: at.get(id).x};
    if (!ports.has(key)) ports.set(key, []);
    ports.get(key).push(end);
    return end;
  };
  // passa pela linha entre duas peças, no vão mais perto do destino
  const lane = (row, goal) => {
    const half = width(row) / 2, spots = [];
    for (let i = 0; i <= rows[row].ids.length; i++) {
      const center = -half - GAPX / 2 + i * (NW + GAPX);
      const isEdge = i === 0 || i === rows[row].ids.length;
      for (const shift of isEdge ? [0, 12, -12, 24, -24] : [0, 12, -12, 24, -24, 34, -34]) spots.push(center + shift);
    }
    if (Math.abs(goal) > half + 14) spots.push(goal, goal + 12, goal - 12, goal + 24, goal - 24);
    const free = spots.filter(x => lanes[row].every(used => Math.abs(used - x) > 10));
    const x = (free.length ? free : spots).reduce((a, b) => Math.abs(b - goal) < Math.abs(a - goal) ? b : a);
    lanes[row].push(x);
    return x;
  };

  const wires = data.edges.map(edge => {
    const a = at.get(edge.from), b = at.get(edge.to);
    const label = clip(edge.label, 12, 500, 168), labelWidth = label ? textWidth(label, 12, 500) + 14 : 0;
    const wire = {edge, label, lines: [label], labelWidth, parts: []};
    if (a.row === b.row && Math.abs(Math.abs(a.x - b.x) - NW - GAPX) < 1 && labelWidth <= GAPX - 14
        && !data.edges.some(e => e.i < edge.i && (e.from === edge.to && e.to === edge.from || e.from === edge.from && e.to === edge.to))) {
      wire.side = Math.sign(b.x - a.x);
      return wire;
    }
    const down = b.row > a.row ? 1 : b.row < a.row ? -1 : 0;
    // na mesma linha, dá a volta por baixo
    const start = attach(edge.from, down < 0 ? "top" : "bottom", b.x), end = attach(edge.to, down > 0 ? "top" : "bottom", a.x);
    const stops = [start];
    if (down) for (let row = a.row + down; row !== b.row; row += down) {
      const before = stops.at(-1).x, left = Math.abs(b.row - row);
      stops.push({x: lane(row, before + (b.x - before) / (left + 1))});
    }
    stops.push(end);
    for (let i = 0; i + 1 < stops.length; i++) {
      const row = a.row + down * i;
      wire.parts.push({from: stops[i], to: stops[i + 1], channel: down < 0 ? row : row + 1});
    }
    return wire;
  });

  // espalha as pontas ao longo do lado da peça, na ordem de onde vêm
  for (const [key, ends] of ports) {
    ends.sort((p, q) => p.toward - q.toward);
    const step = Math.min(PORT + 8, (NW - 40) / Math.max(1, ends.length - 1));
    // em cima e embaixo ficam desencontradas: duas setas não correm uma sobre a outra
    ends.forEach((end, i) => { end.x += (i - (ends.length - 1) / 2) * step + (key.endsWith("top") ? 7 : 0); });
  }
  for (const {parts: [only, more]} of wires) {
    if (only && !more && only.to.id && Math.abs(only.from.x - only.to.x) < 16) only.from.x = only.to.x;
  }

  // cada trecho horizontal ganha um trilho em que não encosta em outro, já contando o texto
  for (const wire of wires) {
    if (!wire.parts.length) continue;
    const longest = wire.parts.reduce((p, q) => Math.abs(q.to.x - q.from.x) > Math.abs(p.to.x - p.from.x) ? q : p);
    for (const part of wire.parts) {
      let left = Math.min(part.from.x, part.to.x), right = Math.max(part.from.x, part.to.x);
      if (part === longest) {
        wire.labelPart = part;
        part.middle = (left + right) / 2;
        left = Math.min(left, part.middle - wire.labelWidth / 2);
        right = Math.max(right, part.middle + wire.labelWidth / 2);
      }
      Object.assign(part, {left, right, straight: part.from.x === part.to.x});
      if (!part.straight || part === longest) channels[part.channel].push(part);
    }
  }
  const tracks = channels.map(parts => {
    const used = [];
    // os que descem para a direita primeiro, os curtos por dentro: menos cruzamentos
    parts.sort((p, q) => p.left - q.left || p.right - q.right);
    for (const part of parts) {
      let n = used.findIndex(list => list.every(o => part.left > o.right + 10 || part.right < o.left - 10));
      if (n < 0) n = used.push([]) - 1;
      used[n].push(part);
      part.track = n;
    }
    return used.length;
  });

  // alturas: canal, borda do grupo, título e linha
  let y = 0;
  const tops = [], channelTop = [], boxes = [], frames = [];
  rows.forEach((row, r) => {
    const band = data.bands[row.band], first = !r || rows[r - 1].band !== row.band, last = !rows[r + 1] || rows[r + 1].band !== row.band;
    channelTop[r] = y + 6;
    y += Math.max(tracks[r] * TRACK + 12, r ? 34 : 0);
    const place = band.place ?? "", next = rows[r + 1] && (data.bands[rows[r + 1].band].place ?? "");
    if (first && place && place !== frames.at(-1)?.place) {
      frames.push({name: PLACES[place], place, y});
      y += TITLE + 8;
    }
    if (first) {
      boxes.push({name: band.name, open: band.open, outside: band.outside, y, band: row.band});
      y += band.name ? TITLE + 8 : band.open ? 0 : PAD;
    }
    tops[r] = y;
    y += NH;
    if (last) {
      y += band.open ? 0 : PAD;
      boxes.at(-1).h = y - boxes.at(-1).y;
      if (place && place !== next) {
        y += PAD;
        frames.at(-1).h = y - frames.at(-1).y;
      }
    }
  });
  channelTop[rows.length] = y + 6;
  y += tracks[rows.length] ? tracks[rows.length] * TRACK + 12 : 0;

  const reach = Math.max(outer, ...lanes.flat().map(x => Math.abs(x) + 8), ...channels.flat().map(p => Math.max(-p.left, p.right) + 4));
  const margin = frames.length ? PAD : 0;
  const shift = reach + PAD + 8 + margin, half = reach + PAD;
  const rail = part => channelTop[part.channel] + part.track * TRACK + TRACK / 2;
  const nodes = data.nodes.map(node => ({node, x: at.get(node.id).x - NW / 2 + shift, y: tops[at.get(node.id).row] + 8, w: NW, h: NH}));
  const edges = wires.map(wire => {
    const a = at.get(wire.edge.from), b = at.get(wire.edge.to);
    if (wire.side) {
      const middle = tops[a.row] + NH / 2;
      const points = [[a.x + wire.side * NW / 2, middle], [b.x - wire.side * NW / 2, middle]];
      return {...wire, points: points.map(p => [p[0] + shift, p[1] + 8]), at: [(a.x + b.x) / 2 + shift, middle + 8]};
    }
    const leaves = wire.parts[0].channel > a.row, enters = wire.parts.at(-1).channel <= b.row;
    const points = [[wire.parts[0].from.x, tops[a.row] + (leaves ? NH : 0)]];
    for (const part of wire.parts) {
      if (part.straight) continue;
      points.push([part.from.x, rail(part)], [part.to.x, rail(part)]);
    }
    points.push([wire.parts.at(-1).to.x, tops[b.row] + (enters ? 0 : NH)]);
    return {...wire, points: points.map(p => [p[0] + shift, p[1] + 8]), at: [wire.labelPart.middle + shift, rail(wire.labelPart) + 8]};
  });
  return {
    nodes, edges, width: 2 * (half + margin) + 16, height: y + 16,
    frames: frames.map(f => ({...f, x: 8, y: f.y + 8, w: 2 * (half + margin)})),
    groups: boxes.filter(b => b.name || !b.open).map(b => ({...b, x: 8 + margin, y: b.y + 8, w: 2 * half})),
  };
}

// quebra só entre palavras: na visão geral, o texto da seta aparece inteiro
function wrapLabel(text) {
  const lines = [];
  for (const word of text.split(" ")) {
    const longer = lines.length ? `${lines.at(-1)} ${word}` : word;
    if (lines.length && textWidth(longer, 12, 500) <= 190) lines[lines.length - 1] = longer;
    else lines.push(word);
  }
  return lines;
}

// a visão geral: pessoas à esquerda, o sistema no meio e os serviços à direita.
// cada seta tem uma faixa só dela, então nenhum texto fica sobre outra seta
function surround(data) {
  const SPACE = 22, STRIP = 16;
  const wires = data.edges.map(edge => {
    const lines = edge.label ? wrapLabel(edge.label) : [];
    return {edge, label: edge.label, lines, labelWidth: Math.max(0, ...lines.map(line => textWidth(line, 12, 500) + 14)), tall: Math.max(34, lines.length * 15 + 18)};
  });
  const direct = wires.filter(w => w.edge.from === SYSTEM || w.edge.to === SYSTEM), detours = wires.filter(w => !direct.includes(w));
  const column = kind => {
    let y = 0;
    const items = data.nodes.filter(n => n.id !== SYSTEM && (n.kind === "person") === (kind === "person")).map(node => {
      const own = wires.filter(w => w.edge.from === node.id || w.edge.to === node.id), sum = own.reduce((s, w) => s + w.tall, 0);
      const item = {node, own, y, h: Math.max(NH, sum), sum};
      y += item.h + SPACE;
      return item;
    });
    const mine = direct.filter(w => items.some(i => i.own.includes(w)));
    return {items, h: Math.max(0, y - SPACE), gap: Math.max(110, ...mine.map(w => w.labelWidth + 72))};
  };
  const people = column("person"), outside = column("external");
  const strips = detours.length ? detours.length * STRIP + 8 : 0, h = Math.max(NH, people.h, outside.h);
  const middle = PAD + (people.items.length ? NW + strips + people.gap : 0), right = middle + NW + outside.gap + strips;
  const nodes = [{node: data.nodes.find(n => n.id === SYSTEM), x: middle, y: PAD, w: NW, h}], ends = new Map();
  for (const [side, x, edge] of [[people, PAD, PAD + NW], [outside, right, right]]) for (const item of side.items) {
    const top = PAD + (h - side.h) / 2 + item.y;
    nodes.push({node: item.node, x, y: top, w: NW, h: item.h});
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
      const [x, y] = at(from === SYSTEM ? to : from), wall = [x < middle ? middle : middle + NW, y];
      const inner = x < middle ? [x + strips, middle] : [middle + NW, x - strips];
      return {...w, points: from === SYSTEM ? [wall, [x, y]] : [[x, y], wall], at: [(inner[0] + inner[1]) / 2, y]};
    }
    // não passa pelo sistema: dá a volta por baixo
    const y = low + w.tall / 2, a = at(from), b = at(to);
    low += w.tall;
    const turn = ([x], shift) => x < middle ? x + 12 + n * STRIP + shift : x - 12 - n * STRIP - shift;
    const p = turn(a, 0), q = turn(b, a[0] === b[0] ? STRIP / 2 : 0);
    return {...w, points: [a, [p, a[1]], [p, y], [q, y], [q, b[1]], b], at: [(p + q) / 2, y]};
  });
  return {nodes, edges, frames: [], groups: [], width: (outside.items.length ? right + NW : middle + NW) + PAD, height: (detours.length ? low : PAD + h) + PAD};
}

// testa várias larguras e fica com a que aparece maior no espaço que há
function layout(data, width, height) {
  if (data.around) return surround(data);
  let best = null;
  const widest = Math.max(...data.bands.map(b => b.ids.length));
  for (let columns = Math.min(2, widest); columns <= Math.min(widest, 7); columns++) {
    const plan = route(data, arrange(data, columns));
    plan.scale = Math.min(width / plan.width, height / plan.height);
    if (!best || plan.scale > best.scale * 1.03) best = plan;
  }
  return best;
}

/* ---------- título e legenda: no arquivo, o desenho precisa se explicar sozinho ---------- */
function key(edges) {
  return [
    ...(edges.some(e => e.async) ? ["Seta rosa e aberta: mensagem, ninguém fica esperando a resposta."] : []),
    ...(edges.some(e => !e.label) ? ["Seta sem texto: chamada de função."] : []),
    ...(edges.some(e => e.dashed) ? ["Seta tracejada: o código lido não mostra a ligação."] : []),
  ];
}
function captioned(plan, title) {
  const max = Math.max(plan.width, 420) - 32, lines = [];
  for (const word of ["A seta sai de quem chama.", ...key(plan.edges.map(e => e.edge))].join(" ").split(" ")) {
    const longer = lines.length ? `${lines.at(-1)} ${word}` : word;
    if (lines.length && textWidth(longer, 12) <= max) lines[lines.length - 1] = longer;
    else lines.push(word);
  }
  const caption = {title: clip(title, 16, 700, max), lines, x: 16, y: plan.height + 10};
  return {...plan, caption, width: max + 32, height: caption.y + 34 + lines.length * 17};
}

/* ---------- desenho: atributos no próprio elemento, para o arquivo exportado se bastar ---------- */
function rounded(points, radius = 9) {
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
const typeOf = node => [(KINDS[node.kind] ?? KINDS.service)[0], node.technology].filter(Boolean).join(" · ");
// sem espaço para os dois, fica a tecnologia: o ícone e a cor já dizem o tipo
function subtitle(node, max) {
  const both = typeOf(node);
  return clip(textWidth(both, 11.5) > max && node.technology ? node.technology : both, 11.5, 400, max);
}
function paint(plan, theme) {
  const t = THEMES[theme];
  const root = svg("svg", {xmlns: SVG, viewBox: `0 0 ${plan.width} ${plan.height}`, width: plan.width, height: plan.height, "font-family": FONT});
  svg("rect", {class: "back", width: plan.width, height: plan.height, fill: t.back}, root);
  for (const f of plan.frames) {
    svg("rect", {class: "frame", x: f.x, y: f.y, width: f.w, height: f.h, rx: 18, fill: "none", stroke: t.title, "stroke-width": 1.4, ...(f.place === "outside" ? {"stroke-dasharray": "2 5"} : {})}, root);
  }
  for (const g of plan.groups) {
    if (!g.open) svg("rect", {x: g.x, y: g.y, width: g.w, height: g.h, rx: 14, fill: t.group, stroke: t.border}, root);
  }
  const wires = svg("g", {class: "wires"}, root), titles = svg("g", {}, root), cards = svg("g", {}, root), labels = svg("g", {class: "labels"}, root);
  for (const f of plan.frames) {
    svg("rect", {x: f.x + 11, y: f.y + 8, width: textWidth(f.name, 13, 700) + 10, height: 19, rx: 4, fill: t.back}, titles);
    svg("text", {x: f.x + 16, y: f.y + 22, fill: t.ink, "font-size": 13, "font-weight": 700}, titles).textContent = f.name;
  }
  for (const g of plan.groups) {
    if (!g.name) continue;
    const name = clip(g.name, 13, 700, 320), x = g.x + 16;
    svg("rect", {x: x - 5, y: g.y + 7, width: textWidth(name, 13, 700) + 10, height: 19, rx: 4, fill: g.open ? t.back : t.group}, titles);
    svg("text", {x, y: g.y + 21, fill: t.title, "font-size": 13, "font-weight": 700}, titles).textContent = name;
  }
  for (const e of plan.edges) {
    const g = svg("g", {class: "wire-of", "data-edge": e.edge.i}, wires), tint = e.edge.async ? t.message : t.line;
    svg("path", {d: rounded(e.points), fill: "none", stroke: tint, "stroke-width": 1.6, ...(e.edge.dashed ? {"stroke-dasharray": "6 5"} : {})}, g);
    const [x, y] = e.points.at(-1), before = e.points.findLast(p => Math.hypot(p[0] - x, p[1] - y) > .5);
    const angle = Math.atan2(y - before[1], x - before[0]) * 180 / Math.PI;
    // a ponta também muda: a cor sozinha some na impressão e para quem não a distingue
    svg("path", {...(e.edge.async ? {d: "M-10 -6L0 0L-10 6", fill: "none", stroke: tint, "stroke-width": 1.8} : {d: "M-9 -5L0 0L-9 5z", fill: tint}), transform: `translate(${x} ${y}) rotate(${angle})`}, g);
    if (!e.label) continue;
    const tag = svg("g", {class: "tag-of", "data-edge": e.edge.i}, labels), tall = e.lines.length * 15 + 4;
    svg("rect", {x: e.at[0] - e.labelWidth / 2, y: e.at[1] - tall / 2, width: e.labelWidth, height: tall, rx: 6, fill: t.back, "fill-opacity": .94}, tag);
    e.lines.forEach((line, i) => {
      svg("text", {x: e.at[0], y: e.at[1] + 4 + (i - (e.lines.length - 1) / 2) * 15, fill: t.label, "font-size": 12, "font-weight": 500, "text-anchor": "middle"}, tag).textContent = line;
    });
    svg("title", {}, tag).textContent = e.edge.full ?? e.edge.details.join("; ");
  }
  for (const {node, x, y, w, h} of plan.nodes) {
    const [, color, icon] = KINDS[node.kind] ?? KINDS.service;
    const tone = theme === "light" ? mix(color, "#101828", .72) : color;
    const g = svg("g", {class: "card", "data-id": node.id, transform: `translate(${x} ${y})`}, cards);
    svg("rect", {width: w, height: h, rx: 12, fill: mix(color, t.node, t.mix), stroke: tone, "stroke-width": 1.5, ...(node.kind === "external" ? {"stroke-dasharray": "5 4"} : {})}, g);
    svg("path", {d: icon, fill: "none", stroke: tone, "stroke-width": 1.8, "stroke-linecap": "round", "stroke-linejoin": "round", transform: `translate(14 ${h / 2 - 12})`}, g);
    const lines = wrapName(node.name, w - 62), top = h / 2 - (lines.length > 1 ? 11 : 3);
    lines.forEach((line, i) => { svg("text", {x: 50, y: top + i * 17, fill: t.ink, "font-size": 14.5, "font-weight": 650}, g).textContent = line; });
    svg("text", {x: 50, y: top + lines.length * 17, fill: t.dim, "font-size": 11.5}, g).textContent = subtitle(node, w - 58);
  }
  if (plan.caption) {
    const {title, lines, x, y} = plan.caption;
    svg("text", {x, y: y + 14, fill: t.ink, "font-size": 16, "font-weight": 700}, root).textContent = title;
    lines.forEach((line, i) => { svg("text", {x, y: y + 34 + i * 17, fill: t.dim, "font-size": 12}, root).textContent = line; });
  }
  return root;
}

/* ---------- levar para outros programas ---------- */
const xml = text => String(text).replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/g, "").replace(/\n/g, "&#10;");

function toMermaid(data) {
  const safe = text => text.replace(/[\[\]{}()|"<>`\n\r;#]/g, " ").replace(/\s+/g, " ").trim();
  const shape = node => ({database: ["[(", ")]"], cache: ["[(", ")]"], storage: ["[(", ")]"], person: ["([", "])"], queue: ["[[", "]]"], external: ["{{", "}}"]})[node.kind] ?? ["[", "]"];
  const byId = new Map(data.nodes.map(n => [n.id, n]));
  const lines = ["flowchart TB"];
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
  for (const e of data.edges) {
    const label = [safe(e.label), e.async ? "assíncrono" : ""].filter(Boolean).join(", ");
    lines.push(`  n_${e.from} ${e.dashed ? "-.->" : "-->"}${label ? `|"${label}"|` : ""} n_${e.to}`);
  }
  return lines.join("\n");
}

function toDrawio(plan) {
  const t = THEMES.light, cells = [];
  const parent = new Map();
  const words = (id, value, x, y, w, h, style) => cells.push(`<mxCell id="${id}" value="${xml(value)}" style="text;html=0;whiteSpace=wrap;align=left;verticalAlign=top;${style}" vertex="1" parent="1"><mxGeometry x="${x}" y="${y}" width="${w}" height="${h}" as="geometry"/></mxCell>`);
  plan.frames.forEach((f, i) => {
    cells.push(`<mxCell id="f${i}" value="${xml(f.name)}" style="rounded=1;absoluteArcSize=1;arcSize=18;html=0;verticalAlign=top;align=left;spacingLeft=10;fontStyle=1;fontSize=13;fillColor=none;strokeColor=${t.title};fontColor=${t.ink};${f.place === "outside" ? "dashed=1;" : ""}" vertex="1" parent="1"><mxGeometry x="${f.x}" y="${f.y}" width="${f.w}" height="${f.h}" as="geometry"/></mxCell>`);
  });
  plan.groups.filter(g => !g.open).forEach((g, i) => {
    cells.push(`<mxCell id="g${i}" value="${xml(g.name)}" style="rounded=1;arcSize=4;container=1;collapsible=0;html=0;verticalAlign=top;align=left;spacingLeft=10;fontStyle=1;fontSize=13;fillColor=${t.group};strokeColor=${t.border};fontColor=${t.title};" vertex="1" parent="1"><mxGeometry x="${g.x}" y="${g.y}" width="${g.w}" height="${g.h}" as="geometry"/></mxCell>`);
    for (const n of plan.nodes) if (n.y >= g.y && n.y + n.h <= g.y + g.h) parent.set(n.node.id, [`g${i}`, g]);
  });
  const drum = "shape=cylinder3;boundedLbl=1;size=9;";
  const looks = {database: drum, cache: drum, storage: drum, person: "rounded=1;arcSize=50;", external: "rounded=1;dashed=1;"};
  for (const {node, x, y, w, h} of plan.nodes) {
    const [, color] = KINDS[node.kind] ?? KINDS.service, [id, g] = parent.get(node.id) ?? ["1", {x: 0, y: 0}];
    const look = looks[node.kind] ?? "rounded=1;";
    cells.push(`<mxCell id="n_${xml(node.id)}" value="${xml(node.name)}&#10;[${xml(typeOf(node))}]" tooltip="${xml(node.responsibility ?? "")}" style="${look}whiteSpace=wrap;html=0;fontStyle=1;fontSize=13;fillColor=${mix(color, "#ffffff", .18)};strokeColor=${mix(color, "#101828", .72)};fontColor=${t.ink};" vertex="1" parent="${id}"><mxGeometry x="${x - g.x}" y="${y - g.y}" width="${w}" height="${h}" as="geometry"/></mxCell>`);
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
  for (const e of plan.edges) {
    const inner = e.points.slice(1, -1).map(p => `<mxPoint x="${p[0]}" y="${p[1]}"/>`).join("");
    cells.push(`<mxCell id="e${e.edge.i}" value="${xml(e.lines.length > 1 ? e.lines.join("\n") : e.edge.label)}" style="edgeStyle=orthogonalEdgeStyle;rounded=1;html=0;fontSize=12;${e.edge.async ? "endArrow=open;endSize=9;" : ""}strokeColor=${e.edge.async ? t.message : t.line};fontColor=${t.label};labelBackgroundColor=#ffffff;${e.edge.dashed ? "dashed=1;" : ""}${spot(e.edge.from, e.points[0], "exit")}${spot(e.edge.to, e.points.at(-1), "entry")}" edge="1" parent="1" source="n_${xml(e.edge.from)}" target="n_${xml(e.edge.to)}"><mxGeometry x="${along(e)}" relative="1" as="geometry"><Array as="points">${inner}</Array></mxGeometry></mxCell>`);
  }
  if (plan.caption) {
    const {title, lines, x, y} = plan.caption, width = plan.width - 32;
    words("title", title, x, y - 6, width, 26, `fontSize=16;fontStyle=1;fontColor=${t.ink};`);
    words("key", lines.join("\n"), x, y + 20, width, lines.length * 17 + 8, `fontSize=12;fontColor=${t.dim};`);
  }
  return `<mxfile host="repo-cinema"><diagram name="Arquitetura" id="arquitetura"><mxGraphModel grid="1" gridSize="10" page="0" background="#ffffff"><root><mxCell id="0"/><mxCell id="1" parent="0"/>${cells.join("")}</root></mxGraphModel></diagram></mxfile>`;
}

// o desenho vai dentro do endereço, depois do #: essa parte não é enviada ao site
async function drawioLink(plan) {
  const packed = new Blob([encodeURIComponent(toDrawio(plan))]).stream().pipeThrough(new CompressionStream("deflate-raw"));
  const bytes = new Uint8Array(await new Response(packed).arrayBuffer());
  let text = "";
  for (const byte of bytes) text += String.fromCharCode(byte);
  // título fixo: o que vem antes do # chega ao site, e o nome do repositório pode ser sigiloso
  return `https://app.diagrams.net/?title=arquitetura.drawio#R${encodeURIComponent(btoa(text))}`;
}

function toExcalidraw(plan) {
  const t = THEMES.light, elements = [];
  let seed = 1;
  const base = (id, type, x, y, width, height, more) => {
    const element = {id, type, x, y, width, height, angle: 0, strokeColor: t.ink, backgroundColor: "transparent", fillStyle: "solid", strokeWidth: 1, strokeStyle: "solid", roughness: 0, opacity: 100, groupIds: [], frameId: null, roundness: null, seed: seed++, version: 1, versionNonce: seed, isDeleted: false, boundElements: [], updated: 1, link: null, locked: false, ...more};
    elements.push(element);
    return element;
  };
  const write = (id, content, x, y, width, height, size, more) => base(id, "text", x, y, width, height,
    {text: content, originalText: content, fontSize: size, fontFamily: 2, textAlign: "center", verticalAlign: "middle", containerId: null, autoResize: true, lineHeight: 1.25, ...more});
  const aside = {textAlign: "left", verticalAlign: "top"};
  for (const [i, f] of plan.frames.entries()) {
    base(`f${i}`, "rectangle", f.x, f.y, f.w, f.h, {strokeColor: t.title, roundness: {type: 3}, strokeStyle: f.place === "outside" ? "dotted" : "solid"});
    write(`ft${i}`, f.name, f.x + 16, f.y + 8, textWidth(f.name, 14, 700), 18, 14, aside);
  }
  for (const [i, g] of plan.groups.entries()) {
    if (!g.open) base(`g${i}`, "rectangle", g.x, g.y, g.w, g.h, {strokeColor: t.border, backgroundColor: t.group, roundness: {type: 3}});
    if (g.name) write(`gt${i}`, g.name, g.x + 16, g.y + 8, textWidth(g.name, 14, 700), 18, 14, {...aside, strokeColor: t.title});
  }
  const cards = new Map();
  for (const {node, x, y, w, h} of plan.nodes) {
    const [, color] = KINDS[node.kind] ?? KINDS.service, id = `n_${node.id}`;
    const card = base(id, node.kind === "person" ? "ellipse" : "rectangle", x, y, w, h, {strokeColor: mix(color, "#101828", .72), backgroundColor: mix(color, "#ffffff", .22), roundness: node.kind === "person" ? {type: 2} : {type: 3}, strokeStyle: node.kind === "external" ? "dashed" : "solid"});
    const type = clip(`[${typeOf(node)}]`, 14.5, 650, w - 30), lines = [...wrapName(node.name, w - 30), type], tall = lines.length * 18.75;
    write(`${id}_t`, lines.join("\n"), x + 5, y + (h - tall) / 2, w - 10, tall, 15, {containerId: id, originalText: `${node.name}\n${type}`});
    card.boundElements.push({type: "text", id: `${id}_t`});
    cards.set(node.id, card);
  }
  for (const e of plan.edges) {
    const id = `e${e.edge.i}`, [ox, oy] = e.points[0], points = e.points.map(p => [p[0] - ox, p[1] - oy]);
    const xs = points.map(p => p[0]), ys = points.map(p => p[1]);
    base(id, "arrow", ox, oy, Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys), {
      strokeColor: e.edge.async ? t.message : t.line, strokeStyle: e.edge.dashed ? "dashed" : "solid", points, lastCommittedPoint: null, startArrowhead: null, endArrowhead: e.edge.async ? "arrow" : "triangle", elbowed: false,
      startBinding: {elementId: `n_${e.edge.from}`, focus: 0, gap: 1}, endBinding: {elementId: `n_${e.edge.to}`, focus: 0, gap: 1}});
    cards.get(e.edge.from).boundElements.push({type: "arrow", id});
    cards.get(e.edge.to).boundElements.push({type: "arrow", id});
    if (!e.label) continue;
    // solto, e não preso à seta: preso, o Excalidraw o moveria para o meio do caminho
    const tall = e.lines.length * 16;
    const back = base(`${id}_b`, "rectangle", e.at[0] - e.labelWidth / 2, e.at[1] - tall / 2 - 1, e.labelWidth, tall + 2, {strokeColor: "transparent", backgroundColor: "#ffffff"});
    write(`${id}_t`, e.lines.join("\n"), e.at[0] - e.labelWidth / 2 + 5, e.at[1] - tall / 2, e.labelWidth - 10, tall, 13, {strokeColor: t.label});
    back.groupIds = elements.at(-1).groupIds = [`${id}_l`];
  }
  if (plan.caption) {
    const {title, lines, x, y} = plan.caption;
    write("title", title, x, y - 4, textWidth(title, 16, 700), 20, 16, aside);
    write("key", lines.join("\n"), x, y + 20, plan.width - 32, lines.length * 15, 12, {...aside, strokeColor: t.dim});
  }
  return elements;
}

async function toPng(plan, theme) {
  const image = new Image();
  // 2x, sem passar do que o navegador aceita numa tela
  const scale = Math.min(2, 8000 / Math.max(plan.width, plan.height));
  image.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(new XMLSerializer().serializeToString(paint(plan, theme)));
  await image.decode();
  const canvas = document.createElement("canvas");
  canvas.width = plan.width * scale;
  canvas.height = plan.height * scale;
  canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
  return new Promise((done, fail) => canvas.toBlob(blob => blob ? done(blob) : fail(new Error("png")), "image/png"));
}

return {SYSTEM, textWidth, clip, prepare, context, only, layout, captioned, key, typeOf, paint, toMermaid, toDrawio, drawioLink, toExcalidraw, toPng};
})();

/* ---------- a aba: navegar, ver detalhes, seguir um fluxo e exportar ---------- */
function setupDiagram(board) {
  const full = Diagram.prepare(board), context = Diagram.context(board), canvas = $("canvas");
  const byId = new Map([...full.nodes, ...(context?.nodes ?? [])].map(n => [n.id, n]));
  // data: a arquitetura completa ou a visão geral
  let data = full, theme = "dark", plan = null, drawing = null, chosen = null, flow = null;
  let view = {x: 0, y: 0, k: 1}, touched = false;

  const say = text => { $("note").textContent = text; };
  const shown = () => flow ? Diagram.only(data, new Set(flow.steps.map(s => s.component))) : data;
  const place = () => { drawing.style.transform = `translate(${view.x}px,${view.y}px) scale(${view.k})`; };
  // a legenda pode ter duas linhas: o desenho para acima dela
  const room = () => canvas.clientHeight - $("legend").offsetHeight - 18;
  function fitView() {
    const w = canvas.clientWidth, h = room();
    const k = Math.min(w / plan.width, h / plan.height, 1.35);
    view = {k, x: (w - plan.width * k) / 2, y: Math.max(0, (h - plan.height * k) / 2)};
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
    drawing = Diagram.paint(plan, theme);
    canvas.prepend(drawing);
    canvas.classList.toggle("light", theme === "light");
    for (const card of drawing.querySelectorAll(".card")) {
      card.setAttribute("tabindex", 0);
      card.setAttribute("role", "button");
      card.setAttribute("aria-label", byId.get(card.dataset.id).name);
      card.onkeydown = e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(card.dataset.id); } };
    }
    mark();
    place();
    if (held) drawing.querySelector(`[data-id="${held}"]`).focus();
  }
  function relayout() {
    // a largura conta o painel de detalhes: abrir o painel não pode trocar as peças de lugar
    const w = $("dbody").clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    plan = Diagram.layout(shown(), w, h - 44);
    render();
    if (!touched) fitView();
  }

  // acende a peça e as vizinhas (um fluxo já é desenhado só com as peças dele)
  function mark() {
    const nodes = new Set(), wires = new Set();
    if (chosen) {
      nodes.add(chosen);
      for (const e of data.edges) if (e.from === chosen || e.to === chosen) { wires.add(e.i); nodes.add(e.from).add(e.to); }
    }
    drawing.classList.toggle("focused", nodes.size > 0);
    for (const card of drawing.querySelectorAll(".card")) {
      card.classList.toggle("near", nodes.has(card.dataset.id));
      card.classList.toggle("chosen", card.dataset.id === chosen);
    }
    for (const wire of drawing.querySelectorAll("[data-edge]")) wire.classList.toggle("near", wires.has(Number(wire.dataset.edge)));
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
    const box = $("details");
    box.replaceChildren();
    box.hidden = !chosen && !flow;
    if (!box.hidden) {
      const shut = el("button", "×", box);
      shut.id = "shut";
      shut.setAttribute("aria-label", "Fechar");
      // follow refaz o layout e a vista: sem fluxo, fechar não pode desfazer o zoom
      shut.onclick = () => flow ? follow() : choose(null);
    }
    if (chosen) {
      const node = byId.get(chosen);
      el("h2", node.name, box);
      el("div", [Diagram.typeOf(node), node.group].filter(Boolean).join(" · "), box).className = "what";
      if (node.responsibility) el("p", node.responsibility, box);
      for (const [title, mine, other] of [["Usa", "from", "to"], ["Usada por", "to", "from"]]) {
        const near = data.edges.filter(e => e[mine] === chosen);
        if (!near.length) continue;
        const list = section(title);
        for (const e of near) {
          const item = el("li", undefined, list);
          goTo(e[other], byId.get(e[other]).name, item);
          item.append(`: ${[e.full ?? e.label, ...e.details].filter(Boolean).join(", ") || "chamada de função"}${e.async ? " (mensagem)" : ""}`);
        }
      }
      if (chosen === Diagram.SYSTEM) el("button", "Ver a arquitetura completa", box).onclick = () => follow();
      if (node.files?.length) {
        const list = section(node.kind === "external" || node.kind === "person" ? "Onde aparece no código" : "No código");
        for (const file of node.files) fileLink(file, el("li", undefined, list));
      }
      const flows = (board.flows ?? []).filter(f => f.steps.some(s => s.component === chosen));
      if (flows.length) {
        const list = section("Participa de");
        for (const f of flows) el("button", f.name, el("li", undefined, list)).onclick = () => follow(board.flows.indexOf(f));
      }
    } else if (flow) {
      el("h2", flow.name, box);
      const list = section("Passo a passo", "ol");
      for (const step of flow.steps) {
        const item = el("li", undefined, list);
        goTo(step.component, byId.get(step.component)?.name ?? step.component, item);
        item.append(`: ${step.action}`);
      }
    }
  }
  const legend = () => ["Arraste para mover, role para aproximar e clique numa peça. A seta sai de quem chama; no vídeo, ela segue o dado.", ...Diagram.key(shown().edges)].join(" ");
  function choose(id) {
    // uma peça fora do fluxo desenhado: volta à arquitetura completa
    if (id && flow && !flow.steps.some(s => s.component === id)) follow();
    chosen = id === chosen ? null : id;
    details();
    mark();
  }
  // o número de um fluxo, "context" para a visão geral ou nada para a arquitetura completa
  function follow(what = "") {
    flow = board.flows?.[what] ?? null;
    data = what === "context" ? context : full;
    chosen = null;
    $("flow").value = what;
    $("legend").textContent = legend();
    details();
    touched = false;
    relayout();
  }

  $("flow").replaceChildren(new Option("Arquitetura completa", ""), ...(context ? [new Option("Visão geral", "context")] : []), ...(board.flows ?? []).map((f, i) => new Option(`Fluxo: ${f.name}`, i)));
  $("flow").onchange = e => follow(e.target.value);
  $("legend").textContent = legend();

  /* arrastar, rolar e pinçar */
  const pointers = new Map();
  let moved = 0;
  canvas.onpointerdown = e => {
    if (e.target.closest("#zoom")) return;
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
    view.x += dx;
    view.y += dy;
    touched = true;
    place();
  };
  canvas.onpointerup = canvas.onpointercancel = e => { pointers.delete(e.pointerId); canvas.classList.remove("moving"); };
  canvas.onpointerleave = e => { if (!canvas.hasPointerCapture(e.pointerId)) pointers.delete(e.pointerId); };
  canvas.onclick = e => {
    if (moved >= 5 || e.target.closest("#zoom")) return;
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
  $("whole").onclick = fitView;

  /* exportar */
  // com um fluxo escolhido, o arquivo leva só o recorte dele
  const file = extension => `${board.name}-${data === context ? "visao-geral" : "arquitetura"}${flow ? `-fluxo-${board.flows.indexOf(flow) + 1}` : ""}.${extension}`;
  // o arquivo não depende do tamanho da janela de quem baixa
  const sheet = () => Diagram.captioned(Diagram.layout(shown(), 1600, 1000), `${board.name}: ${$("flow").selectedOptions[0].text}`);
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
  act("png", async () => { download(await Diagram.toPng(sheet(), theme), file("png")); say("Imagem salva na pasta de downloads."); });
  act("copy", () => copy({"image/png": Diagram.toPng(sheet(), theme)}, "Imagem copiada. Cole onde quiser."));
  act("mermaid", () => copy({"text/plain": new Blob([Diagram.toMermaid(shown())], {type: "text/plain"})}, "Mermaid copiado. Cole no README, no Notion ou no GitHub."));
  act("svg", () => save(new XMLSerializer().serializeToString(Diagram.paint(sheet(), theme)), "image/svg+xml", "svg"));
  function visit(url, done) {
    const page = open(url, "_blank");
    if (page) page.opener = null;
    say(page ? done : "O navegador bloqueou a janela nova. Permita pop-ups para este arquivo ou use a opção de baixar.");
  }
  act("drawio", async () => visit(await Diagram.drawioLink(sheet()),
    "O draw.io abre com o diagrama editável. O desenho vai no próprio endereço, sem envio a servidor."));
  act("drawiofile", () => save(Diagram.toDrawio(sheet()), "application/xml", "drawio"));
  act("excalidraw", async () => {
    const text = JSON.stringify({type: "excalidraw/clipboard", elements: Diagram.toExcalidraw(sheet())});
    const done = "Diagrama copiado. No Excalidraw, clique na tela e aperte Ctrl+V.";
    if (await copy({"text/plain": new Blob([text], {type: "text/plain"})}, done)) visit("https://excalidraw.com/", done);
  });
  act("excalidrawfile", () => save(JSON.stringify({type: "excalidraw", version: 2, source: "repo-cinema", elements: Diagram.toExcalidraw(sheet()), appState: {viewBackgroundColor: "#ffffff"}, files: {}}), "application/json", "excalidraw"));
  $("theme").onclick = () => {
    theme = theme === "dark" ? "light" : "dark";
    $("theme").textContent = theme === "dark" ? "Fundo claro" : "Fundo escuro";
    render();
  };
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
  return {figure: theme => Diagram.paint(Diagram.layout(full, 1100, 800), theme)};
}
