import { $, $$, capital, esc, glyph, icon, icons } from "./ui.js";

export function fileTree(data, name) {
  const root = { label: name, id: "root", children: [], root: true };
  const dirs = new Map([["", root]]),
    entries = new Map(),
    errors = new Map(data.issues.map((e) => [e.file, e]));
  const paths = new Set([...Object.keys(data.sources), ...errors.keys()]);
  for (const path of [...paths].sort()) {
    let parent = root,
      prefix = "";
    const parts = path.split("/");
    for (const part of parts.slice(0, -1)) {
      prefix += part + "/";
      if (!dirs.has(prefix)) {
        const dir = { label: part, id: "dir:" + prefix, children: [] };
        dirs.set(prefix, dir);
        parent.children.push(dir);
      }
      parent = dirs.get(prefix);
    }
    const file = {
      label: parts.at(-1),
      file: path,
      id: "file:" + path,
      kind: "file",
      children: [],
      error: errors.get(path),
    };
    parent.children.push(file);
    entries.set(file.id, file);
  }
  for (const folder of dirs.values())
    folder.children.sort(
      (a, b) => Number(!!a.file) - Number(!!b.file) || a.label.localeCompare(b.label),
    );
  const symbols = data.architecture.nodes.filter((n) => n.kind !== "module");
  for (const n of symbols) entries.set(n.id, { ...n, children: [] });
  for (const n of symbols) {
    const parent = entries.get(n.parent) || entries.get("file:" + n.file);
    parent.children.push(entries.get(n.id));
  }
  return { root, dirs, entries };
}

export function explorer(tree, opened, n, pick) {
  const el = $("#tree");
  const items = [];
  function row(entry, depth = 0) {
    const folder = !entry.file,
      file = entry.kind === "file",
      symbol = !file && !folder;
    const active = entry.id === n?.id,
      selected = file && entry.file === n?.file;
    const children = entry.children.length > 0,
      open = opened.has(entry.id) && children;
    const pic = folder
      ? icon(open ? "folder-open" : "folder")
      : file
        ? icon("file-code-2")
        : glyph(entry.kind);
    const idx = items.push(entry) - 1;
    const arrow = children ? icon(open ? "chevron-down" : "chevron-right") : "";
    const cls = [
      entry.root ? "root" : "",
      active ? "active" : selected ? "selected" : "",
      symbol ? "symbol" : "",
    ].join(" ");
    const warning = entry.error ? icon("triangle-alert") : "";
    const pad = depth * 15 + 5;
    const title = entry.error?.message || entry.signature || entry.file || entry.label;
    const button =
      '<button class="' +
      cls +
      '" style="padding-left:' +
      pad +
      'px" title="' +
      esc(title) +
      '" data-i="' +
      idx +
      '" ' +
      (children ? 'aria-expanded="' + !!open + '"' : "") +
      '><span class="chev">' +
      arrow +
      "</span>" +
      pic +
      '<span class="clip">' +
      esc(entry.label) +
      "</span>" +
      warning +
      "</button>";
    return (
      button +
      (open
        ? '<div class="branch" style="--guide:' +
          (pad + 7) +
          'px">' +
          entry.children.map((c) => row(c, depth + 1)).join("") +
          "</div>"
        : "")
    );
  }
  const y = el.scrollTop;
  el.innerHTML = row(tree.root);
  el.scrollTop = y;
  el.onclick = (e) => {
    const btn = e.target.closest("[data-i]");
    if (!btn) return;
    const t = items[btn.dataset.i];
    if (!t.file || (t.children.length && e.target.closest(".chev"))) {
      if (opened.has(t.id)) opened.delete(t.id);
      else opened.add(t.id);
      explorer(tree, opened, n, pick);
      return;
    }
    pick(t);
  };
  icons();
}
export function legend(graph, excluded, filter) {
  const counts = new Map();
  for (const n of graph.nodes) counts.set(n.kind, (counts.get(n.kind) || 0) + 1);
  const el = $("#legend");
  el.innerHTML =
    '<div class="heading"><h2>Node types</h2><div class="spacer"></div><button title="Reset type filters" id="all-types">' +
    icon("rotate-ccw") +
    "</button></div>" +
    [...counts]
      .map(
        ([k, v]) =>
          '<button data-kind="' +
          k +
          '" class="item ' +
          (excluded.has(k) ? "off" : "") +
          '" title="Toggle ' +
          k +
          ' nodes">' +
          glyph(k) +
          capital(k) +
          "<small>" +
          v +
          "</small></button>",
      )
      .join("");
  $("#all-types").onclick = () => filter(null);
  for (const b of $$(".item", el)) b.onclick = () => filter(b.dataset.kind);
  icons();
}
