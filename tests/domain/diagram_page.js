// Roda as contas do diagram.js fora do navegador. Recebe {kinds, board} e devolve o que cada saída tem.
const fs = require("fs");
const [, , script, input] = process.argv;
const {kinds, board, view} = JSON.parse(fs.readFileSync(input, "utf8"));
const document = {createElement: () => ({getContext: () => ({measureText: text => ({width: text.length * 7})})})};
const Diagram = new Function("document", "KINDS", "SVG", `${fs.readFileSync(script, "utf8")};return Diagram;`)(document, kinds, "");
const full = Diagram.prepare(board), context = Diagram.context(board);
const data = view === "context" ? context : full;
if (!data) console.log(JSON.stringify({context: null}));
else {
  const plan = Diagram.captioned(Diagram.layout(data, 1600, 1000), "Título");
  console.log(JSON.stringify({
    context: context && {nodes: context.nodes.map(n => n.id), edges: context.edges},
    nodes: plan.nodes.map(({node, x, y, w, h}) => ({id: node.id, x, y, w, h})),
    wires: plan.edges.map(({edge, points, at, lines, labelWidth}) => ({i: edge.i, points, at, lines, labelWidth})),
    edges: data.edges, frames: plan.frames, groups: plan.groups, caption: plan.caption, size: [plan.width, plan.height],
    mermaid: Diagram.toMermaid(data), drawio: Diagram.toDrawio(plan), excalidraw: Diagram.toExcalidraw(plan),
  }));
}
