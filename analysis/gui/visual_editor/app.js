/* SC2 Visual Editor — vanilla JS, no build step. */
(() => {
  "use strict";
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));
  const state = {
    info: null,
    preview: null,
    previewUrl: "",
    zoom: 1,
    panX: 0,
    panY: 0,
    tool: "select",
    selected: null,
    selectedTrigger: null,
    objectDrag: null,
    dragGhost: null,
    hover: null,
    painting: false,
    dragging: false,
    dragStart: null,
    brush: { radius: 2, delta: 0.25, flags: 0, layer: 0, texture: 0 },
    show: { terrain: true, units: true, doodads: true, points: true, regions: true },
    place: { kind: "ObjectUnit", type: "Marine", player: 1 },
    job: null,
    jobTimer: null,
    theme: localStorage.getItem("sc2ve-theme") || "dark",
  };

  const canvas = $("#canvas");
  const ctx = canvas.getContext("2d");
  const imageEl = new Image();

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }

  async function api(path, body, method = "POST") {
    const opts = { method, headers: { "Content-Type": "application/json" } };
    if (body !== undefined) opts.body = JSON.stringify(body);
    const res = await fetch(path, opts);
    let data;
    try { data = await res.json(); } catch (e) { data = { message: await res.text() }; }
    if (!res.ok) throw new Error(data.message || data.error || res.statusText);
    return data;
  }

  function toast(message, isError = false) {
    const el = $("#toast");
    el.textContent = message;
    el.style.borderColor = isError ? "var(--error)" : "var(--accent)";
    el.classList.remove("hidden");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => el.classList.add("hidden"), isError ? 6500 : 3500);
  }

  function applyTheme() {
    document.documentElement.dataset.theme = state.theme;
    $("#themeBtn").textContent = state.theme === "dark" ? "Light" : "Dark";
  }

  function mapWidth() { return state.info?.grid?.width || state.info?.terrain?.width || 1; }
  function mapHeight() { return state.info?.grid?.height || state.info?.terrain?.height || 1; }

  function fitScale() {
    const pad = 18;
    return Math.min((canvas.clientWidth - pad) / mapWidth(),
                    (canvas.clientHeight - pad) / mapHeight());
  }

  function transform() {
    const scale = fitScale() * state.zoom;
    return {
      scale,
      ox: (canvas.clientWidth - mapWidth() * scale) / 2 + state.panX,
      oy: (canvas.clientHeight - mapHeight() * scale) / 2 + state.panY,
    };
  }

  function mapToScreen(x, y) {
    const t = transform();
    return { x: t.ox + x * t.scale, y: t.oy + (mapHeight() - y) * t.scale };
  }

  function screenToMap(x, y) {
    const t = transform();
    return {
      x: (x - t.ox) / t.scale,
      y: mapHeight() - (y - t.oy) / t.scale,
    };
  }

  function resizeCanvas() {
    const dpr = window.devicePixelRatio || 1;
    const w = canvas.clientWidth, h = canvas.clientHeight;
    if (!w || !h) return;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    draw();
  }

  function draw() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    $("#statusZoom").textContent = `${Math.round(state.zoom * 100)}%`;
    ctx.clearRect(0, 0, w, h);
    if (!state.info) return;
    const t = transform();
    if (state.preview && state.show.terrain) {
      ctx.drawImage(state.preview, t.ox, t.oy,
                    mapWidth() * t.scale, mapHeight() * t.scale);
    } else {
      ctx.fillStyle = "#1b232d";
      ctx.fillRect(t.ox, t.oy, mapWidth() * t.scale, mapHeight() * t.scale);
    }
    drawGrid(t);
    if (state.show.regions) drawRegions(t);
    drawObjects(t);
    drawSelection(t);
    drawBrush(t);
  }

  function drawGrid(t) {
    if (t.scale < 2.2) return;
    ctx.save();
    ctx.strokeStyle = "rgba(150,190,220,.10)";
    ctx.lineWidth = 1;
    const step = t.scale > 8 ? 1 : 8;
    for (let x = 0; x <= mapWidth(); x += step) {
      const sx = t.ox + x * t.scale;
      ctx.beginPath(); ctx.moveTo(sx, t.oy); ctx.lineTo(sx, t.oy + mapHeight() * t.scale); ctx.stroke();
    }
    for (let y = 0; y <= mapHeight(); y += step) {
      const sy = t.oy + y * t.scale;
      ctx.beginPath(); ctx.moveTo(t.ox, sy); ctx.lineTo(t.ox + mapWidth() * t.scale, sy); ctx.stroke();
    }
    ctx.restore();
  }

  function drawObjects(t) {
    if (!state.info) return;
    for (const item of state.info.objects || []) {
      if (item.x == null) continue;
      if (item.kind === "ObjectUnit" && !state.show.units) continue;
      if (item.kind === "ObjectDoodad" && !state.show.doodads) continue;
      if (item.kind === "ObjectPoint" && !state.show.points) continue;
      let px = item.x, py = item.y;
      if (state.dragGhost?.id === item.id) { px = state.dragGhost.x; py = state.dragGhost.y; }
      const p = mapToScreen(px, py);
      let color = "#f0f0f0";
      let radius = 3;
      if (item.kind === "ObjectUnit") {
        const player = Number(item.player || 0);
        const palette = ["#f0f0f0", "#dc463c", "#4682dc", "#50be78", "#dcc346", "#b464dc", "#e6823c", "#5ad2d2"];
        color = palette[player % palette.length];
        radius = 4;
      } else if (item.kind === "ObjectDoodad") {
        color = "#a07850";
        radius = 2.5;
      } else if (item.type === "StartLoc") {
        color = "#62cdeb";
        radius = 5;
      }
      ctx.save();
      ctx.fillStyle = color;
      ctx.strokeStyle = "rgba(0,0,0,.55)";
      ctx.lineWidth = 1;
      if (item.kind === "ObjectPoint") {
        ctx.beginPath();
        ctx.moveTo(p.x, p.y - radius); ctx.lineTo(p.x + radius, p.y);
        ctx.lineTo(p.x, p.y + radius); ctx.lineTo(p.x - radius, p.y);
        ctx.closePath(); ctx.fill(); ctx.stroke();
      } else {
        ctx.beginPath(); ctx.arc(p.x, p.y, radius, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      }
      if (state.selected?.kind === item.kind && state.selected?.id === item.id) {
        ctx.strokeStyle = "#62cdeb"; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(p.x, p.y, radius + 4, 0, Math.PI * 2); ctx.stroke();
      }
      ctx.restore();
    }
  }

  function drawRegions(t) {
    for (const region of state.info.regions || []) {
      const center = (region.values?.center || "").split(",").map(Number);
      const radius = Number(region.values?.radius || 0);
      if (center.length < 2 || !Number.isFinite(center[0]) || !Number.isFinite(radius)) continue;
      const p = mapToScreen(center[0], center[1]);
      ctx.save();
      ctx.strokeStyle = "rgba(98,205,235,.75)";
      ctx.fillStyle = "rgba(98,205,235,.06)";
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.arc(p.x, p.y, Math.max(4, radius * t.scale), 0, Math.PI * 2);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = "rgba(98,205,235,.9)";
      ctx.font = "11px Segoe UI";
      ctx.fillText(region.name || `Region ${region.id}`, p.x + 4, p.y - 4);
      ctx.restore();
    }
  }

  function drawSelection(t) {
    if (!state.selected) return;
    if (state.selected.kind === "Object") {
      const item = (state.info.objects || []).find((o) => o.id === state.selected.id);
      if (!item || item.x == null) return;
      const p = mapToScreen(item.x, item.y);
      ctx.save(); ctx.strokeStyle = "#62cdeb"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(p.x, p.y, 9, 0, Math.PI * 2); ctx.stroke(); ctx.restore();
    }
  }

  function drawBrush(t) {
    if (!state.hover || !["height", "flags", "texture"].includes(state.tool)) return;
    const p = mapToScreen(state.hover.x, state.hover.y);
    const radius = state.brush.radius * t.scale;
    ctx.save();
    ctx.strokeStyle = "rgba(98,205,235,.9)";
    ctx.fillStyle = "rgba(98,205,235,.10)";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(p.x, p.y, Math.max(2, radius), 0, Math.PI * 2);
    ctx.fill(); ctx.stroke(); ctx.restore();
  }

  function scheduleDraw() {
    if (scheduleDraw._pending) return;
    scheduleDraw._pending = true;
    requestAnimationFrame(() => { scheduleDraw._pending = false; draw(); });
  }

  function loadPreview(url) {
    const img = new Image();
    img.onload = () => { state.preview = img; scheduleDraw(); };
    img.onerror = () => { state.preview = null; scheduleDraw(); };
    img.src = url || `/api/preview.png?rev=${state.info?.revision || 0}`;
  }

  function updateSummary() {
    const info = state.info;
    if (!info) {
      $("#mapSummary").textContent = "Open a map to begin.";
      $("#topStatus").textContent = "No map open";
      $("#statusMap").textContent = "No map";
      return;
    }
    const t = info.terrain || {};
    const v = info.validation || {};
    $("#mapSummary").innerHTML = `
      <div><strong>${escapeHtml(info.map?.name || info.source.split(/[\\/]/).pop())}</strong></div>
      <div class="muted">${t.width}×${t.height} vertices · ${t.tileSet || "?"}</div>
      <div class="muted">${(info.objects || []).length} objects · ${(info.regions || []).length} regions · ${(info.triggers || []).length} triggers</div>
      <div class="muted">${t.cliffCount || 0} cliff cells · ${(info.members || []).length} members</div>`;
    $("#topStatus").textContent = info.current;
    $("#statusMap").textContent = `${t.width}×${t.height} · ${t.tileSet || ""}`;
    $("#statusDirty").textContent = info.history?.index > 0 ? `${info.history.index} edits` : "clean";
    $("#empty").classList.add("hidden");
    $("#undoBtn").disabled = !info.history?.canUndo;
    $("#redoBtn").disabled = !info.history?.canRedo;
    const checks = [
      ["attributes", "Attributes"], ["bet", "BET"], ["het", "HET"],
      ["header_md5", "Header MD5"], ["mapscript", "MapScript"],
      ["triggers", "Triggers"], ["objects", "Objects"],
    ];
    const good = new Set(["ok", "not-present", "custom", "unknown"]);
    const issues = checks.filter(([key]) => v[key] && !good.has(v[key]));
    $("#problems").innerHTML = issues.length
      ? issues.map(([key, label]) => `<div class="error">${label}: ${escapeHtml(v[key])}</div>`).join("")
      : `<div class="ok">Structure checks: ${checks.map(([key, label]) => `${label} ${v[key] || "?"}`).join(" · ")}</div>`;
  }

  function updateHistory() {
    const hist = state.info?.history;
    if (!hist) { $("#historyList").textContent = "No history."; return; }
    $("#historyList").innerHTML = hist.entries.map((entry, i) => `
      <button class="${i === hist.index ? "selected" : ""}" data-history="${i}">
        ${i === hist.index ? "● " : ""}${escapeHtml(entry.label)}
        <span class="muted"> ${entry.time}</span>
      </button>`).join("");
    $$("#historyList [data-history]").forEach((btn) => {
      btn.onclick = () => jumpHistory(Number(btn.dataset.history));
    });
  }

  function updateTriggers() {
    const triggers = state.info?.triggers || [];
    $("#triggerList").innerHTML = triggers.length
      ? triggers.map((tr) => `<button data-trigger="${escapeHtml(tr.id)}">
          ${escapeHtml(tr.name || tr.id)}
          <span class="tag">${(tr.actions || []).length}A</span>
        </button>`).join("")
      : "No triggers.";
    $$("#triggerList [data-trigger]").forEach((btn) => {
      btn.onclick = () => {
        state.selectedTrigger = triggers.find((t) => t.id === btn.dataset.trigger);
        state.selected = null;
        updateInspector();
        $$("#triggerList button").forEach((b) => b.classList.toggle("selected", b === btn));
      };
    });
  }

  function field(label, value) {
    return `<div class="field"><span>${escapeHtml(label)}</span><div>${escapeHtml(value)}</div></div>`;
  }

  function inputField(label, id, value, type = "text") {
    return `<label class="field"><span>${escapeHtml(label)}</span>
      <input id="${id}" type="${type}" value="${escapeHtml(value)}"></label>`;
  }

  function updateInspector() {
    const el = $("#inspector");
    if (state.selectedTrigger) {
      const tr = state.selectedTrigger;
      el.innerHTML = `<div class="tag">Trigger</div>
        ${field("Name", tr.name || tr.id)}
        ${field("Id", tr.id)}
        ${field("Events", (tr.events || []).join(", "))}
        ${field("Conditions", (tr.conditions || []).join(", "))}
        ${field("Actions", (tr.actions || []).join(", "))}
        <div class="hint">Triggers are read-only in this view; use <code>trigger-plan</code> for edits.</div>`;
      return;
    }
    if (state.selected) {
      const item = (state.info.objects || []).find((o) => o.id === state.selected.id);
      if (item) {
        el.innerHTML = `<div class="tag">${escapeHtml(item.kind)}</div>
          ${field("Type", item.type || "")}
          ${field("Id", item.id || "")}
          ${field("Position", `${item.x?.toFixed?.(1) ?? "?"}, ${item.y?.toFixed?.(1) ?? "?"}, ${item.z ?? 0}`)}
          ${field("Player", item.player ?? "—")}
          ${field("Rotation", item.rotation ?? "—")}
          <div class="actions">
            <button id="deleteObject">Delete</button>
            <button id="frameObject">Frame</button>
          </div>`;
        $("#deleteObject").onclick = () => deleteObject(item.id);
        $("#frameObject").onclick = () => {
          state.zoom = Math.max(state.zoom, 2);
          state.panX = -(item.x - mapWidth() / 2) * fitScale() * state.zoom;
          state.panY = (item.y - mapHeight() / 2) * fitScale() * state.zoom;
          scheduleDraw();
        };
        return;
      }
    }
    let html = `<div class="tag">Tool: ${escapeHtml(state.tool)}</div>`;
    if (state.tool === "height") {
      html += inputField("Radius (vertices)", "brushRadius", state.brush.radius, "number");
      html += inputField("Delta (world units)", "brushDelta", state.brush.delta, "number");
      html += `<div class="hint">Drag on the map and release to apply one height stroke.</div>`;
    } else if (state.tool === "flags") {
      html += inputField("Radius (cells)", "brushRadius", state.brush.radius, "number");
      html += inputField("Flags (0–255)", "brushFlags", state.brush.flags, "number");
    } else if (state.tool === "texture") {
      html += inputField("Radius (cells)", "brushRadius", state.brush.radius, "number");
      html += inputField("Layer (0–7)", "brushLayer", state.brush.layer, "number");
      html += inputField("Texture index", "brushTexture", state.brush.texture, "number");
    } else if (state.tool === "region") {
      html += inputField("Radius", "brushRadius", state.brush.radius, "number");
      html += `<div class="hint">Click the map to create a circular region.</div>`;
    } else if (["unit", "doodad", "point"].includes(state.tool)) {
      const kind = state.tool === "unit" ? "ObjectUnit" : state.tool === "doodad" ? "ObjectDoodad" : "ObjectPoint";
      state.place.kind = kind;
      html += inputField("Type", "placeType", state.place.type);
      if (kind === "ObjectUnit") html += inputField("Player", "placePlayer", state.place.player, "number");
      html += `<div class="hint">Click the map to place. ${kind === "ObjectPoint" ? "Point type is usually StartLoc." : ""}</div>`;
    } else {
      html += `<div class="hint">Click an object to inspect; drag empty space with right mouse to pan; wheel to zoom.</div>`;
    }
    el.innerHTML = html;
    const bind = (id, key, parser = Number) => {
      const node = document.getElementById(id);
      if (node) node.oninput = () => { state.brush[key] = parser(node.value); };
    };
    bind("brushRadius", "radius");
    bind("brushDelta", "delta", Number);
    bind("brushFlags", "flags");
    bind("brushLayer", "layer");
    bind("brushTexture", "texture");
    const placeType = document.getElementById("placeType");
    if (placeType) placeType.oninput = () => { state.place.type = placeType.value; };
    const placePlayer = document.getElementById("placePlayer");
    if (placePlayer) placePlayer.oninput = () => { state.place.player = Number(placePlayer.value); };
  }

  function setInfo(info) {
    state.info = info;
    updateSummary();
    updateHistory();
    updateTriggers();
    updateInspector();
    loadPreview(info.previewUrl);
    scheduleDraw();
  }

  async function refreshInfo() {
    try {
      const info = await api("/api/info", undefined, "GET");
      setInfo(info);
    } catch (e) {
      // Service starts with a default map; only show the empty state if it truly has none.
      $("#empty").classList.remove("hidden");
    }
  }

  async function openMap(path) {
    try {
      const info = await api("/api/open", { path });
      state.selected = null;
      state.selectedTrigger = null;
      state.zoom = 1; state.panX = 0; state.panY = 0;
      setInfo(info);
      $("#empty").classList.add("hidden");
      toast(`Opened ${info.source}`);
    } catch (e) { toast(e.message, true); }
  }

  async function applyTerrain(payload) {
    try {
      const info = await api("/api/terrain", payload);
      setInfo(info);
      toast(`${payload.op} applied`);
    } catch (e) { toast(e.message, true); }
  }

  async function placeObject() {
    try {
      const point = state.hover || { x: 0, y: 0 };
      const type = state.tool === "point" ? "StartLoc" : state.place.type;
      const kind = state.tool === "point" ? "ObjectPoint" : state.place.kind;
      const info = await api("/api/object", {
        action: "place", kind, type,
        x: point.x.toFixed(2), y: point.y.toFixed(2),
        z: heightAt(point.x, point.y).toFixed(2),
        player: kind === "ObjectUnit" ? state.place.player : undefined,
      });
      setInfo(info);
      toast(`${type} placed`);
    } catch (e) { toast(e.message, true); }
  }

  async function createRegion() {
    try {
      const point = state.hover || { x: 0, y: 0 };
      const count = (state.info?.regions || []).length + 1;
      const info = await api("/api/region", {
        action: "create", name: `Region ${count}`,
        x: point.x.toFixed(2), y: point.y.toFixed(2),
        radius: Number(state.brush.radius || 4),
      });
      setInfo(info);
      toast("Region created");
    } catch (e) { toast(e.message, true); }
  }

  async function deleteObject(id) {
    if (!confirm(`Delete object ${id}?`)) return;
    try {
      const info = await api("/api/object", { action: "delete", id });
      state.selected = null;
      setInfo(info);
      toast("Object deleted");
    } catch (e) { toast(e.message, true); }
  }

  async function jumpHistory(index) {
    try {
      const info = await api("/api/jump", { index });
      state.selected = null; state.selectedTrigger = null;
      setInfo(info);
    } catch (e) { toast(e.message, true); }
  }

  function heightAt(x, y) {
    const grid = state.info?.grid;
    if (!grid) return 0;
    const ix = Math.max(0, Math.min(grid.width - 1, Math.round(x)));
    const iy = Math.max(0, Math.min(grid.height - 1, Math.round(y)));
    return grid.heights[iy * grid.width + ix] ?? 0;
  }

  function flagsAt(x, y) {
    const grid = state.info?.grid;
    if (!grid) return 0;
    const ix = Math.max(0, Math.min(grid.cellWidth - 1, Math.floor(x)));
    const iy = Math.max(0, Math.min(grid.cellHeight - 1, Math.floor(y)));
    return grid.flags[iy * grid.cellWidth + ix] ?? 0;
  }

  function canvasPoint(ev) {
    const rect = canvas.getBoundingClientRect();
    return { x: ev.clientX - rect.left, y: ev.clientY - rect.top };
  }

  function updateCursor(ev) {
    if (!state.info) return;
    const sp = canvasPoint(ev);
    const mp = screenToMap(sp.x, sp.y);
    state.hover = {
      x: Math.max(0, Math.min(mapWidth(), mp.x)),
      y: Math.max(0, Math.min(mapHeight(), mp.y)),
      screenX: sp.x, screenY: sp.y,
    };
    if (state.tool === "height") {
      $("#statusCursor").textContent =
        `x ${mp.x.toFixed(1)} y ${mp.y.toFixed(1)} · h ${heightAt(mp.x, mp.y).toFixed(2)}`;
    } else if (state.tool === "flags") {
      $("#statusCursor").textContent =
        `cell ${Math.floor(mp.x)},${Math.floor(mp.y)} · flags ${flagsAt(mp.x, mp.y)}`;
    } else {
      $("#statusCursor").textContent = `x ${mp.x.toFixed(1)} y ${mp.y.toFixed(1)}`;
    }
    scheduleDraw();
  }

  function findObject(sp) {
    let best = null;
    let bestDist = 10 * 10;
    for (const item of state.info?.objects || []) {
      if (item.x == null) continue;
      if (item.kind === "ObjectUnit" && !state.show.units) continue;
      if (item.kind === "ObjectDoodad" && !state.show.doodads) continue;
      if (item.kind === "ObjectPoint" && !state.show.points) continue;
      const p = mapToScreen(item.x, item.y);
      const d = (p.x - sp.x) ** 2 + (p.y - sp.y) ** 2;
      if (d < bestDist) { best = item; bestDist = d; }
    }
    return best;
  }

  function bindCanvas() {
    canvas.addEventListener("contextmenu", (e) => e.preventDefault());
    canvas.addEventListener("mousedown", (ev) => {
      if (!state.info) return;
      const sp = canvasPoint(ev);
      if (ev.button === 2 || ev.button === 1 || ev.getModifierState("Space")) {
        state.dragging = true;
        state.dragStart = { x: ev.clientX, y: ev.clientY, panX: state.panX, panY: state.panY };
        return;
      }
      if (ev.button !== 0) return;
      if (state.tool === "select") {
        const item = findObject(sp);
        state.selected = item ? { kind: "Object", id: item.id } : null;
        state.selectedTrigger = null;
        state.objectDrag = item ? { id: item.id, startX: sp.x, startY: sp.y, moved: false } : null;
        state.dragGhost = null;
        updateInspector(); scheduleDraw();
        return;
      }
      if (["unit", "doodad", "point"].includes(state.tool)) {
        updateCursor(ev);
        placeObject();
        return;
      }
      if (state.tool === "region") {
        updateCursor(ev);
        createRegion();
        return;
      }
      state.painting = true;
      updateCursor(ev);
    });
    canvas.addEventListener("mousemove", (ev) => {
      if (state.dragging && state.dragStart) {
        state.panX = state.dragStart.panX + (ev.clientX - state.dragStart.x);
        state.panY = state.dragStart.panY + (ev.clientY - state.dragStart.y);
        scheduleDraw();
      }
      if (state.objectDrag && (ev.buttons & 1)) {
        const sp = canvasPoint(ev);
        const mp = screenToMap(sp.x, sp.y);
        state.objectDrag.moved = Math.abs(sp.x - state.objectDrag.startX) + Math.abs(sp.y - state.objectDrag.startY) > 3;
        if (state.objectDrag.moved) {
          state.dragGhost = { id: state.objectDrag.id, x: mp.x, y: mp.y };
          scheduleDraw();
        }
      }
      updateCursor(ev);
    });
    canvas.addEventListener("mouseup", (ev) => {
      if (state.dragging) { state.dragging = false; state.dragStart = null; return; }
      if (state.objectDrag) {
        const drag = state.objectDrag;
        state.objectDrag = null;
        state.dragGhost = null;
        if (drag.moved && state.hover) {
          api("/api/object", {
            action: "move", id: drag.id,
            x: state.hover.x.toFixed(2), y: state.hover.y.toFixed(2),
            z: heightAt(state.hover.x, state.hover.y).toFixed(2),
          }).then((info) => { setInfo(info); toast("Object moved"); })
            .catch((e) => toast(e.message, true));
        } else {
          scheduleDraw();
        }
        return;
      }
      if (!state.painting || !state.info) return;
      state.painting = false;
      const mp = state.hover;
      if (!mp) return;
      if (state.tool === "height") {
        applyTerrain({ op: "height", x: Math.round(mp.x), y: Math.round(mp.y),
                       radius: state.brush.radius, delta: state.brush.delta });
      } else if (state.tool === "flags") {
        applyTerrain({ op: "flags", x: Math.floor(mp.x), y: Math.floor(mp.y),
                       radius: state.brush.radius, value: state.brush.flags });
      } else if (state.tool === "texture") {
        applyTerrain({ op: "texture", x: Math.floor(mp.x), y: Math.floor(mp.y),
                       radius: state.brush.radius, layer: state.brush.layer,
                       texture: state.brush.texture });
      }
    });
    canvas.addEventListener("wheel", (ev) => {
      if (!state.info) return;
      ev.preventDefault();
      const before = screenToMap(...Object.values(canvasPoint(ev)));
      state.zoom = Math.max(0.25, Math.min(16, state.zoom * (ev.deltaY < 0 ? 1.15 : 0.87)));
      const after = screenToMap(...Object.values(canvasPoint(ev)));
      const t = fitScale() * state.zoom;
      state.panX += (after.x - before.x) * t;
      state.panY -= (after.y - before.y) * t;
      scheduleDraw();
    }, { passive: false });
  }

  function setTool(tool) {
    state.tool = tool;
    state.selectedTrigger = null;
    if (tool === "point") state.place = { kind: "ObjectPoint", type: "StartLoc", player: 1 };
    if (tool === "doodad") state.place = { kind: "ObjectDoodad", type: "CharDoodad", player: 0 };
    if (tool === "unit") state.place = { kind: "ObjectUnit", type: "Marine", player: 1 };
    if (tool === "region") state.brush.radius = Math.max(1, state.brush.radius);
    $$("#left .quick button").forEach((b) => b.classList.toggle("active", b.dataset.tool === tool));
    const hud = $("#brushHud");
    if (["height", "flags", "texture"].includes(tool)) {
      hud.classList.remove("hidden");
      hud.textContent = `Brush: ${tool} · radius ${state.brush.radius}`;
    } else hud.classList.add("hidden");
    updateInspector();
    scheduleDraw();
  }

  function bindPanels() {
    $$(".tabs button").forEach((btn) => {
      btn.onclick = () => {
        $$(".tabs button").forEach((b) => b.classList.toggle("active", b === btn));
        $$(".tab-panel").forEach((p) => p.classList.add("hidden"));
        $(`#panel-${btn.dataset.tab}`).classList.remove("hidden");
      };
    });
    $$("#left [data-layer]").forEach((chk) => {
      chk.onchange = () => { state.show[chk.dataset.layer] = chk.checked; scheduleDraw(); };
    });
    $$("#left .quick button").forEach((btn) => {
      btn.onclick = () => setTool(btn.dataset.tool);
    });
    $("#openBtn").onclick = () => {
      $("#openPath").value = state.info?.source || state.info?.current || "";
      $("#openDialog").classList.remove("hidden");
    };
    $("#openConfirm").onclick = () => {
      $("#openDialog").classList.add("hidden");
      openMap($("#openPath").value.trim());
    };
    $("#saveBtn").onclick = () => {
      const base = (state.info?.source || "map").replace(/\.SC2Map$/i, "");
      $("#savePath").value = `${base}_visual.SC2Map`;
      $("#saveDialog").classList.remove("hidden");
    };
    $("#saveConfirm").onclick = async () => {
      const out = $("#savePath").value.trim();
      try {
        const result = await api("/api/save", { out, force: $("#saveForce").checked });
        $("#saveDialog").classList.add("hidden");
        toast(`Saved ${result.output}`);
      } catch (e) { toast(e.message, true); }
    };
    $("#undoBtn").onclick = async () => {
      try { setInfo(await api("/api/undo", {})); } catch (e) { toast(e.message, true); }
    };
    $("#redoBtn").onclick = async () => {
      try { setInfo(await api("/api/redo", {})); } catch (e) { toast(e.message, true); }
    };
    $("#verifyBtn").onclick = () => {
      $("#verifyLog").textContent = "Idle.";
      $("#verifyDialog").classList.remove("hidden");
    };
    $("#verifyConfirm").onclick = startVerify;
    $("#themeBtn").onclick = () => {
      state.theme = state.theme === "dark" ? "light" : "dark";
      localStorage.setItem("sc2ve-theme", state.theme);
      applyTheme();
    };
    $$("[data-close]").forEach((btn) => {
      btn.onclick = () => $("#" + btn.dataset.close).classList.add("hidden");
    });
    $$(".modal").forEach((modal) => {
      modal.addEventListener("click", (ev) => {
        if (ev.target === modal) modal.classList.add("hidden");
      });
    });
  }

  async function startVerify() {
    const mode = $("#verifyMode").value;
    const acceptance = { mode, section: $("#verifySection").value || "wave" };
    if (mode === "basic") acceptance.require_tick = false;
    if (mode === "terrain") {
      acceptance.min_ground = 0;
      acceptance.expect_texture = $("#verifyTexture")?.value || undefined;
    }
    try {
      const job = await api("/api/verify", {
        bank: $("#verifyBank").value.trim() || "VibeVisual",
        acceptance,
        tries: Number($("#verifyTries").value || 2),
      });
      state.job = job;
      $("#verifyLog").textContent = `[${job.started}] ${job.status}\n${job.command.join(" ")}`;
      $("#verifyConfirm").disabled = true;
      clearInterval(state.jobTimer);
      state.jobTimer = setInterval(pollJob, 2000);
    } catch (e) { $("#verifyLog").textContent = e.message; }
  }

  async function pollJob() {
    if (!state.job) return;
    try {
      const job = await api(`/api/jobs/${state.job.id}`, undefined, "GET");
      state.job = job;
      const result = job.result ? JSON.stringify(job.result, null, 2) : "";
      $("#verifyLog").textContent = `[${job.started}] ${job.status}\n${(job.log || "").slice(-6000)}\n${result}`;
      if (job.status !== "running") {
        clearInterval(state.jobTimer);
        $("#verifyConfirm").disabled = false;
        toast(job.status === "passed" ? "Verify passed" : "Verify failed", job.status !== "passed");
      }
    } catch (e) { /* keep polling */ }
  }

  function bindKeyboard() {
    window.addEventListener("keydown", (ev) => {
      const tag = document.activeElement?.tagName;
      if (ev.key === "Escape") {
        $$(".modal").forEach((m) => m.classList.add("hidden"));
        return;
      }
      if (ev.ctrlKey && ev.key.toLowerCase() === "k") {
        ev.preventDefault();
        openPalette();
        return;
      }
      if (ev.ctrlKey && ev.key.toLowerCase() === "o") { ev.preventDefault(); $("#openBtn").click(); return; }
      if (ev.ctrlKey && ev.key.toLowerCase() === "s") { ev.preventDefault(); $("#saveBtn").click(); return; }
      if (ev.ctrlKey && ev.key.toLowerCase() === "z") {
        ev.preventDefault();
        (ev.shiftKey ? $("#redoBtn") : $("#undoBtn")).click();
        return;
      }
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const map = { v: "select", h: "height", f: "flags", t: "texture", u: "unit", d: "doodad", p: "point", r: "region" };
      if (map[ev.key.toLowerCase()]) setTool(map[ev.key.toLowerCase()]);
    });
  }

  const COMMANDS = [
    { label: "Open map", shortcut: "Ctrl+O", run: () => $("#openBtn").click() },
    { label: "Save map as", shortcut: "Ctrl+S", run: () => $("#saveBtn").click() },
    { label: "Undo", shortcut: "Ctrl+Z", run: () => $("#undoBtn").click() },
    { label: "Redo", shortcut: "Ctrl+Shift+Z", run: () => $("#redoBtn").click() },
    { label: "Verify 2× + Bank", shortcut: "", run: () => $("#verifyBtn").click() },
    { label: "Tool: Select", shortcut: "V", run: () => setTool("select") },
    { label: "Tool: Height brush", shortcut: "H", run: () => setTool("height") },
    { label: "Tool: Flags brush", shortcut: "F", run: () => setTool("flags") },
    { label: "Tool: Texture brush", shortcut: "T", run: () => setTool("texture") },
    { label: "Tool: Place unit", shortcut: "U", run: () => setTool("unit") },
    { label: "Tool: Place doodad", shortcut: "D", run: () => setTool("doodad") },
    { label: "Tool: Start location", shortcut: "P", run: () => setTool("point") },
    { label: "Tool: Region", shortcut: "R", run: () => setTool("region") },
  ];

  function openPalette() {
    $("#commandInput").value = "";
    renderCommands("");
    $("#commandPalette").classList.remove("hidden");
    $("#commandInput").focus();
  }

  function renderCommands(query) {
    const q = query.toLowerCase();
    const list = COMMANDS.filter((c) => c.label.toLowerCase().includes(q));
    $("#commandList").innerHTML = list.map((c, i) =>
      `<button data-command="${i}">${escapeHtml(c.label)}<small>${escapeHtml(c.shortcut)}</small></button>`).join("");
    $$("#commandList [data-command]").forEach((btn) => {
      btn.onclick = () => {
        const cmd = list[Number(btn.dataset.command)];
        $("#commandPalette").classList.add("hidden");
        cmd.run();
      };
    });
  }

  function bindPalette() {
    $("#commandInput").addEventListener("input", (e) => renderCommands(e.target.value));
    $("#commandInput").addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        const first = $("#commandList button");
        if (first) first.click();
      }
    });
  }

  function boot() {
    applyTheme();
    bindPanels();
    bindCanvas();
    bindKeyboard();
    bindPalette();
    new ResizeObserver(resizeCanvas).observe($("#canvasWrap"));
    refreshInfo();
  }

  boot();
})();
