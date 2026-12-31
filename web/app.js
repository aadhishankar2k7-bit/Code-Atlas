import {
  $,
  $$,
  capital,
  dialog,
  esc,
  glyph,
  icon,
  icons,
  notify,
  option,
  plural,
  popup,
  python,
} from "./ui.js";
import { request, setupImport } from "./io.js";
import { fit, highlight, locate, scale, showGraph } from "./graph.js";
import { fileTree, explorer, legend } from "./explorer.js";
import { inspector, sourceFile } from "./inspector.js";
import { catalog, languageList } from "./languages.js";
import { byId, projection, rank } from "./model.js";
import { createDesk } from "./desk.js";
import { list, annotate, compareFile, packages, gitGraph, slice } from "./studio.js";
import { startWalk, stopWalk } from "./walkthrough.js";
import { applyTheme, appearance } from "./themes.js";
import { exportGraph } from "./export.js";
import { compare, simulate, history as timeline } from "./compare.js";
import { ask, heat, evidence } from "./reports.js";
import { space, tour } from "./explore.js";
import { board } from "./board.js";

let project,
  tree,
  opened,
  raw,
  graph,
  scope,
  state,
  seq = 0,
  view = "architecture",
  pending = false;
const isDetail = () => ["flow", "data", "syntax"].includes(view);
const isFunction = (n) => n && ["function", "method"].includes(n.kind);
const actions = {
  select,
  toggle,
  open: openNode,
  reveal,
  peek,
  drill,
  back,
  semantic: () => !!tab?.deep && !pending,
  moved: (n) => state.positions.set(n.id, { x: n.x, y: n.y }),
  edit: (n) => desk.editor(n.file, n.line),
  diff: (n) => compareFile(n.file, tab.git.changes[n.file], tab.base[n.file]),
  walkthrough,
};
let tab;
const desk = createDesk({ activate, capture, busy, failure, available: () => !pending });
const current = () => graph?.nodes.find((n) => n.id === state.selected);
const key = () =>
  [
    view,
    isDetail() ? scope?.id : "",
    view === "syntax" ? raw.route?.join(".") : "",
    raw?.offset || 0,
  ].join("|");
const markKey = (n) => key() + "|" + n.id;
const body = document.body;
const fresh = () => ({
  selected: null,
  group: null,
  expanded: new Set(),
  collapsed: new Set(),
  peek: new Set(),
  exclude: new Set(),
});
function busy(value) {
  pending = value;
  $("#status").textContent = value ? "Analyzing…" : "";
  $("#import").disabled = value;
  for (const b of $$(
    "#views button, #search, #commands, #strip > button, #fold, #deep, #drill, #filter, #group, #layout",
  )) {
    b.disabled = value || !project;
  }
}
function failure(e) {
  notify(
    e.message === "Failed to fetch"
      ? "Lost connection to the local server. Relaunch Code Atlas."
      : e.message,
    6800,
  );
}
function capture() {
  if (!state) return null;
  const n = isDetail() ? scope : current();
  return {
    view,
    scope: n?.id,
    file: n?.file,
    label: n?.label,
    selected: state.selected,
    route: raw.route,
    offset: raw.offset,
    group: state.group,
    lens: state.lens,
    expanded: [...state.expanded],
    collapsed: [...state.collapsed],
    exclude: [...state.exclude],
    peek: [...state.peek],
  };
}
async function activate(t, page, refresh) {
  tab = t;
  project = t.project;
  project.packages = packages(project);
  if (tab.git) project.changes = gitGraph(project, tab.git);
  applyTheme(t.style);
  tree = fileTree(project, t.name);
  scope = null;
  opened = t.opened ??= new Set(
    tree.dirs.size < 25 ? ["root", ...[...tree.dirs.values()].map((d) => d.id)] : ["root"],
  );
  let first = rank(project.architecture);
  if (!page && t.watch?.select) {
    const { select, line } = t.watch;
    first = atLine(select, line) || first;
    delete t.watch.select;
  }
  if (first && !page) opened.add("file:" + first.file);
  if (!refresh) $("#tree").scrollTop = 0;
  $("#deep").classList.toggle("on", !!t.deep);
  if (page) await restore(page);
  else if (first?.kind === "file") await change("project", first, [], 0, {});
  else if (
    project.architecture.nodes.length === 1 &&
    first?.kind === "module" &&
    first.language !== "python"
  )
    await change("syntax", project.project.nodes[0], [], 0, {});
  else await change("architecture", first, [], 0, {});
  if (!refresh && project.issues.some((e) => !e.partial)) warnings();
}
async function restore(page) {
  const mode = [
    "architecture",
    "project",
    "flow",
    "syntax",
    "data",
    "packages",
    ...(tab.git ? ["changes"] : []),
  ].includes(page?.view)
    ? page.view
    : "architecture";
  const all = project[mode]?.nodes || scopes();
  const n =
    all.find((n) => n.id === page.scope) ||
    all.find((n) => n.file === page.file && n.label === page.label);
  if (!project[mode] && !n) return change("architecture", null, [], 0, {});
  const route = Array.isArray(page.route) ? page.route : [];
  return change(mode, n, route, Number.isInteger(page.offset) ? page.offset : 0, page);
}
function push() {
  if (tab.history.length > 60) tab.history.shift();
  tab.history.push(capture());
  $("#back").hidden = false;
}
function back() {
  if (tab.history.length) return restore(tab.history.pop());
  if (isDetail()) return change("architecture", scope, [], 0, {});
  if (view !== "project") return change("project", scope, [], 0, {});
  state.group = "folder";
  state.expanded.clear();
  update();
}

function scopes() {
  return [...project.architecture.nodes.filter(isFunction), ...project.project.nodes];
}
function remember(n) {
  if (isFunction(n) || n?.kind === "file") scope = n;
  else if (n?.file) scope = project.project.nodes.find((f) => f.file === n.file);
}
async function change(mode, target, route = [], offset = 0, saved = null) {
  if (!project) return;
  const previousPage = capture();
  stopWalk();
  const ticket = ++seq;
  busy(true);
  try {
    let g = project[mode],
      id;
    const previous = scope;
    if (!g) {
      const next = target || previous || scopes()[0];
      if (!next) {
        notify("Import valid source to inspect this view.");
        return;
      }
      const language = project.languages[next.file];
      if (mode !== "syntax" && !catalog[language][mode]) {
        notify(
          catalog[language].name +
            " supports Syntax here. " +
            (mode === "flow" ? "Flow" : "Data Flow") +
            " is unavailable.",
          4600,
        );
        mode = "syntax";
      }
      g = await request("detail", {
        view: mode,
        path: next.file,
        scope: next.id,
        text: project.sources[next.file],
        language,
        route,
        offset,
      });
      if (ticket !== seq) return;
      scope = next;
      const start =
        mode === "syntax" ? g.nodes[0] : g.nodes.find((n) => n.kind === "entry") || rank(g);
      id = start?.id;
    } else {
      let choice = target || previous;
      if (mode === "project" && choice) choice = g.nodes.find((f) => f.file === choice.file);
      else if (mode === "architecture" && choice && !g.nodes.some((n) => n.id === choice.id)) {
        choice = g.nodes.find((n) => n.file === choice.file);
      }
      choice = choice || rank(g);
      id = choice?.id;
      remember(choice);
    }
    if (!saved && previousPage) tab.history.push(previousPage);
    if (tab.history.length > 60) tab.history.shift();
    view = mode;
    raw = g;
    state = fresh();
    if (!tab.layouts.has(key())) tab.layouts.set(key(), new Map());
    state.positions = tab.layouts.get(key());
    expose(isDetail() ? scope : raw.nodes.find((n) => n.id === id));
    if (g.nodes.length > 60)
      state.group = { architecture: "file", project: "folder", flow: "range", data: "range" }[view];
    state.selected = id || null;
    if (saved) {
      if ([null, "file", "kind", "range", "folder"].includes(saved.group))
        state.group = saved.group;
      for (const field of ["expanded", "collapsed", "exclude", "peek"])
        if (Array.isArray(saved[field])) state[field] = new Set(saved[field]);
      if (
        g.nodes.some((n) => n.id === saved.selected) ||
        String(saved.selected).startsWith("group:")
      )
        state.selected = saved.selected;
      if (
        saved.lens &&
        ["focus", "impact", "file"].includes(saved.lens.mode) &&
        g.nodes.some((n) => n.id === saved.lens.id)
      )
        state.lens = saved.lens;
    }
    $("#back").hidden = !tab.history.length;
    $("#walk").hidden = mode !== "flow" || !raw.nodes.length;
    $("#packages").classList.toggle("on", mode === "packages");
    $("#git").classList.toggle("on", mode === "changes");
    $("#git span").textContent =
      "Changes" +
      (tab.git?.head && tab.git.head !== "unavailable"
        ? " · " + Object.keys(tab.git.changes).length
        : "");
    for (const b of $$("#views button")) b.setAttribute("aria-pressed", b.dataset.view === view);
    $("#scope").hidden = !isDetail();
    $("#up").hidden = view !== "syntax" || !route.length;
    $("#prev").hidden = view !== "syntax" || !offset;
    $("#next").hidden = view !== "syntax" || offset + 12 >= g.total;
    $("#up").onclick = () =>
      change("syntax", scope, route.slice(0, -1), Math.floor(route.at(-1) / 12) * 12);
    $("#prev").onclick = () => change("syntax", scope, route, offset - 12);
    $("#next").onclick = () => change("syntax", scope, route, offset + 12);
    if (isDetail()) {
      $("#scope").innerHTML =
        glyph(scope.kind) + "<span>" + esc(scope.label) + "</span>" + icon("chevron-down");
      $("#scope").title = "Choose a function or file · " + scope.file;
    }
    update();
  } catch (e) {
    if (saved && mode !== "architecture" && ticket === seq) {
      failure(e);
      return change("architecture", null, [], 0, {});
    }
    failure(e);
  } finally {
    if (ticket === seq) busy(false);
  }
}
function update() {
  const visible = slice(raw, state.lens);
  graph = projection(visible, state);
  const lens = $("#lens");
  lens.hidden = !state.lens;
  if (state.lens)
    lens.innerHTML =
      icon("x") +
      esc(
        { impact: "Impact", focus: "Focus", file: "File" }[state.lens.mode] +
          " · " +
          state.lens.label +
          " · " +
          visible.nodes.length,
      );
  state.selected = graph.owner.get(state.selected) || state.selected;
  if (!graph.nodes.some((n) => n.id === state.selected))
    state.selected = graph.nodes[0]?.id || null;
  if (graph.nodes.length > 900) {
    const all = graph.nodes;
    const selection = all.find((n) => n.id === state.selected);
    const focus = new Set(selection ? [selection.id] : []);
    for (const e of graph.edges)
      if (e.source === selection?.id || e.target === selection?.id) {
        focus.add(e.target);
        focus.add(e.source);
      }
    const subset = all
      .filter((n) => focus.has(n.id))
      .concat(all.filter((n) => !focus.has(n.id)))
      .slice(0, 900);
    if (selection && !subset.includes(selection)) subset[899] = selection;
    const ids = byId(subset);
    graph.nodes = subset;
    graph.edges = graph.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
    graph.limited = true;
  }
  const decorated = graph.nodes.map((n) => {
    const c = tab.git?.changes?.[n.file];
    const status = tab.drafts.has(n.file)
      ? "draft"
      : c && (!c.ranges?.length || c.ranges.some(([a, b]) => a <= n.end && b >= n.line))
        ? c.kind
        : null;
    const peek =
      n.file && state.peek.has(n.id)
        ? (project.sources[n.file] || "")
            .split("\n")
            .slice(n.line - 1, Math.min(n.end, n.line + 6))
            .map((s) => s.slice(0, 256))
            .join("\n")
        : "";
    return { ...n, status, peek, bookmarked: tab.notes.has(markKey(n)) };
  });
  showGraph({ ...graph, nodes: decorated }, view, actions, state);
  $("#filter").classList.toggle("on", state.exclude.size > 0);
  $("#group").classList.toggle("on", !!state.group);
  $("#totals").innerHTML = [
    plural(project.project.nodes.length, "file"),
    plural(graph.nodes.length, "node"),
    plural(graph.edges.length, "edge"),
  ]
    .map((s) => "<span>" + s + "</span>")
    .join("");
  const empty = $("#empty");
  empty.hidden = !!graph.nodes.length;
  empty.innerHTML = state.exclude.size
    ? 'No matching nodes <button id="clear-filter">Reset filters</button>'
    : view === "packages"
      ? "No external imports identified in this project."
      : view === "changes"
        ? "No supported files changed since HEAD."
        : !project.project.nodes.length && !project.issues.length
          ? "Watching for source files…"
          : !project.project.nodes.length
            ? 'No valid files <button id="see-errors">See issues</button>'
            : raw.warnings?.length
              ? esc(raw.warnings[0])
              : view === "data"
                ? "No variable accesses in this scope."
                : "No nodes in this view.";
  if ($("#clear-filter")) $("#clear-filter").onclick = () => filter(null);
  if ($("#see-errors")) $("#see-errors").onclick = warnings;
  const count = issues().length;
  $("#warnings").hidden = !count;
  $("#warnings").innerHTML = icon("triangle-alert") + plural(count, "notice");
  legend(visible, state.exclude, filter);
  panels();
}
function panels() {
  const n = graph.nodes.find((n) => n.id === state.selected);
  breadcrumbs(n);
  if (n && !isDetail() && !n.members && !n.gitOnly) remember(n);
  const lang = project.languages[n?.file || scope?.file];
  const count = new Set(Object.values(project.languages)).size;
  $("#runtime").innerHTML =
    (lang === "python" ? python : icon("code-xml")) +
    esc(catalog[lang]?.name || "Languages") +
    (count > 1 ? " <small>· " + count + " languages</small>" : "");
  const c = tab.git?.changes?.[n?.file];
  inspector(
    n,
    n?.members ? graph : raw,
    project.sources[n?.file] || "",
    actions,
    n && tab.notes.get(markKey(n)),
    c,
  );
  for (const id of ["focus-node", "impact", "note"]) $("#" + id).disabled = !n || !!n.members;
  $("#note").classList.toggle("on", !!n && tab.notes.has(markKey(n)));
  const focus = isDetail() ? scope : n;
  explorer(tree, opened, focus, pickTree);
}
function expose(n) {
  if (!n?.file) return;
  opened.add("root");
  const parts = n.file.split("/");
  for (let i = 1; i < parts.length; i++) opened.add("dir:" + parts.slice(0, i).join("/") + "/");
  if (isFunction(n) || n.kind === "class") {
    opened.add("file:" + n.file);
    let parent = n.parent;
    while (parent) {
      opened.add(parent);
      parent = tree.entries.get(parent)?.parent;
    }
  }
}
function select(id, focus = false) {
  state.selected = id;
  const node = graph.nodes.find((n) => n.id === id);
  if (node && !isDetail()) remember(node);
  if (node) expose(isDetail() ? scope : node);
  if (node && innerWidth > 960) body.classList.remove("no-right");
  if (node && innerWidth <= 960) {
    body.classList.add("no-left");
    body.classList.remove("no-right");
  }
  highlight(id);
  if (focus) locate(id);
  panels();
}
function reveal(id) {
  if (graph.nodes.some((n) => n.id === id)) {
    select(id, true);
    return;
  }
  const n = raw.nodes.find((n) => n.id === id);
  if (!n) return;
  if (state.lens && !slice(raw, state.lens).nodes.some((node) => node.id === id)) state.lens = null;
  state.exclude.delete(n.kind);
  state.collapsed.clear();
  if (state.group) {
    const owner = projection(raw, state).owner.get(id);
    if (owner) state.expanded.add(owner);
  }
  state.selected = id;
  update();
  select(id, true);
}
function toggle(n) {
  if (n.kind === "group") {
    state.expanded.add(n.id);
    state.selected = n.members[0].id;
    if (!isDetail()) remember(n.members[0]);
  } else {
    if (state.collapsed.has(n.id)) state.collapsed.delete(n.id);
    else state.collapsed.add(n.id);
    state.selected = n.id;
    if (!isDetail()) remember(n);
  }
  update();
}
function openNode(n) {
  if (n.kind === "group") toggle(n);
  else if (n.gitOnly) actions.diff(n);
  else if (n.kind === "package") isolate("focus", n);
  else if (n.route && n.children) change("syntax", scope, n.route);
  else if (isFunction(n)) change("flow", n);
  else if (n.kind === "file") change("architecture", n);
  else sourceFile(n.file, project.sources[n.file], n);
}
function pickTree(entry) {
  if (innerWidth <= 960) body.classList.add("no-left");
  if (entry.error && !entry.error.partial) {
    if (project.sources[entry.file] != null) desk.editor(entry.file, entry.error.line);
    else warnings();
    return;
  }
  const file = entry.kind === "file";
  if (file) {
    opened.add(entry.id);
    if (isDetail()) change(view, entry);
    else if (view === "project") reveal(entry.id);
    else change("project", entry);
  } else if (isDetail() && isFunction(entry)) change(view, entry);
  else if (view === "architecture") reveal(entry.id);
  else change("architecture", entry);
}
function filter(k) {
  if (k == null) state.exclude.clear();
  else if (state.exclude.has(k)) state.exclude.delete(k);
  else state.exclude.add(k);
  update();
}
function search(scoped = false) {
  const items = scoped
    ? scopes()
    : [
        ...new Map(
          [...raw.nodes, ...project.architecture.nodes, ...project.project.nodes].map((n) => [
            n.id,
            n,
          ]),
        ).values(),
      ];
  const m = dialog(
    scoped ? "Choose a scope" : "Search project",
    '<input id="query" placeholder="' +
      (scoped ? "Find a function or file…" : "Search nodes and files…") +
      '" autocomplete="off" autofocus><div class="results"></div>',
  );
  const field = $("#query");
  let idx = 0,
    list;
  function choose(i) {
    const n = list[i];
    if (!n) return;
    m.close();
    if (scoped) change(view, n);
    else if (raw.nodes.includes(n)) reveal(n.id);
    else if (n.kind === "file") change("project", n);
    else change("architecture", n);
  }
  function draw() {
    idx = 0;
    const q = field.value.toLowerCase().trim();
    list = items
      .filter((n) => (n.label + " " + n.file + " " + n.kind).toLowerCase().includes(q))
      .slice(0, 120);
    $(".results", m).innerHTML =
      list
        .map(
          (n, i) =>
            '<button data-i="' +
            i +
            '" class="' +
            (!i ? "current" : "") +
            '">' +
            glyph(n.kind) +
            '<span class="clip">' +
            esc(n.label) +
            '</span><small class="clip">' +
            esc(n.file) +
            ":" +
            n.line +
            "</small></button>",
        )
        .join("") || '<p class="muted">No matches</p>';
    icons();
    $(".results", m).scrollTop = 0;
  }
  draw();
  field.focus();
  field.oninput = draw;
  $(".results", m).onclick = (e) => {
    const b = e.target.closest("button");
    if (b) choose(+b.dataset.i);
  };
  field.onkeydown = (e) => {
    if (e.key === "Enter") {
      e.preventDefault();
      choose(idx);
    }
    if (["ArrowDown", "ArrowUp"].includes(e.key) && list.length) {
      e.preventDefault();
      idx = (idx + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length;
      $$(".results button").forEach((b, i) => b.classList.toggle("current", i === idx));
      $(".results .current").scrollIntoView({ block: "nearest" });
    }
  };
}

function issues() {
  return [
    ...project.issues.map((e) => e.file + ":" + e.line + " · " + e.message),
    ...(raw.warnings || []),
    ...(graph.limited
      ? [
          "Showing up to 900 nodes around the selection. Use grouping, search or filters to explore the rest.",
        ]
      : []),
  ];
}
function warnings() {
  dialog(
    "Analysis notices",
    '<div class="help">' +
      issues()
        .map((s) => "<p>" + esc(s) + "</p>")
        .join("") +
      "</div>",
  );
}
function help() {
  const rows = [
    ["Open folder", "Ctrl O"],
    ["Paste code", "Ctrl V"],
    ["Search", "Ctrl K"],
    ["Command palette", "Ctrl P"],
    ["Save workspace with source and notes", "Ctrl S"],
    ["Edit a working copy", "E"],
    ["Bookmark and annotate", "B"],
    ["Go deeper / back", "] / ["],
    ["Change graph view", "1 – 5"],
    ["Reset view", "F"],
    ["Auto layout", "L"],
    ["Toggle minimap", "M"],
    ["Zoom", "+ / −"],
    ["Shortcuts", "?"],
  ];
  dialog(
    "Using Code Atlas",
    '<div class="help"><p>Drag a node to reposition it. Drag the canvas to pan, scroll to zoom and click the minimap to navigate.</p><p>Select a node to inspect it. Double-click a function to follow its flow. Hover a node and use − or + to collapse or expand it. Amber dots mark dynamic or unresolved references.</p><p>Arrows follow the relationship. In Data Flow, reads go from a name to its use and writes go from a statement to its binding. These are static references, independent of which branches run.</p>' +
      "<p>In Syntax, double-click a branch to inspect its children. Use Up to return. The language name in the bottom bar opens the full list of parsers and view support.</p>" +
      rows
        .map(([s, key]) => '<div class="detail-row">' + s + "<kbd>" + key + "</kbd></div>")
        .join("") +
      "</div>",
  );
}

function peek(n = current()) {
  if (!n?.file || n.gitOnly) return;
  if (state.peek.has(n.id)) state.peek.delete(n.id);
  else state.peek.add(n.id);
  state.selected = n.id;
  update();
  locate(n.id);
}
function drill(id) {
  const n = id ? graph.nodes.find((n) => n.id === id) : current();
  if (!n) return notify("Select a node to explore.");
  if (n.kind === "group") {
    push();
    toggle(n);
    return;
  }
  if (n.gitOnly) return actions.diff(n);
  if (n.kind === "package") return isolate("focus", n);
  if (n.kind === "file") {
    const symbol = project.architecture.nodes.find((x) => x.file === n.file && x.kind !== "module");
    if (!symbol) return change("syntax", n);
    const lens = { mode: "file", id: symbol.id, file: n.file, label: n.label };
    push();
    return change("architecture", symbol, [], 0, { lens });
  }
  if (isFunction(n)) return openNode(n);
  if (view === "syntax" && n.route?.length && n.children && n.id !== raw.nodes[0].id)
    return openNode(n);
  if (!state.peek.has(n.id)) {
    push();
    peek(n);
  } else desk.editor(n.file, n.line);
}
function isolate(mode, n = current()) {
  if (!n || n.members) return notify("Select a single node first.");
  push();
  state.lens = { mode, id: n.id, file: n.file, label: n.label };
  state.selected = n.id;
  state.exclude.clear();
  state.collapsed.clear();
  state.group = null;
  update();
}
function edit() {
  const n = current();
  if (n?.file && !n.gitOnly) desk.editor(n.file, n.line);
  else notify("Select a node with source code.");
}
async function walkthrough(n) {
  if (view !== "flow") {
    const target = n || scope;
    if (!target || !catalog[project.languages[target.file]]?.flow)
      return notify("Select a function that supports Flow.");
    await change("flow", target);
  }
  if (view !== "flow") return;
  state.lens = null;
  state.group = null;
  state.collapsed.clear();
  state.exclude.clear();
  update();
  body.classList.remove("no-right");
  if (innerWidth <= 960) body.classList.add("no-left");
  startWalk(project, scope, raw, reveal);
}
function jump(n) {
  const mode = project.project.nodes.some((x) => x.id === n.id) ? "project" : "architecture";
  const dest = project[mode].nodes.find((x) => x.id === n.id);
  if (dest) change(mode, dest).then(() => reveal(n.id));
  else if (n.file) desk.editor(n.file, n.line);
}
function health() {
  const labels = {
    cycle: "Import cycle",
    unused: "Possibly unused",
    complexity: "Complex function",
  };
  list(
    "Code health",
    project.health.map((h) => ({
      title: labels[h.kind] + " · " + h.label,
      icon: { cycle: "repeat", complexity: "split", unused: "circle-dashed" }[h.kind],
      detail: h.file + ":" + h.line + " · " + h.detail,
      action: () => jump(h),
    })),
    "No findings for the supported checks.",
    "Static review of recognized imports, declarations and branches. Check dynamic and external callers before removing code.",
  );
}
function changes() {
  if (!tab.git?.head || tab.git.head === "unavailable") {
    const m = dialog(
      "Git changes",
      '<p class="explain">' +
        (tab.git
          ? "No readable HEAD commit. Select a repository root with a .git directory and Git installed."
          : "Watch a local Git repository to compare the working tree with HEAD. Code Atlas reads supported source files without changing them.") +
        '</p><div class="dialog-actions"><small>Local files only</small><button id="pick-live" class="primary">Watch folder</button></div>',
    );
    $("#pick-live").onclick = () => {
      m.close();
      desk.watch();
    };
    return;
  }
  const count = Object.keys(tab.git.changes).length;
  change("changes").then(() =>
    notify(
      "HEAD " +
        tab.git.head.slice(0, 8) +
        " · " +
        plural(count, "change") +
        (tab.git.limited ? " · results limited" : ""),
    ),
  );
}
function atLine(file, line) {
  return (
    project.architecture.nodes
      .filter((n) => n.file === file && n.kind !== "module" && n.line <= line && n.end >= line)
      .sort((a, b) => a.end - a.line - (b.end - b.line))[0] ||
    project.project.nodes.find((n) => n.file === file)
  );
}
function breadcrumbs(n) {
  const nav = $("#crumbs");
  nav.replaceChildren();
  nav.hidden = !n?.file;
  if (nav.hidden) return;
  const file = project.project.nodes.find((f) => f.file === n.file);
  function item(label, fn) {
    const b = document.createElement("button");
    b.textContent = label;
    b.title = label;
    b.onclick = fn;
    if (nav.childElementCount) nav.append("›");
    nav.append(b);
  }
  item(tab.name, () => change("project", file));
  if (!file) return;
  item(file.file, () => drillFile(file));
  const symbol = isDetail() ? scope : n;
  if (symbol?.file === file.file && symbol.kind !== "file") {
    const parents = [];
    for (
      let s = tree.entries.get(symbol.parent);
      s && s.kind !== "file";
      s = tree.entries.get(s.parent)
    )
      parents.unshift(s);
    for (const s of [...parents, symbol]) item(s.label, () => jump(s));
  }
  if (isDetail()) item(view + " · " + n.line, () => locate(n.id));
  nav.scrollLeft = nav.scrollWidth;
}
async function drillFile(file) {
  await change("project", file);
  drill(file.id);
}
async function openVSCode(ctx) {
  const n = ctx.n;
  if (!ctx.tab.watch || !n?.file || n.gitOnly)
    return notify("Watch a folder and select a file or symbol on disk first.");
  const { uri } = await request("history", { token: ctx.tab.watch.token, editor: n.file });
  if (uri.startsWith("vscode://file/"))
    location.href =
      (ctx.tab.watch.editorScheme === "vscode-insiders"
        ? uri.replace("vscode:", "vscode-insiders:")
        : uri) +
      ":" +
      (n.line || 1);
}
const extra = [
  ["tour", "Codebase tour", "route", (ctx) => tour(ctx)],
  ["present", "Presentation", "presentation", (ctx) => tour(ctx, true)],
  ["space", "3D view", "box", space],
  ["board", "Diagram board", "panels-top-left", board],
  ["compare", "Compare projects or functions", "columns-2", compare],
  ["simulate", "Change simulator", "flask-conical", simulate],
  ["history", "Time Machine", "history", (ctx) => timeline(ctx, false)],
  ["branches", "Architecture diff", "git-compare", (ctx) => timeline(ctx, true)],
  ["api", "API explorer", "network", (ctx) => evidence(ctx, false)],
  ["duplicates", "Duplicate bodies", "copy", (ctx) => evidence(ctx, true)],
  ["coverage", "Test coverage", "circle-check", (ctx) => heat(ctx, true)],
  ["profile", "Performance heatmap", "activity", (ctx) => heat(ctx, false)],
  ["ask", "Ask about this project", "messages-square", ask],
  ["vscode", "Open in VS Code", "square-arrow-out-up-right", openVSCode],
];
async function useTool(id) {
  const context = {
    tab,
    view,
    graph,
    n: current(),
    tabs: desk.tabs,
    load: desk.load,
    watch: desk.watch,
    jump,
    reveal,
    locate: (n) => {
      const target = atLine(n.file, n.line);
      if (target) jump(target);
      sourceFile(n.file, project.sources[n.file], { line: n.line, end: n.end || n.line });
    },
  };
  try {
    await extra.find((v) => v[0] === id)[3](context);
  } catch (e) {
    const status = $("dialog[open] .rfoot");
    if (status) status.textContent = e.message;
    else failure(e);
  }
}
function tools() {
  $("#explore").onclick = () =>
    popup(
      $("#explore"),
      extra
        .map(
          ([id, label, symbol], i) =>
            ([4, 8, 12].includes(i) ? "<hr>" : "") + option(id, label, symbol),
        )
        .join(""),
      useTool,
      true,
    );
  $("#deep").onclick = () => {
    tab.deep = !tab.deep;
    $("#deep").classList.toggle("on", tab.deep);
    notify(tab.deep ? "Zoom into a node to explore it. Zoom out to return." : "Continuous zoom");
  };
  $("#drill").onclick = () => drill();
  $("#back").onclick = back;
  $("#lens").onclick = () => {
    state.lens = null;
    update();
  };
  $("#walk").onclick = () => walkthrough();
  $("#impact").onclick = () => isolate("impact");
  $("#focus-node").onclick = () => isolate("focus");
  $("#git").onclick = changes;
  $("#health").onclick = health;
  $("#packages").onclick = () => change("packages");
  $("#settings").onclick = () => appearance(tab, update);
  $("#note").onclick = () => {
    const n = current();
    if (n) annotate(tab, n, markKey(n), capture(), update);
  };
  $("#bookmarks").onclick = () =>
    list(
      "Bookmarks",
      [...tab.notes.values()].map((note) => ({
        title: note.label,
        detail: [note.file, note.text].filter(Boolean).join(" · "),
        icon: "bookmark",
        action: async () => {
          push();
          await restore(note.page);
          if (current()?.label !== note.label)
            notify("Source changed. This bookmark may have moved.");
          else locate(state.selected);
        },
      })),
      "Select a node and press B to add a bookmark or note.",
    );
  const formats = {
    svg: "SVG vector",
    png: "PNG image",
    pdf: "PDF document",
    html: "Interactive HTML",
  };
  function send(format) {
    exportGraph(format, tab.name, graph, view).catch(failure);
  }
  $("#export").onclick = () =>
    popup(
      $("#export"),
      Object.entries(formats)
        .map(([k, v]) => option(k, v, "download"))
        .join(""),
      send,
      true,
    );
  $("#commands").onclick = () => {
    if (!project) return;
    const commands = [
      ...extra.map(([id, title]) => [title, () => useTool(id)]),
      ["Open folder", () => $("#folder").click(), "Ctrl O"],
      ["Watch folder with Git", () => desk.watch()],
      ["Import files", () => $("#files").click()],
      ["Open saved workspace", () => $("#restore").click()],
      ["Save workspace with source", () => $("#save-space").click(), "Ctrl S"],
      ["Search project", () => search(), "Ctrl K"],
      ["Edit source", edit, "E"],
      ["Expand inline source", () => peek()],
      ["Walk through flow", () => walkthrough()],
      ["Focus dependency chain", () => isolate("focus")],
      ["Show upstream impact", () => isolate("impact")],
      ["Code health", health],
      ["External dependencies", () => change("packages")],
      ["Git changes", changes],
      ["Bookmark and annotate", () => $("#note").click(), "B"],
      ["Show bookmarks", () => $("#bookmarks").click()],
      [
        "Group project by folder",
        async () => {
          await change("project");
          state.group = "folder";
          update();
        },
      ],
      ["Toggle semantic zoom", () => $("#deep").click()],
      ["Go deeper", () => drill(), "]"],
      ["Back", back, "["],
      ["Appearance and node colors", () => $("#settings").click()],
      ["Reset view", () => fit(), "F"],
      ["Auto layout", () => $("#layout").click(), "L"],
      ...$$("[data-view]").map((b, i) => [
        b.textContent.trim() + " view",
        () => change(b.dataset.view),
        String(i + 1),
      ]),
      ...Object.entries(formats).map(([k, v]) => ["Export " + v, () => send(k)]),
      ["Language support", () => languageList(project)],
      ["Keyboard shortcuts", help],
    ];
    list(
      "Command palette",
      commands.map(([title, action, key]) => ({ title, action, key, icon: "chevron-right" })),
    );
  };
}

function setup() {
  icons();
  setupImport(desk.load, desk.watch);
  tools();
  $("#runtime").onclick = () => {
    if (project) languageList(project);
  };
  for (const b of $$("#views button"))
    b.onclick = () => {
      if (view !== b.dataset.view) change(b.dataset.view);
    };
  $("#search").onclick = () => {
    if (raw) search();
  };
  $("#scope").onclick = () => search(true);
  $("#warnings").onclick = warnings;
  $("#help").onclick = help;
  $("#layout").onclick = () => {
    if (raw) {
      state.positions.clear();
      update();
      notify("Layout reset", 1300);
    }
  };
  $("#fold").onclick = () => {
    if (raw) {
      opened.clear();
      opened.add("root");
      panels();
    }
  };
  $("#filter").onclick = () => {
    if (!raw) return;
    const kinds = [...new Set(raw.nodes.map((n) => n.kind))];
    popup(
      $("#filter"),
      "<h4>Show node types</h4>" +
        kinds
          .map((k) => option(k, capital(k), state.exclude.has(k) ? "square" : "square-check"))
          .join("") +
        "<hr>" +
        option("all", "Show all", "rotate-ccw"),
      (k) => filter(k === "all" ? null : k),
    );
  };
  $("#group").onclick = () => {
    if (!raw) return;
    const opts =
      view === "architecture"
        ? [
            ["file", "By file"],
            ["kind", "By node type"],
          ]
        : ["project", "packages", "changes"].includes(view)
          ? [["folder", "By folder"]]
          : [
              ["range", "By source lines"],
              ["kind", "By node type"],
            ];
    opts.push(["", "Ungroup all"]);
    popup(
      $("#group"),
      opts
        .map(([id, name]) => option(id, name, (state.group || "") === id ? "check" : "layers"))
        .join(""),
      (k) => {
        state.group = k || null;
        state.expanded.clear();
        state.collapsed.clear();
        update();
      },
    );
  };
  for (const side of ["left", "right"]) {
    $("#hide-" + side).onclick = () => body.classList.add("no-" + side);
    $("#show-" + side).onclick = () => {
      if (innerWidth <= 960) body.classList.add(side === "left" ? "no-right" : "no-left");
      body.classList.remove("no-" + side);
    };
    const grip = $("#resize-" + side);
    grip.onpointerdown = (e) => {
      grip.setPointerCapture(e.pointerId);
      grip.classList.add("grabbed");
      grip.onpointermove = (ev) => {
        const w = side === "left" ? ev.clientX : innerWidth - ev.clientX;
        const max =
          side === "left" ? Math.min(410, innerWidth * 0.37) : Math.min(730, innerWidth * 0.48);
        document.documentElement.style.setProperty(
          "--" + side,
          Math.max(side === "left" ? 180 : 280, Math.min(max, w)) + "px",
        );
      };
      grip.onlostpointercapture = () => {
        grip.onpointermove = null;
        grip.classList.remove("grabbed");
      };
    };
  }
  const narrow = matchMedia("(max-width:1159px)");
  const small = matchMedia("(max-width:960px)");
  body.classList.toggle("no-left", narrow.matches);
  body.classList.toggle("no-right", small.matches);
  narrow.onchange = () => body.classList.toggle("no-left", narrow.matches);
  small.onchange = () => body.classList.toggle("no-right", small.matches);
  document.addEventListener("keydown", (e) => {
    if ($("dialog[open]") || !raw || pending) return;
    if (e.altKey && e.key === "ArrowLeft") {
      e.preventDefault();
      back();
      return;
    }
    if (e.altKey) return;
    const key = e.key.toLowerCase();
    if (e.ctrlKey || e.metaKey) {
      if (key === "p" || key === "s") {
        e.preventDefault();
        $("#" + (key === "p" ? "commands" : "save-space")).click();
        return;
      }
      if (e.target.closest("textarea,input")) return;
      if (key === "k" || key === "o") {
        e.preventDefault();
        if (key === "k") search();
        else $("#folder").click();
      }
      return;
    }
    if (e.target.closest("textarea,input")) return;
    const act = {
      "]": () => drill(),
      "[": back,
      b: () => $("#note").click(),
      e: () => edit(),
      "?": help,
      f: () => fit(),
      l: () => $("#layout").click(),
      m: () => $("#map-toggle").click(),
      "+": () => scale(1.2),
      "=": () => scale(1.2),
      "-": () => scale(0.83),
    };
    if (Object.hasOwn(act, key)) act[key]();
    if (/^[1-5]$/.test(key)) $$("[data-view]")[Number(key) - 1].click();
  });
  setInterval(
    () => request("alive", {}).catch(() => ($("#status").textContent = "Disconnected")),
    25000,
  );
  desk.load(null, "storefront");
}
setup();
