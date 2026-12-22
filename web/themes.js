import { $, $$, capital, dialog, glyph, icon, types } from "./ui.js";

// Capture the original palette before the first workspace applies overrides.
const defaults = Object.fromEntries(Object.entries(types).map(([kind, entry]) => [kind, entry[1]]));
const darkStrokes = {
  normal: "#74757e",
  active: "#94b6ee",
  incoming: "#b3bfce",
  true: "#67d5ac",
  false: "#e39b82",
  back: "#be9bf7",
  iterate: "#bca1ee",
  done: "#edbd77",
  modifies: "#eeb679",
  defines: "#8ebab1",
  reads: "#82b4eb",
};

// The graph reads this object when drawing and highlighting individual edges.
export const strokes = { ...darkStrokes };
const paperStrokes = {
  normal: "#758299",
  active: "#225dbc",
  incoming: "#526681",
  true: "#0b7459",
  false: "#ab3628",
  back: "#7643aa",
  iterate: "#6945a0",
  done: "#8a5310",
  modifies: "#99500f",
  defines: "#206b66",
  reads: "#225e9b",
};
const paperColors = {
  package: "#885520",
  deleted: "#ad3333",
  branch: "#23588a",
  token: "#437539",
  section: "#6e4389",
  type: "#825516",
  file: "#38558b",
  module: "#146582",
  class: "#8a4c13",
  function: "#7141a0",
  method: "#2957a4",
  variable: "#1d6a51",
  parameter: "#106080",
  condition: "#8a5310",
  loop: "#6b3799",
  entry: "#0b7459",
  exit: "#aa3042",
  return: "#a42d5d",
  statement: "#345ca0",
  break: "#ab3628",
  continue: "#825516",
  unresolved: "#a5530c",
  raise: "#a43136",
  group: "#155b75",
  import: "#375699",
};
const themes = ["graphite", "midnight", "paper"];
const kinds = Object.keys(types).sort();

function safeStyle(value) {
  const theme = themes.includes(value?.theme) ? value.theme : "graphite";
  const colors = {};
  for (const kind of kinds) {
    const color = value?.colors?.[kind];
    if (typeof color === "string" && /^#[0-9a-f]{6}$/i.test(color)) colors[kind] = color;
  }
  return { theme, colors };
}

export function applyTheme(style) {
  const { theme, colors } = safeStyle(style);
  document.documentElement.dataset.theme = theme;
  const paper = theme === "paper";
  for (const kind of kinds) {
    types[kind][1] = colors[kind] ?? (paper ? paperColors[kind] : null) ?? defaults[kind];
  }
  Object.assign(strokes, paper ? paperStrokes : darkStrokes);
  // Markers persist across D3 redraws and are also copied into standalone SVG exports.
  for (const [name, color] of Object.entries(strokes)) {
    $("#arrow-" + name + " path")?.setAttribute("fill", color);
  }
}

function themeOption(theme) {
  return (
    '<button data-theme-id="' +
    theme +
    '" aria-pressed="false">' +
    '<span class="sample"><i></i><i></i></span>' +
    capital(theme) +
    icon("check") +
    "</button>"
  );
}

function colorPicker(kind) {
  return (
    '<div class="color-row"><label>' +
    glyph(kind) +
    capital(kind) +
    '<input type="color" data-kind="' +
    kind +
    '" aria-label="' +
    capital(kind) +
    ' color"></label>' +
    '<button data-clear="' +
    kind +
    '" title="Reset ' +
    kind +
    ' color">' +
    icon("undo-2") +
    "</button></div>"
  );
}

export function appearance(tab, paint) {
  const style = safeStyle(tab.style);
  const m = dialog(
    "Appearance",
    '<div class="scheme-options">' +
      themes.map(themeOption).join("") +
      '</div><div class="scheme-heading"><h3>Node colors</h3><button id="reset-colors">Reset colors</button></div>' +
      '<div class="color-grid">' +
      kinds.map(colorPicker).join("") +
      "</div>" +
      '<div class="dialog-actions"><small>Save the workspace to keep these settings.</small>' +
      '<button id="theme-ok" class="primary">Done</button></div>',
    "appearance",
  );
  function refresh(redraw = true) {
    tab.style = style;
    applyTheme(style);
    for (const option of $$("[data-theme-id]", m)) {
      option.setAttribute("aria-pressed", option.dataset.themeId === style.theme);
    }
    for (const input of $$(".color-grid input", m)) {
      const kind = input.dataset.kind;
      const row = input.closest(".color-row");
      input.value = types[kind][1];
      input.title = capital(kind) + " · " + input.value;
      $(".glyph", row).style.setProperty("--tint", input.value);
      $("button", row).disabled = !Object.hasOwn(style.colors, kind);
    }
    $("#reset-colors", m).disabled = !Object.keys(style.colors).length;
    if (redraw) paint();
  }
  for (const option of $$("[data-theme-id]", m)) {
    option.onclick = () => {
      style.theme = option.dataset.themeId;
      refresh();
    };
  }
  for (const input of $$(".color-grid input", m)) {
    input.oninput = () => {
      $(".glyph", input.closest(".color-row")).style.setProperty("--tint", input.value);
    };
    input.onchange = () => {
      style.colors[input.dataset.kind] = input.value;
      refresh();
    };
  }
  for (const b of $$("[data-clear]", m)) {
    b.onclick = () => {
      delete style.colors[b.dataset.clear];
      refresh();
    };
  }
  $("#reset-colors", m).onclick = () => {
    style.colors = {};
    refresh();
  };
  $("#theme-ok", m).onclick = () => m.close();
  refresh(false);
}
