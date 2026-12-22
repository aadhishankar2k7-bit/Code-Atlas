// Coordinates are graph-space node centers. Dagre handles ranks, cycles
// and gaps for labelled edges. Very large overviews use bounded grid work.
import { base } from "./ui.js";

// Keeping statements in source order makes a variable's successive uses
// easier to trace. Split input-only and written bindings to either side.
function dataColumns(nodes, edges) {
  const writes = new Set(edges.filter((e) => e.kind !== "reads").map((e) => e.target));
  const cols = [[], [], []];
  for (const n of nodes) {
    const isName = ["variable", "unresolved", "parameter"].includes(n.kind);
    n.col = isName ? (writes.has(n.id) ? 2 : 0) : 1;
    cols[n.col].push(n);
  }
  const uses = new Map();
  for (const e of edges) {
    const key = e.kind === "reads" ? e.source : e.target;
    if (!uses.has(key)) uses.set(key, []);
    uses.get(key).push(e.line);
  }
  const order = (n) => {
    const lines = uses.get(n.id) || [n.line];
    return lines.reduce((sum, line) => sum + line, 0) / lines.length;
  };
  // Place each binding near the average position of its uses.
  cols[0].sort(
    (a, b) => Math.min(...(uses.get(a.id) || [a.line])) - Math.min(...(uses.get(b.id) || [b.line])),
  );
  cols[2].sort((a, b) => order(a) - order(b));
  const mid = Math.max(0, ...cols[1].map((n) => n.w));
  for (const col of cols) {
    col.forEach((n, i) => {
      n.x = (n.col - 1) * (mid / 2 + n.w / 2 + 141);
      n.y = (i - (col.length - 1) / 2) * 108;
    });
  }
}

export function geometry(model, view) {
  const flow = view === "flow",
    data = view === "data";
  const nodes = model.nodes.map((n) => {
    const meta =
      n.kind === "group"
        ? n.members.length + " nodes"
        : n.kind === "package"
          ? n.uses.length + " import site" + (n.uses.length === 1 ? "" : "s")
          : view === "project" || view === "changes"
            ? n.file.split("/").slice(0, -1).join("/") || "Root"
            : base(n.file) + (flow || data ? " · " + n.line : "");
    const w =
      flow || data
        ? Math.max(148, Math.min(304, n.label.length * 8.5 + 62))
        : Math.min(
            294,
            Math.max(175, n.label.length * 9.5 + 68, Math.min(meta.length, 22) * 7 + 80),
          );
    return {
      ...n,
      w: n.peek ? Math.max(366, w) : w,
      h: (flow || data ? 46 : 70) + (n.peek ? 17 * n.peek.split("\n").length + 18 : 0),
      meta,
      compact: flow || data,
    };
  });
  const edges = model.edges.map((e, i) => ({ ...e, key: "e" + i }));
  const index = new Map(nodes.map((n) => [n.id, n]));
  const grid = nodes.length > 180 || edges.length > 400 || edges.length === 0;
  const columns = data && !grid && !nodes.some((n) => n.kind === "group" || n.peek);
  if (columns) {
    dataColumns(nodes, edges);
  } else if (grid) {
    const cols = Math.ceil(Math.sqrt(nodes.length * 0.64));
    const dx = Math.max(340, ...nodes.map((n) => n.w + 84)),
      dy = Math.max(138, ...nodes.map((n) => n.h + 68));
    nodes.forEach((n, i) => {
      n.x = (i % cols) * dx;
      n.y = Math.floor(i / cols) * dy;
    });
    for (const e of edges) {
      e.grid = { dx, dy };
    }
  } else {
    const g = new dagre.graphlib.Graph({ multigraph: true });
    g.setGraph({
      rankdir: flow ? "TB" : "LR",
      ranksep: flow ? 37 : data ? 74 : view === "project" ? 106 : 86,
      nodesep: flow ? 44 : data ? 38 : 78,
      edgesep: 24,
      ranker: flow ? "longest-path" : "network-simplex",
      marginx: 0,
      marginy: 0,
    });
    g.setDefaultEdgeLabel(() => ({}));
    for (const n of nodes) g.setNode(n.id, { width: n.w, height: n.h });
    for (const e of edges) {
      const labelled = (flow || data) && e.label;
      g.setEdge(
        e.source,
        e.target,
        labelled
          ? { width: Math.min(116, 8 * e.label.length + 13), height: 17, labelpos: "c" }
          : {},
        e.key,
      );
    }
    dagre.layout(g);
    for (const n of nodes) {
      const { x, y } = g.node(n.id);
      Object.assign(n, { x, y });
    }
    for (const e of edges) {
      const route = g.edge(e.source, e.target, e.key);
      if (!route) continue;
      e.via = route.points.slice(1, -1);
      if (route.x !== undefined) e.anchor = { x: route.x, y: route.y };
    }
  }
  for (const e of edges) {
    e.a = index.get(e.source);
    e.b = index.get(e.target);
    if (columns) {
      e.paired = edges.some((f) => f.target === e.source && f.source === e.target);
      e.statement = e.a.col === 1 ? e.a : e.b;
      e.variable = e.a.col === 1 ? e.b : e.a;
    }
  }
  // Keep labels on visible segments even when many reads converge on one
  // binding. Each side of the statements has an independent label column.
  if (columns)
    for (const side of [0, 2]) {
      const lane = edges.filter((e) => e.variable.col === side);
      for (const e of lane) {
        e.tagY = (e.a.y + e.b.y) / 2 + (e.paired ? (e.kind === "reads" ? -35 : 35) : 0);
      }
      lane.sort((a, b) => a.tagY - b.tagY);
      for (let i = 1; i < lane.length; i++) {
        const tag = lane[i],
          prev = lane[i - 1];
        if (tag.tagY - prev.tagY < 29) {
          const diff = (29 - tag.tagY + prev.tagY) / 2;
          tag.tagY += diff;
          prev.tagY -= diff;
          for (let j = i - 2; j >= 0; j--)
            lane[j].tagY = Math.min(lane[j].tagY, lane[j + 1].tagY - 29);
        }
      }
    }
  return { nodes, edges, index, flow, data };
}

export function bounds(nodes) {
  let l = Infinity,
    t = Infinity,
    r = -Infinity,
    b = -Infinity;
  for (const n of nodes) {
    l = Math.min(l, n.x - n.w / 2);
    r = Math.max(r, n.x + n.w / 2);
    t = Math.min(t, n.y - n.h / 2);
    b = Math.max(b, n.y + n.h / 2);
  }
  return nodes.length ? { l, t, w: r - l, h: b - t } : { l: 0, t: 0, w: 1, h: 1 };
}
const curve = d3
  .line()
  .x((p) => p.x)
  .y((p) => p.y)
  .curve(d3.curveBasis);
export function pathFor(e, flow) {
  const { a, b } = e;
  if (a === b) {
    const x = a.x + a.w / 2,
      y = a.y;
    return `M${x},${y} C${x + 65},${y + 12} ${x + 65},${y - a.h} ${x - 21},${y - a.h / 2 - 6}`;
  }
  const dir = (flow ? b.y - a.y : b.x - a.x) >= 0 ? 1 : -1;
  const p = flow ? { x: a.x, y: a.y + (dir * a.h) / 2 } : { x: a.x + (dir * a.w) / 2, y: a.y };
  const q = flow
    ? { x: b.x, y: b.y - dir * (b.h / 2 + 4) }
    : { x: b.x - dir * (b.w / 2 + 5), y: b.y };
  const start = `M${p.x},${p.y}`;
  const end = `${q.x},${q.y}`;
  if (e.grid && !a.moved && !b.moved) {
    // Keep long edges in the gaps between rows and columns.
    const { dx, dy } = e.grid;
    const offset = ((Number(e.key.slice(1)) % 7) - 3) * 3;
    if (flow) {
      const ay = a.y + (dir * dy) / 2 + offset,
        by = b.y - (dir * dy) / 2 + offset;
      const x = a.x + dx / 2 + offset;
      return rounded([p, { x: p.x, y: ay }, { x, y: ay }, { x, y: by }, { x: q.x, y: by }, q]);
    }
    const ax = a.x + (dir * dx) / 2 + offset,
      bx = b.x - (dir * dx) / 2 + offset;
    const y = a.y + dy / 2 + offset;
    return rounded([p, { x: ax, y: p.y }, { x: ax, y }, { x: bx, y }, { x: bx, y: q.y }, q]);
  }
  if (e.statement) {
    const offset = e.paired ? (e.kind === "reads" ? -35 : 35) : 0;
    const cx = (p.x + q.x) / 2;
    const cy = a.moved || b.moved ? (p.y + q.y) / 2 + offset : e.tagY;
    e.anchor = { x: cx, y: cy };
    return `${start} C${cx},${p.y} ${cx - dir * 42},${cy} ${cx},${cy} S${cx},${q.y} ${end}`;
  }
  if (e.via?.length > 3 && !a.moved && !b.moved) return rounded([p, ...e.via, q]);
  if (e.via?.length && !a.moved && !b.moved && (e.via.length > 1 || flow || e.anchor)) {
    return curve([p, ...e.via, q]);
  }
  if (flow) {
    const mid = (p.y + q.y) / 2;
    return `${start} C${p.x},${mid} ${q.x},${mid} ${end}`;
  }
  const gap = Math.max(Math.abs(q.x - p.x) * 0.49, 38) * dir;
  return `${start} C${p.x + gap},${p.y} ${q.x - gap},${q.y} ${end}`;
}

function rounded(points) {
  const path = d3.path();
  path.moveTo(points[0].x, points[0].y);
  for (let i = 1; i < points.length - 1; i++) {
    const p = points[i],
      next = points[i + 1],
      prev = points[i - 1];
    const r = Math.min(
      10,
      Math.hypot(p.x - prev.x, p.y - prev.y) * 0.35,
      Math.hypot(next.x - p.x, next.y - p.y) * 0.35,
    );
    path.arcTo(p.x, p.y, next.x, next.y, r);
  }
  path.lineTo(points.at(-1).x, points.at(-1).y);
  return path.toString();
}
