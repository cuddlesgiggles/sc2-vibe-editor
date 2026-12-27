/* SC2 可视化编辑器 — 原生 JS，无构建步骤。 */
(() => {
  "use strict";
  const $ = (sel) => document.querySelector(sel);
  const $$ = (sel) => Array.from(document.querySelectorAll(sel));
  const TOOL_NAMES = {
    select: "选择", height: "高度", flags: "路径标记", texture: "纹理",
    cliff: "悬崖", unit: "放置单位", doodad: "放置装饰物", point: "出生点", region: "区域",
  };
  const KIND_NAMES = { ObjectUnit: "单位", ObjectDoodad: "装饰物", ObjectPoint: "点/出生点" };
  const state = {
    info: null,
    preview: null,
    overlays: null,
    zoom: 1,
    panX: 0,
    panY: 0,
    tool: "select",
    selected: null,
    selectedTrigger: null,
    triggerQuery: "",
    objectQuery: "",
    objectDrag: null,
    dragGhost: null,
    hover: null,
    painting: false,
    dragging: false,
    dragStart: null,
    brush: { radius: 2, delta: 0.25, flags: 0, layer: 0, texture: 0, cliff: 6 },
    show: { terrain: true, flags: false, cliffs: false, units: true, doodads: true, points: true, regions: true },
    place: { kind: "ObjectUnit", type: "Marine", player: 1, regionName: "" },
    nativeFunctions: { action: [], condition: [] },
    job: null,
    jobTimer: null,
    theme: localStorage.getItem("sc2ve-theme") || "dark",
  };

  const canvas = $("#canvas");
  const ctx = canvas.getContext("2d");
  const minimap = $("#minimap");
  const mctx = minimap.getContext("2d");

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
    if (!res.ok) throw new Error(data.message || data.error || "请求失败");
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
    $("#themeBtn").textContent = state.theme === "dark" ? "浅色" : "深色";
  }

  function mapWidth() { return state.info?.grid?.width || state.info?.terrain?.width || 1; }
  function mapHeight() { return state.info?.grid?.height || state.info?.terrain?.height || 1; }
  function cellWidth() { return state.info?.grid?.cellWidth || Math.max(1, mapWidth() - 1); }
  function cellHeight() { return state.info?.grid?.cellHeight || Math.max(1, mapHeight() - 1); }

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
    return { x: (x - t.ox) / t.scale, y: mapHeight() - (y - t.oy) / t.scale };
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

  function buildOverlays(info) {
    const grid = info?.grid;
    if (!grid) { state.overlays = null; return; }
    const cliffCounts = {};
    for (const level of grid.cliffLevels || []) cliffCounts[level] = (cliffCounts[level] || 0) + 1;
    const baseCliff = Number(Object.keys(cliffCounts).sort((a, b) => cliffCounts[b] - cliffCounts[a])[0] ?? 0);
    const make = (draw) => {
      const off = document.createElement("canvas");
      off.width = grid.cellWidth; off.height = grid.cellHeight;
      const octx = off.getContext("2d");
      const img = octx.createImageData(grid.cellWidth, grid.cellHeight);
      for (let y = 0; y < grid.cellHeight; y++) {
        for (let x = 0; x < grid.cellWidth; x++) {
          const rgba = draw(x, y);
          if (!rgba) continue;
          const pos = (y * grid.cellWidth + x) * 4;
          img.data[pos] = rgba[0]; img.data[pos + 1] = rgba[1];
          img.data[pos + 2] = rgba[2]; img.data[pos + 3] = rgba[3];
        }
      }
      octx.putImageData(img, 0, 0);
      return off;
    };
    state.overlays = {
      flags: make((x, y) => {
        const value = grid.flags[y * grid.cellWidth + x] ?? 2;
        if (value === 2) return null;
        if (value === 0) return [220, 60, 60, 150];
        if (value === 1) return [230, 170, 50, 130];
        if (value === 3) return [70, 130, 220, 130];
        return [180, 100, 220, 120];
      }),
      cliffs: make((x, y) => {
        const level = grid.cliffLevels?.[y * grid.cellWidth + x] ?? 0;
        if (level === baseCliff) return null;
        const hue = (level * 37) % 360;
        const c = hslToRgb(hue / 360, 0.75, 0.55);
        return [c[0], c[1], c[2], 95];
      }),
    };
  }

  function hslToRgb(h, s, l) {
    const f = (n) => {
      const k = (n + h * 12) % 12;
      const a = s * Math.min(l, 1 - l);
      return Math.round(255 * (l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1))));
    };
    return [f(0), f(8), f(4)];
  }

  function draw() {
    const w = canvas.clientWidth, h = canvas.clientHeight;
    $("#statusZoom").textContent = `${Math.round(state.zoom * 100)}%`;
    ctx.clearRect(0, 0, w, h);
    if (!state.info) { drawMinimap(); return; }
    const t = transform();
    if (state.preview && state.show.terrain) {
      ctx.drawImage(state.preview, t.ox, t.oy,
                    mapWidth() * t.scale, mapHeight() * t.scale);
    } else {
      ctx.fillStyle = "#1b232d";
      ctx.fillRect(t.ox, t.oy, mapWidth() * t.scale, mapHeight() * t.scale);
    }
    drawOverlay(t);
    drawGrid(t);
    if (state.show.regions) drawRegions(t);
    drawObjects(t);
    drawSelection(t);
    drawBrush(t);
    drawMinimap();
  }

  function drawOverlay(t) {
    if (!state.overlays) return;
    ctx.save();
    ctx.imageSmoothingEnabled = false;
    if (state.show.flags) {
      ctx.drawImage(state.overlays.flags, t.ox, t.oy,
                    mapWidth() * t.scale, mapHeight() * t.scale);
    }
    if (state.show.cliffs) {
      ctx.globalAlpha = 0.8;
      ctx.drawImage(state.overlays.cliffs, t.ox, t.oy,
                    mapWidth() * t.scale, mapHeight() * t.scale);
    }
    ctx.restore();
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
        radius = 3;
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
      } else if (item.kind === "ObjectDoodad") {
        ctx.fillRect(p.x - radius, p.y - radius, radius * 2, radius * 2);
        ctx.strokeRect(p.x - radius, p.y - radius, radius * 2, radius * 2);
      } else {
        ctx.beginPath(); ctx.arc(p.x, p.y, radius, 0, Math.PI * 2); ctx.fill(); ctx.stroke();
      }
      if (state.selected?.kind === "Object" && state.selected?.id === item.id) {
        ctx.strokeStyle = "#62cdeb"; ctx.lineWidth = 2;
        ctx.beginPath(); ctx.arc(p.x, p.y, radius + 4, 0, Math.PI * 2); ctx.stroke();
      }
      if (state.selected?.kind === "Object" && state.selected?.id === item.id || state.zoom >= 2.5) {
        ctx.fillStyle = "rgba(221,228,236,.9)";
        ctx.font = "11px Segoe UI, Microsoft YaHei";
        ctx.fillText(item.type || item.kind, p.x + radius + 4, p.y - radius - 2);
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
      const selected = state.selected?.kind === "Region" && state.selected?.id === region.id;
      ctx.save();
      ctx.strokeStyle = selected ? "#ffffff" : "rgba(98,205,235,.75)";
      ctx.fillStyle = "rgba(98,205,235,.06)";
      ctx.lineWidth = selected ? 2.5 : 1.5;
      ctx.beginPath();
      ctx.arc(p.x, p.y, Math.max(4, radius * t.scale), 0, Math.PI * 2);
      ctx.fill(); ctx.stroke();
      ctx.fillStyle = "rgba(98,205,235,.9)";
      ctx.font = "11px Segoe UI, Microsoft YaHei";
      ctx.fillText(region.name || `区域 ${region.id}`, p.x + 4, p.y - 4);
      ctx.restore();
    }
  }

  function drawSelection(t) {
    if (!state.selected || state.selected.kind !== "Object") return;
    const item = (state.info.objects || []).find((o) => o.id === state.selected.id);
    if (!item || item.x == null) return;
    const p = mapToScreen(item.x, item.y);
    ctx.save(); ctx.strokeStyle = "#62cdeb"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.arc(p.x, p.y, 9, 0, Math.PI * 2); ctx.stroke(); ctx.restore();
  }

  function drawBrush(t) {
    if (!state.hover || !["height", "flags", "texture", "cliff", "region"].includes(state.tool)) return;
    const p = mapToScreen(state.hover.x, state.hover.y);
    const radius = Math.max(2, state.brush.radius * t.scale);
    ctx.save();
    ctx.strokeStyle = "rgba(98,205,235,.9)";
    ctx.fillStyle = "rgba(98,205,235,.10)";
    ctx.lineWidth = 1.5;
    ctx.beginPath(); ctx.arc(p.x, p.y, radius, 0, Math.PI * 2);
    ctx.fill(); ctx.stroke(); ctx.restore();
  }

  function drawMinimap() {
    if (!minimap) return;
    const w = minimap.width, h = minimap.height;
    mctx.clearRect(0, 0, w, h);
    mctx.fillStyle = "#131920"; mctx.fillRect(0, 0, w, h);
    if (!state.info) return;
    if (state.preview) mctx.drawImage(state.preview, 0, 0, w, h);
    else { mctx.fillStyle = "#1b232d"; mctx.fillRect(0, 0, w, h); }
    if (state.overlays && state.show.flags) {
      mctx.imageSmoothingEnabled = false;
      mctx.drawImage(state.overlays.flags, 0, 0, w, h);
    }
    const t = transform();
    const p0 = screenToMap(0, 0);
    const p1 = screenToMap(canvas.clientWidth, canvas.clientHeight);
    const x0 = Math.max(0, Math.min(mapWidth(), p0.x)) / mapWidth() * w;
    const x1 = Math.max(0, Math.min(mapWidth(), p1.x)) / mapWidth() * w;
    const y0 = Math.max(0, Math.min(mapHeight(), p0.y)) / mapHeight() * h;
    const y1 = Math.max(0, Math.min(mapHeight(), p1.y)) / mapHeight() * h;
    mctx.strokeStyle = "#62cdeb"; mctx.lineWidth = 1.5;
    mctx.strokeRect(Math.min(x0, x1), h - Math.max(y0, y1),
                    Math.abs(x1 - x0), Math.abs(y1 - y0));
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
      $("#mapSummary").textContent = "请打开一张地图。";
      $("#topStatus").textContent = "未打开地图";
      $("#statusMap").textContent = "未打开";
      return;
    }
    const t = info.terrain || {};
    const v = info.validation || {};
    const title = info.metadata?.name || info.map?.name || info.source.split(/[\\/]/).pop();
    $("#mapSummary").innerHTML = `
      <div><strong>${escapeHtml(title)}</strong></div>
      <div class="muted">${t.width}×${t.height} 顶点 · ${escapeHtml(t.tileSet || "?")}</div>
      <div class="muted">${(info.objects || []).length} 对象 · ${(info.regions || []).length} 区域 · ${(info.triggers || []).length} 触发器</div>
      <div class="muted">${t.cliffCount || 0} 悬崖格 · ${(info.members || []).length} 成员</div>`;
    $("#topStatus").textContent = info.current;
    $("#statusMap").textContent = `${t.width}×${t.height} · ${t.tileSet || ""}`;
    $("#statusDirty").textContent = info.history?.index > 0 ? `已编辑 ${info.history.index} 步` : "未修改";
    $("#empty").classList.add("hidden");
    $("#undoBtn").disabled = !info.history?.canUndo;
    $("#redoBtn").disabled = !info.history?.canRedo;
    const checks = [
      ["attributes", "Attributes"], ["bet", "BET"], ["het", "HET"],
      ["header_md5", "头部 MD5"], ["mapscript", "MapScript"],
      ["triggers", "触发器"], ["objects", "对象"],
    ];
    const good = new Set(["ok", "not-present", "custom", "unknown"]);
    const issues = checks.filter(([key]) => v[key] && !good.has(v[key]));
    $("#problems").innerHTML = issues.length
      ? issues.map(([key, label]) => `<div class="error">${label}: ${escapeHtml(v[key])}</div>`).join("")
      : `<div class="ok">结构检查：${checks.map(([key, label]) => `${label} ${v[key] || "?"}`).join(" · ")}</div>`;
    updateOverview();
  }

  function updateOverview() {
    const info = state.info;
    if (!info) { $("#overviewInfo").textContent = "—"; return; }
    const t = info.terrain || {};
    const meta = info.metadata || {};
    const players = info.map?.players || [];
    const deps = info.dependencies || [];
    $("#overviewInfo").innerHTML = `
      <div class="field"><span>名称</span><div>${escapeHtml(meta.name || "（未设置）")}</div></div>
      <div class="field"><span>作者</span><div>${escapeHtml(meta.author || "（未设置）")}</div></div>
      <div class="field"><span>描述</span><div>${escapeHtml(meta.description || "（未设置）")}</div></div>
      <div class="field"><span>尺寸 / 地形</span><div>${t.width}×${t.height} · ${escapeHtml(t.tileSet || "?")} · uv ${escapeHtml(t.uvtiling || "?")}</div></div>
      <div class="field"><span>玩家槽位</span><div>${players.length} 个（控制器：${escapeHtml(players.map((p) => p.controller).join(", ") || "—")}）</div></div>
      <div class="field"><span>依赖</span><div>${deps.length ? deps.map((d) => escapeHtml(d.file || d.raw)).join("<br>") : "无"}</div></div>
      ${info.generatedPlan ? `<div class="field"><span>生成计划</span><div>${escapeHtml(info.generatedPlan.mode || "")} · ${escapeHtml(info.generatedPlan.template || "")} · Bank ${escapeHtml(info.generatedPlan.bank || "")}<br>${escapeHtml(info.generatedPlan.output || "")}</div></div>` : ""}
      <div class="field"><span>成员（${(info.members || []).length}）</span>
        <div class="member-list">${(info.members || []).map((name) => `<div>${escapeHtml(name)}</div>`).join("")}</div></div>`;
  }

  function updateHistory() {
    const hist = state.info?.history;
    if (!hist) { $("#historyList").textContent = "无历史。"; return; }
    $("#historyList").innerHTML = hist.entries.map((entry, i) => `
      <button class="${i === hist.index ? "selected" : ""}" data-history="${i}">
        ${i === hist.index ? "● " : ""}${escapeHtml(entry.label)}
        <span class="muted"> ${entry.time}</span>
      </button>`).join("");
    $$("#historyList [data-history]").forEach((btn) => {
      btn.onclick = () => jumpHistory(Number(btn.dataset.history));
    });
  }

  function updateObjectList() {
    const objects = state.info?.objects || [];
    const q = state.objectQuery.trim().toLowerCase();
    const filtered = objects.filter((item) => !q ||
      String(item.type || "").toLowerCase().includes(q) ||
      String(item.id || "").toLowerCase().includes(q) ||
      String(KIND_NAMES[item.kind] || item.kind).toLowerCase().includes(q));
    $("#objectList").innerHTML = filtered.length
      ? filtered.map((item) => `<button data-object="${escapeHtml(item.id)}">
          <span class="ok">●</span> ${escapeHtml(item.type || item.kind)}
          <span class="muted">${escapeHtml(item.id)}</span>
        </button>`).join("")
      : (objects.length ? "没有匹配的对象。" : "无对象。");
    $$("#objectList [data-object]").forEach((btn) => {
      btn.onclick = () => {
        const item = objects.find((o) => o.id === btn.dataset.object);
        if (!item) return;
        state.selected = { kind: "Object", id: item.id };
        state.selectedTrigger = null;
        updateInspector();
        if (item.x != null) frameAt(item.x, item.y);
        $$("#objectList button").forEach((b) => b.classList.toggle("selected", b === btn));
      };
    });
  }

  function updateTriggers() {
    const triggers = state.info?.triggers || [];
    const q = state.triggerQuery.trim().toLowerCase();
    const filtered = triggers.filter((tr) => !q ||
      String(tr.name || "").toLowerCase().includes(q) ||
      String(tr.id || "").toLowerCase().includes(q));
    $("#triggerList").innerHTML = filtered.length
      ? filtered.map((tr) => `<button data-trigger="${escapeHtml(tr.id)}">
          ${escapeHtml(tr.name || tr.id)}
          <span class="tag">${(tr.actions || []).length} 动作</span>
        </button>`).join("")
      : (triggers.length ? "没有匹配的触发器。" : "无触发器。");
    $$("#triggerList [data-trigger]").forEach((btn) => {
      btn.onclick = () => {
        state.selectedTrigger = triggers.find((t) => t.id === btn.dataset.trigger);
        state.selected = null;
        updateInspector();
        $$("#triggerList button").forEach((b) => b.classList.toggle("selected", b === btn));
        scheduleDraw();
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

  function selectField(label, id, value, options) {
    return `<label class="field"><span>${escapeHtml(label)}</span>
      <select id="${id}">${options.map(([val, text]) =>
        `<option value="${escapeHtml(val)}"${String(val) === String(value) ? " selected" : ""}>${escapeHtml(text)}</option>`).join("")}</select></label>`;
  }

  function renderTriggerGraph() {
    const triggers = state.info?.triggers || [];
    const calls = {};
    for (const call of state.info?.triggerCalls || []) calls[call.id] = call;
    const nodeText = (id) => {
      const call = calls[id];
      if (!call) return id;
      const params = (call.parameters || []).map((p) =>
        p.value ?? p.value_id ?? p.expression ?? "").filter(Boolean).join(", ");
      return call.name + (params ? `(${params})` : "");
    };
    let y = 20;
    const parts = [];
    let height = 80;
    for (const trigger of triggers) {
      const rows = [];
      for (const id of trigger.events || []) rows.push(["事件", id, "#62cdeb"]);
      for (const id of trigger.conditions || []) rows.push(["条件", id, "#dcc346"]);
      for (const id of trigger.actions || []) rows.push(["动作", id, "#7bd88f"]);
      const blockHeight = Math.max(60, rows.length * 30 + 20);
      parts.push(`<rect x="20" y="${y}" width="220" height="${blockHeight}" rx="6" fill="#252f3b" stroke="#62cdeb"/>`);
      parts.push(`<text x="34" y="${y + 26}" fill="#dde4ec" font-family="Segoe UI, Microsoft YaHei" font-size="14" font-weight="600">${escapeHtml(trigger.name || trigger.id)}</text>`);
      parts.push(`<text x="34" y="${y + 46}" fill="#8a98a8" font-family="Consolas" font-size="11">${escapeHtml(trigger.id)}</text>`);
      let ry = y + 18;
      for (const [kind, id, color] of rows) {
        const text = `${kind}: ${nodeText(id)}`;
        parts.push(`<line x1="240" y1="${y + 30}" x2="300" y2="${ry}" stroke="#33404f" stroke-width="1.5"/>`);
        parts.push(`<rect x="300" y="${ry - 14}" width="${Math.min(560, 120 + text.length * 7)}" height="24" rx="4" fill="#1b232d" stroke="${color}"/>`);
        parts.push(`<text x="308" y="${ry + 2}" fill="#dde4ec" font-family="Segoe UI, Microsoft YaHei" font-size="12">${escapeHtml(text)}</text>`);
        ry += 30;
      }
      y += blockHeight + 24;
      height = y + 20;
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" width="920" height="${height}" viewBox="0 0 920 ${height}">${parts.join("")}</svg>`;
  }

  function updateInspector() {
    const el = $("#inspector");
    if (state.selectedTrigger) {
      const tr = state.selectedTrigger;
      const nameKeys = { events: "eventNames", conditions: "conditionNames", actions: "actionNames" };
      const named = (key) => (tr[nameKeys[key]] || tr[key] || []).join(", ") || "—";
      const rowHtml = (ids, names, kind) => (ids || []).map((id, index) => `
        <div class="action-row">
          <span>${escapeHtml((names || ids)[index] || id)}</span>
          <button data-remove-node="${escapeHtml(id)}" data-remove-kind="${kind}" title="删除">×</button>
        </div>`).join("");
      const rows = (id, names, kind) => `<div class="action-rows">${rowHtml(id, names, kind) || '<span class="muted">无</span>'}</div>`;
      el.innerHTML = `<div class="tag">触发器</div>
        ${field("名称", tr.name || tr.id)}
        ${field("Id", tr.id)}
        ${field("事件", named("events"))}
        <div class="field"><span>条件</span>${rows(tr.conditions, tr.conditionNames, "Condition")}</div>
        <div class="field"><span>动作</span>${rows(tr.actions, tr.actionNames, "Action")}</div>
        <div class="field"><span>添加节点</span>
          <select id="addNodeKind">
            <option value="action">动作</option>
            <option value="condition">条件</option>
          </select>
          <input id="addNodeSearch" placeholder="搜索原生函数名…">
          <select id="addNodeFunc"></select>
          <div id="addNodeParams"></div>
        </div>
        <div class="actions"><button id="addNodeBtn" class="accent">添加节点</button></div>
        <div class="hint">支持无参/字面量参数节点；复杂表达式与自定义 FunctionDef 仍走 trigger-plan CLI。</div>`;
      $$("[data-remove-node]").forEach((btn) => {
        btn.onclick = () => triggerAction({ action: "remove", trigger: tr.id,
          call: btn.dataset.removeNode, kind: btn.dataset.removeKind });
      });
      const kindSelect = $("#addNodeKind");
      const searchInput = $("#addNodeSearch");
      const funcSelect = $("#addNodeFunc");
      const paramsBox = $("#addNodeParams");
      const addBtn = $("#addNodeBtn");
      function renderParams() {
        const functions = state.nativeFunctions[kindSelect.value] || [];
        const fn = functions.find((item) => item.name === funcSelect.value);
        if (!fn) { paramsBox.innerHTML = ""; return; }
        const supported = new Set(["int", "fixed", "float", "bool", "string", "text"]);
        paramsBox.innerHTML = (fn.parameters || []).map((param, index) => {
          const type = String(param).split(" ")[0];
          const name = String(param).split(" ").slice(1).join(" ") || `参数${index}`;
          return `<label class="field"><span>${escapeHtml(name)} (${escapeHtml(type)})</span>
            <input id="nodeParam${index}" type="text" data-type="${escapeHtml(type)}"></label>`;
        }).join("") + (fn.parameters || []).some((p) => !supported.has(String(p).split(" ")[0])
          ? '<div class="hint error">含当前 UI 不支持的参数类型，请用 CLI trigger-plan。</div>' : "");
      }
      function renderFunctions() {
        const q = (searchInput.value || "").trim().toLowerCase();
        const functions = (state.nativeFunctions[kindSelect.value] || []).filter(
          (item) => !q || item.name.toLowerCase().includes(q));
        funcSelect.innerHTML = functions.slice(0, 120).map((item) =>
          `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)}${item.parameters?.length ? " (" + escapeHtml(item.parameters.join(", ")) + ")" : ""}</option>`).join("");
        renderParams();
      }
      kindSelect.onchange = renderFunctions;
      searchInput.oninput = renderFunctions;
      funcSelect.onchange = renderParams;
      renderFunctions();
      addBtn.onclick = () => {
        const kind = kindSelect.value === "condition" ? "Condition" : "Action";
        const fn = funcSelect.value;
        if (!fn) return;
        const parameters = Array.from(document.querySelectorAll("[id^=nodeParam]"))
          .map((node) => node.value);
        triggerAction({ action: "add", trigger: tr.id, kind, function: fn, parameters });
      };
      return;
    }
    if (state.selected?.kind === "Region") {
      const region = (state.info.regions || []).find((r) => r.id === state.selected.id);
      if (region) {
        const center = region.values?.center || "—";
        const radius = region.values?.radius || "—";
        el.innerHTML = `<div class="tag">区域</div>
          ${field("名称", region.name || "")}
          ${field("Id", region.id || "")}
          ${field("中心", center)}
          ${field("半径", radius)}
          <div class="actions">
            <button id="deleteRegion">删除区域</button>
            <button id="frameRegion">定位</button>
          </div>`;
        $("#deleteRegion").onclick = () => deleteRegion(region.id);
        $("#frameRegion").onclick = () => {
          const parts = String(center).split(",").map(Number);
          if (parts.length >= 2) frameAt(parts[0], parts[1]);
        };
        return;
      }
    }
    if (state.selected) {
      const item = (state.info.objects || []).find((o) => o.id === state.selected.id);
      if (item) {
        el.innerHTML = `<div class="tag">${escapeHtml(KIND_NAMES[item.kind] || item.kind)}</div>
          ${field("类型", item.type || "")}
          ${field("Id", item.id || "")}
          <div class="grid2">
            <label class="field"><span>X</span><input id="objX" type="number" step="0.1" value="${item.x ?? 0}"></label>
            <label class="field"><span>Y</span><input id="objY" type="number" step="0.1" value="${item.y ?? 0}"></label>
            <label class="field"><span>Z</span><input id="objZ" type="number" step="0.1" value="${item.z ?? 0}"></label>
            <label class="field"><span>朝向</span><input id="objRot" type="number" step="1" placeholder="—"></label>
            <label class="field"><span>缩放 x,y,z</span><input id="objScale" type="text" placeholder="1,1,1"></label>
            <label class="field"><span>玩家</span><input id="objPlayer" type="number" min="0" max="15" value="${item.player ?? 0}"></label>
          </div>
          <div class="actions">
            <button id="saveObject" class="accent">应用修改</button>
            <button id="deleteObject">删除</button>
            <button id="frameObject">定位</button>
          </div>`;
        $("#saveObject").onclick = () => saveObject(item);
        $("#deleteObject").onclick = () => deleteObject(item.id);
        $("#frameObject").onclick = () => frameAt(item.x, item.y);
        return;
      }
    }
    let html = `<div class="tag">当前工具：${escapeHtml(TOOL_NAMES[state.tool] || state.tool)}</div>`;
    if (state.tool === "height") {
      html += inputField("半径（顶点）", "brushRadius", state.brush.radius, "number");
      html += inputField("增量（世界高度）", "brushDelta", state.brush.delta, "number");
      html += `<div class="hint">在地图上按住左键拖拽，松开后按落点应用一次高度笔刷。</div>`;
    } else if (state.tool === "flags") {
      html += inputField("半径（格）", "brushRadius", state.brush.radius, "number");
      html += inputField("路径标记（0–255）", "brushFlags", state.brush.flags, "number");
      html += `<div class="hint">0=阻挡红，1=橙，2=默认（不叠加），3=蓝，其它=紫；建议在左侧勾选“路径标记”查看。</div>`;
    } else if (state.tool === "texture") {
      const textures = (state.info?.terrain?.textures || []).map((t) => [t.index, `${t.index}: ${t.name || "（空）"}`]);
      html += inputField("半径（格）", "brushRadius", state.brush.radius, "number");
      html += selectField("混合层（0–7）", "brushLayer", state.brush.layer,
        Array.from({ length: 8 }, (_, i) => [i, `层 ${i}`]));
      if (textures.length) html += selectField("纹理", "brushTexture", state.brush.texture, textures);
      else html += inputField("纹理索引", "brushTexture", state.brush.texture, "number");
      html += `<div class="hint">把所选纹理槽填到该层，并同步 cell 的纹理索引。</div>`;
    } else if (state.tool === "cliff") {
      html += inputField("半径（格）", "brushRadius", state.brush.radius, "number");
      html += inputField("悬崖等级（0–15）", "brushCliff", state.brush.cliff, "number");
      html += `<div class="hint">按 2×2 地形格同步悬崖等级；可勾选“悬崖等级”叠加层查看。</div>`;
    } else if (state.tool === "region") {
      html += inputField("区域名称", "regionName", state.place.regionName || "");
      html += inputField("半径", "brushRadius", state.brush.radius, "number");
      html += `<div class="hint">点击地图创建圆形区域；可在选择工具下点区域边界删除。</div>`;
    } else if (["unit", "doodad", "point"].includes(state.tool)) {
      const kind = state.tool === "unit" ? "ObjectUnit" : state.tool === "doodad" ? "ObjectDoodad" : "ObjectPoint";
      state.place.kind = kind;
      html += `<label class="field"><span>类型</span>
        <input id="placeType" list="unitTypes" value="${escapeHtml(state.place.type)}"></label>`;
      if (kind === "ObjectUnit") html += inputField("玩家", "placePlayer", state.place.player, "number");
      html += `<div class="hint">点击地图放置。${kind === "ObjectPoint" ? "出生点通常使用 StartLoc。" : "单位类型可直接输入，或从常用单位下拉选择。"}</div>`;
    } else {
      html += `<div class="hint">左键点击对象/区域查看属性；左键拖拽对象可移动；右键拖拽平移；滚轮缩放；Ctrl+K 命令面板。</div>`;
    }
    el.innerHTML = html;
    const bind = (id, key, parser = Number) => {
      const node = document.getElementById(id);
      if (node) node.oninput = () => { state.brush[key] = parser(node.value); };
    };
    bind("brushRadius", "radius");
    bind("brushDelta", "delta");
    bind("brushFlags", "flags");
    bind("brushLayer", "layer");
    bind("brushTexture", "texture");
    bind("brushCliff", "cliff");
    const regionName = document.getElementById("regionName");
    if (regionName) regionName.oninput = () => { state.place.regionName = regionName.value; };
    const placeType = document.getElementById("placeType");
    if (placeType) placeType.oninput = () => { state.place.type = placeType.value; };
    const placePlayer = document.getElementById("placePlayer");
    if (placePlayer) placePlayer.oninput = () => { state.place.player = Number(placePlayer.value); };
  }

  function setInfo(info) {
    state.info = info;
    buildOverlays(info);
    updateSummary();
    updateHistory();
    updateObjectList();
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
      toast(`已打开 ${info.source}`);
    } catch (e) { toast(e.message, true); }
  }

  async function applyTerrain(payload) {
    try {
      const info = await api("/api/terrain", payload);
      setInfo(info);
      const opNames = { height: "高度", flags: "路径标记", texture: "纹理", cliff: "悬崖" };
      toast(`${opNames[payload.op] || payload.op} 已应用`);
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
      toast(`${type} 已放置`);
    } catch (e) { toast(e.message, true); }
  }

  async function createRegion() {
    try {
      const point = state.hover || { x: 0, y: 0 };
      const count = (state.info?.regions || []).length + 1;
      const name = (state.place.regionName || "").trim() || `区域 ${count}`;
      const info = await api("/api/region", {
        action: "create", name,
        x: point.x.toFixed(2), y: point.y.toFixed(2),
        radius: Number(state.brush.radius || 4),
      });
      setInfo(info);
      toast(`区域 ${name} 已创建`);
    } catch (e) { toast(e.message, true); }
  }

  async function saveObject(item) {
    try {
      const payload = {
        action: "move", id: item.id,
        x: Number(document.getElementById("objX").value),
        y: Number(document.getElementById("objY").value),
        z: Number(document.getElementById("objZ").value),
      };
      const rot = document.getElementById("objRot").value.trim();
      const scale = document.getElementById("objScale").value.trim();
      if (rot) payload.rotation = rot;
      if (scale) payload.scale = scale;
      if (item.kind === "ObjectUnit") payload.player = Number(document.getElementById("objPlayer").value);
      const info = await api("/api/object", payload);
      setInfo(info);
      toast("对象属性已更新");
    } catch (e) { toast(e.message, true); }
  }

  async function deleteObject(id) {
    if (!confirm(`确定删除对象 ${id}？`)) return;
    try {
      const info = await api("/api/object", { action: "delete", id });
      state.selected = null;
      setInfo(info);
      toast("对象已删除");
    } catch (e) { toast(e.message, true); }
  }

  async function deleteRegion(id) {
    if (!confirm(`确定删除区域 ${id}？`)) return;
    try {
      const info = await api("/api/region", { action: "delete", id });
      state.selected = null;
      setInfo(info);
      toast("区域已删除");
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

  function cliffAt(x, y) {
    const grid = state.info?.grid;
    if (!grid) return 0;
    const ix = Math.max(0, Math.min(grid.cellWidth - 1, Math.floor(x)));
    const iy = Math.max(0, Math.min(grid.cellHeight - 1, Math.floor(y)));
    return grid.cliffLevels?.[iy * grid.cellWidth + ix] ?? 0;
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
    let text = `x ${mp.x.toFixed(1)} y ${mp.y.toFixed(1)}`;
    if (state.tool === "height") text += ` · 高度 ${heightAt(mp.x, mp.y).toFixed(2)}`;
    else if (state.tool === "flags") text += ` · 格 ${Math.floor(mp.x)},${Math.floor(mp.y)} · flags ${flagsAt(mp.x, mp.y)}`;
    else if (state.tool === "cliff") text += ` · 悬崖 ${cliffAt(mp.x, mp.y)}`;
    $("#statusCursor").textContent = text;
    scheduleDraw();
  }

  function findObject(sp) {
    let best = null;
    let bestDist = 12 * 12;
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

  function findRegion(sp) {
    if (!state.show.regions) return null;
    const mp = screenToMap(sp.x, sp.y);
    for (const region of state.info?.regions || []) {
      const center = (region.values?.center || "").split(",").map(Number);
      const radius = Number(region.values?.radius || 0);
      if (center.length < 2 || !Number.isFinite(center[0]) || !Number.isFinite(radius)) continue;
      const d = Math.hypot(mp.x - center[0], mp.y - center[1]);
      if (d <= radius + 0.5) return region;
    }
    return null;
  }

  function frameAt(x, y) {
    state.zoom = Math.max(state.zoom, 2);
    state.panX = -(x - mapWidth() / 2) * fitScale() * state.zoom;
    state.panY = (y - mapHeight() / 2) * fitScale() * state.zoom;
    scheduleDraw();
  }

  function fitView() {
    state.zoom = 1; state.panX = 0; state.panY = 0; scheduleDraw();
  }

  function bindCanvas() {
    canvas.addEventListener("contextmenu", (e) => e.preventDefault());
    canvas.addEventListener("mousedown", (ev) => {
      if (!state.info) return;
      const sp = canvasPoint(ev);
      if (ev.button === 2 || ev.button === 1) {
        state.dragging = true;
        state.dragStart = { x: ev.clientX, y: ev.clientY, panX: state.panX, panY: state.panY };
        return;
      }
      if (ev.button !== 0) return;
      if (state.tool === "select") {
        const item = findObject(sp);
        if (item) {
          state.selected = { kind: "Object", id: item.id };
          state.selectedTrigger = null;
          state.objectDrag = { id: item.id, startX: sp.x, startY: sp.y, moved: false };
        } else {
          const region = findRegion(sp);
          state.selected = region ? { kind: "Region", id: region.id } : null;
          state.selectedTrigger = null;
          state.objectDrag = null;
        }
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
          }).then((info) => { setInfo(info); toast("对象已移动"); })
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
      } else if (state.tool === "cliff") {
        applyTerrain({ op: "cliff", x: Math.floor(mp.x), y: Math.floor(mp.y),
                       radius: state.brush.radius, level: state.brush.cliff });
      }
    });
    canvas.addEventListener("wheel", (ev) => {
      if (!state.info) return;
      ev.preventDefault();
      const sp = canvasPoint(ev);
      const before = screenToMap(sp.x, sp.y);
      state.zoom = Math.max(0.25, Math.min(24, state.zoom * (ev.deltaY < 0 ? 1.15 : 0.87)));
      const after = screenToMap(sp.x, sp.y);
      const t = fitScale() * state.zoom;
      state.panX += (after.x - before.x) * t;
      state.panY -= (after.y - before.y) * t;
      scheduleDraw();
    }, { passive: false });
  }

  function setTool(tool) {
    state.tool = tool;
    state.selectedTrigger = null;
    if (tool === "point") state.place = { kind: "ObjectPoint", type: "StartLoc", player: 1, regionName: state.place.regionName };
    if (tool === "doodad") state.place = { kind: "ObjectDoodad", type: "CharDoodad", player: 0, regionName: state.place.regionName };
    if (tool === "unit") state.place = { kind: "ObjectUnit", type: state.place.type || "Marine", player: state.place.player || 1, regionName: state.place.regionName };
    if (tool === "region") state.brush.radius = Math.max(1, state.brush.radius);
    $$("#left .quick button").forEach((b) => b.classList.toggle("active", b.dataset.tool === tool));
    const hud = $("#brushHud");
    if (["height", "flags", "texture", "cliff"].includes(tool)) {
      hud.classList.remove("hidden");
      hud.textContent = `笔刷：${TOOL_NAMES[tool]} · 半径 ${state.brush.radius}`;
    } else hud.classList.add("hidden");
    const toolLabel = $("#toolName");
    if (toolLabel) toolLabel.textContent = TOOL_NAMES[tool] || tool;
    updateInspector();
    scheduleDraw();
  }

  async function triggerAction(payload) {
    try {
      const info = await api("/api/trigger/action", payload);
      setInfo(info);
      state.selectedTrigger = (info.triggers || []).find((t) => t.id === payload.trigger) || null;
      updateInspector();
      toast(payload.action === "add" ? "动作已添加" : "动作已删除");
    } catch (e) { toast(e.message, true); }
  }

  async function loadNativeFunctions() {
    try {
      const [actions, conditions] = await Promise.all([
        api("/api/native/search?kind=action&limit=1200", undefined, "GET"),
        api("/api/native/search?kind=condition&limit=1200", undefined, "GET"),
      ]);
      state.nativeFunctions = {
        action: actions.functions || [], condition: conditions.functions || [],
      };
    } catch (e) { state.nativeFunctions = { action: [], condition: [] }; }
  }

  function openProps() {
    if (!state.info) return;
    const meta = state.info.metadata || {};
    $("#propName").value = meta.name || "";
    $("#propAuthor").value = meta.author || "";
    $("#propDesc").value = meta.description || "";
    const t = state.info.terrain || {};
    $("#propInfo").textContent = `当前地图：${t.width}×${t.height} · ${t.tileSet || "?"} · ${(state.info.map?.players || []).length} 个玩家槽位 · ${(state.info.members || []).length} 个成员`;
    $("#propsDialog").classList.remove("hidden");
  }

  async function saveProps() {
    try {
      const info = await api("/api/metadata", {
        name: $("#propName").value,
        author: $("#propAuthor").value,
        description: $("#propDesc").value,
      });
      setInfo(info);
      $("#propsDialog").classList.add("hidden");
      toast("地图属性已更新");
    } catch (e) { toast(e.message, true); }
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
    const triggerGraphBtn = $("#triggerGraphBtn");
    if (triggerGraphBtn) triggerGraphBtn.onclick = () => {
      $("#triggerGraph").innerHTML = renderTriggerGraph();
      $("#triggerGraphDialog").classList.remove("hidden");
    };
    const triggerSearch = $("#triggerSearch");
    if (triggerSearch) triggerSearch.oninput = () => { state.triggerQuery = triggerSearch.value; updateTriggers(); };
    const objectSearch = $("#objectSearch");
    if (objectSearch) objectSearch.oninput = () => { state.objectQuery = objectSearch.value; updateObjectList(); };
    $("#uiBtn").onclick = async () => {
      try {
        const data = await api("/api/ui", undefined, "GET");
        $("#uiSpec").value = JSON.stringify(data.spec, null, 2);
        $("#uiPreview").innerHTML = data.svg || "";
        $("#uiCounts").textContent = "计数：" + JSON.stringify(data.counts || {});
        $("#uiOut").value = "build/visual_editor/ui_probe_" + Date.now() + ".SC2Map";
        $("#uiDialog").classList.remove("hidden");
      } catch (e) { toast(e.message, true); }
    };
    $("#uiRefresh").onclick = async () => {
      try {
        const spec = JSON.parse($("#uiSpec").value);
        const data = await api("/api/ui/preview", { spec });
        $("#uiPreview").innerHTML = data.svg || "";
        $("#uiSpec").value = JSON.stringify(data.spec, null, 2);
        $("#uiCounts").textContent = "计数：" + JSON.stringify(data.counts || {});
      } catch (e) { toast(e.message, true); }
    };
    $("#uiSample").onclick = async () => {
      try {
        const data = await api("/api/ui/preview", { reset: true });
        $("#uiSpec").value = JSON.stringify(data.spec, null, 2);
        $("#uiPreview").innerHTML = data.svg || "";
        $("#uiCounts").textContent = "计数：" + JSON.stringify(data.counts || {});
      } catch (e) { toast(e.message, true); }
    };
    $("#uiBuild").onclick = async () => {
      try {
        const spec = JSON.parse($("#uiSpec").value);
        const info = await api("/api/ui/build", { spec, out: $("#uiOut").value.trim() });
        state.selected = null; state.selectedTrigger = null;
        state.zoom = 1; state.panX = 0; state.panY = 0;
        setInfo(info);
        $("#uiDialog").classList.add("hidden");
        toast("UI 探针地图已生成；点“验证 2×”做真机验收");
      } catch (e) { toast(e.message, true); }
    };
    $("#aiBtn").onclick = () => {
      $("#aiLog").textContent = "等待生成。";
      $("#aiOut").value = "build/visual_editor/ai_mod.SC2Map";
      $("#aiDialog").classList.remove("hidden");
    };
    const AI_PRESETS = {
      tower_defense: "做一个单人星际塔防游戏，Char 地图，8 波，3 座防御塔，20 点生命，每波给 120 矿，敌人是虫族小狗，标题叫「星海塔防」",
      tavern: "做一个星际酒馆战棋，10 回合，100 点生命，准备 4 秒，战斗 4 秒，标题叫「星海酒馆」",
      single_unit: "做一个单一兵种作战 5v5，机枪，120 秒内，标题叫「机枪大战」",
      coop_commander: "做一个合作任务，Mengsk 指挥官，对抗 Amon 核心，标题叫「星海合作」",
      custom_unit: "设计一个雷兽，身上挂载虚空舰，技能是范围伤害和减速",
      wave_defense: "做一个 2 人合作防守，Char 地图，守住 8 波，每波给 120 矿，夜晚氛围，标题叫「星海防守」",
    };
    const presetSelect = $("#aiPreset");
    if (presetSelect) presetSelect.onchange = () => {
      const key = presetSelect.value;
      if (!key) return;
      $("#aiBrief").value = AI_PRESETS[key] || "";
      $("#aiMode").value = key;
    };
    $("#aiConfirm").onclick = async () => {
      const brief = $("#aiBrief").value.trim();
      if (!brief) { toast("请先输入 brief", true); return; }
      const button = $("#aiConfirm");
      button.disabled = true;
      $("#aiLog").textContent = "正在生成（plan → apply）…";
      try {
        const info = await api("/api/generate", {
          brief,
          name: $("#aiName").value.trim() || undefined,
          template: $("#aiTemplate").value.trim() || undefined,
          mode: $("#aiMode").value || undefined,
          players: Number($("#aiPlayers").value || 0) || undefined,
          out: $("#aiOut").value.trim() || undefined,
          force: false,
        });
        state.selected = null; state.selectedTrigger = null;
        state.zoom = 1; state.panX = 0; state.panY = 0;
        setInfo(info);
        const plan = info.generatedPlan || {};
        $("#aiLog").textContent = `完成：mode=${plan.mode || "?"} · template=${plan.template || "?"} · bank=${plan.bank || "?"}
输出：${plan.output || info.current}`;
        toast("Mod 已生成并打开");
      } catch (e) {
        $("#aiLog").textContent = "生成失败：" + e.message;
        toast(e.message, true);
      } finally { button.disabled = false; }
    };
    $("#newBtn").onclick = () => {
      $("#newOut").value = "build/visual_editor/new_map.SC2Map";
      $("#newDialog").classList.remove("hidden");
    };
    $("#newConfirm").onclick = async () => {
      try {
        const info = await api("/api/new", {
          template: $("#newTemplate").value,
          name: $("#newName").value.trim() || "新地图",
          author: $("#newAuthor").value.trim() || "Agent",
          players: Number($("#newPlayers").value || 2),
          out: $("#newOut").value.trim(),
        });
        state.selected = null; state.selectedTrigger = null;
        state.zoom = 1; state.panX = 0; state.panY = 0;
        setInfo(info);
        $("#newDialog").classList.add("hidden");
        toast("已新建地图");
      } catch (e) { toast(e.message, true); }
    };
    $("#openBtn").onclick = () => {
      $("#openPath").value = state.info?.source || state.info?.current || "";
      $("#openDialog").classList.remove("hidden");
    };
    $("#openDefault").onclick = () => {
      $("#openDialog").classList.add("hidden");
      openMap("mod/coop_melee_exp.SC2Map");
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
        toast(`已保存到 ${result.output}`);
      } catch (e) { toast(e.message, true); }
    };
    $("#propsBtn").onclick = openProps;
    $("#propsConfirm").onclick = saveProps;
    $("#undoBtn").onclick = async () => {
      try { setInfo(await api("/api/undo", {})); } catch (e) { toast(e.message, true); }
    };
    $("#redoBtn").onclick = async () => {
      try { setInfo(await api("/api/redo", {})); } catch (e) { toast(e.message, true); }
    };
    $("#fitBtn").onclick = fitView;
    $("#zoomInBtn").onclick = () => { state.zoom = Math.min(24, state.zoom * 1.2); scheduleDraw(); };
    $("#zoomOutBtn").onclick = () => { state.zoom = Math.max(0.25, state.zoom / 1.2); scheduleDraw(); };
    $("#compileBtn").onclick = async () => {
      try {
        toast("编译预检中…");
        const result = await api("/api/compile", {});
        if (result.status === "passed") toast(`编译通过（${result.checker_version || "compiler"}）`);
        else if (result.status === "unavailable") toast(result.reason || "未找到编译器", true);
        else toast(`编译${result.status}：${result.error_count ?? "?"} 个错误`, true);
      } catch (e) { toast(e.message, true); }
    };
    $("#verifyBtn").onclick = () => {
      const acc = state.info?.generatedAcceptance;
      if (acc) {
        $("#verifyBank").value = acc.bank || "VibeVisual";
        if (acc.mode) $("#verifyMode").value = acc.mode;
        $("#verifySection").value = acc.section || "wave";
        $("#verifyUsePlan").checked = true;
      } else {
        $("#verifyUsePlan").checked = false;
      }
      $("#verifyLog").textContent = "空闲。";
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
    minimap.addEventListener("click", (ev) => {
      if (!state.info) return;
      const rect = minimap.getBoundingClientRect();
      const x = (ev.clientX - rect.left) / rect.width * mapWidth();
      const y = mapHeight() - (ev.clientY - rect.top) / rect.height * mapHeight();
      frameAt(x, y);
    });
  }

  async function startVerify() {
    const mode = $("#verifyMode").value;
    const acceptance = { mode, section: $("#verifySection").value || "wave" };
    if (mode === "basic") acceptance.require_tick = false;
    if (mode === "terrain") acceptance.min_ground = 0;
    try {
      const usePlan = $("#verifyUsePlan").checked && !!state.info?.generatedAcceptance;
      const job = await api("/api/verify", {
        bank: $("#verifyBank").value.trim() || "VibeVisual",
        acceptance,
        use_plan: usePlan,
        tries: Number($("#verifyTries").value || 2),
      });
      state.job = job;
      $("#verifyLog").textContent = `[${job.started}] 运行中\n${job.command.join(" ")}`;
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
      const statusNames = { running: "运行中", passed: "通过", failed: "失败" };
      $("#verifyLog").textContent = `[${job.started}] ${statusNames[job.status] || job.status}\n${(job.log || "").slice(-6000)}\n${result}`;
      if (job.status !== "running") {
        clearInterval(state.jobTimer);
        $("#verifyConfirm").disabled = false;
        toast(job.status === "passed" ? "验证通过" : "验证失败", job.status !== "passed");
      }
    } catch (e) { /* 继续轮询 */ }
  }

  function bindKeyboard() {
    window.addEventListener("keydown", (ev) => {
      const tag = document.activeElement?.tagName;
      if (ev.key === "Escape") {
        $$(".modal").forEach((m) => m.classList.add("hidden"));
        return;
      }
      if (ev.ctrlKey && ev.key.toLowerCase() === "k") { ev.preventDefault(); openPalette(); return; }
      if (ev.ctrlKey && ev.key.toLowerCase() === "o") { ev.preventDefault(); $("#openBtn").click(); return; }
      if (ev.ctrlKey && ev.key.toLowerCase() === "s") { ev.preventDefault(); $("#saveBtn").click(); return; }
      if (ev.ctrlKey && ev.key.toLowerCase() === "z") {
        ev.preventDefault();
        (ev.shiftKey ? $("#redoBtn") : $("#undoBtn")).click();
        return;
      }
      if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
      const map = { v: "select", h: "height", f: "flags", t: "texture", c: "cliff", u: "unit", d: "doodad", p: "point", r: "region" };
      if (map[ev.key.toLowerCase()]) setTool(map[ev.key.toLowerCase()]);
    });
  }

  const COMMANDS = [
    { label: "AI 生成 Mod（自然语言）", shortcut: "", run: () => $("#aiBtn").click() },
    { label: "游戏内 UI 设计", shortcut: "", run: () => $("#uiBtn").click() },
    { label: "新建地图", shortcut: "", run: () => $("#newBtn").click() },
    { label: "打开地图", shortcut: "Ctrl+O", run: () => $("#openBtn").click() },
    { label: "另存为", shortcut: "Ctrl+S", run: () => $("#saveBtn").click() },
    { label: "地图属性", shortcut: "", run: openProps },
    { label: "撤销", shortcut: "Ctrl+Z", run: () => $("#undoBtn").click() },
    { label: "重做", shortcut: "Ctrl+Shift+Z", run: () => $("#redoBtn").click() },
    { label: "验证 2× + Bank", shortcut: "", run: () => $("#verifyBtn").click() },
    { label: "Galaxy 编译预检", shortcut: "", run: () => $("#compileBtn").click() },
    { label: "适应窗口", shortcut: "", run: fitView },
    { label: "工具：选择", shortcut: "V", run: () => setTool("select") },
    { label: "工具：高度笔刷", shortcut: "H", run: () => setTool("height") },
    { label: "工具：路径标记笔刷", shortcut: "F", run: () => setTool("flags") },
    { label: "工具：纹理笔刷", shortcut: "T", run: () => setTool("texture") },
    { label: "工具：悬崖等级笔刷", shortcut: "C", run: () => setTool("cliff") },
    { label: "工具：放置单位", shortcut: "U", run: () => setTool("unit") },
    { label: "工具：放置装饰物", shortcut: "D", run: () => setTool("doodad") },
    { label: "工具：出生点", shortcut: "P", run: () => setTool("point") },
    { label: "工具：区域", shortcut: "R", run: () => setTool("region") },
    { label: "切换浅色/深色主题", shortcut: "", run: () => $("#themeBtn").click() },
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
    setTool("select");
    loadNativeFunctions().then(refreshInfo);
  }

  boot();
})();
