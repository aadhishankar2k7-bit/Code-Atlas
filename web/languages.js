import { $, dialog, esc } from "./ui.js";

export let catalog = {};
const extensions = new Map(),
  names = new Map();
export function setupCatalog(data) {
  if (!data) return;
  catalog = data;
  for (const [id, language] of Object.entries(catalog)) {
    for (const entry of language.patterns) {
      if (entry.startsWith("=")) names.set(entry.slice(1).toLowerCase(), id);
      else extensions.set(entry, id);
    }
  }
}
export function detectName(path) {
  if (/\.[CH]$/.test(path)) return "cpp";
  const file = path.split("/").at(-1).toLowerCase();
  return (
    names.get(file) ||
    (/^((docker|container)file)\./.test(file) ? "dockerfile" : null) ||
    (file.lastIndexOf(".") > 0 ? extensions.get(file.split(".").at(-1)) : null)
  );
}
export function fileName(lang) {
  const first = catalog[lang].patterns[0];
  return first.startsWith("=") ? first.slice(1) : "snippet." + first;
}
export function level(lang) {
  const item = catalog[lang];
  if (!item) return "";
  const parts = ["Syntax"];
  if (item.flow) parts.push("Flow");
  if (item.data) parts.push("Data Flow");
  return parts.join(" · ");
}
export function options() {
  return Object.entries(catalog)
    .sort((a, b) => a[1].name.localeCompare(b[1].name))
    .map(([key, entry]) => '<option value="' + key + '">' + esc(entry.name) + "</option>")
    .join("");
}
export function languageList(project) {
  const used = new Map();
  for (const id of Object.values(project.languages)) used.set(id, (used.get(id) || 0) + 1);
  const items = Object.entries(catalog).sort(
    ([a, x], [b, y]) => (used.get(b) || 0) - (used.get(a) || 0) || x.name.localeCompare(y.name),
  );
  const m = dialog(
    "Languages and formats",
    '<input id="find-lang" placeholder="Find a language or extension…" aria-label="Filter languages" autofocus>' +
      '<p class="catalog-note">Every parser supports Syntax. Flow and Data Flow are available for the languages marked below. Symbol and import resolution vary by grammar.</p><div class="language-list"></div>',
  );
  const input = $("#find-lang", m);
  const render = () => {
    const q = input.value.trim().toLowerCase().replace(/^\./, "");
    $(".language-list", m).innerHTML =
      items
        .filter(([k, v]) => [k, v.name, ...v.patterns].join(" ").toLowerCase().includes(q))
        .map(
          ([k, v]) =>
            "<div><span>" +
            esc(v.name) +
            (used.has(k) ? " <small>· " + used.get(k) + " in project</small>" : "") +
            "<small>" +
            esc(v.patterns.map((p) => (p.startsWith("=") ? p.slice(1) : "." + p)).join("  ")) +
            "</small></span><small>" +
            level(k) +
            "</small></div>",
        )
        .join("") || '<p class="muted">No matching languages</p>';
  };
  render();
  input.oninput = render;
  input.focus();
}

// Suggestions for pasted text are editable. Files always use their names.
export function suggest(text) {
  const src = text.slice(0, 6000).trim();
  for (const [lang, test] of [
    ["php", /^<\?php/],
    ["bash", /^#!.*\b(bash|sh|zsh)\b/],
    ["xml", /^<\?xml|^<svg\b/],
    ["vue", /^<template\b|<script\s+setup\b/],
    ["html", /^<(?:!doctype|html|div|section|body|head|p|span|main|article|button)\b/i],
    ["powershell", /\b(?:Write-Host|Write-Output|Get-ChildItem|Import-Module)\b/i],
    ["dockerfile", /^FROM\s+\S+/m],
    ["solidity", /^pragma solidity\b/m],
    ["zig", /@import\("|@as\(|\bpub fn main\(\) !?void\b/],
    ["objc", /^@(?:interface|implementation|protocol)\b/m],
    ["gdscript", /^extends\s+\w+[\s\S]*^func\s+\w+/m],
    ["rust", /\b(?:pub\s+)?fn\s+\w+\s*\(|\blet mut\b/],
    [
      "go",
      /^package \w+\s*(?:\n|;)[\s\S]*\bfunc\b|\bfunc\s+\w+\s*\([^)]*\w+\s+(?:int|string|bool)\b/,
    ],
    ["dart", /^import ['"](?:package|dart):|\bvoid main\(\)\s*(?:async\s*)?{[\s\S]*?\bprint\(/m],
    ["cpp", /#include\s*[<"](?:iostream|vector|string)[>"]|std::/],
    ["c", /#include\s*[<"]\w+\.h[>"]/],
    [
      "csharp",
      /\busing System\b|\bConsole\.Write|public static (?:void|int) Main\(|\bnamespace\s+[\w.]+\s*[;{]/,
    ],
    ["kotlin", /\bfun\s+\w+\s*\(/],
    ["swift", /\bfunc\s+\w+\s*\(.*\)\s*(?:->|\{)|^import (?:UIKit|SwiftUI|Foundation)/m],
    ["scala", /\bdef\s+\w+\s*\([^)]*\)\s*:\s*\w+\s*=/],
    [
      "java",
      /\b(?:public |private )(?:final )?class\s+\w+\s*\{|\bSystem\.out\.|^import java\.|\bstatic void main\s*\(\s*String/m,
    ],
    ["python", /^(?:async )?def\s+\w+\s*\(.*\).*:|^from\s+\S+\s+import\s+|^class\s+\w+.*:$/m],
    ["ruby", /^\s*def\s+\w+.*\n[\s\S]*\bend\b|^require_relative\s+['"]/m],
    ["elixir", /^defmodule\b|\bdefp?\s+\w+.*\bdo\b/m],
    ["clojure", /^\(defn?\s/],
    ["haskell", /^module\s+\S+\s+where|^\w+\s*::\s*.+->/m],
    ["perl", /^use (?:strict|warnings);|^sub \w+\s*\{/m],
    ["r", /\w+\s*<-\s*function\s*\(/],
    ["lua", /^(?:local\s+)?function\s+\w+\([^)]*\)\s+[\s\S]*\bend\b|^local \w+\s*=/m],
    ["sql", /^(?:CREATE\s+TABLE|SELECT\s+.+\s+FROM|INSERT INTO)\b/i],
    ["json", /^(?:\[\s*)?\{\s*"[^"]+"\s*:/],
    ["tsx", /\b(?:function|const)\b[\s\S]*\breturn\s*\(?\s*<[A-Za-z]/],
    [
      "typescript",
      /\b(?:interface|type)\s+\w+\s*[={]|\w+\s*:\s*(?:number|string|boolean|unknown)\b/,
    ],
    [
      "javascript",
      /\b(?:const|let|var)\s+\w+\s*=|\bfunction\s+\w+\s*\([^)]*\)\s*\{|=>|\bconsole\.log\(|\bconstructor\s*\(|\bexport (?:default |class )/,
    ],
    ["java", /\bclass\s+\w+\s*\{/],
    ["c", /^(?:static +)?(?:int|double|float|void|char|unsigned|long)\s+\w+\s*\([^)]*\)\s*\{/m],
    ["css", /^[.#]?\w[\w-]*\s*\{[^{}]*[\w-]+:\s*[^{}]+}/],
    ["toml", /^\[[\w.-]+\]\s*\n\w+\s*=/m],
    ["yaml", /^(?:---\s*\n)?[\w-]+:\s+.*\n\s*[\w-]+:\s/],
  ])
    if (test.test(src)) return lang;
  return "python";
}
