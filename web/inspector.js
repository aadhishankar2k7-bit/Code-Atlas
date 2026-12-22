import {
  $,
  $$,
  base,
  capital,
  dialog,
  esc,
  glyph,
  icon,
  icons,
  notify,
  plural,
  color,
} from "./ui.js";
import { catalog } from "./languages.js";

let project, cached;
export function setSourceData(data) {
  project = data;
  cached = null;
}
export function linesFor(path) {
  if (cached?.path === path) return cached.lines;
  const source = project.sources[path] || "";
  const ranges = project.highlights?.[path];
  let html;
  if (!ranges) html = tokenize(source);
  else {
    const styles = ["", "comment", "string", "number", "class-name", "keyword", "function"];
    const bytes = new TextEncoder().encode(source);
    const decoder = new TextDecoder();
    const slice = (a, b) => esc(decoder.decode(bytes.subarray(a, b)));
    const chunks = [];
    let last = 0;
    for (let i = 0; i < ranges.length; i += 3) {
      const start = ranges[i],
        end = ranges[i + 1],
        style = styles[ranges[i + 2]];
      if (start < last) continue;
      chunks.push(slice(last, start));
      chunks.push(
        slice(start, end)
          .split("\n")
          .map((t) => '<span class="token ' + style + '">' + t + "</span>")
          .join("\n"),
      );
      last = end;
    }
    chunks.push(slice(last));
    html = chunks.join("");
  }
  cached = { path, lines: html.split("\n") };
  return cached.lines;
}

// Preserve multi-line token colors while keeping each source line selectable.
function tokenize(source) {
  if (source.length > 64000) {
    const lines = source.split("\n"),
      parts = [];
    if (lines.length < 2) return esc(source);
    for (let i = 0; i < lines.length; i += 120) {
      const chunk = lines.slice(i, i + 120).join("\n");
      parts.push(chunk.length > 64000 ? esc(chunk) : tokenize(chunk));
    }
    return parts.join("\n");
  }
  if (source.split("\n").some((x) => x.length > 3000)) return esc(source);
  function html(t) {
    if (typeof t === "string") return esc(t);
    if (Array.isArray(t)) return t.map(html).join("");
    return html(t.content)
      .split("\n")
      .map((s) => '<span class="token ' + esc(t.type) + '">' + s + "</span>")
      .join("\n");
  }
  try {
    return html(Prism.tokenize(source, Prism.languages.python));
  } catch {
    return esc(source);
  }
}
function code(path, start = 1, end, focus = null) {
  const rows = linesFor(path)
    .slice(start - 1, end)
    .map((s, i) => {
      const n = i + start,
        selected = focus && n >= focus.line && n <= focus.end;
      return (
        '<span class="line' +
        (selected ? " focus" : "") +
        '"><span class="ln">' +
        n +
        "</span>" +
        s +
        "</span>"
      );
    });
  return '<pre class="code" tabindex="0"><code>' + rows.join("") + "</code></pre>";
}
export function sourceFile(path, text, n) {
  const m = dialog(path, code(path, 1, undefined, n), "full");
  const line = $(".focus", m);
  if (line) $(".code", m).scrollTop = Math.max(0, line.offsetTop - 135);
}
function link(n, meta = "") {
  return (
    '<button class="link" data-target="' +
    esc(n.id) +
    '" title="' +
    esc((n.file || n.detail) + (n.line ? ":" + n.line : "")) +
    '">' +
    glyph(n.kind) +
    '<span class="clip">' +
    esc(n.label) +
    "</span><small>" +
    esc(meta) +
    "</small></button>"
  );
}
function intro(n) {
  return (
    '<div class="intro"><div class="symbol-title">' +
    glyph(n.kind) +
    "<h1>" +
    esc(n.label) +
    "</h1></div>" +
    '<div class="meta"><b style="color:' +
    color(n.kind) +
    '">' +
    capital(n.kind) +
    "</b>" +
    (n.file
      ? '<span title="' +
        esc(n.file) +
        '">' +
        esc(base(n.file)) +
        ":" +
        n.line +
        (n.end > n.line ? "–" + n.end : "") +
        "</span>"
      : "") +
    "</div>" +
    (n.detail ? "<p>" + esc(n.detail) + "</p>" : "") +
    "</div>"
  );
}
const verbs = {
  contains: "inside",
  calls: "called by",
  defines: "defined by",
  imports: "imported by",
  inherits: "base of",
  modifies: "modified by",
  writes: "written by",
  deletes: "deleted by",
};
function connections(n, g) {
  const parts = [];
  let count = 0;
  const index = new Map(g.nodes.map((n) => [n.id, n]));
  for (const incoming of [true, false]) {
    const edges = g.edges.filter((e) => (incoming ? e.target : e.source) === n.id);
    if (!edges.length) continue;
    count += edges.length;
    const kind = edges[0].kind;
    const uniform =
      ["calls", "imports", "defines", "inherits"].includes(kind) &&
      edges.every((edge) => edge.kind === kind && !edge.links);
    const title = uniform
      ? capital(incoming ? verbs[kind] : kind)
      : incoming
        ? "Incoming"
        : "Outgoing";
    parts.push(`<h4>${title}</h4>`);
    for (const e of edges) {
      const other = index.get(incoming ? e.source : e.target);
      let label = e.label || e.kind;
      if (incoming && verbs[e.kind] && !e.links) label = verbs[e.kind];
      if (e.kind === "reads") label = incoming ? "reads" : "read by";
      if (uniform && other.file) label = base(other.file);
      if (uniform && other.kind === "file") label = "";
      if (e.lines?.length > 1) label += " ×" + e.lines.length;
      parts.push(link(other, label));
    }
  }
  return (
    '<div class="section-title"><h3>' +
    "Connections <small>" +
    count +
    "</small></h3></div>" +
    (parts.length
      ? '<div class="connections">' + parts.join("") + "</div>"
      : '<p class="muted">No resolved connections in this view.</p>')
  );
}
function refs(n) {
  if (!n.references?.length) return "";
  const lines = n.references
    .map(
      (r) =>
        '<div class="detail-row"><span class="clip" title="' +
        esc(r.label) +
        '">' +
        esc(r.label) +
        " · " +
        r.line +
        "</span><small>" +
        esc(r.status) +
        "</small></div>",
    )
    .join("");
  return (
    '<div class="section-title"><h3>' +
    'Other references</h3></div><div class="refs">' +
    lines +
    "</div>"
  );
}

export function inspector(n, graph, src, actions, note, change) {
  const el = $("#inspector");
  el.scrollTop = 0;
  if (!n) {
    el.innerHTML = '<p class="muted">Select a node to inspect its source and connections.</p>';
    return;
  }
  if (n.kind === "package") {
    el.innerHTML =
      intro(n) +
      '<div class="section-title"><h3>Import sites</h3></div><div class="connections">' +
      n.uses
        .map(
          (u, i) =>
            `<button class="link usage" data-usage="${i}">${glyph("file")}<span class="clip">${esc(u.file)}:${u.line}</span></button><p class="usage-detail">${esc(u.label)}</p>`,
        )
        .join("") +
      "</div>";
    for (const b of $$(".usage", el))
      b.onclick = () => {
        const u = n.uses[+b.dataset.usage];
        sourceFile(u.file, project.sources[u.file], { line: u.line, end: u.line });
      };
  } else if (n.gitOnly) {
    el.innerHTML =
      intro(n) +
      '<p class="muted">This file has no current graph. Open its Git comparison to inspect available source.</p>';
  } else if (n.members) {
    el.innerHTML =
      intro(n) +
      '<button class="detail-action" id="expand">' +
      icon("expand") +
      "Expand " +
      plural(n.members.length, "node") +
      "</button>" +
      connections(n, graph) +
      '<div class="section-title"><h3>Members</h3></div><div class="connections">' +
      n.members.map((m) => link(m, m.kind)).join("") +
      "</div>";
    $("#expand").onclick = () => actions.toggle(n);
  } else {
    const text = src
      .split("\n")
      .slice(n.line - 1, n.end)
      .join("\n");
    el.innerHTML =
      intro(n) +
      '<div class="section-title"><h3>' +
      'Source</h3><button id="edit-code" title="Edit a working copy (E)">' +
      icon("pencil") +
      '</button><button id="copy" title="Copy source">' +
      icon("copy") +
      '</button><button id="full" title="Show full file">' +
      icon("maximize-2") +
      "</button></div>" +
      code(n.file, n.line, n.end) +
      (n.children && n.route?.length && n.id !== graph.nodes[0]?.id
        ? '<button id="dive" class="detail-action">Inspect children ' +
          icon("arrow-right") +
          "</button>"
        : "") +
      connections(n, graph) +
      refs(n) +
      (["function", "method"].includes(n.kind)
        ? '<button class="detail-action" id="inspect-flow">' +
          (catalog[n.language]?.flow ? "Open flow" : "Open syntax") +
          icon("arrow-up-right") +
          "</button>" +
          (catalog[n.language]?.flow
            ? '<button class="detail-action" id="run-path">' +
              icon("play") +
              "Walk through</button>"
            : "")
        : "");
    $("#copy").onclick = async () => {
      try {
        await navigator.clipboard.writeText(text);
        notify("Source copied");
      } catch {
        notify("Clipboard unavailable. Select the code and copy it manually.");
      }
    };
    $("#full").onclick = () => sourceFile(n.file, src, n);
    $("#edit-code").onclick = () => actions.edit(n);
    if ($("#run-path")) $("#run-path").onclick = () => actions.walkthrough(n);
    if ($("#dive")) $("#dive").onclick = () => actions.open(n);
    if ($("#inspect-flow")) $("#inspect-flow").onclick = () => actions.open(n);
  }
  if (change) {
    $(".intro", el)?.insertAdjacentHTML(
      "beforeend",
      '<button id="diff" class="' +
        change.kind +
        '">' +
        icon("git-compare") +
        capital(change.kind) +
        " · Compare with HEAD</button>",
    );
    $("#diff").onclick = () => actions.diff(n);
  }
  if (note)
    $(".intro", el)?.insertAdjacentHTML(
      "beforeend",
      '<p class="saved-note">' + icon("bookmark") + esc(note.text || "Bookmarked") + "</p>",
    );
  for (const b of $$(".link[data-target]", el)) b.onclick = () => actions.reveal(b.dataset.target);
  icons();
}
