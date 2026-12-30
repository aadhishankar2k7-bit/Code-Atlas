import { $, esc, icons, notify } from "./ui.js";
import { request } from "./io.js";
import { room, diagram, detail, button, choice, row } from "./surface.js";
import { slice } from "./studio.js";

export const inputs = (p) =>
  Object.entries(p.sources).map(([path, text]) => ({ path, text, language: p.languages[path] }));
function indexed(p, mode) {
  const g = p[mode],
    by = new Map(g.nodes.map((n) => [n.id, n])),
    keys = new Map(),
    items = new Map(),
    links = new Map();
  const lines = new Map(),
    counts = new Map();
  for (const n of g.nodes) {
    const parts = [n.kind, n.label];
    let parent = by.get(n.parent);
    while (parent && parts.length < 160) {
      parts.unshift(parent.label);
      parent = by.get(parent.parent);
    }
    const base = JSON.stringify([n.file, ...parts]);
    const nth = counts.get(base) || 0;
    counts.set(base, nth + 1);
    const key = base + "#" + nth;
    keys.set(n.id, key);
    items.set(key, n);
  }
  for (const e of g.edges)
    links.set(JSON.stringify([keys.get(e.source), keys.get(e.target), e.kind]), e);
  function body(n) {
    if (!lines.has(n.file)) lines.set(n.file, p.sources[n.file]?.split("\n") || []);
    return lines
      .get(n.file)
      .slice(n.line - 1, n.end)
      .join("\n");
  }
  return { keys, items, links, body };
}

export function delta(a, b, mode) {
  const before = indexed(a, mode),
    after = indexed(b, mode);
  const changes = [],
    markers = [new Map(), new Map()],
    wires = [new Set(), new Set()];
  for (const [side, source, target, status] of [
    [0, before, after, "removed"],
    [1, after, before, "added"],
  ]) {
    for (const [key, n] of source.items) {
      const peer = target.items.get(key);
      if (!peer) {
        markers[side].set(n.id, status);
        changes.push({ n, side, status });
      } else if (!side && source.body(n) !== target.body(peer)) {
        markers[0].set(n.id, "modified");
        markers[1].set(peer.id, "modified");
        changes.push({ n: peer, side: 1, status: "modified" });
      }
    }
    for (const [key, e] of source.links)
      if (!target.links.has(key)) {
        wires[side].add(e);
        const [from, to] = JSON.parse(key),
          n = source.items.get(from);
        changes.push({
          n,
          side,
          status,
          link: n.label + " → " + source.items.get(to).label + " · " + e.kind,
        });
      }
  }
  return { changes, markers, wires, before, after };
}

export function renderPair(r, a, b, mode, titles) {
  const diff = delta(a, b, mode);
  r.body.innerHTML = `<div class="pair">${titles.map((t) => `<section><h3>${esc(t)}</h3><div class="chart"></div><div class="sample"></div></section>`).join("")}</div><div class="diff-list"></div>`;
  const sections = [...r.body.querySelectorAll("section")],
    sides = [diff.before, diff.after],
    selects = [];
  function inspect(side, n) {
    const key = sides[side].keys.get(n.id);
    for (const [i, p] of [a, b].entries()) {
      const match = sides[i].items.get(key);
      const sample = $(".sample", sections[i]);
      if (match) detail(sample, p, match);
      else sample.textContent = "No matching declaration";
      selects[i](match?.id);
    }
  }
  for (const [i, p] of [a, b].entries()) {
    const linked = new Set(
      [...diff.wires[i]].map((e) => JSON.stringify([e.source, e.target, e.kind])),
    );
    selects.push(
      diagram($(".chart", sections[i]), p[mode], {
        mode,
        mark: (n) => diff.markers[i].get(n.id) || "",
        link: (e) =>
          linked.has(JSON.stringify([e.source, e.target, e.kind])) ? (i ? "added" : "removed") : "",
        pick: (n) => inspect(i, n),
      }),
    );
  }
  const list = $(".diff-list", r.body);
  const counts = { added: 0, removed: 0, modified: 0, links: 0 };
  for (const d of diff.changes) counts[d.link ? "links" : d.status]++;
  for (const { side, n, status, link } of diff.changes.slice(0, 400)) {
    row(list, link || n.label, status + " · " + n.file, () => inspect(side, n), status);
  }
  if (!diff.changes.length) list.textContent = "No differences in this view";
  const first = diff.changes[0];
  if (first) inspect(first.side, first.n);
  const warnings =
    (a.issues?.length || 0) + (b.issues?.length || 0) + (a.omitted || 0) + (b.omitted || 0);
  r.say(
    `${counts.added} added · ${counts.removed} removed · ${counts.modified} edited · ${counts.links} link changes${warnings ? " · " + warnings + " parse notices or omitted files" : ""} · Matched by file, name and declaration order${diff.changes.length > 400 ? " · Showing first 400" : ""}`,
  );
}

export function compare(ctx) {
  const tabs = ctx.tabs,
    labels = tabs.map((t, i) => t.name + " · " + (i + 1));
  const idx = tabs.indexOf(ctx.tab);
  const r = room(
    "Compare projects",
    choice("left-project", labels, idx) +
      choice("right-project", labels, (idx + 1) % tabs.length) +
      choice("compare-view", ["Architecture", "Files", "Functions"]),
  );
  const show = () => {
    const [a, b] = ["left", "right"].map((k) => tabs[+$("#" + k + "-project").value]);
    const mode = $("#compare-view").value;
    if (mode !== "2") {
      renderPair(r, a.project, b.project, mode === "0" ? "architecture" : "project", [
        a.name,
        b.name,
      ]);
      if (a === b)
        r.say(
          "Both sides show the same tab. Open another project with Import, or select Functions above.",
        );
      return;
    }
    r.body.innerHTML = '<div class="pair"></div>';
    for (const [i, t] of [a, b].entries()) {
      const functions = t.project.architecture.nodes.filter((n) =>
        ["function", "method"].includes(n.kind),
      );
      const section = document.createElement("section");
      $(".pair", r.body).append(section);
      const index = functions.findIndex((n) => n.id === ctx.n?.id);
      section.innerHTML =
        choice(
          "func-" + i,
          functions.map((n) => n.file + " · " + n.label + " · " + n.line),
          Math.max(0, index + i) % functions.length,
        ) + '<div class="chart"></div><div class="sample"></div>';
      const choose = $("select", section);
      function refresh() {
        const n = functions[choose.value];
        if (!n) {
          section.textContent = "No functions in this project.";
          return;
        }
        detail($(".sample", section), t.project, n);
        diagram($(".chart", section), slice(t.project.architecture, { mode: "focus", id: n.id }), {
          focus: n.id,
          pick: (node) => detail($(".sample", section), t.project, node),
        });
      }
      choose.onchange = refresh;
      refresh();
    }
    r.say(
      "Each graph follows the selected function’s callers and dependencies. Select any node to read its source.",
    );
  };
  r.bar.onchange = show;
  show();
}

export async function history(ctx, diff) {
  const t = ctx.tab;
  if (!t.watch) {
    const r = room(
      diff ? "Compare branches" : "Time Machine",
      button("choose-root", "Watch repository", "folder-git-2"),
      false,
    );
    r.body.innerHTML =
      "<p>Choose a local repository with a .git directory. Open this tool again from the watched tab.</p>";
    r.on("choose-root", () => {
      r.m.close();
      ctx.watch();
    });
    return;
  }
  const r = room(diff ? "Architecture diff" : "Time Machine");
  const query = (extra) => request("history", { token: t.watch.token, ...extra });
  r.say("Reading local Git history…");
  const { branches, commits } = await query({});
  if (!r.live()) return;
  const log = commits.reverse();
  if (!log.length) return r.say("No readable commits on this branch.");
  const revisions = [
    { title: "Current map", project: t.project },
    ...branches,
    ...commits.slice().reverse(),
  ];
  const labels = revisions.map((x) =>
    x.oid ? (x.date ? x.oid.slice(0, 8) + " · " + x.title : "Branch · " + x.title) : x.title,
  );
  const slider = `<input aria-label="Revision" type="range" id="revision" min="0" max="${log.length - 1}" value="${log.length - 1}">`;
  r.bar.innerHTML =
    (diff
      ? choice("left-revision", labels, branches.length + 1) + choice("right-revision", labels)
      : button("older", "", "chevron-left") +
        slider +
        button("newer", "", "chevron-right") +
        button("play-log", "Play", "play")) +
    choice("timeline-view", ["Architecture", "Files"]) +
    button("open-revision", "Open snapshot", "folder-open");
  icons();
  const cache = new Map();
  async function read(x) {
    if (x.project) return x.project;
    if (!cache.has(x.oid)) {
      const { files, omitted } = await query({ oid: x.oid });
      const p = files.length
        ? await request("analyze", { files })
        : {
            project: { nodes: [], edges: [] },
            architecture: { nodes: [], edges: [] },
            sources: {},
            issues: [],
          };
      p.omitted = omitted;
      if (cache.size >= 3) cache.delete(cache.keys().next().value);
      cache.set(x.oid, p);
    }
    return cache.get(x.oid);
  }
  let ticket = 0,
    timer,
    playing = false,
    latest,
    delay;
  const sliderEl = $("#revision", r.bar);
  const selected = () => (diff ? revisions[$("#left-revision").value] : log[+sliderEl.value]);
  function stop() {
    playing = false;
    clearTimeout(timer);
    if (!diff && r.live()) $("#play-log").textContent = "Play";
  }
  const render = r.run(async () => {
    const seq = ++ticket;
    const rev = selected(),
      mode = $("#timeline-view").value === "0" ? "architecture" : "project";
    latest = null;
    $("#open-revision").disabled = true;
    r.say("Reading " + rev.title + "…");
    const a = await read(rev);
    if (seq !== ticket || !r.live()) return;
    if (diff) {
      const right = revisions[$("#right-revision").value],
        b = await read(right);
      if (seq !== ticket || !r.live()) return;
      renderPair(r, a, b, mode, [rev.title, right.title]);
    } else {
      const g = a[mode];
      r.body.innerHTML = `<div class="timeline"><h3>${esc(rev.date)} · ${esc(rev.title)}</h3><div class="chart"></div><div class="sample"></div></div>`;
      diagram($(".chart", r.body), g, { mode, pick: (n) => detail($(".sample", r.body), a, n) });
      r.say(
        `${rev.oid.slice(0, 8)} · ${+sliderEl.value + 1} / ${log.length} · ${g.nodes.length} nodes · ${g.edges.length} edges · ${a.issues.length + a.omitted} notices or skipped files`,
      );
      $("#older").disabled = +sliderEl.value === 0;
      $("#newer").disabled = +sliderEl.value === log.length - 1;
      if (playing && +sliderEl.value < log.length - 1)
        timer = setTimeout(() => {
          if (r.live()) {
            sliderEl.stepUp();
            render();
          }
        }, 1200);
      else stop();
    }
    latest = a;
    $("#open-revision").disabled = !rev.oid || !Object.keys(a.sources).length;
  });
  r.on("open-revision", () => {
    if (latest) {
      stop();
      r.m.close();
      ctx.load(inputs(latest), t.name + " · " + selected().oid.slice(0, 8));
    }
  });
  r.bar.onchange = (e) => {
    if (e.target !== sliderEl) {
      stop();
      render();
    }
  };
  if (!diff) {
    sliderEl.oninput = () => {
      stop();
      ticket++;
      latest = null;
      clearTimeout(delay);
      delay = setTimeout(() => {
        if (r.live()) render();
      }, 160);
    };
    r.on("older", () => {
      stop();
      sliderEl.stepDown();
      render();
    });
    r.on("newer", () => {
      stop();
      sliderEl.stepUp();
      render();
    });
    r.on("play-log", () => {
      if (playing) {
        stop();
        return;
      }
      if (+sliderEl.value === log.length - 1) sliderEl.value = 0;
      playing = true;
      $("#play-log").textContent = "Pause";
      render();
    });
  }
  await render();
}

export function simulate(ctx) {
  const p = ctx.tab.project,
    n = ctx.n;
  if (!n?.file || p.sources[n.file] === undefined)
    return notify("Select a declaration or file first.");
  const file = p.sources[n.file],
    declaration = ["function", "method", "class"].includes(n.kind);
  const methods =
    declaration && n.language === "python"
      ? ["Edit file", "Rename declaration", "Remove declaration"]
      : ["Edit file"];
  const r = room(
    "Change simulator",
    choice("change-kind", methods) +
      '<input id="replacement" aria-label="New declaration name" placeholder="New name" hidden>' +
      button("run-change", "Compare", "git-compare", "primary") +
      button("revise", "Edit again", "pencil") +
      button("open-copy", "Open as tab", "plus"),
  );
  const start = () => {
    r.body.innerHTML = `<div class="pair"><section><h3>${esc(n.file)} · proposed source</h3><textarea id="proposed" spellcheck="false"></textarea></section><section><h3>Upstream dependencies</h3><div class="chart"></div></section></div>`;
    const box = $("#proposed");
    box.value = edited;
    box.scrollTop = Math.max(0, n.line - 4) * 22;
    const isFile = n.kind === "file";
    const source = isFile ? p.project : p.architecture;
    const anchor =
      source.nodes.find((v) => v.id === n.id) ||
      source.nodes.find((v) => v.file === n.file && v.line <= n.line && v.end >= n.line);
    diagram(
      $(".chart", r.body),
      anchor ? slice(source, { mode: "impact", id: anchor.id }) : source,
      { focus: anchor?.id },
    );
    $("#run-change").disabled = false;
    $("#revise").disabled = true;
    $("#open-copy").disabled = true;
    $("#change-kind").disabled = false;
    $("#replacement").disabled = false;
    box.oninput = () => {
      edited = box.value;
    };
    r.say(
      "Edit a temporary copy. Compare to see changes in resolved calls and declarations. Call sites stay untouched.",
    );
    controls();
  };
  let edited = file,
    files;
  function controls() {
    const k = $("#change-kind").value;
    $("#replacement").hidden = k !== "1";
    $("#proposed").readOnly = k !== "0";
    $("#proposed").value = k === "0" ? edited : file;
  }
  r.on("change-kind", controls, "change");
  r.on("revise", start);
  r.on("open-copy", () => {
    r.m.close();
    ctx.load(files, ctx.tab.name + " · preview");
  });
  r.on("run-change", async () => {
    const k = $("#change-kind").value,
      lines = file.split("\n");
    let text = edited;
    if (k !== "0") {
      const header = lines[n.line - 1],
        match = header.match(/^(\s*(?:async\s+)?(?:def|class)\s+)([^\s(:\[]+)/u);
      if (match?.[2] !== n.label) return r.say("Edit the declaration manually in Edit file.");
      if (k === "1") {
        const name = $("#replacement").value.trim();
        if (!/^[\p{ID_Start}_][\p{ID_Continue}]*$/u.test(name))
          return r.say("Enter a valid Python identifier.");
        lines[n.line - 1] = match[1] + name + header.slice(match[0].length);
      } else {
        let first = n.line - 1;
        while (first > 0 && lines[first - 1].trimStart().startsWith("@")) first--;
        lines.splice(first, n.end - first, header.match(/^\s*/)[0] + "pass");
      }
      text = lines.join("\n");
    }
    files = inputs(p).map((f) => (f.path === n.file ? { ...f, text } : f));
    if (new Blob([text]).size > 2 * 1024 * 1024)
      return r.say("Choose a source file of 2 MiB or less.");
    $("#run-change").disabled = true;
    r.say("Analyzing the copy…");
    let after;
    try {
      after = await request("analyze", { files });
    } finally {
      if (r.live()) $("#run-change").disabled = false;
    }
    if (!r.live()) return;
    const error = after.issues.find((e) => e.file === n.file && !e.partial);
    if (error) return r.say(error.file + " · " + error.line + " · " + error.message);
    renderPair(r, p, after, "architecture", ["Original", "Proposed"]);
    for (const id of ["run-change", "change-kind", "replacement"]) $("#" + id).disabled = true;
    $("#revise").disabled = false;
    $("#open-copy").disabled = false;
  });
  start();
}
