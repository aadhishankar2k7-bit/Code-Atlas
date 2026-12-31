import { $, dialog, esc, icons, icon, color } from "./ui.js";
import { geometry, bounds, pathFor } from "./layout.js";

export const button = (id, text, symbol = "", cls = "") =>
  `<button id="${id}" class="${cls}">${symbol ? icon(symbol) : ""}${esc(text)}</button>`;
export const choice = (id, items, index = 0) =>
  `<select id="${id}" aria-label="${esc(id.replaceAll("-", " "))}">${items.map((item, i) => `<option value="${i}" ${index === i ? "selected" : ""}>${esc(item)}</option>`).join("")}</select>`;
export function room(title, tools = "", wide = true) {
  const m = dialog(
    title,
    `<div class="rbar">${tools}</div><div class="rbody"></div><div class="rfoot" role="status"></div>`,
    "room" + (wide ? " wide" : ""),
  );
  const bar = $(".rbar", m),
    body = $(".rbody", m),
    foot = $(".rfoot", m);
  function say(t) {
    foot.textContent = t;
  }
  const live = () => m.open && body.isConnected;
  const run =
    (fn) =>
    async (...args) => {
      try {
        await fn(...args);
      } catch (e) {
        if (live()) say(e.message);
      }
    };
  const on = (id, f, ev = "click") => {
    $("#" + id, m)["on" + ev] = run(f);
  };
  return { m, bar, body, foot, say, live, run, on };
}
export function snippet(p, n, limit = 100) {
  return (p.sources[n.file] || "")
    .split("\n")
    .slice(n.line - 1, Math.min(n.end ?? n.line, n.line - 1 + limit))
    .join("\n");
}
export function row(parent, title, info, action, kind = "") {
  const b = document.createElement("button");
  b.className = "rrow " + kind;
  b.innerHTML = `<span>${esc(title)}</span><small>${esc(info)}</small>`;
  b.onclick = action;
  parent.append(b);
  return b;
}
export function detail(parent, p, n) {
  parent.replaceChildren();
  const title = document.createElement("strong");
  title.textContent = n.file + " · " + n.line + (n.end > n.line ? "–" + n.end : "");
  const pre = document.createElement("pre");
  pre.textContent = snippet(p, n, 300) + (n.end - n.line >= 300 ? "\n…" : "");
  parent.append(title, pre);
}
let serial = 0;
export function diagram(
  el,
  model,
  {
    mode = "architecture",
    pick,
    mark = () => "",
    link = () => "",
    labels = () => "",
    focus = null,
  } = {},
) {
  el.replaceChildren();
  el.classList.add("sheet");
  if (!model.nodes.length) {
    el.textContent = "No visible nodes";
    return () => {};
  }
  const svg = d3.select(el).append("svg").attr("class", "plot");
  const key = "tip" + ++serial;
  svg
    .append("defs")
    .append("marker")
    .attr("id", key)
    .attr("viewBox", "0 -5 10 10")
    .attr("refX", 9)
    .attr("markerWidth", 7)
    .attr("markerHeight", 7)
    .attr("orient", "auto")
    .append("path")
    .attr("d", "M0,-4L9,0L0,4Z")
    .attr("fill", "var(--sub)");
  const g = svg.append("g");
  const zoom = d3
    .zoom()
    .scaleExtent([0.001, 10])
    .on("zoom", (e) => g.attr("transform", e.transform));
  svg.call(zoom).on("dblclick.zoom", null);
  const cut = model.nodes.length > 900;
  const nodes = cut ? model.nodes.slice(0, 900) : model.nodes;
  const ids = new Set(nodes.map((n) => n.id));
  const edges = model.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
  const graph = geometry({ nodes, edges }, mode);
  const lines = g
    .selectAll("path.route")
    .data(graph.edges)
    .join("path")
    .attr("class", (d) => "route " + (d.kind === "candidate" ? "candidate" : link(d)))
    .attr("marker-end", "url(#" + key + ")")
    .attr("d", (e) => pathFor(e, graph.flow));
  lines.append("title").text((e) => e.a.label + " → " + e.b.label + " · " + (e.label || e.kind));
  const shapes = g
    .selectAll("g.point")
    .data(graph.nodes)
    .join("g")
    .attr("class", (n) => "point " + mark(n))
    .attr("transform", (n) => `translate(${n.x},${n.y})`)
    .attr("tabindex", 0)
    .attr("role", "button")
    .attr("aria-label", (n) => n.label);
  shapes
    .append("rect")
    .attr("x", (n) => -n.w / 2)
    .attr("y", (n) => -n.h / 2)
    .attr("width", (n) => n.w)
    .attr("height", (n) => n.h)
    .attr("rx", 5);
  shapes
    .append("circle")
    .attr("cx", (n) => -n.w / 2 + 17)
    .attr("cy", (n) => (n.compact ? 0 : -9))
    .attr("r", 4)
    .attr("fill", (n) => color(n.kind));
  const crop = (s, n) => (s.length > n ? s.slice(0, n - 1) + "…" : s);
  shapes
    .append("text")
    .attr("x", (n) => -n.w / 2 + 30)
    .attr("y", (n) => (n.compact ? 5 : -4))
    .text((n) => crop(n.label, Math.floor((n.w - 36) / 8.6)));
  shapes
    .filter((n) => !n.compact)
    .append("text")
    .attr("class", "sub")
    .attr("x", (n) => -n.w / 2 + 30)
    .attr("y", 18)
    .text((n) => crop(labels(n) || n.meta, Math.floor((n.w - 35) / 7.6)));
  shapes
    .append("title")
    .text((n) => n.label + " · " + (n.file || n.meta) + " · " + (labels(n) || n.line || ""));
  function select(id) {
    shapes.classed("chosen", (n) => id === n.id);
    lines.classed("lit", (e) => e.source === id || e.target === id);
  }
  function selectNode(e, n) {
    if (!e.defaultPrevented) {
      select(n.id);
      pick?.(n);
    }
  }
  shapes.on("click", selectNode).on("keydown", (e, n) => {
    if (e.key === "Enter") selectNode(e, n);
  });
  function fit() {
    const b = bounds(graph.nodes);
    const k = Math.min(1.4, (el.clientWidth - 44) / b.w, (el.clientHeight - 44) / b.h);
    svg.call(
      zoom.transform,
      d3.zoomIdentity
        .translate(el.clientWidth / 2, el.clientHeight / 2)
        .scale(Math.max(0.001, k))
        .translate(-b.l - b.w / 2, -b.t - b.h / 2),
    );
  }
  const reset = document.createElement("button");
  reset.className = "sheet-fit";
  reset.title = "Fit diagram";
  reset.innerHTML = (cut ? "First 900 · " : "") + icon("scan");
  reset.onclick = fit;
  el.append(reset);
  icons();
  const observer = new ResizeObserver(() => {
    if (!el.isConnected || !svg.node().isConnected || !el.closest("dialog[open]"))
      observer.disconnect();
    else fit();
  });
  observer.observe(el);
  fit();
  select(focus);
  return select;
}
