import { $, color } from "./ui.js";
import { room, button, choice } from "./surface.js";
import { geometry, bounds } from "./layout.js";

export function validBoard(b) {
  if (!b) return null;
  if (
    !Array.isArray(b.nodes) ||
    !Array.isArray(b.edges) ||
    b.nodes.length > 3000 ||
    b.edges.length > 12000
  )
    throw Error("Invalid diagram size.");
  const ids = new Set();
  for (const n of b.nodes) {
    if (
      typeof n.id !== "string" ||
      ids.has(n.id) ||
      typeof n.label !== "string" ||
      typeof n.kind !== "string" ||
      ![n.x, n.y, n.w, n.h].every((x) => Number.isFinite(x) && Math.abs(x) < 1e8)
    )
      throw Error("Invalid diagram node.");
    ids.add(n.id);
  }
  for (const e of b.edges)
    if (!ids.has(e.source) || !ids.has(e.target) || typeof e.label !== "string")
      throw Error("Invalid diagram connection.");
  return b;
}

export function board(ctx) {
  const t = ctx.tab;
  const choices = [
    { label: "Current view", model: ctx.graph, view: ctx.view },
    ...ctx.tabs.flatMap((a) =>
      ["architecture", "project"].map((view) => ({
        label: a.name + " · " + view,
        model: a.project[view],
        view,
      })),
    ),
  ];
  const r = room(
    "Diagram board",
    choice(
      "board-source",
      choices.map((k) => k.label),
    ) +
      button("insert-graph", "Add map", "plus") +
      button("new-box", "Block", "square") +
      button("new-note", "Note", "sticky-note") +
      button("create-link", "Connect", "move-right") +
      button("remove-box", "Delete", "trash-2") +
      button("undo-board", "Undo", "undo-2") +
      button("fit-board", "Fit", "scan"),
  );
  r.body.innerHTML =
    '<div class="sheet board"><svg class="plot"><defs><marker id="board-end" viewBox="0 -5 10 10" refX="9" markerWidth="6" markerHeight="6" orient="auto"><path d="M0,-4L9,0L0,4Z" fill="var(--sub)"/></marker></defs><g></g></svg></div>';
  const svg = d3.select($(".plot", r.body)),
    g = svg.select("g");
  let b = (t.board ??= { nodes: [], edges: [] }),
    sel,
    link,
    tr = d3.zoomIdentity;
  const previous = [];
  const zoom = d3
    .zoom()
    .scaleExtent([0.001, 20])
    .on("zoom", (e) => {
      tr = e.transform;
      g.attr("transform", tr);
    });
  svg.call(zoom).on("dblclick.zoom", null);
  const sync = () => {
    t.board = b;
    t.notesChanged = true;
  };
  function save() {
    previous.push(structuredClone(b));
    if (previous.length > 12) previous.shift();
    sync();
  }
  const point = () => tr.invert([r.body.clientWidth / 2, r.body.clientHeight / 2]);
  function fit() {
    if (!b.nodes.length) return;
    const q = bounds(b.nodes),
      w = r.body.clientWidth,
      h = r.body.clientHeight;
    const k = Math.min(1.3, (w - 60) / q.w, (h - 60) / q.h);
    svg.call(
      zoom.transform,
      d3.zoomIdentity
        .translate(w / 2, h / 2)
        .scale(k)
        .translate(-q.l - q.w / 2, -q.t - q.h / 2),
    );
  }
  function insert() {
    const a = choices[+$("#board-source").value];
    if (!a.model.nodes.length) return r.say("Choose a nonempty map.");
    if (
      b.nodes.length + a.model.nodes.length + 1 > 3000 ||
      b.edges.length + a.model.edges.length > 12000
    )
      return r.say("This board is full. Add a smaller map or group it first.");
    save();
    const group = crypto.randomUUID(),
      map = geometry(a.model, a.view),
      size = bounds(map.nodes),
      existing = bounds(b.nodes);
    const left = b.nodes.length ? existing.l + existing.w + 110 : 0;
    const dx = left - size.l,
      dy = -size.t;
    b.nodes.push({
      id: group,
      kind: "frame",
      x: left + size.w / 2,
      y: size.h / 2 - 12,
      w: size.w + 64,
      h: size.h + 108,
      label: a.label === "Current view" ? t.name + " · " + a.view : a.label,
    });
    for (const n of map.nodes)
      b.nodes.push({
        id: group + n.id,
        group,
        label: n.label,
        info: n.meta,
        x: n.x + dx,
        y: n.y + dy,
        w: n.w,
        h: n.h,
        kind: n.kind,
      });
    for (const e of map.edges)
      b.edges.push({
        source: group + e.source,
        target: group + e.target,
        label: e.label || e.kind,
      });
    sel = group;
    draw();
    fit();
  }
  function add(kind) {
    const label = prompt(kind === "note" ? "Annotation" : "Block name")?.trim();
    if (!label || b.nodes.length >= 3000) return;
    save();
    const [x, y] = point();
    sel = crypto.randomUUID();
    b.nodes.push({ id: sel, kind, label, x, y, w: 250, h: kind === "note" ? 100 : 66 });
    draw();
  }
  function draw() {
    g.selectAll("*").remove();
    const by = new Map(b.nodes.map((n) => [n.id, n]));
    const frames = g.append("g"),
      wires = g.append("g"),
      cards = g.append("g");
    function choose(n) {
      if (link && link !== n.id && n.kind !== "frame") {
        const label = prompt("Label this user-defined connection", "relates to");
        if (label && b.edges.length < 12000) {
          save();
          b.edges.push({ source: link, target: n.id, label, custom: true });
        }
      }
      link = null;
      sel = n.id;
      highlight();
      if (wires.selectAll("g").size() !== b.edges.length) draw();
    }
    function highlight() {
      g.selectAll(".piece").classed("chosen", (n) => n.id === sel);
      $("#remove-box").disabled = !sel;
      $("#create-link").disabled = !sel || by.get(sel)?.kind === "frame";
      $("#undo-board").disabled = !previous.length;
      r.say(
        link
          ? "Select a target. Dashed connections are manual."
          : "Drag a frame to move its map · Double-click to rename · Click a dashed link to remove it · Save with the workspace",
      );
    }
    const edges = wires.selectAll("g").data(b.edges).join("g");
    edges
      .append("path")
      .attr("class", (e) => "route" + (e.custom ? " candidate" : ""))
      .attr("marker-end", "url(#board-end)")
      .append("title")
      .text((e) => e.label);
    edges
      .filter((e) => e.custom)
      .style("cursor", "pointer")
      .on("click", (ev, e) => {
        if (confirm("Remove this manual link?")) {
          save();
          b.edges.splice(b.edges.indexOf(e), 1);
          draw();
        }
      })
      .append("text")
      .attr("text-anchor", "middle")
      .text((e) => e.label);
    function position() {
      g.selectAll(".piece").attr("transform", (n) => `translate(${n.x},${n.y})`);
      edges.each(function (e) {
        const a = by.get(e.source),
          z = by.get(e.target);
        const dx = z.x - a.x,
          dy = z.y - a.y;
        function edge(n, sign) {
          const t = sign / Math.max((Math.abs(dx) * 2) / n.w, (Math.abs(dy) * 2) / n.h, 0.0001);
          return [n.x + dx * t, n.y + dy * t];
        }
        d3.select(this)
          .select("path")
          .attr(
            "d",
            a === z
              ? `M${a.x + a.w / 2},${a.y} c55,0 55,-65 -18,-${a.h / 2}`
              : `M${edge(a, 1)} L${edge(z, -1)}`,
          );
        d3.select(this)
          .select("text")
          .attr("x", (a.x + z.x) / 2)
          .attr("y", (a.y + z.y) / 2 - 6);
      });
    }
    for (const n of b.nodes) {
      const frame = n.kind === "frame";
      const node = (frame ? frames : cards)
        .append("g")
        .datum(n)
        .attr("class", "piece point" + (frame ? " frame" : ""))
        .on("click", (e, n) => {
          if (!e.defaultPrevented) choose(n);
        });
      node.call(
        d3
          .drag()
          .container(() => g.node())
          .clickDistance(3)
          .on("start", () => {
            n.start = true;
          })
          .on("drag", (e) => {
            if (n.start) {
              delete n.start;
              save();
              sel = n.id;
              highlight();
            }
            if (frame)
              for (const child of b.nodes)
                if (child.group === n.id) {
                  child.x += e.dx;
                  child.y += e.dy;
                }
            n.x += e.dx;
            n.y += e.dy;
            position();
          })
          .on("end", () => delete n.start),
      );
      node.on("dblclick", () => {
        const label = prompt("Edit label", n.label);
        if (label) {
          save();
          n.label = label;
          draw();
        }
      });
      node
        .append("rect")
        .attr("x", -n.w / 2)
        .attr("y", -n.h / 2)
        .attr("width", n.w)
        .attr("height", n.h)
        .attr("rx", 5);
      if (!frame)
        node
          .append("circle")
          .attr("r", 4)
          .attr("cx", -n.w / 2 + 15)
          .attr("fill", n.kind === "note" ? "#d7af7a" : color(n.kind));
      const limit = Math.max(5, Math.floor((n.w - 36) / 8.5));
      const parts =
        n.kind === "note"
          ? n.label.match(/.{1,25}/gu)?.slice(0, 4) || []
          : [n.label.length > limit ? n.label.slice(0, limit) + "…" : n.label];
      parts.forEach((s, i) =>
        node
          .append("text")
          .attr("x", -n.w / 2 + 28)
          .attr("y", frame ? -n.h / 2 + 25 : 5 + (i - (parts.length - 1) / 2) * 18)
          .text(s),
      );
      node.append("title").text(n.label + " · " + (n.info || n.kind));
    }
    position();
    highlight();
  }
  svg.on("click", (ev) => {
    if (ev.target === svg.node()) {
      link = null;
      sel = null;
      draw();
    }
  });
  r.on("insert-graph", insert);
  r.on("new-box", () => add("block"));
  r.on("new-note", () => add("note"));
  r.on("fit-board", fit);
  r.on("create-link", () => {
    link = link ? null : sel;
    draw();
  });
  r.on("remove-box", () => {
    if (!sel) return;
    save();
    const ids = new Set(b.nodes.filter((n) => n.id === sel || n.group === sel).map((n) => n.id));
    b.nodes = b.nodes.filter((n) => !ids.has(n.id));
    b.edges = b.edges.filter((e) => !ids.has(e.source) && !ids.has(e.target));
    sel = link = null;
    draw();
  });
  r.on("undo-board", () => {
    if (previous.length) {
      b = previous.pop();
      sync();
      sel = link = null;
      draw();
    }
  });
  if (!b.nodes.length && ctx.graph.nodes.length && ctx.graph.edges.length <= 12000) {
    const dirty = t.notesChanged;
    insert();
    t.notesChanged = dirty;
    previous.length = 0;
    draw();
  } else {
    draw();
    fit();
  }
}
