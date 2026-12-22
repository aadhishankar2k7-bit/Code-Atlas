import { $, base, esc, icon, icons, glyph, color, capital } from "./ui.js";
import { geometry, bounds, pathFor } from "./layout.js";

import { strokes } from "./themes.js";
let levelCooldown = 0;
const ease = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : 260;
const stage = d3.select("#stage"),
  world = stage.select(".world"),
  mini = d3.select("#mini");
let graph, model, actions, active, view, selected, miniTransform;
let tr = d3.zoomIdentity,
  autoFit = true;
for (const [k, tint] of Object.entries(strokes)) {
  stage
    .select("defs")
    .append("marker")
    .attr("id", "arrow-" + k)
    .attr("viewBox", "0 -5 10 10")
    .attr("refX", 9)
    .attr("refY", 0)
    .attr("markerUnits", "userSpaceOnUse")
    .attr("markerWidth", 9)
    .attr("markerHeight", 9)
    .attr("orient", "auto")
    .append("path")
    .attr("d", "M0,-4L9,0L0,4Z")
    .attr("fill", tint);
}
const zoom = d3
  .zoom()
  .scaleExtent([0.008, 12])
  .clickDistance(4)
  .on("zoom", (e) => {
    tr = e.transform;
    if (e.sourceEvent) autoFit = false;
    world.attr("transform", tr);
    $("#percent").textContent = Math.round(tr.k * 100) + "%";
    const unit =
      22 * tr.k * (tr.k < 0.1 ? 20 : tr.k < 0.3 ? 4 : tr.k < 0.58 ? 2 : tr.k > 4 ? 0.25 : 1);
    $("#canvas").style.backgroundSize = unit + "px " + unit + "px";
    $("#canvas").style.backgroundPosition = tr.x + "px " + tr.y + "px";
    viewport();
    if (
      e.sourceEvent?.type === "wheel" &&
      actions?.semantic() &&
      performance.now() > levelCooldown
    ) {
      const ev = e.sourceEvent;
      const b = bounds(graph.nodes);
      const small = Math.min(
        0.45,
        ($("#stage").clientWidth / b.w) * 0.57,
        ($("#stage").clientHeight / b.h) * 0.57,
      );
      const deeper = ev.deltaY < 0 && tr.k > 1.85;
      const back = ev.deltaY > 0 && tr.k < small;
      if (deeper || back) {
        const id = ev.target.closest(".node")?.dataset.id || selected;
        if (id || back) {
          levelCooldown = performance.now() + 800;
          requestAnimationFrame(() => (deeper ? actions.drill(id) : actions.back()));
        }
      }
    }
  });
stage
  .call(zoom)
  .on("dblclick.zoom", null)
  .on("click", (e) => {
    if (!e.defaultPrevented && e.target === $("#stage")) actions.select(null);
  });

function viewport() {
  if (!miniTransform) return;
  const { x, y, k } = miniTransform;
  mini
    .select(".viewport")
    .attr("x", x - (tr.x * k) / tr.k)
    .attr("y", y - (tr.y * k) / tr.k)
    .attr("width", ($("#stage").clientWidth * k) / tr.k)
    .attr("height", ($("#stage").clientHeight * k) / tr.k);
}
function center(x, y, k, smooth) {
  const t = d3.zoomIdentity
    .translate($("#stage").clientWidth / 2 - x * k, $("#stage").clientHeight / 2 - y * k)
    .scale(k);
  stage.interrupt();
  (smooth && ease ? stage.transition().duration(ease) : stage).call(zoom.transform, t);
}
export function fit(smooth = true) {
  if (!graph?.nodes.length) return;
  autoFit = true;
  const b = bounds(graph.nodes);
  const w = $("#stage").clientWidth,
    h = $("#stage").clientHeight;
  const maxK = graph.nodes.length < 4 ? 1.05 : 1.2;
  const bottom = $("#mini").clientHeight ? $("#mini").clientHeight + 28 : 70;
  const k = Math.max(0.025, Math.min(maxK, (w - 58) / b.w, (h - bottom - 65) / b.h));
  center(b.l + b.w / 2, b.t + b.h / 2 + (bottom - 65) / 2 / k, k, smooth);
}
export function locate(id) {
  const n = graph?.index.get(id);
  if (!n) return;
  const x = tr.applyX(n.x),
    y = tr.applyY(n.y);
  if (
    tr.k < 0.65 ||
    x < (n.w * tr.k) / 2 ||
    y < 80 ||
    x > $("#stage").clientWidth - (n.w * tr.k) / 2 ||
    y > $("#stage").clientHeight - 64
  ) {
    autoFit = false;
    center(n.x, n.y, Math.max(0.88, tr.k), true);
  }
}
new ResizeObserver(() => {
  if (autoFit) fit(false);
  if (graph) minimap();
}).observe($("#stage"));
export function scale(k, relative = true) {
  autoFit = false;
  stage
    .interrupt()
    .transition()
    .duration(ease * 0.7)
    .call(relative ? zoom.scaleBy : zoom.scaleTo, k);
}
$("#in").onclick = () => scale(1.24);
$("#out").onclick = () => scale(0.806);
$("#percent").onclick = () => scale(1, false);
$("#reset").onclick = () => fit();
$("#map-toggle").onclick = () => {
  const hidden = $("#mini").classList.toggle("hidden");
  $("#map-toggle").setAttribute("aria-pressed", !hidden);
  if (!hidden && graph) minimap();
};

function minimap() {
  const { nodes, edges } = graph,
    b = bounds(nodes),
    w = $("#mini").clientWidth,
    h = $("#mini").clientHeight;
  if (!w || !h) return;
  const margin = 14,
    k = Math.min((w - 2 * margin) / b.w, (h - 2 * margin) / b.h);
  const x = (w - b.w * k) / 2 - b.l * k,
    y = (h - b.h * k) / 2 - b.t * k;
  miniTransform = { x, y, k };
  mini.selectAll("*").remove();
  mini
    .selectAll("line")
    .data(edges)
    .join("line")
    .attr("x1", (d) => x + d.a.x * k)
    .attr("y1", (d) => y + d.a.y * k)
    .attr("x2", (d) => x + d.b.x * k)
    .attr("y2", (d) => y + d.b.y * k)
    .attr("stroke", "#47474c");
  mini
    .selectAll(".mapnode")
    .data(nodes)
    .join("rect")
    .attr("class", "mapnode")
    .attr("rx", 1.5)
    .attr("x", (d) => x + (d.x - d.w / 2) * k)
    .attr("y", (d) => y + (d.y - d.h / 2) * k)
    .attr("width", (d) => Math.max(2, d.w * k))
    .attr("height", (d) => Math.max(2, d.h * k));
  mini.append("rect").attr("class", "viewport").attr("rx", 2);
  mapColor();
  viewport();
}
function mapColor() {
  mini
    .selectAll(".mapnode")
    .attr("fill", (d) => (d.id === selected ? "#c4d5f6" : color(d.kind)))
    .attr("opacity", (d) => (d.id === selected ? 1 : 0.54));
}
function mapMove(e) {
  if (!miniTransform) return;
  autoFit = false;
  const { x, y, k } = miniTransform;
  center((e.x - x) / k, (e.y - y) / k, tr.k, false);
}
mini.call(
  d3
    .drag()
    .container(() => $("#mini"))
    .on("start drag", mapMove),
);

const move = d3
  .drag()
  .clickDistance(4)
  .filter((e) => !e.button && !e.target.closest("button"))
  .on("end", (_e, n) => {
    if (n.moved) actions.moved(n);
  })
  .on("start", function () {
    stage.interrupt();
  })
  .on("drag", function (e, n) {
    autoFit = false;
    n.moved = true;
    n.x = e.x;
    n.y = e.y;
    d3.select(this).raise().attr("transform", position(n));
    paintEdges(world.selectAll(".wire").filter((d) => d.a === n || d.b === n));
    minimap();
  });

function position(n) {
  return "translate(" + n.x + "," + n.y + ")";
}
function drawNode(n, collapsed) {
  const count = model.out.get(n.id)?.size || 0;
  const isGroup = n.kind === "group",
    isClosed = isGroup || collapsed.has(n.id);
  const control =
    count || isGroup
      ? '<button class="collapse ' +
        (isClosed ? "closed" : "") +
        '" title="' +
        (isClosed ? "Expand" : "Collapse") +
        '" aria-label="' +
        (isClosed ? "Expand" : "Collapse") +
        " " +
        esc(n.label) +
        '">' +
        icon(isClosed ? "plus" : "minus") +
        "</button>"
      : "";
  const qual =
    n.kind === "method" && graph.index.has(n.parent)
      ? graph.index.get(n.parent).label + " · " + base(n.file)
      : n.meta;
  const title =
    capital(n.kind) +
    " · " +
    (n.signature || n.label) +
    (n.file ? " · " + n.file + ":" + n.line : "");
  const uncertain = n.references?.some((r) =>
    ["dynamic", "unresolved", "ambiguous"].includes(r.status),
  );
  return (
    '<div class="node-content ' +
    (n.compact ? "compact" : "") +
    '" style="--tint:' +
    color(n.kind) +
    '" role="button" tabindex="0" title="' +
    esc(title) +
    '" aria-label="' +
    esc(title) +
    '">' +
    glyph(n.kind) +
    '<div class="labels"><strong>' +
    esc(n.label) +
    "</strong>" +
    (n.compact ? "" : "<span>" + esc(qual) + "</span>") +
    "</div>" +
    (uncertain ? '<i class="uncertain" title="Unresolved or dynamic references"></i>' : "") +
    (n.bookmarked ? '<i class="flag"></i>' : "") +
    (n.status ? '<i class="delta ' + n.status + '" title="' + n.status + '"></i>' : "") +
    (n.peek ? '<pre class="node-code">' + esc(n.peek) + "</pre>" : "") +
    (n.file && !n.gitOnly
      ? '<button class="peek" title="Toggle inline code">' + icon("code") + "</button>"
      : "") +
    control +
    "</div>"
  );
}
function edgeTag(d) {
  if (d.label) return d.label;
  if (view === "architecture" && d.kind === "calls") return "";
  if (view === "project" || view === "architecture") return d.kind;
  return "";
}
function paintEdges(selection) {
  selection.each(function (e) {
    const wire = d3.select(this),
      path = wire.select(".path").attr("d", pathFor(e, graph.flow));
    if (edgeTag(e)) {
      const el = path.node();
      const p =
        e.anchor && ((!e.a.moved && !e.b.moved) || e.statement)
          ? e.anchor
          : el.getPointAtLength(el.getTotalLength() * 0.5);
      d3.select(e.tag).attr("transform", `translate(${p.x},${p.y})`);
    }
  });
}

export function highlight(id) {
  selected = id;
  const adjacent = new Set([id]);
  world.selectAll(".wire").each(function (e) {
    const linked = e.source === id || e.target === id;
    if (linked) {
      adjacent.add(e.source);
      adjacent.add(e.target);
    }
    const kind =
      (graph.flow || graph.data) && Object.hasOwn(strokes, e.kind)
        ? e.kind
        : linked
          ? e.target === id
            ? "incoming"
            : "active"
          : "normal";
    const wire = d3.select(this).classed("connected", linked);
    wire
      .select(".path")
      .attr("stroke", strokes[kind])
      .attr("marker-end", "url(#arrow-" + kind + ")");
    if (e.tag) d3.select(e.tag).attr("fill", strokes[kind]);
  });
  active = id && graph.index.has(id);
  world.classed("active", !!active);
  world
    .selectAll(".node")
    .classed("selected", (n) => n.id === id)
    .classed("neighbor", (n) => adjacent.has(n.id));
  mapColor();
}

export function showGraph(data, mode, handlers, state) {
  for (const [key, tint] of Object.entries(strokes))
    stage.select("#arrow-" + key + " path").attr("fill", tint);
  graph = geometry(data, mode);
  for (const n of graph.nodes) {
    const pos = state.positions.get(n.id);
    if (pos) {
      n.x = pos.x;
      n.y = pos.y;
      n.moved = true;
    }
  }
  model = data;
  actions = handlers;
  view = mode;
  world.selectAll(".edges > *, .nodes > *").remove();
  const wires = world
    .select(".edges")
    .selectAll(".wire")
    .data(graph.edges)
    .join("g")
    .attr("class", "wire")
    .attr("data-kind", (d) => d.kind);
  wires.append("path").attr("class", "path");
  wires
    .append("title")
    .text(
      (e) =>
        e.a.label +
        " → " +
        e.b.label +
        " · " +
        e.kind +
        (e.lines ? " · line " + e.lines.join(", ") : ""),
    );
  // Place captions in front of every wire, including crossing paths.
  const tags = world
    .select(".edges")
    .selectAll(".tag")
    .data(graph.edges.filter(edgeTag))
    .join("g")
    .attr("class", "tag")
    .attr("data-kind", (d) => d.kind)
    .each(function (d) {
      d.tag = this;
    });
  const size = (d) => Math.max(37, edgeTag(d).length * 7.3 + 12);
  tags
    .append("rect")
    .attr("width", size)
    .attr("x", (d) => -size(d) / 2)
    .attr("height", 20)
    .attr("y", -10)
    .attr("rx", 4);
  tags.append("text").attr("text-anchor", "middle").attr("dy", "0.35em").text(edgeTag);
  paintEdges(wires);

  const nodes = world
    .select(".nodes")
    .selectAll(".node")
    .data(graph.nodes)
    .join("g")
    .attr("class", "node")
    .attr("transform", position)
    .attr("data-id", (n) => n.id)
    .call(move);
  const incoming = new Set(),
    outgoing = new Set();
  for (const edge of graph.edges) {
    const reverse = graph.flow ? edge.a.y > edge.b.y : edge.a.x > edge.b.x;
    incoming.add(reverse ? edge.source : edge.target);
    outgoing.add(reverse ? edge.target : edge.source);
  }
  for (const side of [-1, 1]) {
    nodes
      .filter((n) => (side < 0 ? incoming : outgoing).has(n.id))
      .append("circle")
      .attr("class", "port")
      .attr("cx", (n) => (graph.flow ? 0 : (side * n.w) / 2))
      .attr("cy", (n) => (graph.flow ? (side * n.h) / 2 : 0))
      .attr("r", 4);
  }
  nodes
    .append("foreignObject")
    .attr("width", (n) => n.w)
    .attr("height", (n) => n.h)
    .attr("x", (n) => -n.w / 2)
    .attr("y", (n) => -n.h / 2)
    .append("xhtml:div")
    .attr("class", "mount")
    .html((n) => drawNode(n, state.collapsed));
  nodes.selectAll("circle").raise();
  nodes
    .on("click", (e, n) => {
      if (e.defaultPrevented) return;
      if (e.target.closest(".collapse")) actions.toggle(n);
      else if (e.target.closest(".peek")) actions.peek(n);
      else actions.select(n.id);
    })
    .on("dblclick", (e, n) => {
      if (!e.target.closest("button")) actions.open(n);
    })
    .on("keydown", (e, n) => {
      if (e.target.closest("button")) return;
      if (["Enter", " "].includes(e.key)) {
        e.preventDefault();
        actions.select(n.id);
      }
    });
  icons();
  highlight(state.selected);
  $("#mini").classList.toggle("empty", !graph.nodes.length);
  minimap();
  fit(false);
  if (ease) $("#stage .nodes").animate([{ opacity: 0.38 }, { opacity: 1 }], { duration: 155 });
}
