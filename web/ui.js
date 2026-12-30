// Presentation helpers. Source, path and label strings are always escaped.
export const $ = (q, root = document) => root.querySelector(q);
export const $$ = (q, root = document) => [...root.querySelectorAll(q)];
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
export const base = (path) => path.split("/").pop();
export const plural = (count, name) => count + " " + name + (count === 1 ? "" : "s");
export const capital = (s) => s[0].toUpperCase() + s.slice(1);
export const icon = (name) => '<i data-lucide="' + name + '"></i>';
export function icons() {
  lucide.createIcons({ attrs: { "aria-hidden": "true" } });
  // Refresh just the new placeholders on subsequent inspector updates.
  for (const el of $$("svg[data-lucide]")) el.removeAttribute("data-lucide");
}

export const types = {
  package: ["package", "#cfad81"],
  deleted: ["file-minus-2", "#e89292"],
  branch: ["git-fork", "#9ebfe9"],
  token: ["text", "#a2bfa4"],
  section: ["list-tree", "#b6a2d9"],
  type: ["component", "#dcb584"],
  file: ["file-code-2", "#9ebfe9"],
  module: ["package", "#74c4eb"],
  class: ["box", "#dcb584"],
  function: ["fx", "#b4a5db"],
  method: ["braces", "#89b7ea"],
  variable: ["variable", "#86c9b2"],
  parameter: ["square-dashed", "#7dc1f8"],
  condition: ["diamond", "#dcb584"],
  loop: ["repeat-2", "#b59afc"],
  entry: ["play", "#86c9b2"],
  exit: ["square", "#ea859d"],
  return: ["corner-down-left", "#eb91ad"],
  statement: ["code", "#8eb4e4"],
  break: ["step-forward", "#f18b75"],
  continue: ["fast-forward", "#eac078"],
  unresolved: ["circle-dashed", "#f0a46f"],
  raise: ["triangle-alert", "#f88c85"],
  group: ["layers", "#7fc7dc"],
  import: ["download", "#93b7ff"],
};
export const color = (k) => (types[k] || types.statement)[1];
const math =
  '<svg viewBox="0 0 24 24" class="fx" fill="none" stroke="currentColor" stroke-width="2.1" stroke-linecap="round"><path d="M15 3.7c-2.5-1.4-4.8-.6-5.4 3L7.3 17.6c-.6 3.3-2.4 4-4.8 2.7M5.5 10h8M14 13l6.5 7m0-7L14 20"/></svg>';
export function glyph(kind) {
  const [name, tint] = types[kind] || types.statement;
  return (
    '<span class="glyph" style="--tint:' +
    tint +
    '">' +
    (name === "fx" ? math : icon(name)) +
    "</span>"
  );
}

export const python =
  '<svg class="python" viewBox="0 0 24 24"><path fill="#65aeed" fill-rule="evenodd" d="M6 6V4Q6 1 12 1t6 3v5q0 2.5-2.5 2.5h-7Q5 11.5 5 15v2H3Q.5 17 .5 12T3 7h9V6zm3-3a1 1 0 1 0 0 2 1 1 0 1 0 0-2"/><path fill="#ebc267" transform="rotate(180 12 12)" fill-rule="evenodd" d="M6 6V4Q6 1 12 1t6 3v5q0 2.5-2.5 2.5h-7Q5 11.5 5 15v2H3Q.5 17 .5 12T3 7h9V6zm3-3a1 1 0 1 0 0 2 1 1 0 1 0 0-2"/></svg>';
let timer;
export function notify(message, ms = 3000) {
  const el = $("#notice");
  el.textContent = message;
  el.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => (el.hidden = true), ms);
}

export function popup(anchor, html, onPick, alignRight = false) {
  const menu = $("#menu");
  if (!menu.hidden && menu.anchor === anchor) {
    menu.hidden = true;
    return;
  }
  menu.anchor = anchor;
  menu.innerHTML = html;
  menu.hidden = false;
  icons();
  const box = anchor.getBoundingClientRect();
  const x = alignRight ? box.right - menu.offsetWidth : box.left;
  menu.style.left = Math.max(6, Math.min(innerWidth - menu.offsetWidth - 6, x)) + "px";
  menu.style.top =
    Math.max(6, Math.min(innerHeight - menu.offsetHeight - 6, box.bottom + 7)) + "px";
  menu.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    menu.hidden = true;
    onPick(b.dataset.value);
  };
  menu.querySelector("button")?.focus({ preventScroll: true });
}
export const option = (value, label, symbol, note = "") =>
  '<button data-value="' +
  esc(value) +
  '">' +
  icon(symbol) +
  "<span>" +
  esc(label) +
  "</span><small>" +
  esc(note) +
  "</small></button>";
document.addEventListener("pointerdown", (e) => {
  const m = $("#menu");
  if (!m.hidden && !m.contains(e.target) && !m.anchor?.contains(e.target)) m.hidden = true;
});
document.addEventListener("keydown", (e) => {
  const m = $("#menu");
  if (m.hidden) return;
  if (e.key === "Escape") {
    m.hidden = true;
    m.anchor?.focus();
  }
  if (["ArrowDown", "ArrowUp"].includes(e.key)) {
    const buttons = $$("button", m);
    buttons[
      (buttons.indexOf(document.activeElement) +
        (e.key === "ArrowDown" ? 1 : -1) +
        buttons.length) %
        buttons.length
    ]?.focus();
    e.preventDefault();
  }
});
export function dialog(title, body, variant = "") {
  const m = $("#modal");
  m.onkeydown = null;
  $("#menu").hidden = true;
  m.className = variant;
  m.innerHTML =
    '<header><h3 id="dialog-title">' +
    esc(title) +
    '</h3><button title="Close" id="close-dialog">' +
    icon("x") +
    "</button></header>" +
    body;
  icons();
  if (!m.open) m.showModal();
  $("#close-dialog").onclick = () => m.close();
  m.onclick = (e) => {
    if (
      e.target === m &&
      (e.clientX < m.offsetLeft ||
        e.clientX > m.offsetLeft + m.offsetWidth ||
        e.clientY < m.offsetTop ||
        e.clientY > m.offsetTop + m.offsetHeight)
    )
      m.close();
  };
  return m;
}
