import { $, color, notify } from "./ui.js";
import { room, diagram, detail, button, choice } from "./surface.js";
import { geometry, bounds } from "./layout.js";
import { rank } from "./model.js";

export function tour(ctx, present = false) {
  const p = ctx.tab.project;
  const model = present ? ctx.graph : p.architecture;
  if (!model.nodes.length) return notify("Select a nonempty graph to begin.");
  const by = new Map(model.nodes.map((n) => [n.id, n])),
    out = new Map(),
    inc = new Map();
  for (const e of model.edges) {
    if (!out.has(e.source)) out.set(e.source, []);
    if (!inc.has(e.target)) inc.set(e.target, []);
    out.get(e.source).push(e);
    inc.get(e.target).push(e);
  }
  // Directed breadth-first stops. A disconnected component starts a fresh section.
  const ordered = [],
    seen = new Set(),
    starts = new Set();
  function visit(n) {
    if (!n || seen.has(n.id)) return;
    starts.add(n.id);
    seen.add(n.id);
    const queue = [n];
    for (const item of queue) {
      ordered.push(item);
      for (const { target } of out.get(item.id) || [])
        if (!seen.has(target)) {
          seen.add(target);
          queue.push(by.get(target));
        }
    }
  }
  if (present) visit(by.get(ctx.n?.id));
  const roots = model.nodes
    .filter((n) => !inc.has(n.id))
    .sort((a, b) => (out.get(b.id)?.length || 0) - (out.get(a.id)?.length || 0));
  visit(roots[0] || rank(model));
  for (const n of [...roots, ...model.nodes]) visit(n);
  const r = room(
    present ? "Presentation" : "Codebase tour",
    button("tour-prev", "", "arrow-left") +
      '<span id="counter"></span>' +
      button("tour-next", "Next", "arrow-right") +
      button("tour-open", "Inspect", "locate") +
      button("present", "Present", "maximize"),
  );
  r.body.innerHTML =
    '<div class="tour"><div class="chart"></div><aside><small></small><h2></h2><p></p><div class="sample"></div><div class="steps-to"></div></aside></div>';
  const box = $(".tour", r.body);
  let i = 0;
  function draw() {
    const n = ordered[i],
      incoming = inc.get(n.id) || [],
      outgoing = out.get(n.id) || [];
    const edges = [...new Set([...incoming, ...outgoing])].slice(0, 60);
    const ids = new Set([n.id, ...edges.flatMap((e) => [e.source, e.target])]);
    const jump = (node) => {
      i = ordered.findIndex((v) => v.id === node.id);
      draw();
    };
    $("#counter").textContent = `${i + 1} / ${ordered.length}`;
    $("#tour-next").disabled = i === ordered.length - 1;
    $("#tour-prev").disabled = i === 0;
    $("small", box).textContent = (starts.has(n.id) ? "Start · " : "") + n.kind;
    $("h2", box).textContent = n.label;
    const refs = n.references?.length || 0;
    const calls = outgoing.filter((e) => e.kind === "calls").map((e) => by.get(e.target).label);
    const names =
      calls.slice(0, 3).join(", ") +
      (calls.length > 3 ? " and " + (calls.length - 3) + " more" : "");
    const summary = calls.length
      ? "Calls " + names + ". "
      : !incoming.length
        ? "No incoming links in this view. "
        : "";
    $("p", box).textContent =
      summary +
      `${incoming.length} incoming · ${outgoing.length} outgoing${refs ? " · " + refs + " other references" : ""}`;
    const sample = $(".sample", box);
    sample.replaceChildren();
    if (n.file && p.sources[n.file] !== undefined) detail(sample, p, n);
    else sample.textContent = n.detail || n.meta || "";
    const links = $(".steps-to", box);
    links.replaceChildren();
    for (const e of edges) {
      const peer = by.get(e.source === n.id ? e.target : e.source);
      const b = document.createElement("button");
      b.textContent = (e.source === n.id ? "→ " : "← ") + (e.label || e.kind) + " · " + peer.label;
      b.onclick = () => jump(peer);
      links.append(b);
    }
    diagram(
      $(".chart", box),
      { nodes: [...ids].map((id) => by.get(id)), edges },
      { focus: n.id, pick: jump, mode: present ? ctx.view : "architecture" },
    );
    r.say(
      "← / →  Navigate · Select a neighbor to follow it · Esc  Close" +
        (incoming.length + outgoing.length > 60 ? " · First 60 links shown" : ""),
    );
  }
  r.on("tour-prev", () => {
    if (i > 0) {
      i--;
      draw();
    }
  });
  r.on("tour-next", () => {
    if (i < ordered.length - 1) {
      i++;
      draw();
    }
  });
  r.on("tour-open", () => {
    r.m.close();
    if (present) ctx.reveal(ordered[i].id);
    else ctx.jump(ordered[i]);
  });
  function toggle() {
    r.m.classList.toggle("present");
    $("#present").textContent = r.m.classList.contains("present") ? "Windowed" : "Present";
    draw();
  }
  r.on("present", toggle);
  r.body.tabIndex = 0;
  r.body.focus();
  r.m.onkeydown = (e) => {
    if (e.key === "ArrowLeft") $("#tour-prev").click();
    if (e.key === "ArrowRight") $("#tour-next").click();
  };
  if (present) toggle();
  else draw();
}

export function space(ctx) {
  if (!ctx.graph.nodes.length) return notify("Open a nonempty view.");
  const r = room(
    "3D view",
    button("spin", "Rotate", "rotate-3d") +
      button("home-space", "Reset", "scan") +
      button("inspect-space", "Inspect", "locate"),
  );
  r.body.innerHTML = '<canvas id="space" aria-label="Rotatable graph"></canvas>';
  const canvas = $("#space"),
    c = canvas.getContext("2d");
  const g = geometry(ctx.graph, ctx.view),
    b = bounds(g.nodes);
  const files = [...new Set(g.nodes.map((n) => n.file))];
  const max = Math.max(240, b.w, b.h);
  g.nodes.forEach((n, i) => {
    const layer = files.length === 1 ? i : files.indexOf(n.file);
    n.vec = [
      n.x - b.l - b.w / 2,
      n.y - b.t - b.h / 2,
      (layer / Math.max(1, (files.length === 1 ? g.nodes.length : files.length) - 1) - 0.5) *
        max *
        0.6,
    ];
  });
  let selected = ctx.n?.id,
    hover,
    spin = false,
    yaw = -0.42,
    pitch = 0.24,
    k = 1,
    x = 0,
    y = 0,
    drag,
    frame,
    depth = [];
  const fg = getComputedStyle(canvas).color,
    panel = getComputedStyle(r.m).backgroundColor;
  function draw() {
    const w = canvas.clientWidth,
      h = canvas.clientHeight,
      dpr = Math.min(devicePixelRatio, 2);
    if (!w || !h) return;
    if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
      canvas.width = Math.round(w * dpr);
      canvas.height = Math.round(h * dpr);
    }
    c.setTransform(dpr, 0, 0, dpr, 0, 0);
    c.clearRect(0, 0, w, h);
    const center = hover || selected,
      near = new Set([center]);
    for (const n of g.nodes) {
      const [u, v, z] = n.vec;
      const xx = u * Math.cos(yaw) + z * Math.sin(yaw),
        zz = z * Math.cos(yaw) - u * Math.sin(yaw);
      const yy = v * Math.cos(pitch) - zz * Math.sin(pitch);
      n.z = v * Math.sin(pitch) + zz * Math.cos(pitch);
      const f = (max * 1.7) / (max * 1.7 - n.z);
      const scale = (k * Math.min(w * 0.89, h * 1.09) * f) / max;
      n.sx = w / 2 + x + xx * scale;
      n.sy = h / 2 + y + yy * scale;
      n.r = (n.id === center ? 9 : g.nodes.length > 100 ? 3 : 5) * f;
    }
    for (const e of g.edges) {
      const { a, b } = e,
        hot = a.id === center || b.id === center;
      if (hot) {
        near.add(a.id);
        near.add(b.id);
      }
      c.globalAlpha = hot ? 0.8 : 0.17;
      c.lineWidth = hot ? 1.6 : 1;
      c.strokeStyle = hot ? color(a.kind) : fg;
      c.beginPath();
      c.moveTo(a.sx, a.sy);
      c.lineTo(b.sx, b.sy);
      c.stroke();
      if (hot) {
        const theta = Math.atan2(b.sy - a.sy, b.sx - a.sx);
        c.save();
        c.translate(b.sx, b.sy);
        c.rotate(theta);
        c.beginPath();
        c.moveTo(-b.r - 8, -4);
        c.lineTo(-b.r, 0);
        c.lineTo(-b.r - 8, 4);
        c.stroke();
        c.restore();
      }
    }
    depth = [...g.nodes].sort((a, b) => a.z - b.z);
    const labels = [];
    for (const n of depth) {
      const hot = near.has(n.id);
      c.globalAlpha = hot || !center ? 1 : 0.45;
      c.fillStyle = color(n.kind);
      c.beginPath();
      c.arc(n.sx, n.sy, n.r, 0, Math.PI * 2);
      c.fill();
      if (hot || g.nodes.length < 28 || k > 3) labels.push(n);
    }
    const occupied = [];
    labels.sort(
      (a, b) =>
        Number(b.id === center) - Number(a.id === center) ||
        Number(near.has(b.id)) - Number(near.has(a.id)) ||
        b.z - a.z,
    );
    for (const n of labels) {
      c.globalAlpha = near.has(n.id) || !center ? 1 : 0.52;
      c.font = "12px Jet, monospace";
      c.textBaseline = "middle";
      const text = n.label.slice(0, 32),
        width = c.measureText(text).width;
      const options = [
        [n.sx + n.r + 6, n.sy],
        [n.sx - width / 2, n.sy - n.r - 13],
        [n.sx - width / 2, n.sy + n.r + 13],
        [n.sx - n.r - width - 6, n.sy],
      ];
      const pt = options.find(
        ([x, y]) =>
          x >= 0 &&
          y >= 10 &&
          x + width < w &&
          y < h - 10 &&
          !occupied.some((b) => Math.abs(b.y - y) < 19 && b.x < x + width + 5 && b.right > x - 5),
      );
      if (!pt) continue;
      const [x, y] = pt;
      occupied.push({ x, y, right: x + width });
      c.fillStyle = panel;
      c.fillRect(x - 2, y - 9, width + 4, 18);
      c.fillStyle = fg;
      c.fillText(text, x, y);
    }
    $("#inspect-space").disabled = !selected;
    r.say(
      (g.index.get(center)?.label || "Graph") +
        " · Drag to orbit · Shift-drag to pan · Wheel to zoom · Depth by " +
        (files.length === 1 ? "node order" : "file"),
    );
  }
  const hit = (e) =>
    depth.findLast((n) => Math.hypot(n.sx - e.offsetX, n.sy - e.offsetY) < Math.max(n.r + 3, 10))
      ?.id;
  canvas.onpointerdown = (e) => {
    drag = [e.clientX, e.clientY, yaw, pitch, x, y];
    canvas.setPointerCapture(e.pointerId);
  };
  canvas.onpointermove = (e) => {
    if (drag) {
      const dx = e.clientX - drag[0],
        dy = e.clientY - drag[1];
      if (e.shiftKey) {
        x = drag[4] + dx;
        y = drag[5] + dy;
      } else {
        yaw = drag[2] + dx * 0.009;
        pitch = drag[3] + dy * 0.009;
      }
      hover = null;
    } else hover = hit(e);
    draw();
  };
  canvas.onpointerup = (e) => {
    if (drag && Math.hypot(drag[0] - e.clientX, drag[1] - e.clientY) < 4) selected = hit(e);
    drag = null;
    draw();
  };
  canvas.onpointerleave = () => {
    hover = null;
    draw();
  };
  canvas.onpointercancel = () => {
    drag = null;
  };
  canvas.onwheel = (e) => {
    e.preventDefault();
    k = Math.min(20, Math.max(0.1, k * Math.exp(-e.deltaY * 0.0015)));
    draw();
  };
  function animate() {
    if (!spin || !r.live()) return;
    yaw += 0.004;
    draw();
    frame = requestAnimationFrame(animate);
  }
  r.on("spin", () => {
    spin = !spin;
    $("#spin").textContent = spin ? "Pause" : "Rotate";
    cancelAnimationFrame(frame);
    animate();
  });
  r.on("inspect-space", () => {
    r.m.close();
    ctx.reveal(selected);
  });
  r.on("home-space", () => {
    k = 1;
    x = y = 0;
    yaw = -0.42;
    pitch = 0.24;
    draw();
  });
  const obs = new ResizeObserver(draw);
  obs.observe(canvas);
  r.m.addEventListener(
    "close",
    () => {
      obs.disconnect();
      cancelAnimationFrame(frame);
    },
    { once: true },
  );
  draw();
}
