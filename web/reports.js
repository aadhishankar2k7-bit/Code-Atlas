import { $, esc, icons } from "./ui.js";
import { room, choice, button, diagram, row, detail, snippet } from "./surface.js";
import { inputs } from "./compare.js";
import { request } from "./io.js";

function columns(r) {
  r.body.innerHTML =
    '<div class="rcols"><div class="rlist"></div><section><div class="chart"></div><div class="sample"></div></section></div>';
  return [$(".rlist", r.body), $(".chart", r.body), $(".sample", r.body)];
}

export async function evidence(ctx, duplicates) {
  const p = ctx.tab.project;
  const r = room(
    duplicates ? "Duplicate bodies" : "API explorer",
    button("open-site", "Inspect in project", "locate"),
  );
  const [list, chart, sample] = columns(r);
  let selected;
  const go = $("#open-site");
  go.disabled = true;
  r.on("open-site", () => {
    r.m.close();
    ctx.locate(selected);
  });
  r.say("Reading parsed source…");
  if (!Object.keys(p.sources).length) return r.say("Import source files to start.");
  const { sites, duplicates: groups, clipped } = await request("review", { files: inputs(p) });
  if (!r.live()) return;
  const limit = clipped ? " · Analysis limit reached" : "";
  function inspect(n) {
    selected = n;
    go.disabled = false;
    detail(sample, p, n);
  }
  if (duplicates) {
    chart.remove();
    sample.classList.add("stretch");
    r.say(
      "Matching syntax with normalized identifiers. Review differences in values and scope before refactoring." +
        limit,
    );
    if (!groups.length) list.textContent = "No matching nontrivial bodies detected.";
    groups.forEach((g, i) => {
      const h = document.createElement("h3");
      h.textContent = `Group ${i + 1} · ${g.length} declarations`;
      list.append(h);
      for (const n of g)
        row(list, n.label, n.file + " · " + n.line, () => {
          inspect(n);
          for (const peer of g.filter((x) => x !== n).slice(0, 8)) {
            const more = document.createElement("div");
            detail(more, p, peer);
            sample.append(more);
          }
        });
    });
    list.querySelector("button")?.click();
    return;
  }
  if (!sites.length) {
    list.textContent = "No recognized request, route or query sites.";
    r.say(
      "Supports literal fetch, axios and requests calls, common Python decorators, Express-style routes and direct SQL calls.",
    );
    return;
  }
  const graph = apiGraph(sites);
  let select = () => {};
  function pick(n) {
    select(n.id);
    inspect(n);
    for (const b of list.children) b.classList.toggle("active", b.dataset.id === n.id);
  }
  for (const n of graph.nodes) {
    row(list, n.label, n.kindText + " · " + n.file + " · " + n.line, () => pick(n)).dataset.id =
      n.id;
  }
  select = diagram(chart, graph, { pick, labels: (n) => n.kindText + " · " + n.line });
  pick(graph.nodes[0]);
  r.say(
    "Dashed links match unique literal method and path candidates. Solid links show lexical containment. Hosts, mounts and dynamic paths are unresolved." +
      limit,
  );
}

export function apiGraph(sites) {
  const nodes = sites.map((s, i) => ({
    ...s,
    id: "site-" + i,
    kind: s.kind === "route" ? "function" : s.kind === "query" ? "variable" : "statement",
    kindText: s.kind,
    end: s.line,
    label: (s.kind === "query" ? "" : s.method + " ") + (s.value || "dynamic · unresolved"),
  }));
  const edges = [],
    routes = new Map();
  const key = (n) => n.method + " " + n.value;
  for (const n of nodes)
    if (
      n.kindText === "route" &&
      n.method !== "?" &&
      n.value?.startsWith("/") &&
      !/[{}:*?]/.test(n.value)
    ) {
      routes.set(key(n), routes.has(key(n)) ? null : n);
    }
  for (const n of nodes) {
    if (n.kindText === "request") {
      const target = routes.get(key(n));
      if (target)
        edges.push({
          source: n.id,
          target: target.id,
          kind: "candidate",
          label: "Matching method and path · unverified",
        });
    } else if (n.kindText === "query" && n.scope) {
      for (const route of nodes)
        if (route.file === n.file && route.kindText === "route" && route.scope === n.scope)
          edges.push({
            source: route.id,
            target: n.id,
            kind: "contains",
            label: "Query inside handler",
          });
    }
  }
  return { nodes, edges };
}

// Only exact or unambiguous, whole-component suffixes may identify a file.
export function reportData(p, text, coverage) {
  const files = Object.keys(p.sources),
    rows = new Map(),
    missing = new Set(),
    paths = new Map();
  function add(name, line, value) {
    const path = String(name || "")
      .replaceAll("\\", "/")
      .replace(/^\.\//, "");
    if (!paths.has(path))
      paths.set(
        path,
        files.includes(path)
          ? [path]
          : files.filter((f) => path.endsWith("/" + f) || f.endsWith("/" + path)),
      );
    const matches = paths.get(path);
    if (!path || matches.length !== 1) {
      missing.add(path);
      return;
    }
    if (!Number.isInteger(line) || line < 1 || !Number.isFinite(value) || value < 0) return;
    const file = matches[0];
    if (!rows.has(file)) rows.set(file, new Map());
    const lines = rows.get(file);
    lines.set(line, (lines.get(line) || 0) + value);
  }
  let unit = "samples";
  if (coverage && /^SF:/m.test(text)) {
    let file;
    for (const line of text.split(/\r?\n/)) {
      if (line.startsWith("SF:")) file = line.slice(3);
      if (line.startsWith("DA:")) {
        const [n, count] = line.slice(3).split(",");
        add(file, +n, +count);
      }
      if (line === "end_of_record") file = null;
    }
  } else {
    const data = JSON.parse(text);
    if (coverage) {
      for (const [file, d] of Object.entries(data.files || data)) {
        if (!d) continue;
        for (const n of d.executed_lines || []) add(file, n, 1);
        for (const n of d.missing_lines || []) add(file, n, 0);
        for (const [id, s] of Object.entries(d.statementMap || {}))
          add(d.path || file, s.start.line, d.s[id]);
      }
    } else if (Array.isArray(data.nodes)) {
      const samples = new Map();
      if (data.samples?.length)
        for (const id of data.samples) samples.set(id, (samples.get(id) || 0) + 1);
      for (const n of data.nodes) {
        const f = n.callFrame;
        if (!f?.url) continue;
        let path = f.url;
        try {
          path = decodeURIComponent(path);
        } catch {}
        const hits = samples.size ? samples.get(n.id) || 0 : n.hitCount || 0;
        if (hits > 0) add(path, f.lineNumber + 1, hits);
      }
    } else {
      unit = "ms";
      for (const s of data.entries || []) add(s.file, s.line, s.ms);
    }
  }
  if (!rows.size)
    throw Error(
      "No measured lines matched a unique file. Check the report format and project paths.",
    );
  return { rows, unit, missing: missing.size };
}

export function heat(ctx, coverage) {
  const t = ctx.tab,
    p = t.project,
    mode = coverage ? "coverage" : "profile";
  const r = room(
    coverage ? "Test coverage" : "Performance heatmap",
    choice("metric-level", ["Architecture", "Files"]) +
      button("import-metric", "Import report", "file-up") +
      '<input type="file" id="report-file" hidden>' +
      button("clear-report", "Clear"),
  );
  const [list, chart, sample] = columns(r);
  const hint = coverage
    ? "Import LCOV, coverage.py JSON or Istanbul coverage-final.json. Percentages count executed lines among measured lines."
    : 'Import Chrome .cpuprofile self samples or JSON timings. Example  {"entries":[{"file":"checkout.py","line":7,"ms":12.4}]}';
  let graph;
  function render() {
    list.replaceChildren();
    chart.replaceChildren();
    sample.replaceChildren();
    const data = t[mode];
    if (!data) {
      list.textContent = hint;
      r.say("Reports stay in this tab. No code is executed.");
      return;
    }
    const level = $("#metric-level").value === "0" ? "architecture" : "project";
    graph = p[level];
    const scores = [];
    for (const n of graph.nodes) {
      const lines = data.rows.get(n.file);
      if (!lines) continue;
      let total = 0,
        hit = 0;
      for (const [line, v] of lines)
        if (line >= n.line && line <= n.end) {
          total++;
          hit += coverage ? Number(v > 0) : v;
        }
      if (total) scores.push({ n, value: coverage ? (100 * hit) / total : hit });
    }
    const peak = Math.max(0.00001, ...scores.map((s) => s.value));
    scores.sort((a, b) => (coverage ? a.value - b.value : b.value - a.value));
    const map = new Map(
      scores.map(({ n, value }) => [
        n.id,
        {
          text: coverage ? Math.round(value) + "%" : Number(value.toFixed(2)) + " " + data.unit,
          heat: coverage ? 1 - value / 100 : value / peak,
        },
      ]),
    );
    const label = (n) => map.get(n.id)?.text || "No measurement";
    const mark = (n) =>
      !map.has(n.id)
        ? "unknown"
        : map.get(n.id).heat > 0.66
          ? "hot"
          : map.get(n.id).heat > 0.25
            ? "warm"
            : "cool";
    const pick = (n) => {
      detail(sample, p, n);
      sample.prepend(label(n) + " · ");
    };
    const select = diagram(chart, graph, { pick, mark, labels: label, mode: level });
    for (const { n } of scores.slice(0, 1000))
      row(
        list,
        n.label + " · " + label(n),
        n.file + " · " + n.line,
        () => {
          select(n.id);
          pick(n);
        },
        mark(n),
      );
    list.querySelector("button")?.click();
    r.say(
      `${data.rows.size} files matched · ${data.missing} paths unmatched · ${coverage ? "Red indicates low measured line coverage" : "Red indicates higher measured cost"} · Gray has no data. Nested ranges overlap. Verify the report revision.`,
    );
  }
  r.on("import-metric", () => $("#report-file").click());
  r.on("clear-report", () => {
    delete t[mode];
    render();
  });
  r.on(
    "report-file",
    async (e) => {
      const file = e.target.files[0];
      e.target.value = "";
      if (!file) return;
      if (file.size > 32000000) throw Error("Choose a report smaller than 32 MB.");
      const result = reportData(p, await file.text(), coverage);
      if (r.live()) {
        t[mode] = result;
        render();
      }
    },
    "change",
  );
  r.on("metric-level", render, "change");
  render();
}

export function ask(ctx) {
  const p = ctx.tab.project;
  const r = room(
    "Ask about this project",
    '<input id="question" maxlength="1200" placeholder="Which functions call process_order?" aria-label="Question">' +
      button("find-evidence", "Search", "search") +
      button("models", "Local model", "cpu"),
  );
  const [list, chart, sample] = columns(r);
  chart.remove();
  sample.classList.add("stretch");
  const q = $("#question");
  const nodes = p.architecture.nodes;
  const by = new Map(nodes.map((n) => [n.id, n]));
  const links = new Map();
  for (const e of p.architecture.edges) {
    for (const id of [e.source, e.target]) {
      if (!links.has(id)) links.set(id, []);
      const a = links.get(id);
      if (a.length < 30)
        a.push(by.get(e.source)?.label + " → " + by.get(e.target)?.label + " (" + e.kind + ")");
    }
  }
  q.value = ctx.n?.label || "";
  function find() {
    list.replaceChildren();
    sample.replaceChildren();
    const tokens = q.value
      .toLowerCase()
      .split(/[^\p{L}\d_.$]+/u)
      .filter((s) => s.length > 1);
    const matches = nodes
      .map((n) => {
        const name = n.label.toLowerCase(),
          file = n.file.toLowerCase();
        const score = tokens.reduce(
          (s, t) => s + (t === name ? 100 : name.includes(t) ? 10 : file.includes(t) ? 3 : 0),
          0,
        );
        return { n, score };
      })
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .map((x) => x.n);
    const results = matches.length
      ? matches.slice(0, 40)
      : ctx.n?.file
        ? [ctx.n]
        : nodes.slice(0, 6);
    const chunks = [];
    for (const n of results) {
      const evidence =
        n.file +
        ":" +
        n.line +
        " · " +
        n.label +
        "\n" +
        (links.get(n.id) || []).join("\n") +
        "\n" +
        snippet(p, n, 24).slice(0, 2200);
      if (chunks.length < 5) chunks.push(evidence);
      row(list, n.label, n.file + " · " + n.line, () => (sample.textContent = evidence));
    }
    sample.textContent = chunks.join("\n\n").slice(0, 14000);
    r.say(
      (matches.length
        ? matches.length + " matching symbols"
        : "No symbol match. Using selection or first symbols") +
        " · Search stays in the browser. Ask sends only this question and the displayed excerpts to local Ollama.",
    );
  }
  r.on("find-evidence", find);
  q.onkeydown = (e) => {
    if (e.key === "Enter") find();
  };
  r.on("models", async () => {
    r.say("Checking models on 127.0.0.1:11434…");
    const { models } = await request("assistant", {});
    if (!r.live()) return;
    if (!models.length) return r.say("No downloaded models found. You can still search by symbol.");
    $("#models").remove();
    r.bar.insertAdjacentHTML(
      "beforeend",
      choice("model", models) + button("ask-local", "Ask locally", "arrow-up"),
    );
    icons();
    r.on("ask-local", async () => {
      if (!q.value.trim() || !sample.textContent)
        return r.say("Enter a question and search for relevant source.");
      const context = sample.textContent.split("\n\n—— Source evidence ——\n\n").at(-1);
      const askButton = $("#ask-local");
      askButton.disabled = true;
      r.say("Waiting for the local model…");
      try {
        const data = await request("assistant", {
          model: models[$("#model").value],
          question: q.value,
          context,
        });
        if (!r.live()) return;
        sample.textContent = data.answer + "\n\n—— Source evidence ——\n\n" + context;
        r.say("Model output can be incorrect. Select a result to check the source.");
      } finally {
        askButton.disabled = false;
      }
    });
    find();
  });
  find();
  q.focus();
  q.select();
}
