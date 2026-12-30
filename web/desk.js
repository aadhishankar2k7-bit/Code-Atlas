// Each project has an independent navigation stack, layouts and in-memory edits.
// Only an explicit workspace or file download writes a copy outside this app.
import { $, base, esc, icon, icons, notify, option, popup } from "./ui.js";
import { request } from "./io.js";
import { setupCatalog } from "./languages.js";
import { linesFor, setSourceData } from "./inspector.js";
import { download, readWorkspace, saveWorkspace, sourceFiles } from "./studio.js";

export function createDesk({ activate, capture, busy, failure, available }) {
  const tabs = [];
  let active,
    loading = false;
  const buffer = $("#buffer");
  const unsaved = (t) =>
    t.notesChanged || (t.savedRevision !== t.revision && (t.drafts.size > 0 || t.savedDrafts));
  window.addEventListener("beforeunload", (event) => {
    if (!tabs.some(unsaved)) return;
    event.preventDefault();
    event.returnValue = true;
  });
  function draw() {
    $("#tabs").innerHTML = tabs
      .map(
        (t, i) =>
          `<div class="tab ${active === t ? "current" : ""}"><button data-open="${i}" title="${esc(t.name)}">${icon(t.watch ? "folder-sync" : "folder")}<span class="clip">${esc(t.name)}${t.drafts.size ? " •" : ""}</span></button>${tabs.length > 1 ? '<button data-close="' + i + '" title="Close project">' + icon("x") + "</button>" : ""}</div>`,
      )
      .join("");
    $("#sync").hidden = !active?.watch;
    $("#sync span").textContent = active?.paused ? "Paused" : "Live";
    icons();
    $("#tabs .current")?.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  async function switchTo(t, refresh = false) {
    if (active && active !== t) active.page = capture();
    if (refresh) t.page = capture();
    active = t;
    setSourceData(t.project);
    draw();
    document.title = "Code Atlas · " + t.name;
    if (!refresh) editor(t.editing, 0, false);
    else if (t.editing) {
      if (t.project.sources[t.editing] === undefined && !t.drafts.has(t.editing)) editor(null);
      else if (!t.drafts.has(t.editing) && buffer.value !== t.project.sources[t.editing])
        editor(t.editing, 0, false);
    }
    await activate(t, t.page, refresh);
    status();
  }
  $("#tabs").onclick = async (e) => {
    if (loading || !available()) return;
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.open !== undefined) {
      const next = tabs[+b.dataset.open];
      if (next !== active) await switchTo(next);
      return;
    }
    const idx = +b.dataset.close,
      t = tabs[idx];
    if (
      unsaved(t) &&
      !confirm(
        "Close this project and discard the in-memory copy? Save a workspace first to keep changes.",
      )
    )
      return;
    clearTimeout(t.timer);
    if (t.watch) request("watch", { token: t.watch.token, close: true }).catch(() => {});
    tabs.splice(idx, 1);
    if (t === active) await switchTo(tabs[Math.min(idx, tabs.length - 1)]);
    else draw();
  };
  async function load(files, name, sample = "example", extras = {}) {
    if (loading) return;
    loading = true;
    busy(true);
    let initial;
    try {
      const project = files ? await request("analyze", { files }) : await request(sample);
      if (!active) initial = project.watch;
      setupCatalog(project.catalog);
      const t = {
        name,
        project,
        base: project.sources,
        drafts: new Map(),
        notes: new Map(),
        history: [],
        layouts: new Map(),
        style: structuredClone(active?.style || { theme: "graphite", colors: {} }),
        revision: 0,
        ...extras,
      };
      tabs.push(t);
      await switchTo(t);
    } catch (e) {
      failure(e);
    } finally {
      loading = false;
      busy(false);
    }
    if (initial) await watch(initial);
  }
  async function watch(session) {
    try {
      const link = session || (await request("choose", {}));
      if (!link.token) return;
      const data = await request("watch", { token: link.token });
      if (!data.files.length) throw Error("No recognized sources in this folder.");
      await load(data.files, data.name, null, { watch: link, stamp: data.stamp, git: data.git });
    } catch (e) {
      failure(e);
    }
  }
  async function sync(force = false) {
    const t = active;
    if (
      !t?.watch ||
      t.syncing ||
      loading ||
      !available() ||
      t.analyzing ||
      (!force && (t.paused || document.hidden || $("dialog[open]") || t.timer))
    )
      return;
    t.syncing = true;
    const version = t.revision;
    try {
      const data = await request("watch", { token: t.watch.token, stamp: force ? null : t.stamp });
      if (t !== active || data.unchanged || version !== t.revision) return;
      const result = data.files.length
        ? await request("analyze", { files: data.files })
        : {
            project: { nodes: [], edges: [] },
            architecture: { nodes: [], edges: [] },
            sources: {},
            highlights: {},
            languages: {},
            issues: [],
            health: [],
            dependencies: [],
          };
      if (t !== active || version !== t.revision || !available() || loading) return;
      const conflict = [...t.drafts.keys()].some((p) => result.sources[p] !== t.base[p]);
      t.base = result.sources;
      t.git = data.git;
      t.stamp = data.stamp;
      t.baseline = result;
      if (t.drafts.size) await preview(t, true);
      else {
        t.project = result;
        await switchTo(t, true);
      }
      notify(
        conflict
          ? "Disk changed. Your draft is still active. Revert to see the disk version."
          : "Folder refreshed",
        conflict ? 5600 : 1800,
      );
    } catch (e) {
      t.paused = true;
      draw();
      failure(e);
    } finally {
      t.syncing = false;
    }
  }
  function syncMenu() {
    popup(
      $("#sync"),
      option("refresh", "Refresh now", "refresh-cw") +
        option(
          "pause",
          active.paused ? "Resume live sync" : "Pause live sync",
          active.paused ? "play" : "pause",
        ),
      (key) => {
        if (key === "refresh") sync(true);
        else {
          active.paused = !active.paused;
          draw();
          if (!active.paused) sync(true);
        }
      },
    );
  }
  setInterval(() => sync(), 3200);
  $("#sync").onclick = syncMenu;
  $("#add-tab").onclick = () => $("#import").click();
  $("#restore").onchange = async (e) => {
    const file = e.target.files[0];
    e.target.value = "";
    if (!file) return;
    try {
      const d = await readWorkspace(file);
      await load(d.files, d.name, null, d.restore);
    } catch (e) {
      failure(e);
    }
  };
  $("#save-space").onclick = () => {
    if (!active || !saveWorkspace(active, capture())) return;
    active.savedRevision = active.revision;
    active.savedDrafts = active.drafts.size > 0;
    active.notesChanged = false;
  };

  function lines() {
    buffer.classList.remove("colored");
    $("#edit-colors").textContent = "";
    $("#lines").textContent = Array.from(
      { length: buffer.value.split("\n").length },
      (_, i) => i + 1,
    ).join("\n");
    $("#lines").scrollTop = buffer.scrollTop;
  }
  function status() {
    const path = active?.editing;
    if (!path) return;
    if (buffer.value.length < 160000 && active.project.sources[path] === buffer.value) {
      $("#edit-colors").innerHTML = linesFor(path).join("\n") + "\n";
      buffer.classList.add("colored");
      buffer.onscroll();
    }
    const issue = active.project.issues.find((e) => e.file === path);
    const invalid = active.draftErrors?.get(path);
    $("#edit-status").textContent =
      active.drafts.has(path) && active.project.sources[path] !== buffer.value
        ? active.analyzing || active.timer
          ? "Updating graph…"
          : invalid
            ? "Line " + invalid.line + " · " + invalid.message + " · Last valid map"
            : "Draft · Last valid map"
        : issue
          ? "Line " + issue.line + " · " + issue.message
          : active.drafts.has(path)
            ? "Draft · graph updated"
            : "Local copy";
    $("#undo-draft").disabled = !active.drafts.has(path);
  }
  function editor(path, line = 1, focus = true) {
    if (!active) return;
    active.editing = path;
    $("#editor").hidden = !path;
    if (!path) return;
    $("#editing").textContent = path;
    buffer.value = active.drafts.get(path) ?? active.project.sources[path] ?? "";
    if (focus) buffer.focus();
    const offset = buffer.value
      .split("\n")
      .slice(0, Math.max(0, line - 1))
      .reduce((sum, s) => sum + s.length + 1, 0);
    buffer.setSelectionRange(offset, offset);
    buffer.scrollTop = Math.max(0, (line - 3) * 21);
    lines();
    status();
  }
  async function preview(t, refreshing = false) {
    const version = t.revision;
    t.timer = null;
    t.analyzing = true;
    try {
      const files = sourceFiles(t);
      let proposed = t.drafts.size ? await request("analyze", { files }) : t.baseline;
      if (version !== t.revision) return;
      const errors = proposed.issues.filter((e) => t.drafts.has(e.file) && !e.partial);
      t.draftErrors = new Map(errors.map((e) => [e.file, e]));
      if (errors.length) {
        // Keep the last mapped text only for broken drafts. Other files, including
        // changes from a watched folder, must still advance together.
        for (const file of files) {
          if (t.draftErrors.has(file.path)) file.text = t.project.sources[file.path] ?? file.text;
        }
        const same =
          files.length === Object.keys(t.project.sources).length &&
          files.every(
            (file) =>
              file.text === t.project.sources[file.path] &&
              file.language === t.project.languages[file.path],
          );
        if (same && !refreshing) {
          t.analyzing = false;
          if (t === active) status();
          return;
        }
        proposed = same ? t.project : await request("analyze", { files });
        if (version !== t.revision) return;
      }
      t.analyzing = false;
      t.project = proposed;
      if (t === active && !loading) await switchTo(t, true);
    } catch (e) {
      if (t === active && version === t.revision) {
        $("#edit-status").textContent = "Last valid map";
        failure(e);
      }
    } finally {
      if (version === t.revision) t.analyzing = false;
    }
  }
  buffer.oninput = () => {
    const t = active;
    t.baseline ??= t.project;
    if (buffer.value === t.base[t.editing]) t.drafts.delete(t.editing);
    else t.drafts.set(t.editing, buffer.value);
    lines();
    draw();
    t.revision++;
    $("#edit-status").textContent = "Updating graph…";
    $("#undo-draft").disabled = !t.drafts.has(t.editing);
    clearTimeout(t.timer);
    t.timer = setTimeout(() => preview(t), 480);
  };
  buffer.onscroll = () => {
    $("#lines").scrollTop = buffer.scrollTop;
    $("#edit-colors").scrollTop = buffer.scrollTop;
    $("#edit-colors").scrollLeft = buffer.scrollLeft;
  };
  buffer.onkeydown = (e) => {
    if (e.key === "Tab" && !e.shiftKey) {
      e.preventDefault();
      buffer.setRangeText("    ", buffer.selectionStart, buffer.selectionEnd, "end");
      buffer.oninput();
    }
    if (e.key === "Escape") editor(null);
  };
  $("#close-editor").onclick = () => editor(null);
  $("#save-file").onclick = () => download(base(active.editing), buffer.value);
  $("#undo-draft").onclick = () => {
    if (!confirm("Discard this draft and reload the latest imported version?")) return;
    const t = active;
    t.revision++;
    clearTimeout(t.timer);
    t.timer = null;
    t.drafts.delete(t.editing);
    buffer.value = t.base[t.editing] ?? "";
    lines();
    draw();
    preview(t);
  };
  const grip = $("#split");
  grip.onpointerdown = (e) => {
    grip.setPointerCapture(e.pointerId);
    grip.onpointermove = (ev) => {
      const r = $("#workspace").getBoundingClientRect();
      $("#editor").style.height =
        Math.max(115, Math.min(r.height - 160, r.bottom - ev.clientY)) + "px";
    };
    grip.onlostpointercapture = () => (grip.onpointermove = null);
  };
  return {
    load,
    tabs,
    watch,
    editor,
    get current() {
      return active;
    },
  };
}
