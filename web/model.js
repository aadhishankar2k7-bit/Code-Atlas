// Build a visible graph without changing the raw analysis. Collapsing a
// branch never draws shortcuts across the hidden nodes.
import { base, capital } from "./ui.js";

export function byId(nodes) {
  return new Map(nodes.map((n) => [n.id, n]));
}

export function rank(graph) {
  const weights = new Map(graph.nodes.map((n) => [n.id, 0]));
  for (const e of graph.edges) {
    weights.set(e.source, weights.get(e.source) + 1);
    weights.set(e.target, weights.get(e.target) + 1);
  }
  return graph.nodes.reduce((a, b) => (!a || weights.get(b.id) > weights.get(a.id) ? b : a), null);
}

export function projection(graph, state) {
  const { exclude, group, expanded, collapsed } = state;
  const owner = new Map(),
    groups = new Map(),
    nodes = [];
  for (const n of graph.nodes) {
    if (exclude.has(n.kind)) continue;
    let key = null;
    if (group === "file") key = n.file;
    if (group === "folder" && n.file) key = n.file.split("/").slice(0, -1).join("/") || ".";
    if (group === "kind") key = capital(n.kind);
    if (group === "range")
      key = "Lines " + (Math.floor((n.line - 1) / 25) * 25 + 1) + "–" + Math.ceil(n.line / 25) * 25;
    const id = "group:" + key;
    if (!key || expanded.has(id)) {
      nodes.push(n);
      continue;
    }
    if (!groups.has(id))
      groups.set(id, {
        kind: "group",
        id,
        label: key === "." ? "Project root" : base(key),
        detail: key,
        members: [],
      });
    groups.get(id).members.push(n);
  }
  for (const g of groups.values()) {
    if (g.members.length === 1) {
      nodes.push(g.members[0]);
      continue;
    }
    nodes.push(g);
    for (const n of g.members) owner.set(n.id, g.id);
  }
  const existing = byId(nodes),
    edges = [],
    bundles = new Map();
  for (const e of graph.edges) {
    const source = owner.get(e.source) || e.source,
      target = owner.get(e.target) || e.target;
    if (!existing.has(source) || !existing.has(target)) continue;
    if (source === e.source && target === e.target) {
      edges.push(e);
      continue;
    }
    if (source === target) continue;
    const k = JSON.stringify([source, target, e.kind]);
    if (!bundles.has(k)) {
      const bundle = { source, target, kind: e.kind, links: [] };
      edges.push(bundle);
      bundles.set(k, bundle);
    }
    bundles.get(k).links.push(e);
  }
  for (const e of bundles.values())
    e.label = e.kind + (e.links.length > 1 ? " ×" + e.links.length : "");
  const out = new Map(),
    incoming = new Map();
  for (const e of edges) {
    if (e.target === e.source) continue;
    if (!out.has(e.source)) out.set(e.source, new Set());
    out.get(e.source).add(e.target);
    if (!incoming.has(e.target)) incoming.set(e.target, new Set());
    incoming.get(e.target).add(e.source);
  }
  // Descendants with another visible caller remain accessible. Exclude
  // outgoing arcs from collapsed nodes even if the target is still visible.
  const hidden = new Set(),
    queue = [...collapsed];
  for (let i = 0; i < queue.length; i++) {
    const parent = queue[i];
    for (const child of out.get(parent) || []) {
      if (hidden.has(child) || collapsed.has(child)) continue;
      if ([...incoming.get(child)].every((id) => hidden.has(id) || collapsed.has(id))) {
        hidden.add(child);
        queue.push(child);
      }
    }
  }
  return {
    nodes: nodes.filter((n) => !hidden.has(n.id)),
    edges: edges.filter(
      (e) => !hidden.has(e.source) && !hidden.has(e.target) && !collapsed.has(e.source),
    ),
    owner,
    out,
  };
}
