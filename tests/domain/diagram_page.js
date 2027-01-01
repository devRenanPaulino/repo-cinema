// Roda as contas do diagram.js fora do navegador. Recebe {kinds, board} e devolve o que cada saída tem.
const fs = require("fs");
const [, , script, input] = process.argv;
const {kinds, board, view} = JSON.parse(fs.readFileSync(input, "utf8"));
const document = {createElement: () => ({getContext: () => ({measureText: text => ({width: text.length * 7})})})};
// a mesma função da página que escolhe nome, cor e ícone
const page = fs.readFileSync(script.replace(/diagram\.js$/, "player.html"), "utf8"), kindOf = /^const kindOf = .*$/m.exec(page)[0];
const Diagram = new Function("document", "KINDS", "SVG", `${kindOf}\n${fs.readFileSync(script, "utf8")};return Diagram;`)(document, kinds, "");
const full = Diagram.prepare(board), context = Diagram.context(board);
const data = view === "context" ? context : full;
if (!data) console.log(JSON.stringify({context: null}));
else {
  const lit = view === "context" ? null : Diagram.path(data, board.flows?.[0]);
  const plan = Diagram.captioned(Diagram.layout(data), "Título", lit);
  console.log(JSON.stringify({
    context: context && {nodes: context.nodes.map(n => n.id), edges: context.edges},
    lit: lit && {heads: Object.fromEntries([...lit.heads].map(([i, ids]) => [i, [...ids]])), wires: [...lit.wires], cards: [...lit.cards], ids: [...lit.ids]},
    types: data.nodes.map(Diagram.typeOf), nodes: plan.nodes.map(({node, x, y, w, h}) => ({id: node.id, x, y, w, h})),
    wires: plan.edges.map(({edge, points, at, lines, labelWidth}) => ({i: edge.i, points, at, lines, labelWidth})),
    edges: data.edges, strands: Diagram.strands(plan, lit).map(({id, points, tips, marks}) => ({id, points, tips, marks: marks.map(m => m.n)})), badges: Diagram.badges(plan, lit), through: lit?.through,
    cards: plan.nodes.map(n => Diagram.cardLines(n.node, n.w)), names: plan.nodes.map(n => Diagram.nameLines(n.node, n.w)), subtitles: plan.nodes.map(n => Diagram.subtitle(n.node, n.w - 42)), inside: plan.nodes.find(n => n.inside)?.inside, frames: plan.frames, groups: plan.groups, caption: plan.caption, size: [plan.width, plan.height],
    mermaid: Diagram.toMermaid(data, lit), drawio: Diagram.toDrawio(plan, lit), excalidraw: Diagram.toExcalidraw(plan, lit),
  }));
}
