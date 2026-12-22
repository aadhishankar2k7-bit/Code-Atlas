import { $, $$, capital, dialog, esc, icon, icons, notify } from "./ui.js";
import { request } from "./io.js";

let session = 0;
let timer = null;
const MANUAL_LIMIT = 400;

function pause() {
  clearTimeout(timer);
  timer = null;
}
function clearPath() {
  for (const el of $$(".walk-path")) el.classList.remove("walk-path");
}
export function stopWalk() {
  session++;
  pause();
  clearPath();
  const pane = $("#steps");
  pane.hidden = true;
  pane.replaceChildren();
  const m = $("dialog.walk-input[open]");
  if (m) m.close();
}

function exampleInputs(scope, info) {
  const sample = { qty: 2, stock: 8, price: 250 };
  if (
    scope.file === "checkout.py" &&
    scope.label === "process_order" &&
    info.parameters.join() === "items"
  )
    return { items: [sample, { qty: 10, stock: 12, price: 100 }] };
  if (
    ["services/pricing.py", "services/inventory.py"].includes(scope.file) &&
    info.parameters.join() === "item"
  )
    return { item: sample };
  if (scope.file === "services/pricing.py" && info.parameters.join() === "subtotal,quantity")
    return { subtotal: 1000, quantity: 10 };
  if (scope.file === "services/receipts.py" && info.parameters.join() === "cents")
    return { cents: 1250 };
  return Object.fromEntries(
    info.parameters.map((key) => [
      key,
      Object.hasOwn(info.defaults, key) ? info.defaults[key] : null,
    ]),
  );
}

export async function startWalk(project, scope, raw, reveal) {
  stopWalk();
  const id = session;
  if (!raw.nodes.length) return notify("Choose a function with a visible flow.");
  const open = (result) => player(project, scope, raw, reveal, result);
  if (project.languages[scope.file] !== "python") {
    open(null);
    return;
  }
  const data = { path: scope.file, scope: scope.id, text: project.sources[scope.file] };
  const m = dialog(
    "Walk through " + scope.label,
    '<p class="walk-hint">Enter Python parameter values as JSON. The model follows supported operations without running your program. Choose branches yourself for a manual walkthrough.</p>' +
      '<textarea id="walk-inputs" aria-label="Input values as JSON" spellcheck="false" disabled></textarea>' +
      '<p id="walk-error" role="status">Reading parameters…</p>' +
      '<div class="dialog-actions"><button id="walk-manual">Manual path</button>' +
      '<button id="walk-start" disabled class="primary">' +
      icon("play") +
      "Start walkthrough</button></div>",
    "walk-input",
  );
  const field = $("#walk-inputs", m);
  const submit = $("#walk-start", m);
  const status = $("#walk-error", m);
  const current = () => session === id && m.open && field.isConnected;
  $("#walk-manual").onclick = () => {
    m.close();
    open(null);
  };
  try {
    const info = await request("walk", { ...data, inputs: null });
    if (!current()) return;
    if (info.status !== "inputs") {
      status.textContent = info.message;
      return;
    }
    field.value = JSON.stringify(exampleInputs(scope, info), null, 2);
    field.disabled = false;
    field.focus();
    submit.disabled = false;
    status.textContent = "";
  } catch (e) {
    if (current()) status.textContent = e.message;
    return;
  }
  field.onkeydown = (e) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "Enter") {
      e.preventDefault();
      submit.click();
    }
  };
  submit.onclick = async () => {
    submit.disabled = true;
    status.textContent = "Modeling this path…";
    try {
      const inputs = JSON.parse(field.value);
      if (!inputs || typeof inputs !== "object" || Array.isArray(inputs))
        throw Error("Use a JSON object with parameter names.");
      const sources = Object.fromEntries(
        Object.entries(project.sources).filter(
          ([file]) => project.languages[file] === "python" && file !== scope.file,
        ),
      );
      const result = await request("walk", { ...data, inputs, sources });
      if (!current()) return;
      if (!result.steps.length) {
        status.textContent = result.message || "This operation is unsupported.";
        return;
      }
      m.close();
      open(result);
    } catch (e) {
      if (current())
        status.textContent =
          e instanceof SyntaxError
            ? "Check your JSON syntax. Use double quotes for keys and strings."
            : e.message;
    } finally {
      submit.disabled = false;
    }
  };
}

function control(name, symbol, title) {
  return (
    '<button id="walk-' +
    name +
    '" title="' +
    title +
    '" aria-label="' +
    title +
    '">' +
    icon(symbol) +
    "</button>"
  );
}

function valuesTable(values, previous) {
  const items = Object.entries(values).map(([name, value]) => {
    const text = JSON.stringify(value);
    const updated = previous && text !== JSON.stringify(previous[name]);
    return (
      '<div class="walk-pair' +
      (updated ? " updated" : "") +
      '"><dt>' +
      esc(name) +
      "</dt><dd>" +
      esc(text) +
      "</dd></div>"
    );
  });
  return items.length ? '<dl class="walk-values">' + items.join("") + "</dl>" : "";
}

function player(project, scope, raw, reveal, result) {
  pause();
  const pane = $("#steps");
  const manual = !result;
  const nodes = new Map(raw.nodes.map((n) => [n.id, n]));
  const start = raw.nodes.find((n) => n.kind === "entry") || raw.nodes[0];
  const steps = manual ? [start] : result.steps;
  let index = 0;
  let playing = false;
  const choices = () =>
    manual ? raw.edges.filter((e) => e.source === steps[index].id && nodes.has(e.target)) : [];
  function go(delta, choice) {
    pause();
    if (manual && delta === 1) {
      const next = choice || choices()[0];
      if (!next || index + 1 >= MANUAL_LIMIT) {
        playing = false;
        render();
        return;
      }
      steps.splice(index + 1, steps.length, { ...nodes.get(next.target), edge: next });
    }
    index = Math.max(0, Math.min(steps.length - 1, index + delta));
    render();
  }
  function render() {
    const step = steps[index];
    reveal(step.id);
    clearPath();
    if (index > 0) {
      const last = steps[index - 1];
      for (const wire of $$("#stage .wire")) {
        const e = wire.__data__;
        if (
          e.source === last.id &&
          e.target === step.id &&
          (!step.edge || step.edge.kind === e.kind)
        )
          wire.classList.add("walk-path");
      }
    }
    const branches = choices();
    const stop = manual
      ? branches.length === 0 || index + 1 >= MANUAL_LIMIT
      : index + 1 === steps.length;
    const canNext = !stop && branches.length < 2;
    if (!canNext) playing = false;
    const position = manual ? "Step " + (index + 1) : index + 1 + " / " + steps.length;
    const description = manual
      ? stop
        ? branches.length
          ? "Step limit reached"
          : "End of path"
        : branches.length > 1
          ? "Choose a branch"
          : "Manual path"
      : step.message;
    pane.hidden = false;
    pane.innerHTML =
      '<div class="walk-controls">' +
      control("restart", "rotate-ccw", "Restart path") +
      control("prev", "skip-back", "Previous step") +
      control("play", playing ? "pause" : "play", playing ? "Pause" : "Play") +
      control("next", "skip-forward", "Next step") +
      "<small>" +
      position +
      '</small><div class="spacer"></div>' +
      (project.languages[scope.file] === "python"
        ? control("edit", "sliders-horizontal", "Change inputs")
        : "") +
      control("close", "x", "End walkthrough") +
      '</div><div class="walk-state" aria-live="polite"><div class="walk-label">Line ' +
      step.line +
      " · " +
      esc(description) +
      "</div>" +
      (stop && !manual
        ? result.status === "complete"
          ? '<div id="walk-result">Result <code>' +
            esc(JSON.stringify(result.result)) +
            "</code></div>"
          : '<div id="walk-result" class="walk-stopped">Stopped · ' + esc(result.message) + "</div>"
        : "") +
      (manual
        ? '<div class="walk-choices">' +
          (branches.length > 1 && !stop
            ? branches
                .map(
                  (e, i) =>
                    '<button class="walk-branch" data-index="' +
                    i +
                    '">' +
                    esc(e.label || capital(e.kind)) +
                    '<small class="clip">' +
                    esc(nodes.get(e.target).label) +
                    "</small></button>",
                )
                .join("")
            : "") +
          "</div>"
        : valuesTable(step.values, steps[index - 1]?.values)) +
      "</div>";
    $("#walk-next").disabled = !canNext;
    $("#walk-play").disabled = !canNext;
    $("#walk-prev").disabled = index === 0;
    $("#walk-close").onclick = stopWalk;
    $("#walk-restart").onclick = () => {
      playing = false;
      go(-index);
    };
    $("#walk-prev").onclick = () => {
      playing = false;
      go(-1);
    };
    $("#walk-next").onclick = () => {
      playing = false;
      go(1);
    };
    $("#walk-play").onclick = () => {
      pause();
      playing = !playing;
      render();
    };
    if ($("#walk-edit")) $("#walk-edit").onclick = () => startWalk(project, scope, raw, reveal);
    for (const b of $$(".walk-branch", pane)) b.onclick = () => go(1, branches[+b.dataset.index]);
    icons();
    if (playing)
      timer = setTimeout(() => {
        if ($("dialog[open]") || document.hidden) {
          playing = false;
          render();
        } else go(1);
      }, 960);
  }
  render();
}
