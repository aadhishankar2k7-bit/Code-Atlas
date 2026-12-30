import { $, dialog, notify, option, popup } from "./ui.js";
import { catalog, detectName, fileName, level, options, suggest } from "./languages.js";

export async function request(path, body) {
  const options = body
    ? {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      }
    : {};
  const response = await fetch("/api/" + path, options);
  if (!response.headers.get("content-type")?.includes("application/json"))
    throw Error("The local analysis server is unavailable.");
  const result = await response.json();
  if (!response.ok) throw Error(result.error || "Could not analyze this source.");
  return result;
}

// File objects never leave the browser. Only chosen sources and
// relative names are sent to this app's loopback origin.
async function readFile(file, path) {
  const bytes = new Uint8Array(await file.arrayBuffer());
  let value = "";
  for (let i = 0; i < bytes.length; i += 16384)
    value += String.fromCharCode(...bytes.subarray(i, i + 16384));
  return { path, bytes: btoa(value) };
}
const skip = new Set([
  ".git",
  ".hg",
  ".svn",
  "__pycache__",
  "node_modules",
  "venv",
  ".venv",
  ".mypy_cache",
  ".tox",
  ".pytest_cache",
  "site-packages",
  "vendor",
  "target",
  "dist",
  "build",
  "coverage",
  ".next",
  ".nuxt",
  ".gradle",
  ".idea",
  ".cache",
  "obj",
  ".ruff_cache",
]);
async function readSelection(input, load) {
  const chosen = [...input.files];
  input.value = "";
  if (!chosen.length) return;
  const folder = input.id === "folder";
  if (!folder && chosen.length === 1 && !detectName(chosen[0].name)) {
    const file = chosen[0];
    if (file.size > 2 * 1024 * 1024) throw Error("Choose a file of 2 MiB or less.");
    const bytes = new Uint8Array(await file.arrayBuffer());
    const encoding =
      bytes[0] === 0xff && bytes[1] === 0xfe
        ? "utf-16le"
        : bytes[0] === 0xfe && bytes[1] === 0xff
          ? "utf-16be"
          : "utf-8";
    let text;
    try {
      text = new TextDecoder(encoding, { fatal: true }).decode(bytes);
    } catch {
      throw Error("Choose a UTF-8 or UTF-16 text file.");
    }
    if (text.includes("\0")) throw Error("Binary input cannot be analyzed.");
    return paste(load, text, file.name);
  }
  const items = [];
  for (const file of chosen) {
    if (!detectName(file.name)) continue;
    if (
      folder &&
      /(?:\.min\.(?:css|js)|^(?:package-lock|npm-shrinkwrap)\.json$|^pnpm-lock\.yaml$)/i.test(
        file.name,
      )
    )
      continue;
    const parts = folder ? file.webkitRelativePath.split("/").slice(1) : [file.name];
    if (parts.slice(0, -1).some((p) => skip.has(p.toLowerCase()))) continue;
    items.push([file, parts.join("/")]);
  }
  if (!items.length)
    throw Error(
      "No supported files found. Click the language name below to see recognized formats.",
    );
  if (items.length > 1000 || items.reduce((sum, [f]) => sum + f.size, 0) > 16 * 1024 * 1024)
    throw Error("Choose a smaller folder. The limit is 1,000 files and 16 MiB of source.");
  const name = folder
    ? chosen[0].webkitRelativePath.split("/")[0]
    : items.length === 1
      ? items[0][0].name
      : "Selected files";
  const files = [];
  for (const [file, path] of items) files.push(await readFile(file, path));
  await load(files, name);
}
export function paste(load, value = "", originalName = "") {
  const m = dialog(
    originalName ? "Choose a language" : "Paste code",
    '<div class="paste-head"><input id="paste-name" value="snippet.py" aria-label="File name"><select id="paste-lang" aria-label="Language">' +
      options() +
      '</select></div><textarea id="paste-text" placeholder="Paste or type source code…" spellcheck="false" autofocus></textarea><div class="dialog-actions"><small id="levels"></small><button id="cancel">Cancel</button><button id="analyze" class="primary">Analyze code</button></div>',
  );
  const t = $("#paste-text");
  const lang = $("#paste-lang"),
    name = $("#paste-name");
  let fixed = false,
    customName = Boolean(originalName);
  function choose(key) {
    if (!catalog[key]) return;
    lang.value = key;
    $("#levels").textContent = level(key);
  }
  lang.onchange = () => {
    fixed = true;
    choose(lang.value);
    if (!customName) name.value = fileName(lang.value);
  };
  name.oninput = () => {
    customName = true;
    fixed = true;
    choose(detectName(name.value));
  };
  t.oninput = () => {
    if (!fixed) {
      choose(suggest(t.value));
      if (!customName) name.value = fileName(lang.value);
    }
  };
  t.value = value;
  t.oninput();
  if (originalName) {
    name.value = originalName;
    t.readOnly = true;
    lang.focus();
  } else t.focus();
  $("#cancel").onclick = () => m.close();
  t.onkeydown = (e) => {
    if (e.key === "Tab" && !e.shiftKey && !t.readOnly) {
      e.preventDefault();
      t.setRangeText("    ", t.selectionStart, t.selectionEnd, "end");
    }
    if ((e.ctrlKey || e.metaKey) && e.key === "Enter") $("#analyze").click();
  };
  $("#analyze").onclick = () => {
    if (!t.value.trim() && !originalName) {
      t.placeholder = "Enter some code first.";
      t.focus();
      return;
    }
    const path = name.value.trim() || fileName(lang.value);
    const language = lang.value;
    m.close();
    load([{ path, language, text: t.value }], originalName ? path : "Pasted code");
  };
}
export function setupImport(load, watch) {
  for (const input of [$("#files"), $("#folder")]) {
    input.onchange = () => readSelection(input, load).catch((e) => notify(e.message, 6500));
  }
  $("#import").onclick = () => {
    const choices =
      option("folder", "Open folder", "folder-open", "Ctrl O") +
      option("watch", "Watch folder with Git", "folder-sync") +
      option("files", "Import files", "file-plus-2") +
      option("paste", "Paste code", "clipboard-paste", "Ctrl V") +
      option("restore", "Open workspace", "panels-top-left") +
      "<hr>" +
      option("sample", "Python example", "boxes") +
      option("mixed", "Multilingual example", "layers") +
      option("api-example", "API example", "network");
    popup(
      $("#import"),
      choices,
      (choice) => {
        if (choice === "paste") paste(load);
        else if (choice === "watch") watch();
        else if (choice === "sample") load(null, "storefront");
        else if (choice === "mixed") load(null, "marketplace", "mixed");
        else if (choice === "api-example")
          load(
            [
              {
                path: "client.ts",
                text: 'export async function products() {\n  const response = await fetch("/products");\n  return response.json();\n}\n',
              },
              {
                path: "routes.py",
                text: 'from flask import Flask\n\napp = Flask(__name__)\n\n@app.get("/products")\ndef products():\n    return db.execute("SELECT id, price FROM products").fetchall()\n\ndef subtotal(price, qty):\n    result = price * qty\n    return max(0, result)\n\ndef line_cost(amount, count):\n    value = amount * count\n    return max(0, value)\n',
              },
            ],
            "catalog",
          );
        else $("#" + choice).click();
      },
      true,
    );
  };
  document.addEventListener("paste", (e) => {
    if ($("dialog[open]") || e.target.closest("input, textarea")) return;
    const text = e.clipboardData.getData("text/plain");
    if (text) {
      e.preventDefault();
      paste(load, text);
    }
  });
}
