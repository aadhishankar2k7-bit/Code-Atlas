import { $, $$, dialog, esc, icon, icons, capital, notify } from "./ui.js";
import { validBoard } from "./board.js";

export function download(name, text) {
  const href = URL.createObjectURL(new Blob([text], { type: "application/octet-stream" }));
  const a = document.createElement("a");
  a.href = href;
  a.download = name.replace(/[<>:"/\\|?*\u0000-\u001f]/g, "_");
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 30000);
}

export function list(title, rows, empty, info = "") {
  const m = dialog(
    title,
    (info ? '<p class="explain">' + esc(info) + "</p>" : "") +
      (rows.length
        ? '<input id="find-action" placeholder="Filter…" autocomplete="off" autofocus>'
        : "") +
      '<div class="results choices"></div>',
  );
  const field = $("#find-action", m);
  let shown, index;
  function run(i) {
    const row = shown[i];
    if (!row) return;
    m.close();
    row.action();
  }
  function render() {
    const q = field?.value.trim().toLowerCase() || "";
    shown = rows
      .filter((r) => [r.title, r.detail, r.key].join(" ").toLowerCase().includes(q))
      .slice(0, 200);
    index = 0;
    $(".choices", m).innerHTML =
      shown
        .map(
          (r, i) =>
            `<button data-row="${i}" class="${i ? "" : "current"}">${icon(r.icon || "arrow-right")}<span>${esc(r.title)}${r.detail ? "<small>" + esc(r.detail) + "</small>" : ""}</span>${r.key ? "<kbd>" + esc(r.key) + "</kbd>" : ""}</button>`,
        )
        .join("") || '<p class="muted">' + esc(rows.length ? "No matches" : empty) + "</p>";
    $(".choices", m).scrollTop = 0;
    icons();
  }
  $(".choices", m).onclick = (e) => {
    const b = e.target.closest("button");
    if (b) run(+b.dataset.row);
  };
  if (field) {
    field.oninput = render;
    field.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        run(index);
      }
      if (shown.length && ["ArrowUp", "ArrowDown"].includes(e.key)) {
        e.preventDefault();
        index = (index + (e.key === "ArrowUp" ? -1 : 1) + shown.length) % shown.length;
        $$(".choices button", m).forEach((b, i) => b.classList.toggle("current", i === index));
        $(".choices .current", m).scrollIntoView({ block: "nearest" });
      }
    };
    field.focus();
  }
  render();
  return m;
}

export function annotate(tab, node, key, page, paint) {
  const saved = tab.notes.get(key);
  const m = dialog(
    saved ? "Edit bookmark" : "Bookmark node",
    `<p class="explain">${esc(node.label)} · ${esc(node.file || page.view)}</p>
 <textarea id="annotation" maxlength="4000" placeholder="Optional note…" autofocus></textarea>
 <div class="dialog-actions"><button id="remove-mark">${saved ? "Remove bookmark" : "Cancel"}</button><button class="primary" id="mark-ok">Save bookmark</button></div>`,
  );
  $("#annotation").value = saved?.text || "";
  $("#remove-mark").onclick = () => {
    if (tab.notes.delete(key)) tab.notesChanged = true;
    m.close();
    paint();
  };
  $("#mark-ok").onclick = () => {
    tab.notesChanged = true;
    tab.notes.set(key, { text: $("#annotation").value, label: node.label, file: node.file, page });
    m.close();
    paint();
  };
}

export function compareFile(path, change, source) {
  const text = change.diff || (change.kind === "deleted" ? change.before : source);
  const m = dialog(
    path,
    `<p class="explain">${capital(change.kind)} relative to HEAD</p><pre class="patch"></pre>`,
    "full",
  );
  const lines = text?.split("\n") || ["Preview unavailable for this file."];
  $(".patch", m).innerHTML = lines
    .map(
      (line) =>
        `<span class="${line.startsWith("+") ? "plus" : line.startsWith("-") ? "minus" : line.startsWith("@@") ? "hunk" : ""}">${esc(line)}</span>`,
    )
    .join("\n");
}

export function packages(project) {
  const edges = [],
    nodes = [],
    seen = new Set(),
    files = new Map(project.project.nodes.map((n) => [n.file, n]));
  for (const dep of project.dependencies) {
    const id = "pkg:" + dep.name;
    nodes.push({
      kind: "package",
      id,
      label: dep.name,
      uses: dep.uses,
      detail: "Import reference",
    });
    const byFile = new Map();
    for (const u of dep.uses) {
      const file = files.get(u.file);
      if (!file) continue;
      if (!seen.has(u.file)) {
        nodes.push(file);
        seen.add(u.file);
      }
      if (!byFile.has(file.id)) byFile.set(file.id, []);
      byFile.get(file.id).push(u.line);
    }
    for (const [source, lines] of byFile)
      edges.push({ source, target: id, kind: "imports", line: lines[0], lines });
  }
  return { nodes, edges };
}

export function gitGraph(project, repo) {
  const files = new Map(project.project.nodes.map((n) => [n.file, n]));
  const nodes = Object.entries(repo.changes).map(
    ([file, c]) =>
      files.get(file) || {
        id: "git:" + file,
        kind: c.kind === "deleted" ? "deleted" : "file",
        file,
        label: file.split("/").at(-1),
        line: 1,
        end: 1,
        gitOnly: true,
      },
  );
  const ids = new Set(nodes.map((n) => n.id));
  return {
    nodes,
    edges: project.project.edges.filter((e) => ids.has(e.source) && ids.has(e.target)),
  };
}

// Follow only directed paths into or out of the anchor.
export function slice(graph, lens) {
  if (!lens) return graph;
  if (lens.mode === "file")
    return subgraph(
      graph,
      new Set(graph.nodes.filter((n) => n.file === lens.file).map((n) => n.id)),
    );
  const all = new Set();
  for (const reverse of lens.mode === "impact" ? [true] : [true, false]) {
    const links = new Map();
    for (const e of graph.edges) {
      const from = reverse ? e.target : e.source,
        to = reverse ? e.source : e.target;
      if (!links.has(from)) links.set(from, []);
      links.get(from).push(to);
    }
    const seen = new Set([lens.id]);
    for (const id of seen) {
      all.add(id);
      for (const other of links.get(id) || []) seen.add(other);
    }
  }
  return subgraph(graph, all);
}
function subgraph(graph, ids) {
  return {
    nodes: graph.nodes.filter((n) => ids.has(n.id)),
    edges: graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target)),
  };
}

export function saveWorkspace(tab, page) {
  const snapshot = {
    version: 1,
    board: tab.board,
    name: tab.name,
    files: sourceFiles(tab),
    notes: [...tab.notes],
    layouts: [...tab.layouts].map(([k, v]) => [k, [...v]]),
    style: tab.style,
    page,
  };
  if (!snapshot.files.length) {
    notify("No readable source files to save.");
    return false;
  }
  const sizes = snapshot.files.map((file) => new Blob([file.text]).size);
  if (
    sizes.some((n) => n > 2 * 1024 * 1024) ||
    sizes.reduce((sum, n) => sum + n, 0) > 16 * 1024 * 1024 ||
    snapshot.files.length > 1000 ||
    new Blob([JSON.stringify({ files: snapshot.files })]).size > 32 * 1024 * 1024
  ) {
    notify(
      "This workspace exceeds import limits. Save edited files as copies or reduce the project size.",
      6000,
    );
    return false;
  }
  const text = JSON.stringify(snapshot);
  if (new Blob([text]).size > 40 * 1024 * 1024) {
    notify(
      "Workspace exceeds 40 MiB. Save edited files as copies or reduce the project size.",
      6000,
    );
    return false;
  }
  download(tab.name + ".atlas", text);
  notify("Workspace saved as a local copy including source and notes.");
  return true;
}
export function sourceFiles(tab) {
  const p = tab.project;
  return Object.entries({ ...tab.base, ...Object.fromEntries(tab.drafts) }).map(([path, text]) => ({
    path,
    text,
    language: tab.baseline?.languages[path] ?? p.languages[path],
  }));
}
export async function readWorkspace(file) {
  if (file.size > 40 * 1024 * 1024) throw Error("Workspace exceeds 40 MiB.");
  const data = JSON.parse(await file.text());
  if (data.version !== 1 || !Array.isArray(data.files) || typeof data.name !== "string")
    throw Error("Invalid Code Atlas workspace.");
  const notes = new Map(data.notes);
  for (const [key, item] of notes)
    if (typeof key !== "string" || !item?.page || typeof item.text !== "string")
      throw Error("Invalid bookmark.");
  const layouts = new Map();
  for (const [key, positions] of data.layouts || []) {
    const map = new Map();
    for (const [id, p] of positions) {
      if (
        typeof id === "string" &&
        [p.x, p.y].every((n) => Number.isFinite(n) && Math.abs(n) <= 1e7)
      )
        map.set(id, p);
    }
    layouts.set(key, map);
  }
  const style = { theme: data.style?.theme, colors: { ...data.style?.colors } };
  return {
    name: data.name,
    files: data.files,
    restore: { notes, layouts, style, page: data.page, board: validBoard(data.board) },
  };
}
