// Build a portable diagram from what is on the canvas. Do not serialize D3
// data, hidden group members, project paths, inspector contents or source files.
const SVG = "http://www.w3.org/2000/svg";
const SANS = "Segoe UI,Arial,sans-serif";
const MONO = "Consolas,Menlo,monospace";
const measure = document.createElement("canvas").getContext("2d");

function element(parent, tag, attrs = {}, label) {
  const el = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
  if (label != null) el.textContent = label;
  parent?.append(el);
  return el;
}

function clean(value) {
  // XML 1.0 excludes most ASCII control characters even in text nodes.
  return String(value).replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\ufffe\uffff]/gu, "");
}

function label(parent, el, x, y, available, family) {
  const style = getComputedStyle(el);
  const size = parseFloat(style.fontSize);
  const text = clean(el.textContent).replace(/\s+/gu, " ");
  measure.font = `${size}px ${family}`;
  let shown = text;
  if (measure.measureText(text).width > available) {
    const chars = Array.from(text);
    let lo = 0,
      hi = chars.length;
    while (lo < hi) {
      const mid = Math.ceil((lo + hi) / 2);
      if (measure.measureText(chars.slice(0, mid).join("") + "…").width > available) hi = mid - 1;
      else lo = mid;
    }
    shown = chars.slice(0, lo).join("") + "…";
  }
  return element(
    parent,
    "text",
    { x, y, fill: style.color, "font-size": size, "font-family": family },
    shown,
  );
}

function addNode(parent, node, index, interactive, neutral) {
  const { x, y, w, h, compact } = node.__data__;
  const box = node.querySelector(".node-content");
  const style = getComputedStyle(box);
  const group = element(parent, "g", {
    class: "node",
    transform: `translate(${x - w / 2} ${y - h / 2})`,
  });
  if (interactive) {
    group.dataset.key = index;
    if (node.classList.contains("selected")) group.dataset.initial = "true";
    group.setAttribute("tabindex", "0");
    group.setAttribute("role", "button");
  }
  element(group, "rect", {
    class: "face",
    width: w,
    height: h,
    rx: parseFloat(style.borderRadius),
    fill: neutral?.backgroundColor ?? style.backgroundColor,
    stroke: neutral?.borderColor ?? style.borderColor,
    "stroke-width": Math.max(1, parseFloat(style.borderWidth)),
  });
  // Glyphs come from the bundled icon set. Replace HTML layout with pure
  // SVG shapes so the same file also works in image viewers and on canvas.
  const glyph = node.querySelector(".glyph svg");
  if (glyph) {
    const icon = glyph.cloneNode(true);
    const size = compact ? 17 : 19;
    icon.setAttribute("x", compact ? 13 : 16);
    icon.setAttribute("y", compact ? (h - size) / 2 : 15);
    icon.setAttribute("width", size);
    icon.setAttribute("height", size);
    icon.setAttribute("color", getComputedStyle(glyph).color);
    group.append(icon);
  }
  const sub = box.querySelector(".labels span");
  const left = compact ? 42 : 45;
  const primary = label(
    group,
    box.querySelector(".labels strong"),
    left,
    sub ? h / 2 - 3 : h / 2 + 5,
    w - left - 12,
    MONO,
  );
  if (sub) label(group, sub, left, h / 2 + 17, w - left - 12, SANS);
  if (interactive) group.setAttribute("aria-label", primary.textContent);
  const status = box.querySelector(".delta");
  if (status)
    element(group, "rect", {
      x: 0,
      y: 5,
      width: 3,
      height: h - 10,
      fill: getComputedStyle(status).color,
    });
  const flag = box.querySelector(".flag");
  if (flag)
    element(group, "path", {
      d: "M8,0h6v10l-3,-3l-3,3Z",
      fill: getComputedStyle(flag).backgroundColor,
    });
  const uncertainty = box.querySelector(".uncertain");
  if (uncertainty)
    element(group, "circle", {
      cx: w - 12,
      cy: 12,
      r: 3,
      fill: getComputedStyle(uncertainty).backgroundColor,
    });
  for (const port of node.querySelectorAll(".port")) {
    const paint = getComputedStyle(port);
    element(group, "circle", {
      cx: w / 2 + Number(port.getAttribute("cx")),
      cy: h / 2 + Number(port.getAttribute("cy")),
      r: 4,
      stroke: paint.stroke,
      fill: paint.fill,
      "stroke-width": paint.strokeWidth,
    });
  }
}

function snapshot(interactive) {
  const stage = document.querySelector("#stage");
  const world = stage.querySelector(".world");
  const nodes = Array.from(world.querySelectorAll(".node"));
  if (!nodes.length) throw Error("Show at least one node to export.");
  const keys = new Map(nodes.map((node, i) => [node.__data__.id, i]));
  const b = world.getBBox();
  const x = Math.floor(b.x) - 42,
    y = Math.floor(b.y) - 42;
  const width = Math.ceil(b.width) + 84,
    height = Math.ceil(b.height) + 84;
  const svg = element(null, "svg", {
    width,
    height,
    viewBox: [x, y, width, height].join(" "),
    "font-family": SANS,
  });
  const defs = element(svg, "defs");
  for (const marker of stage.querySelectorAll("defs marker")) defs.append(marker.cloneNode(true));
  const background = getComputedStyle(document.querySelector("#canvas")).backgroundColor;
  element(svg, "rect", { x, y, width, height, fill: background });
  const diagram = element(svg, "g", { id: "diagram" });
  // In HTML a new selection must replace the original highlight. Preserve
  // branch colors while removing marks specific to the initial selection.
  const neighbor =
    world.querySelector(".node.neighbor:not(.selected) .node-content") ||
    world.querySelector(".node:not(.selected) .node-content");
  const neutral = interactive && neighbor ? getComputedStyle(neighbor) : null;
  const normal = defs.querySelector("#arrow-normal path");

  for (const path of world.querySelectorAll(".wire .path")) {
    const edge = path.closest(".wire").__data__;
    const paint = getComputedStyle(path);
    const copy = element(diagram, "path", {
      class: "wire",
      d: path.getAttribute("d"),
      fill: "none",
      stroke: paint.stroke,
      "stroke-width": paint.strokeWidth,
      "stroke-dasharray": paint.strokeDasharray,
      opacity: paint.opacity,
      "marker-end": path.getAttribute("marker-end"),
    });
    if (interactive) {
      if (normal && /^url\(#arrow-(active|incoming)\)$/.test(copy.getAttribute("marker-end"))) {
        copy.setAttribute("marker-end", "url(#arrow-normal)");
        copy.setAttribute("stroke", normal.getAttribute("fill"));
      }
      copy.setAttribute("opacity", "1");
      copy.setAttribute("stroke-width", "1.5");
      copy.dataset.from = keys.get(edge.source);
      copy.dataset.to = keys.get(edge.target);
    }
  }
  for (const tag of world.querySelectorAll(".tag")) {
    const g = element(diagram, "g", { transform: tag.getAttribute("transform") });
    const rect = tag.querySelector("rect"),
      shape = getComputedStyle(rect);
    const box = rect.cloneNode(false);
    box.setAttribute("stroke", shape.stroke);
    box.setAttribute("fill", shape.fill);
    g.append(box);
    const text = tag.querySelector("text"),
      paint = getComputedStyle(text);
    element(
      g,
      "text",
      {
        "text-anchor": "middle",
        dy: "0.35em",
        fill: paint.fill,
        "font-size": paint.fontSize,
        "font-weight": paint.fontWeight,
      },
      clean(text.textContent),
    );
    if (interactive) {
      g.classList.add("tag");
      g.dataset.from = keys.get(tag.__data__.source);
      g.dataset.to = keys.get(tag.__data__.target);
    }
  }
  nodes.forEach((node, i) => addNode(diagram, node, i, interactive, neutral));
  return { svg, width, height, background };
}

function serialize(svg) {
  return new XMLSerializer().serializeToString(svg);
}

async function rasterize({ svg, width, height }) {
  // Keep a predictable memory budget even for huge projects. SVG and HTML
  // preserve the full vector diagram and have no bitmap dimension limit.
  const scale = Math.min(2.5, 8192 / width, 8192 / height, Math.sqrt(16000000 / (width * height)));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  svg.setAttribute("width", canvas.width);
  svg.setAttribute("height", canvas.height);
  svg.setAttribute("preserveAspectRatio", "none");
  const url = URL.createObjectURL(new Blob([serialize(svg)], { type: "image/svg+xml" }));
  try {
    const image = new Image();
    image.src = url;
    await image.decode();
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return canvas;
  } finally {
    URL.revokeObjectURL(url);
  }
}

function encodeCanvas(canvas, type) {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(Error("Image conversion failed. Try SVG instead."))),
      type,
      0.97,
    );
  });
}

// Single-page PDF with a high resolution image. Offsets are byte lengths,
// including the binary stream, and all PDF control strings are ASCII.
async function pdf(canvas) {
  const image = await encodeCanvas(canvas, "image/jpeg");
  const scale = 842 / Math.max(canvas.width, canvas.height);
  const w = (canvas.width * scale).toFixed(2),
    h = (canvas.height * scale).toFixed(2);
  const draw = `q ${w} 0 0 ${h} 0 0 cm /Map Do Q\n`;
  const parts = [],
    offsets = [];
  let position = 0;
  function append(part) {
    parts.push(part);
    position += typeof part === "string" ? part.length : part.size;
  }
  function object(...chunks) {
    offsets.push(position);
    append(`${offsets.length} 0 obj\n`);
    for (const chunk of chunks) append(chunk);
    append("\nendobj\n");
  }
  append("%PDF-1.4\n");
  object("<< /Type /Catalog /Pages 2 0 R >>");
  object("<< /Type /Pages /Kids [3 0 R] /Count 1 >>");
  object(
    `<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${w} ${h}] /Resources << /XObject << /Map 4 0 R >> >> /Contents 5 0 R >>`,
  );
  object(
    `<< /Type /XObject /Subtype /Image /Width ${canvas.width} /Height ${canvas.height} /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode /Length ${image.size} >>\nstream\n`,
    image,
    "\nendstream",
  );
  object(`<< /Length ${draw.length} >>\nstream\n${draw}endstream`);
  const start = position;
  const size = offsets.length + 1;
  append(`xref\n0 ${size}\n0000000000 65535 f \n`);
  for (const offset of offsets) append(String(offset).padStart(10, "0") + " 00000 n \n");
  append(`trailer\n<< /Size ${size} /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`);
  return new Blob(parts, { type: "application/pdf" });
}

// The downloaded viewer has no dependencies. Keep all data out of the script
// context. Only the text and geometry of the portable SVG travel with it.
function viewer() {
  const canvas = document.querySelector("main>svg");
  const nodes = canvas.querySelectorAll(".node");
  const links = canvas.querySelectorAll(".wire,.tag");
  const status = document.querySelector("output");
  const home = canvas.getAttribute("viewBox");
  const width = canvas.viewBox.baseVal.width;
  let drag;
  function select(node) {
    const key = node?.dataset.key;
    const near = new Set([key]);
    let incoming = 0,
      outgoing = 0;
    for (const link of links) {
      const { from, to } = link.dataset;
      const connected = from === key || to === key;
      link.classList.toggle("muted", !!node && !connected);
      if (connected) {
        near.add(from);
        near.add(to);
        if (link.classList.contains("wire")) {
          if (from === key) outgoing++;
          if (to === key) incoming++;
        }
      }
    }
    for (const entry of nodes) {
      entry.classList.toggle("muted", !!node && !near.has(entry.dataset.key));
      entry.setAttribute("aria-pressed", String(entry === node));
    }
    status.textContent = node
      ? `${node.getAttribute("aria-label")}   ·   ${incoming} in   ·   ${outgoing} out`
      : "Drag to pan   ·   Scroll to zoom   ·   Click a node to trace links";
  }
  function zoom(ratio, point) {
    const b = canvas.viewBox.baseVal;
    const step = Math.max(width / 128, Math.min(width * 4, b.width * ratio)) / b.width;
    const x = point?.x ?? b.x + b.width / 2,
      y = point?.y ?? b.y + b.height / 2;
    canvas.setAttribute(
      "viewBox",
      [x + (b.x - x) * step, y + (b.y - y) * step, b.width * step, b.height * step].join(" "),
    );
  }
  canvas.addEventListener(
    "wheel",
    (e) => {
      e.preventDefault();
      const p = new DOMPoint(e.clientX, e.clientY).matrixTransform(canvas.getScreenCTM().inverse());
      zoom(e.deltaY > 0 ? 1.15 : 1 / 1.15, p);
    },
    { passive: false },
  );
  canvas.onpointerdown = (e) => {
    if (e.button || !e.isPrimary) return;
    drag = {
      x: e.clientX,
      y: e.clientY,
      node: e.target.closest(".node"),
      scale: canvas.getScreenCTM().a,
      moved: false,
    };
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (!drag || !e.isPrimary) return;
    const dx = e.clientX - drag.x,
      dy = e.clientY - drag.y;
    if (!drag.moved && Math.hypot(dx, dy) < 3) return;
    const b = canvas.viewBox.baseVal;
    b.x -= dx / drag.scale;
    b.y -= dy / drag.scale;
    Object.assign(drag, { x: e.clientX, y: e.clientY, moved: true });
  };
  canvas.onpointerup = (e) => {
    if (!e.isPrimary) return;
    if (drag && !drag.moved) select(drag.node);
    drag = null;
  };
  canvas.onlostpointercapture = () => {
    drag = null;
  };
  document.querySelector("#fit").onclick = () => canvas.setAttribute("viewBox", home);
  document.querySelector("#plus").onclick = () => zoom(0.8);
  document.querySelector("#minus").onclick = () => zoom(1.25);
  document.onkeydown = (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "Escape") select(null);
    if (e.key === "f") canvas.setAttribute("viewBox", home);
    if (["+", "="].includes(e.key)) zoom(0.8);
    if (e.key === "-") zoom(1.25);
    if (e.target.matches(".node") && ["Enter", " "].includes(e.key)) {
      e.preventDefault();
      select(e.target);
    }
  };
  select(canvas.querySelector("[data-initial]"));
}

function html({ svg, background }, title) {
  const nonce = Array.from(crypto.getRandomValues(new Uint8Array(16)), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
  const label = document.createElement("span");
  label.textContent = title;
  const fg = getComputedStyle(document.body).color;
  const selected = document.querySelector("#stage .node.selected .node-content");
  const accent = selected ? getComputedStyle(selected).borderColor : "#80adf2";
  return new Blob(
    [
      `<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'; base-uri 'none'; form-action 'none'">
<title>${label.innerHTML}</title>
<style nonce="${nonce}">
body{margin:0;background:${background};color:${fg};font:14px ${SANS};height:100dvh;display:flex;flex-direction:column}
header{display:flex;gap:10px;align-items:center;padding:10px 16px;border-bottom:1px solid #8885}
strong,output{white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
output{font-size:12px;opacity:.8;margin:0 auto}
button{font:inherit;color:inherit;background:none;border:none;border-radius:4px;cursor:pointer;padding:6px 10px}
button:hover{background:#8883}
main{min-height:0;flex:1}
main>svg{width:100%;height:100%;display:block;user-select:none;cursor:grab;touch-action:none}
main>svg:active{cursor:grabbing}
.node{cursor:pointer;outline:none}
.node[aria-pressed="true"] .face,.node:focus-visible .face,.node:hover .face{stroke:${accent};stroke-width:3}
main>svg:has(.node[aria-pressed="true"]) .wire:not(.muted){stroke-width:2.5}
.muted{opacity:.24}
@media(max-width:700px){header{flex-wrap:wrap;gap:4px}strong{flex:1}output{order:1;width:100%}}
</style></head>
<body><header><strong>${label.innerHTML}</strong><output></output>
<button id="minus" aria-label="Zoom out">−</button><button id="plus" aria-label="Zoom in">+</button>
<button id="fit">Fit</button></header><main>${serialize(svg)}</main>
<script nonce="${nonce}">(${viewer.toString()})();</script></body></html>`,
    ],
    { type: "text/html;charset=utf-8" },
  );
}

function download(file, name) {
  const a = document.createElement("a");
  const url = URL.createObjectURL(file);
  a.download = name;
  a.href = url;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 30000);
}

export async function exportGraph(format, title, graph, view) {
  if (!graph?.nodes.length) throw Error("Show at least one node to export.");
  if (!["svg", "html", "pdf", "png"].includes(format)) throw Error("Unknown export format.");
  const name = clean(title || "Code Atlas");
  const mode =
    {
      architecture: "Architecture",
      flow: "Flow",
      data: "Data Flow",
      project: "Project",
      syntax: "Syntax",
      packages: "Dependencies",
      changes: "Changes",
    }[view] || "Graph";
  const stem = name
    .replace(/[\\/:*?"<>|]/g, "-")
    .trim()
    .slice(0, 100);
  const map = snapshot(format === "html");
  let file;
  if (format === "html") file = html(map, name + " · " + mode);
  else if (format === "svg") file = new Blob([serialize(map.svg)], { type: "image/svg+xml" });
  else {
    const canvas = await rasterize(map);
    file = format === "pdf" ? await pdf(canvas) : await encodeCanvas(canvas, "image/png");
  }
  download(file, stem + " - " + mode + "." + format);
}
