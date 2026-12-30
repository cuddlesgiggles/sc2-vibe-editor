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
    nativeFunctions: { action: [], condition: [], event: [], value: [] },
    triggerGraphQuery: "",
    triggerModeSession: "",
    unitFiles: {},
    data: {
      catalogs: [], records: [], assets: [], filteredRecords: [], availableCatalogs: [],
      selectedCatalog: "", selectedRecord: null, detail: null,
      recordQuery: "", selectedAsset: null, pendingFile: null, tab: "catalog",
    },
    job: null,
    jobTimer: null,
    nativeTimer: null,
    nativeWritebackNotice: "",
    sync: { timer: null, busy: false, mutation: false, bannerEvent: null, lastEventId: localStorage.getItem("sc2ve-last-event") || "" },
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

  const KIND_LABELS = {
    unit: "单位", ability: "技能", effect: "效果", behavior: "Behavior",
    actor: "Actor", button: "按钮", upgrade: "升级", userdata: "UserData",
    other: "其它",
  };
  const KIND_COLORS = {
    unit: "#62cdeb", ability: "#7bd88f", effect: "#e6b450", behavior: "#ec7078",
    actor: "#b464dc", button: "#5ad2d2", upgrade: "#e6823c", userdata: "#c8d66b",
    other: "#8a98a8",
  };

  function renderLogicGraph() {
    const data = state.logic;
    if (!data) return "";
    const query = (state.logicQuery || "").trim().toLowerCase();
    const allOrder = data.order || Object.keys(KIND_LABELS);
    const groups = {};
    for (const node of data.nodes || []) (groups[node.kind] ||= []).push(node);
    const order = allOrder.filter((kind) => (groups[kind] || []).length);
    const colWidth = 250, nodeWidth = 206, nodeHeight = 34, rowGap = 12, pad = 24;
    const positions = {};
    let maxRows = 1;
    order.forEach((kind, col) => {
      const rows = (groups[kind] || []).slice().sort((a, b) => a.label.localeCompare(b.label));
      maxRows = Math.max(maxRows, rows.length);
      rows.forEach((node, row) => {
        positions[node.id] = { x: pad + col * colWidth, y: 54 + row * (nodeHeight + rowGap), kind };
      });
    });
    const width = pad * 2 + order.length * colWidth;
    const height = 54 + maxRows * (nodeHeight + rowGap) + pad;
    const parts = [];
    for (let i = 0; i < order.length; i++) {
      const kind = order[i];
      parts.push(`<text x="${pad + i * colWidth}" y="26" fill="${KIND_COLORS[kind] || "#8a98a8"}" font-family="Segoe UI, Microsoft YaHei" font-size="14" font-weight="600">${escapeHtml(KIND_LABELS[kind] || kind)} (${(groups[kind] || []).length})</text>`);
    }
    for (const edge of data.edges || []) {
      const a = positions[edge.from], b = positions[edge.to];
      if (!a || !b) continue;
      const x1 = a.x + nodeWidth, y1 = a.y + nodeHeight / 2;
      const x2 = b.x, y2 = b.y + nodeHeight / 2;
      const dim = query && !String(edge.from).toLowerCase().includes(query) && !String(edge.to).toLowerCase().includes(query);
      const mid = (x1 + x2) / 2;
      parts.push(`<path d="M ${x1} ${y1} C ${mid} ${y1}, ${mid} ${y2}, ${x2} ${y2}" fill="none" stroke="${dim ? "#22303d" : "#3e566b"}" stroke-width="1.2"/>`);
    }
    for (const node of data.nodes || []) {
      const p = positions[node.id];
      if (!p) continue;
      const match = !query || node.id.toLowerCase().includes(query) || node.label.toLowerCase().includes(query) || node.kind.toLowerCase().includes(query);
      const color = KIND_COLORS[node.kind] || KIND_COLORS.other;
      const label = node.label.length > 28 ? node.label.slice(0, 27) + "…" : node.label;
      parts.push(`<g data-logic-node="${escapeHtml(node.id)}" style="cursor:pointer" opacity="${match ? 1 : 0.18}">`);
      parts.push(`<rect x="${p.x}" y="${p.y}" width="${nodeWidth}" height="${nodeHeight}" rx="5" fill="#1b232d" stroke="${color}" stroke-width="1.4"/>`);
      parts.push(`<text x="${p.x + 8}" y="${p.y + 22}" fill="#dde4ec" font-family="Segoe UI, Microsoft YaHei" font-size="12">${escapeHtml(label)}</text>`);
      parts.push(`</g>`);
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}"><rect width="${width}" height="${height}" fill="#101820"/>${parts.join("")}</svg>`;
  }

  function renderLogicDetail(node) {
    if (!node) { $("#logicDetail").textContent = "点击节点查看字段。"; return; }
    const lines = [
      `类型: ${KIND_LABELS[node.kind] || node.kind} (${node.tag})`,
      `ID: ${node.rawId}`,
      `Parent: ${node.parent || "—"}`,
      `来源: ${node.member || "—"}`,
    ];
    for (const [key, value] of Object.entries(node.fields || {})) lines.push(`${key}: ${value}`);
    $("#logicDetail").textContent = lines.join("\n");
  }

  function bindLogicGraph() {
    const graph = $("#logicGraph");
    if (!graph) return;
    graph.addEventListener("click", (ev) => {
      const target = ev.target.closest("[data-logic-node]");
      if (!target) return;
      const node = (state.logic?.nodes || []).find((item) => item.id === target.dataset.logicNode);
      renderLogicDetail(node);
    });
  }

  async function openLogic() {
    try {
      const data = await api("/api/logic", undefined, "GET");
      state.logic = data;
      state.logicQuery = "";
      const stats = data.stats || {};
      const kinds = Object.entries(stats.kinds || {}).map(([k, v]) => `${KIND_LABELS[k] || k} ${v}`).join(" · ");
      $("#logicStats").textContent = `${stats.nodes || 0} 节点 · ${stats.edges || 0} 条引用 · ${kinds}${(data.missing || []).length ? ` · ${data.missing.length} 外链` : ""}`;
      $("#logicSearch").value = "";
      $("#logicGraph").innerHTML = renderLogicGraph();
      renderLogicDetail(null);
      $("#logicDialog").classList.remove("hidden");
    } catch (e) { toast(e.message, true); }
  }

  function stopNativePoll() {
    if (state.nativeTimer) { clearTimeout(state.nativeTimer); state.nativeTimer = null; }
  }

  function renderNativeStatus(st) {
    const labels = {
      idle: "未启动", starting: "启动中", loaded: "运行中", exited: "已退出",
      timeout: "等待超时", closed: "已关闭",
    };
    const parts = [labels[st.stage] || st.stage];
    if (st.pid) parts.push("PID " + st.pid);
    if (st.elapsed) parts.push(st.elapsed + "s");
    if (st.message) parts.push(st.message);
    $("#nativeStatus").textContent = parts.join(" · ");
    $("#nativeStatus").style.color = st.loaded ? "var(--ok)" : (st.stage === "starting" ? "var(--warn)" : "");
    $("#nativeOpenBtn").disabled = !!st.running;
    $("#nativeCloseBtn").disabled = !st.running;
    const writebackBtn = $("#nativeWritebackBtn");
    if (writebackBtn) writebackBtn.disabled = !st.copyChanged;
    const notice = $("#nativeSyncNotice");
    if (notice) {
      const bits = [];
      if (st.copyChanged) {
        state.nativeWritebackNotice = "";
        bits.push("原生副本有未回写改动（已保存）");
      }
      if (st.syncNotice) {
        state.nativeWritebackNotice = "";
        bits.push(st.syncNotice);
      }
      notice.textContent = bits.length ? bits.join(" · ") : (state.nativeWritebackNotice || "");
      notice.className = bits.length ? "hint warn" : (state.nativeWritebackNotice ? "hint ok" : "hint");
    }
    if (!st.loaded) {
      $("#nativeView").textContent = st.message || (st.running ? "等待编辑器窗口…" : "点击“启动原生编辑器”查看真实编辑器画面。");
    }
  }

  async function writebackNative() {
    try {
      const strategy = $("#nativeMergeStrategy") ? $("#nativeMergeStrategy").value : "auto";
      const result = await api("/api/native/writeback", { strategy });
      if (result.info) setInfo(result.info);
      const merge = result.merge || {};
      const text = merge.changed
        ? `已回写 ${merge.operations} 个成员（策略 ${merge.strategy}）`
        : "原生副本与网页内容一致，无需回写";
      state.nativeWritebackNotice = text;
      toast(merge.changed ? "原生编辑器改动已回写网页" : "没有需要回写的改动");
      const st = await api("/api/native/status", undefined, "GET");
      renderNativeStatus(st);
    } catch (e) {
      state.nativeWritebackNotice = "";
      $("#nativeSyncNotice").textContent = e.message;
      $("#nativeSyncNotice").className = "hint error";
      toast(e.message, true);
    }
  }

  async function pollNative() {
    if ($("#nativeDialog").classList.contains("hidden")) { stopNativePoll(); return; }
    try {
      const st = await api("/api/native/status", undefined, "GET");
      renderNativeStatus(st);
      if (st.loaded) {
        const view = $("#nativeView");
        let img = $("#nativeImg");
        if (!img) {
          view.textContent = "";
          img = document.createElement("img");
          img.id = "nativeImg";
          img.alt = "原生编辑器实时画面";
          img.onerror = () => { $("#nativeStatus").textContent = "截图抓取失败，稍后自动重试"; };
          view.appendChild(img);
        }
        img.src = "/api/native.png?t=" + Date.now();
      } else {
        const view = $("#nativeView");
        if (view.querySelector("img")) view.textContent = st.message || "等待编辑器窗口…";
      }
    } catch (e) {
      $("#nativeStatus").textContent = "状态查询失败：" + e.message;
    }
    state.nativeTimer = setTimeout(pollNative, 1500);
  }

  async function openNative() {
    $("#nativeDialog").classList.remove("hidden");
    try {
      const st = await api("/api/native/status", undefined, "GET");
      renderNativeStatus(st);
      stopNativePoll();
      if (st.running || st.loaded) pollNative();
    } catch (e) { toast(e.message, true); }
  }

  async function startNative() {
    $("#nativeOpenBtn").disabled = true;
    $("#nativeStatus").textContent = "正在启动原生编辑器，首次加载可能需要几十秒…";
    try {
      const st = await api("/api/native/open", {}, "POST");
      renderNativeStatus(st);
      stopNativePoll();
      pollNative();
    } catch (e) {
      $("#nativeOpenBtn").disabled = false;
      $("#nativeStatus").textContent = "启动失败：" + e.message;
      toast(e.message, true);
    }
  }

  async function closeNative() {
    try {
      const st = await api("/api/native/close", {}, "POST");
      stopNativePoll();
      renderNativeStatus(st);
      $("#nativeView").textContent = "点击“启动原生编辑器”查看真实编辑器画面。";
    } catch (e) { toast(e.message, true); }
  }

  async function reloadNative() {
    try {
      await api("/api/native/close", {}, "POST");
      stopNativePoll();
      $("#nativeView").textContent = "正在重新加载当前地图快照…";
      const st = await api("/api/native/open", {}, "POST");
      renderNativeStatus(st);
      pollNative();
    } catch (e) { toast(e.message, true); }
  }

  async function refreshNative() {
    try {
      const st = await api("/api/native/status", undefined, "GET");
      renderNativeStatus(st);
      if (st.loaded) {
        const img = $("#nativeImg");
        if (img) img.src = "/api/native.png?t=" + Date.now();
      }
    } catch (e) { toast(e.message, true); }
  }

  function triggerParamText(param) {
    if (!param) return "";
    const expr = param.expression;
    if (expr) {
      const id = expr.id || "";
      if (expr.kind === "variable") {
        const item = (state.info?.triggerVariables || []).find((v) => v.id === id);
        return `变量:${item?.name || id}`;
      }
      if (expr.kind === "trigger") {
        const item = (state.info?.triggers || []).find((t) => t.id === id);
        return `触发器:${item?.name || id}`;
      }
      if (expr.kind === "function_call") {
        const callsMap = {};
        for (const call of state.info?.triggerCalls || []) callsMap[call.id] = call;
        if (!callsMap[id]) return `表达式:${id}`;
        return `表达式:${triggerCallText(id, callsMap)}`;
      }
      if (expr.kind === "preset") return `预设:${expr.id}`;
      if (expr.kind === "parameter") return `参数:${expr.id}`;
      return `${expr.kind}:${id}`;
    }
    if (param.value !== null && param.value !== undefined && param.value !== "") return String(param.value);
    if (param.value_id) return `触发器:${param.value_id}`;
    if (param.missing) return "缺参数";
    return "";
  }

  function triggerCallText(callId, calls) {
    const call = calls[callId];
    if (!call) return callId;
    const params = (call.parameters || []).map(triggerParamText).filter(Boolean).join(", ");
    return (call.name || "?") + (params ? `(${params})` : "");
  }

  function renderTriggerGraph() {
    const triggers = state.info?.triggers || [];
    const calls = {};
    for (const call of state.info?.triggerCalls || []) calls[call.id] = call;
    const functions = state.info?.triggerFunctions || [];
    const variables = state.info?.triggerVariables || [];
    const query = (state.triggerGraphQuery || "").trim().toLowerCase();
    const matches = (text) => !query || String(text).toLowerCase().includes(query);
    const parts = [];
    let y = 20;
    for (const trigger of triggers) {
      const rows = [];
      for (const id of trigger.events || []) rows.push(["事件", id, "#62cdeb"]);
      for (const id of trigger.conditions || []) rows.push(["条件", id, "#dcc346"]);
      for (const id of trigger.actions || []) rows.push(["动作", id, "#7bd88f"]);
      const blockHeight = Math.max(60, rows.length * 30 + 20);
      const triggerText = `${trigger.name || trigger.id} ${trigger.id} ${rows.map((row) => triggerCallText(row[1], calls)).join(" ")}`;
      const dim = !matches(triggerText);
      parts.push(`<g data-graph-trigger="${escapeHtml(trigger.id)}" style="cursor:pointer" opacity="${dim ? 0.18 : 1}">`);
      parts.push(`<rect x="20" y="${y}" width="240" height="${blockHeight}" rx="6" fill="#252f3b" stroke="#62cdeb"/>`);
      parts.push(`<text x="34" y="${y + 26}" fill="#dde4ec" font-family="Segoe UI, Microsoft YaHei" font-size="14" font-weight="600">${escapeHtml(trigger.name || trigger.id)}</text>`);
      parts.push(`<text x="34" y="${y + 46}" fill="#8a98a8" font-family="Consolas" font-size="11">${escapeHtml(trigger.id)}</text>`);
      parts.push(`</g>`);
      let ry = y + 18;
      for (const [kind, id, color] of rows) {
        const text = `${kind}: ${triggerCallText(id, calls)}`;
        const rowDim = !matches(text) && !matches(trigger.name || trigger.id);
        parts.push(`<g data-graph-trigger="${escapeHtml(trigger.id)}" data-graph-call="${escapeHtml(id)}" style="cursor:pointer" opacity="${rowDim && query ? 0.18 : 1}">`);
        parts.push(`<line x1="260" y1="${y + 30}" x2="308" y2="${ry}" stroke="#33404f" stroke-width="1.5"/>`);
        parts.push(`<rect x="308" y="${ry - 14}" width="${Math.min(660, 130 + text.length * 7)}" height="24" rx="4" fill="#1b232d" stroke="${color}"/>`);
        parts.push(`<text x="316" y="${ry + 2}" fill="#dde4ec" font-family="Segoe UI, Microsoft YaHei" font-size="12">${escapeHtml(text)}</text>`);
        parts.push(`</g>`);
        ry += 30;
      }
      y += blockHeight + 24;
    }
    const sectionsY = y + 12;
    const columns = [
      { title: `自定义函数 (${functions.length})`, color: "#e6b450", x: 20, rows: functions.map((fn) => ({
        text: `${fn.name || fn.id} · ${fn.kind === "Action" ? "Action/void" : "Function/" + (fn.return_type || "void")}` +
          ` · 参数[${(fn.parameters || []).map((p) => `${p.name}:${p.type}`).join(", ") || "无"}]` +
          ` · 函数体[${(fn.body || []).map((id) => triggerCallText(id, calls)).join("; ") || "空"}]`,
      })) },
      { title: `变量 (${variables.length})`, color: "#b464dc", x: 530, rows: variables.map((v) => {
        const ownerName = v.owner ? ((triggers.find((t) => t.id === v.owner)?.name) ||
          (functions.find((f) => f.id === v.owner)?.name) || v.owner) : "";
        return {
          text: `${v.name || v.id} · ${v.type || "?"} · ${v.scope === "local" ? "局部@" + ownerName : "全局"}` +
            (v.initial ? ` = ${v.initial.value ?? v.initial.preset ?? v.initial.value_type ?? "?"}` : ""),
        };
      }) },
    ];
    let maxY = sectionsY;
    for (const column of columns) {
      let cy = sectionsY;
      parts.push(`<text x="${column.x}" y="${cy + 14}" fill="${column.color}" font-family="Segoe UI, Microsoft YaHei" font-size="13" font-weight="600">${escapeHtml(column.title)}</text>`);
      cy += 26;
      if (!column.rows.length) {
        parts.push(`<text x="${column.x}" y="${cy + 12}" fill="#8a98a8" font-family="Segoe UI, Microsoft YaHei" font-size="12">暂无</text>`);
        cy += 26;
      }
      for (const row of column.rows) {
        const dim = !matches(row.text);
        parts.push(`<rect x="${column.x}" y="${cy}" width="490" height="24" rx="4" fill="#1b232d" stroke="${column.color}" opacity="${dim ? 0.18 : 1}"/>`);
        parts.push(`<text x="${column.x + 8}" y="${cy + 16}" fill="#dde4ec" font-family="Segoe UI, Microsoft YaHei" font-size="11" opacity="${dim ? 0.18 : 1}">${escapeHtml(row.text.length > 72 ? row.text.slice(0, 71) + "…" : row.text)}</text>`);
        cy += 30;
      }
      maxY = Math.max(maxY, cy);
    }
    const height = Math.max(120, maxY + 20);
    const stats = $("#triggerGraphStats");
    if (stats) {
      stats.textContent = `触发器 ${triggers.length} · 节点 ${Object.keys(calls).length} · 函数 ${functions.length} · 变量 ${variables.length}`;
    }
    return `<svg xmlns="http://www.w3.org/2000/svg" width="1040" height="${height}" viewBox="0 0 1040 ${height}"><rect width="1040" height="${height}" fill="#101820"/>${parts.join("")}</svg>`;
  }

  function bindTriggerGraph() {
    const graph = $("#triggerGraph");
    if (!graph) return;
    graph.addEventListener("click", (ev) => {
      const node = ev.target.closest("[data-graph-trigger]");
      if (!node || !state.info) return;
      const trigger = (state.info.triggers || []).find((t) => t.id === node.dataset.graphTrigger);
      if (!trigger) return;
      state.selectedTrigger = trigger;
      state.selected = null;
      const triggerTab = document.querySelector('.tabs button[data-tab="triggers"]');
      if (triggerTab && !triggerTab.classList.contains("active")) triggerTab.click();
      $$("#triggerList button").forEach((b) =>
        b.classList.toggle("selected", b.dataset.trigger === trigger.id));
      $("#triggerGraphDialog").classList.add("hidden");
      updateInspector();
      scheduleDraw();
      toast(`已定位触发器 ${trigger.name || trigger.id}`);
    });
  }

  function triggerOwnerName(id) {
    const trigger = (state.info?.triggers || []).find((t) => t.id === id);
    if (trigger) return `触发器:${trigger.name || trigger.id}`;
    const fn = (state.info?.triggerFunctions || []).find((f) => f.id === id);
    if (fn) return `函数:${fn.name || fn.id}`;
    return id || "";
  }

  function renderTriggerLib() {
    const vars = state.info?.triggerVariables || [];
    const funcs = state.info?.triggerFunctions || [];
    const triggers = state.info?.triggers || [];
    const calls = state.info?.triggerCalls || [];
    const varList = $("#triggerVarList");
    if (varList) {
      varList.innerHTML = vars.length ? vars.map((v) =>
        `<div class="action-row"><span>${escapeHtml(v.name || v.id)} <span class="tag">${escapeHtml(v.type || "?")}</span>` +
        `<span class="tag">${v.scope === "local" ? "局部@" + escapeHtml(triggerOwnerName(v.owner)) : "全局"}</span>` +
        (v.initial ? ` <span class="muted">= ${escapeHtml(v.initial.value ?? v.initial.preset ?? v.initial.value_type ?? "?")}</span>` : "") +
        `</span><button data-remove-var="${escapeHtml(v.id)}" title="删除变量">×</button></div>`).join("")
        : '<span class="muted">暂无变量。</span>';
      $$("#triggerVarList [data-remove-var]").forEach((btn) => {
        btn.onclick = () => triggerAction({ action: "remove_variable", variable: btn.dataset.removeVar });
      });
    }
    const funcList = $("#triggerFuncList");
    if (funcList) {
      funcList.innerHTML = funcs.length ? funcs.map((fn) =>
        `<div class="action-row"><span>${escapeHtml(fn.name || fn.id)} <span class="tag">${fn.kind === "Action" ? "Action" : "Function/" + escapeHtml(fn.return_type || "void")}</span>` +
        `<span class="muted"> (${escapeHtml((fn.parameters || []).map((p) => `${p.name}:${p.type}`).join(", ") || "无参数")})</span>` +
        `<span class="muted"> 体 ${(fn.body || []).length} 调用</span></span>` +
        `<button data-remove-func="${escapeHtml(fn.id)}" title="删除函数">×</button></div>`).join("")
        : '<span class="muted">暂无自定义函数。</span>';
      $$("#triggerFuncList [data-remove-func]").forEach((btn) => {
        btn.onclick = () => triggerAction({ action: "remove_function", function: btn.dataset.removeFunc });
      });
    }
    const ownerSelect = $("#newVarOwner");
    if (ownerSelect) {
      const current = ownerSelect.value;
      const owners = [
        ...triggers.map((t) => [t.id, `触发器：${t.name || t.id}`]),
        ...funcs.map((f) => [f.id, `函数：${f.name || f.id}`]),
      ];
      ownerSelect.innerHTML = owners.map(([val, text]) =>
        `<option value="${escapeHtml(val)}">${escapeHtml(text)}</option>`).join("") ||
        `<option value="">（无触发器/函数）</option>`;
      if (owners.some(([val]) => val === current)) ownerSelect.value = current;
    }
    const bodyBox = $("#newFuncBody");
    if (bodyBox) {
      bodyBox.innerHTML = calls.length ? calls.map((call) =>
        `<label class="row"><input type="checkbox" value="${escapeHtml(call.id)}"> ` +
        `${escapeHtml(call.name || call.id)} <span class="muted">(${escapeHtml(call.id)})</span></label>`).join("")
        : '<span class="muted">暂无可用 FunctionCall。</span>';
    }
  }

  function openTriggerLib() {
    renderTriggerLib();
    $("#triggerLibDialog").classList.remove("hidden");
  }

  async function addTriggerVariable() {
    const payload = {
      action: "add_variable",
      name: $("#newVarName").value.trim(),
      type: $("#newVarType").value,
      scope: $("#newVarScope").value,
      initial: $("#newVarInitial").value,
    };
    if (payload.scope === "local") payload.owner = $("#newVarOwner").value;
    if (!payload.name) { toast("请输入变量名", true); return; }
    await triggerAction(payload);
    $("#newVarName").value = "";
  }

  async function addTriggerFunction() {
    const kind = $("#newFuncKind").value;
    const params = [];
    for (const part of $("#newFuncParams").value.split(",")) {
      const text = part.trim();
      if (!text) continue;
      if (!text.includes(":")) { toast(`参数格式应为 name:type，收到 ${text}`, true); return; }
      const index = text.indexOf(":");
      params.push({ name: text.slice(0, index).trim(), type: text.slice(index + 1).trim() });
    }
    const body = $$("#newFuncBody input[type=checkbox]:checked").map((node) => node.value);
    const payload = {
      action: "add_function",
      name: $("#newFuncName").value.trim(),
      kind,
      return_type: kind === "Function" ? $("#newFuncReturn").value : "void",
      return_value: $("#newFuncReturnValue").value,
      parameters: params,
      body,
    };
    if (!payload.name) { toast("请输入函数名", true); return; }
    await triggerAction(payload);
    $("#newFuncName").value = "";
    $("#newFuncParams").value = "";
    $("#newFuncReturnValue").value = "";
  }

  function updateInspector() {
    const el = $("#inspector");
    if (state.selectedTrigger) {
      const tr = (state.info?.triggers || []).find((t) => t.id === state.selectedTrigger.id) || state.selectedTrigger;
      const nameKeys = { events: "eventNames", conditions: "conditionNames", actions: "actionNames" };
      const named = (key) => (tr[nameKeys[key]] || tr[key] || []).join(", ") || "—";
      const rowHtml = (ids, names, kind) => (ids || []).map((id, index) => `
        <div class="action-row">
          <span>${escapeHtml((names || ids)[index] || id)}</span>
          <button data-remove-node="${escapeHtml(id)}" data-remove-kind="${kind}" title="删除">×</button>
        </div>`).join("");
      const rows = (id, names, kind) => `<div class="action-rows">${rowHtml(id, names, kind) || '<span class="muted">无</span>'}</div>`;
      el.innerHTML = `<div class="tag">触发器</div>
        <div class="field"><span>名称（英文/数字，用于 Galaxy 符号）</span>
          <div class="inline-edit">
            <input id="triggerNameInput" value="${escapeHtml(tr.name || "")}">
            <button id="triggerRenameBtn">改名</button>
          </div>
        </div>
        ${field("Id", tr.id)}
        <div id="triggerModeInline" class="hint"></div>
        ${field("事件", named("events"))}
        <div class="field"><span>条件</span>${rows(tr.conditions, tr.conditionNames, "Condition")}</div>
        <div class="field"><span>动作</span>${rows(tr.actions, tr.actionNames, "Action")}</div>
        <div class="field"><span>添加节点</span>
          <select id="addNodeKind">
            <option value="action">动作</option>
            <option value="condition">条件</option>
          </select>
          <select id="addNodeSource">
            <option value="native">原生函数</option>
            <option value="custom">自定义函数（本地 FunctionDef）</option>
          </select>
          <input id="addNodeSearch" placeholder="搜索函数名…">
          <select id="addNodeFunc"></select>
          <div id="addNodeParams"></div>
        </div>
        <div class="actions">
          <button id="addNodeBtn" class="accent">添加节点</button>
          <button id="triggerDeleteBtn" title="删除触发器">删除触发器</button>
        </div>
        <div class="hint">参数支持字面量、变量引用、触发器引用；自定义 Action/Function 在「变量/函数」中管理。</div>`;
      $$("[data-remove-node]").forEach((btn) => {
        btn.onclick = () => triggerAction({ action: "remove", trigger: tr.id,
          call: btn.dataset.removeNode, kind: btn.dataset.removeKind });
      });
      $("#triggerRenameBtn").onclick = () => {
        const name = $("#triggerNameInput").value.trim();
        if (!name) { toast("触发器名称不能为空", true); return; }
        triggerAction({ action: "rename_trigger", trigger: tr.id, name });
      };
      $("#triggerDeleteBtn").onclick = () => {
        if (!confirm(`确定删除触发器 ${tr.name || tr.id} 及其未共享节点？`)) return;
        triggerAction({ action: "remove_trigger", trigger: tr.id });
      };
      const kindSelect = $("#addNodeKind");
      const sourceSelect = $("#addNodeSource");
      const searchInput = $("#addNodeSearch");
      const funcSelect = $("#addNodeFunc");
      const paramsBox = $("#addNodeParams");
      const addBtn = $("#addNodeBtn");
      const literalTypes = new Set(["int", "fixed", "float", "bool", "string", "text"]);
      function compatibleCustomFunctions() {
        const kind = kindSelect.value === "condition" ? "Condition" : "Action";
        return (state.info?.triggerFunctions || []).filter((fn) => {
          const returnType = fn.kind === "Action" ? "void" : fn.return_type;
          return kind === "Condition" ? returnType === "bool" : returnType === "void";
        });
      }
      function currentFnSpec() {
        if (sourceSelect.value === "custom") {
          const fn = (state.info?.triggerFunctions || []).find((f) => f.id === funcSelect.value);
          if (!fn) return null;
          return {
            id: fn.id, name: fn.name || fn.id, source: "custom",
            parameters: (fn.parameters || []).map((p) => ({
              name: p.name || "param", type: p.type || "int",
            })),
          };
        }
        const fn = (state.nativeFunctions[kindSelect.value] || []).find((item) => item.name === funcSelect.value);
        if (!fn) return null;
        return {
          name: fn.name, source: "native",
          parameters: (fn.parameters || []).map((raw, index) => {
            const parts = String(raw).split(" ");
            return { type: parts[0], name: parts.slice(1).join(" ") || `参数${index + 1}` };
          }),
        };
      }
      function fillModeValue(box, mode, type, index, trigger, prefix) {
        if (mode === "variable") {
          const candidates = (state.info?.triggerVariables || []).filter(
            (v) => v.scope === "global" || v.owner === trigger.id);
          box.innerHTML = `<select class="${prefix}Variable" data-index="${index}">` +
            (candidates.length
              ? candidates.map((v) => `<option value="${escapeHtml(v.id)}">${escapeHtml(v.name || v.id)} (${escapeHtml(v.type || "?")}${v.scope === "local" ? " 局部" : ""})</option>`).join("")
              : '<option value="">（无可用变量，请先在「变量/函数」添加）</option>') + `</select>`;
        } else if (mode === "trigger") {
          box.innerHTML = `<select class="${prefix}Trigger" data-index="${index}">` +
            (state.info?.triggers || []).map((t) =>
              `<option value="${escapeHtml(t.id)}">${escapeHtml(t.name || t.id)}</option>`).join("") + `</select>`;
        } else {
          box.innerHTML = `<input class="${prefix}Input" data-index="${index}" data-type="${escapeHtml(type)}" placeholder="字面量 (${escapeHtml(type)})">`;
        }
      }
      function nestedSpecForRow(row) {
        const sourceSelect = row.querySelector(".nested-source");
        const funcSelect = row.querySelector(".nested-func");
        if (!sourceSelect || !funcSelect || !funcSelect.value) return null;
        if (sourceSelect.value === "custom") {
          const fn = (state.info?.triggerFunctions || []).find((f) => f.id === funcSelect.value);
          if (!fn) return null;
          return {
            id: fn.id, name: fn.name || fn.id, source: "custom",
            parameters: (fn.parameters || []).map((p) => ({
              name: p.name || "param", type: p.type || "int",
            })),
          };
        }
        const fn = (state.nativeFunctions.value || []).find((item) => item.name === funcSelect.value);
        if (!fn) return null;
        return {
          name: fn.name, source: "native",
          parameters: (fn.parameters || []).map((raw, idx) => {
            const parts = String(raw).split(" ");
            return { type: parts[0], name: parts.slice(1).join(" ") || `参数${idx + 1}` };
          }),
        };
      }
      function renderNestedCall(row) {
        const sourceSelect = row.querySelector(".nested-source");
        const funcSelect = row.querySelector(".nested-func");
        const nestedBox = row.querySelector(".nested-params");
        if (!sourceSelect || !funcSelect || !nestedBox) return;
        const previous = funcSelect.value;
        if (sourceSelect.value === "custom") {
          const functions = (state.info?.triggerFunctions || []).filter(
            (fn) => fn.kind !== "Action" && fn.return_type && fn.return_type !== "void");
          funcSelect.innerHTML = functions.map((fn) =>
            `<option value="${escapeHtml(fn.id)}">${escapeHtml(fn.name || fn.id)} (${escapeHtml(fn.return_type || "?")})</option>`).join("");
        } else {
          const functions = state.nativeFunctions.value || [];
          funcSelect.innerHTML = functions.map((item) =>
            `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)} (${escapeHtml(item.return_type || "?")})${item.parameters?.length ? " · " + escapeHtml(item.parameters.join(", ")) : ""}</option>`).join("");
        }
        if (previous && Array.from(funcSelect.options).some((opt) => opt.value === previous)) {
          funcSelect.value = previous;
        }
        const spec = nestedSpecForRow(row);
        if (!spec) { nestedBox.innerHTML = ""; return; }
        nestedBox.innerHTML = (spec.parameters || []).map((param, idx) =>
          `<div class="param-row nested-param" data-nested-index="${idx}">
             <span class="param-label">${escapeHtml(param.name)} (${escapeHtml(param.type)})</span>
             <select class="nested-mode" data-index="${idx}">
               <option value="literal">字面量</option>
               <option value="variable">变量</option>
               <option value="trigger">触发器</option>
             </select>
             <div class="nested-value" data-index="${idx}"></div>
           </div>`).join("");
        Array.from(nestedBox.querySelectorAll(".nested-param")).forEach((nestedRow, idx) => {
          const modeSelect = nestedRow.querySelector(".nested-mode");
          const valueBox = nestedRow.querySelector(".nested-value");
          const type = (spec.parameters[idx] || {}).type || "int";
          modeSelect.onchange = () =>
            fillModeValue(valueBox, modeSelect.value, type, idx, tr, "nestedParam");
          fillModeValue(valueBox, modeSelect.value, type, idx, tr, "nestedParam");
        });
      }
      function renderParamValue(row, index, type) {
        const mode = row.querySelector(".param-mode").value;
        const box = row.querySelector(".param-value");
        if (mode === "call") {
          box.innerHTML = `<div class="nested-call">
            <select class="nested-source"><option value="native">原生函数</option><option value="custom">自定义函数</option></select>
            <select class="nested-func"></select>
            <div class="nested-params"></div>
          </div>`;
          const sourceSelect = box.querySelector(".nested-source");
          const funcSelect = box.querySelector(".nested-func");
          sourceSelect.onchange = () => renderNestedCall(row);
          funcSelect.onchange = () => renderNestedCall(row);
          renderNestedCall(row);
        } else {
          fillModeValue(box, mode, type, index, tr, "nodeParam");
        }
      }
      function renderParams() {
        const spec = currentFnSpec();
        if (!spec) { paramsBox.innerHTML = ""; return; }
        if (!(spec.parameters || []).length) {
          paramsBox.innerHTML = '<div class="hint">该函数无参数。</div>';
          return;
        }
        paramsBox.innerHTML = spec.parameters.map((param, index) =>
          `<div class="param-row" data-param-index="${index}">
             <span class="param-label">${escapeHtml(param.name)} (${escapeHtml(param.type)})${literalTypes.has(param.type) ? "" : " · 仅支持变量/触发器引用"}</span>
             <select class="param-mode" data-index="${index}">
               <option value="literal">字面量</option>
               <option value="variable">变量引用</option>
               <option value="trigger">触发器引用</option>
               <option value="call">函数表达式</option>
             </select>
             <div class="param-value" data-index="${index}"></div>
           </div>`).join("");
        $$("#addNodeParams .param-row").forEach((row, index) => {
          row.querySelector(".param-mode").onchange = () =>
            renderParamValue(row, index, spec.parameters[index].type);
          renderParamValue(row, index, spec.parameters[index].type);
        });
      }
      function renderFunctions() {
        const q = (searchInput.value || "").trim().toLowerCase();
        if (sourceSelect.value === "custom") {
          const functions = compatibleCustomFunctions().filter(
            (fn) => !q || String(fn.name || "").toLowerCase().includes(q));
          funcSelect.innerHTML = functions.map((fn) =>
            `<option value="${escapeHtml(fn.id)}">${escapeHtml(fn.name || fn.id)}${fn.parameters?.length ? " (" + escapeHtml(fn.parameters.map((p) => `${p.name}:${p.type}`).join(", ")) + ")" : ""}</option>`).join("");
        } else {
          const functions = (state.nativeFunctions[kindSelect.value] || []).filter(
            (item) => !q || item.name.toLowerCase().includes(q));
          funcSelect.innerHTML = functions.slice(0, 120).map((item) =>
            `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)}${item.parameters?.length ? " (" + escapeHtml(item.parameters.join(", ")) + ")" : ""}</option>`).join("");
        }
        renderParams();
      }
      kindSelect.onchange = renderFunctions;
      sourceSelect.onchange = renderFunctions;
      searchInput.oninput = renderFunctions;
      funcSelect.onchange = renderParams;
      renderFunctions();
      addBtn.onclick = () => {
        const kind = kindSelect.value === "condition" ? "Condition" : "Action";
        const spec = currentFnSpec();
        if (!spec) { toast("请选择函数", true); return; }
        const parameters = [];
        const parameterExpressions = [];
        for (const row of $$("#addNodeParams > .param-row")) {
          const mode = row.querySelector(".param-mode").value;
          if (mode === "variable") {
            const node = row.querySelector(".nodeParamVariable");
            if (!node || !node.value) { toast("请选择变量（或先添加变量）", true); return; }
            parameters.push("");
            parameterExpressions.push({ kind: "variable", id: node.value });
          } else if (mode === "trigger") {
            const node = row.querySelector(".nodeParamTrigger");
            if (!node || !node.value) { toast("请选择触发器", true); return; }
            parameters.push("");
            parameterExpressions.push({ kind: "trigger", id: node.value });
          } else if (mode === "call") {
            const nestedSpec = nestedSpecForRow(row);
            if (!nestedSpec) { toast("请选择表达式函数（需有返回值）", true); return; }
            const nestedParams = [];
            const nestedExprs = [];
            for (const nestedRow of Array.from(row.querySelectorAll(".nested-param"))) {
              const nestedMode = nestedRow.querySelector(".nested-mode").value;
              if (nestedMode === "variable") {
                const node = nestedRow.querySelector(".nestedParamVariable");
                if (!node || !node.value) { toast("请选择嵌套变量", true); return; }
                nestedParams.push("");
                nestedExprs.push({ kind: "variable", id: node.value });
              } else if (nestedMode === "trigger") {
                const node = nestedRow.querySelector(".nestedParamTrigger");
                if (!node || !node.value) { toast("请选择嵌套触发器", true); return; }
                nestedParams.push("");
                nestedExprs.push({ kind: "trigger", id: node.value });
              } else {
                const node = nestedRow.querySelector(".nestedParamInput");
                nestedParams.push(node ? node.value : "");
                nestedExprs.push(null);
              }
            }
            parameters.push("");
            parameterExpressions.push({
              kind: "call_expression",
              source: nestedSpec.source,
              function: nestedSpec.source === "custom" ? nestedSpec.id : nestedSpec.name,
              parameters: nestedParams,
              parameterExpressions: nestedExprs,
            });
          } else {
            const node = row.querySelector(".nodeParamInput");
            parameters.push(node ? node.value : "");
            parameterExpressions.push(null);
          }
        }
        triggerAction({
          action: "add", trigger: tr.id, kind, source: spec.source,
          function: spec.source === "custom" ? spec.id : spec.name,
          parameters, parameterExpressions,
        });
      };
      updateTriggerMode();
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
    updateTriggerMode();
    loadPreview(info.previewUrl);
    scheduleDraw();
  }

  function updateTriggerMode() {
    const select = $("#triggerMapScriptMode");
    const hint = $("#triggerModeHint");
    const inline = $("#triggerModeInline");
    if (!select) return;
    const info = state.info;
    if (!info) {
      if (hint) { hint.textContent = ""; hint.className = "hint"; }
      if (inline) inline.textContent = "";
      return;
    }
    if (state.triggerModeSession !== info.session) {
      state.triggerModeSession = info.session;
      select.value = info.mapScriptCustom ? "xml-only" : "regenerate";
    }
    const custom = !!info.mapScriptCustom;
    const value = select.value;
    if (hint) {
      if (custom) {
        hint.className = value === "regenerate" ? "hint error" : "hint";
        hint.textContent = value === "overwrite"
          ? "将覆盖自定义 MapScript.galaxy 并按触发器重新生成（可从历史撤销；原图不变）。"
          : value === "xml-only"
            ? "检测到自定义 MapScript.galaxy：当前只修改 Triggers/TriggerStrings XML，不重生成 MapScript；游戏仍运行原自定义脚本。"
            : "当前 MapScript 是自定义脚本，此模式会被拒绝；请选择「仅修改触发器 XML」或「覆盖并重生成」。";
      } else {
        hint.className = "hint";
        hint.textContent = value === "xml-only"
          ? "仅修改触发器 XML，不重生成 MapScript（需自行维护脚本）。"
          : value === "overwrite"
            ? "按触发器重新生成并覆盖 MapScript（普通地图通常无需选此模式）。"
            : "触发器改动后自动重新生成 MapScript.galaxy。";
      }
    }
    if (inline) {
      const label = select.options[select.selectedIndex]?.text || value;
      inline.textContent = `MapScript 模式：${label}${custom ? " · 检测到自定义 MapScript" : ""}`;
    }
  }

  async function refreshInfo() {
    try {
      const info = await api("/api/info", undefined, "GET");
      setInfo(info);
    } catch (e) {
      $("#empty").classList.remove("hidden");
    }
  }

  function hideSyncBanner() {
    state.sync.bannerEvent = null;
    $("#syncBanner").classList.add("hidden");
  }

  function showSyncBanner(event) {
    state.sync.bannerEvent = event;
    $("#syncBannerText").textContent = event.message || "检测到外部更新";
    $("#syncReloadBtn").classList.toggle("hidden", event.status !== "pending");
    $("#syncOpenBtn").classList.toggle("hidden", event.status !== "available");
    $("#syncBanner").classList.remove("hidden");
  }

  async function pollSync() {
    if (state.sync.busy) return;
    state.sync.busy = true;
    try {
      const data = await api("/api/sync", undefined, "GET");
      const events = data.events || [];
      const latest = events[events.length - 1];
      let needRefresh = false;
      if (latest && latest.id !== state.sync.lastEventId) {
        state.sync.lastEventId = latest.id;
        localStorage.setItem("sc2ve-last-event", latest.id);
        if (latest.status === "applied") {
          hideSyncBanner();
          toast(latest.message || "已同步外部更新");
          needRefresh = true;
        } else if (latest.status === "pending") {
          showSyncBanner(latest);
          toast(latest.message || "外部有更新，等待确认", true);
        } else if (latest.status === "available") {
          showSyncBanner(latest);
          toast(latest.message || "MCP 有新地图", false);
        }
      }
      if (data.reloaded) needRefresh = true;
      if (!state.sync.mutation && state.info && data.session
          && data.session === state.info.session
          && data.revision && data.revision !== state.info.revision) {
        needRefresh = true;
      } else if (state.sync.mutation) {
        needRefresh = false;
      }
      if (needRefresh) await refreshInfo();
    } catch (e) {
      /* 服务暂时不可用则继续轮询 */
    } finally {
      state.sync.busy = false;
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
    const labels = {
      add: "节点已添加", remove: "节点已删除",
      add_trigger: "触发器已新建", rename_trigger: "触发器已改名",
      remove_trigger: "触发器已删除", add_variable: "变量已添加",
      remove_variable: "变量已删除", add_function: "自定义函数已添加",
      remove_function: "自定义函数已删除",
    };
    state.sync.mutation = true;
    const modeSelect = $("#triggerMapScriptMode");
    const mapScriptMode = payload.mapScriptMode || (modeSelect ? modeSelect.value : "regenerate");
    const request = { ...payload, mapScriptMode };
    try {
      const previousId = payload.trigger || state.selectedTrigger?.id || "";
      const info = await api("/api/trigger/action", request);
      setInfo(info);
      if (payload.action === "add_trigger") {
        state.selectedTrigger = (info.triggers || []).find((t) => t.name === payload.name) || null;
      } else if (payload.action === "remove_trigger") {
        state.selectedTrigger = null;
      } else {
        state.selectedTrigger = (info.triggers || []).find((t) => t.id === previousId) || null;
      }
      updateInspector();
      if (payload.action === "add_trigger" && state.selectedTrigger) {
        $$("#triggerList button").forEach((b) =>
          b.classList.toggle("selected", b.dataset.trigger === state.selectedTrigger.id));
      }
      if (!$("#triggerGraphDialog").classList.contains("hidden")) renderTriggerGraph();
      if (!$("#triggerLibDialog").classList.contains("hidden")) renderTriggerLib();
      let message = labels[payload.action] || "触发器已更新";
      if (mapScriptMode === "xml-only") message += "（仅触发器 XML，未重生成 MapScript）";
      else if (mapScriptMode === "overwrite") message += "（已覆盖并重生成 MapScript）";
      toast(message);
    } catch (e) { toast(e.message, true); }
    finally { state.sync.mutation = false; }
  }

  async function loadNativeFunctions() {
    try {
      const [actions, conditions, events, values] = await Promise.all([
        api("/api/native/search?kind=action&limit=1200", undefined, "GET"),
        api("/api/native/search?kind=condition&limit=1200", undefined, "GET"),
        api("/api/native/search?kind=event&limit=500", undefined, "GET"),
        api("/api/native/search?kind=value&limit=1200", undefined, "GET"),
      ]);
      state.nativeFunctions = {
        action: actions.functions || [], condition: conditions.functions || [],
        event: events.functions || [], value: values.functions || [],
      };
    } catch (e) { state.nativeFunctions = { action: [], condition: [], event: [], value: [] }; }
    populateTriggerEvents();
  }

  function populateTriggerEvents() {
    const select = $("#newTriggerEvent");
    if (!select) return;
    const current = select.value;
    const events = (state.nativeFunctions.event || []).filter(
      (item) => !(item.parameters || []).length);
    const preferred = events.some((item) => item.name === "TriggerAddEventMapInit")
      ? "TriggerAddEventMapInit" : (events[0]?.name || "");
    select.innerHTML = `<option value="">无事件</option>` + events.map((item) =>
      `<option value="${escapeHtml(item.name)}">${escapeHtml(item.name)}</option>`).join("");
    select.value = current && events.some((item) => item.name === current) ? current : preferred;
  }

  // ---------- deep custom unit designer ----------
  function bindUnitFile(key, fileSelector, pathSelector, dir) {
    const input = $(fileSelector);
    if (!input) return;
    input.onchange = () => {
      const file = input.files && input.files[0];
      if (!file) { delete state.unitFiles[key]; return; }
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || "");
        const base64 = result.includes(",") ? result.slice(result.indexOf(",") + 1) : result;
        state.unitFiles[key] = { name: file.name, base64, size: file.size };
        const pathInput = $(pathSelector);
        if (pathInput) pathInput.value = `Assets\\${dir}\\${file.name}`;
      };
      reader.readAsDataURL(file);
    };
  }

  function numberFromInput(selector, integer = false) {
    const raw = $(selector).value.trim();
    if (raw === "") return undefined;
    const value = Number(raw);
    if (!Number.isFinite(value)) throw new Error(`输入不是数字: ${selector}`);
    return integer ? Math.round(value) : value;
  }

  function collectUnitPayload() {
    const id = $("#unitId").value.trim() || "AgentCustomUnit";
    const parent = $("#unitParent").value.trim() || "Ultralisk";
    const spec = {
      id, parent,
      model: $("#unitModel").value.trim() || parent,
      mount_mode: $("#unitMountMode").value || "actor",
    };
    const attach = $("#unitAttachModel").value.trim();
    if (attach) spec.attach_model = attach;
    const numeric = [
      ["life", "#unitLife", true], ["speed", "#unitSpeed", false],
      ["scale", "#unitScale", false],
      ["scale_x", "#unitScaleX", false], ["scale_y", "#unitScaleY", false],
      ["scale_z", "#unitScaleZ", false],
      ["armor", "#unitArmor", true], ["shields", "#unitShields", true],
      ["shield_regen", "#unitShieldRegen", false],
      ["life_regen", "#unitLifeRegen", false], ["energy", "#unitEnergy", true],
      ["energy_regen", "#unitEnergyRegen", false], ["radius", "#unitRadius", false],
      ["sight", "#unitSight", true], ["food", "#unitFood", true],
      ["cost_minerals", "#unitCostMinerals", true],
      ["cost_vespene", "#unitCostVespene", true],
    ];
    for (const [key, selector, integer] of numeric) {
      const value = numberFromInput(selector, integer);
      if (value !== undefined) spec[key] = value;
    }
    const assets = [];
    const slots = [
      ["model", "#unitModelPath", "model_path", "主模型文件"],
      ["portrait", "#unitPortraitPath", "portrait", "肖像文件"],
      ["icon", "#unitIconPath", "icon", "图标文件"],
    ];
    for (const [key, pathSelector, specKey, label] of slots) {
      const path = $(pathSelector).value.trim().replace(/\//g, "\\");
      const file = state.unitFiles[key];
      if (path) {
        spec[specKey] = path;
        if (file && file.base64) assets.push({ member: path, data_base64: file.base64 });
      } else if (file && file.base64) {
        throw new Error(`已选择${label}，请填写目标路径`);
      }
    }
    try {
      const skills = JSON.parse($("#unitSkills").value.trim() || "[]");
      if (!Array.isArray(skills) || !skills.length) throw new Error("必须是非空数组");
      spec.skills = skills;
    } catch (e) { throw new Error("技能 JSON 无效: " + e.message); }
    const upgradeText = $("#unitUpgrade").value.trim();
    if (upgradeText) {
      try {
        spec.upgrade = JSON.parse(upgradeText);
      } catch (e) { throw new Error("升级 JSON 无效: " + e.message); }
    }
    const out = $("#unitOut").value.trim() || `build/visual_editor/unit_${id}.SC2Map`;
    return {
      customUnit: spec, assets,
      name: $("#unitName").value.trim() || undefined,
      out,
    };
  }

  async function parseUnitBrief() {
    const brief = $("#unitBrief").value.trim();
    if (!brief) { toast("请输入单位自然语言描述", true); return; }
    try {
      const data = await api("/api/unit/parse", { brief });
      const spec = data.spec || {};
      const setValue = (selector, value) => {
        const node = $(selector);
        if (!node) return;
        node.value = (value === null || value === undefined || value === "") ? "" : String(value);
      };
      setValue("#unitId", spec.id);
      setValue("#unitParent", spec.parent);
      setValue("#unitModel", spec.model);
      setValue("#unitAttachModel", spec.attach_model);
      if ($("#unitMountMode") && spec.mount_mode) $("#unitMountMode").value = spec.mount_mode;
      const numericPairs = [
        ["#unitScale", "scale"], ["#unitScaleX", "scale_x"], ["#unitScaleY", "scale_y"],
        ["#unitScaleZ", "scale_z"], ["#unitLife", "life"], ["#unitSpeed", "speed"],
        ["#unitArmor", "armor"], ["#unitShields", "shields"],
        ["#unitShieldRegen", "shield_regen"], ["#unitLifeRegen", "life_regen"],
        ["#unitEnergy", "energy"], ["#unitEnergyRegen", "energy_regen"],
        ["#unitRadius", "radius"], ["#unitSight", "sight"], ["#unitFood", "food"],
        ["#unitCostMinerals", "cost_minerals"], ["#unitCostVespene", "cost_vespene"],
      ];
      for (const [selector, key] of numericPairs) setValue(selector, spec[key]);
      setValue("#unitModelPath", spec.model_path);
      setValue("#unitPortraitPath", spec.portrait);
      setValue("#unitIconPath", spec.icon);
      setValue("#unitSkills", JSON.stringify(spec.skills || [], null, 2));
      setValue("#unitUpgrade", spec.upgrade ? JSON.stringify(spec.upgrade, null, 2) : "");
      const out = $("#unitOut");
      if (out && /^build\/visual_editor\/unit_.*\.SC2Map$/.test(out.value.trim())) {
        out.value = `build/visual_editor/unit_${spec.id}.SC2Map`;
      }
      $("#unitSummary").textContent = `已按自然语言回填：${spec.id} · parent=${spec.parent} · 技能 ${(spec.skills || []).length}（模型/图标文件可选择导入）`;
      $("#unitPreviewLog").textContent = JSON.stringify(spec, null, 2);
      toast("已解析并回填单位表单");
    } catch (e) { toast(e.message, true); }
  }

  async function previewUnit() {
    try {
      const payload = collectUnitPayload();
      const data = await api("/api/unit/preview", payload);
      const assets = (data.spec.assets || []).map((item) =>
        `${item.member} (${item.size} 字节)`);
      $("#unitSummary").innerHTML = `<div><strong>${escapeHtml(data.spec.id)}</strong> · parent=${escapeHtml(data.spec.parent)} · 技能 ${data.counts.skills} · 操作 ${data.counts.operations}</div>` +
        `<div class="muted">属性：${escapeHtml(Object.entries(data.stats).map(([k, v]) => `${k}=${v}`).join(" · "))}</div>` +
        `<div class="muted">导入资产：${assets.length ? escapeHtml(assets.join("；")) : "无"}</div>`;
      $("#unitPreviewLog").textContent = [
        "== UnitData.xml ==", data.unitXml || "（无）", "",
        "== ModelData.xml ==", data.modelXml || "（无）", "",
        "== ActorData.xml ==", data.actorXml || "（无）", "",
        "操作成员:", ...data.operations,
      ].join("\n");
      toast("单位 Spec 预览已更新");
    } catch (e) { toast(e.message, true); }
  }

  async function buildUnit() {
    let payload;
    try { payload = collectUnitPayload(); } catch (e) { toast(e.message, true); return; }
    const button = $("#unitBuildBtn");
    state.sync.mutation = true;
    if (button) button.disabled = true;
    try {
      const info = await api("/api/unit/build", payload);
      state.selected = null;
      state.selectedTrigger = null;
      state.zoom = 1; state.panX = 0; state.panY = 0;
      setInfo(info);
      const plan = info.generatedPlan || {};
      const unit = plan.unit || {};
      $("#unitPreviewLog").textContent =
        `生成完成：${unit.id || "?"} · parent=${unit.parent || "?"}\n` +
        `资产：${(unit.assets || []).join("；") || "无"}\n` +
        `Bank：${plan.bank || "?"}\n输出：${plan.output || info.current}`;
      $("#unitSummary").textContent = `已生成并打开 ${plan.output || info.current}`;
      $("#unitDialog").classList.add("hidden");
      toast("单位地图已生成并打开");
    } catch (e) { toast(e.message, true); }
    finally { state.sync.mutation = false; if (button) button.disabled = false; }
  }

  function openUnitDialog() {
    state.unitFiles = {};
    const summary = $("#unitSummary");
    if (summary) summary.textContent = "点击「预览」查看归一化 Spec、属性与生成的 Catalog 片段。";
    const log = $("#unitPreviewLog");
    if (log) log.textContent = "";
    $("#unitDialog").classList.remove("hidden");
  }

  // ---------- GameData Catalog / Assets panel ----------
  function switchDataTab(tab) {
    state.data.tab = tab;
    $$("[data-datatab]").forEach((btn) =>
      btn.classList.toggle("active", btn.dataset.datatab === tab));
    $("#dataCatalogPanel").classList.toggle("hidden", tab !== "catalog");
    $("#dataAssetsPanel").classList.toggle("hidden", tab !== "assets");
  }

  function updateDataStats() {
    const stats = $("#dataStats");
    if (!stats) return;
    stats.textContent = `Catalog ${state.data.catalogs.length} 文件 · 记录 ${state.data.records.length} · 资产 ${state.data.assets.length}`;
  }

  async function refreshData() {
    try {
      const data = await api("/api/data", undefined, "GET");
      state.data.catalogs = data.catalogs || [];
      state.data.records = data.records || [];
      state.data.availableCatalogs = data.availableCatalogs || [];
      renderNewCatalogOptions();
      const filter = $("#dataCatalogFilter");
      const current = state.data.selectedCatalog || "";
      filter.innerHTML = `<option value="">全部 Catalog (${state.data.records.length})</option>` +
        state.data.catalogs.map((item) =>
          `<option value="${escapeHtml(item.member)}">${escapeHtml(item.filename)} (${item.count})</option>`).join("");
      filter.value = state.data.catalogs.some((item) => item.member === current) ? current : "";
      state.data.selectedCatalog = filter.value;
      renderDataRecordList();
      const selected = state.data.selectedRecord;
      if (selected && state.data.records.some((r) =>
        r.member === selected.member && r.tag === selected.tag && r.id === selected.id)) {
        await loadDataRecord(selected, true);
      } else if (!selected && state.data.filteredRecords.length) {
        await loadDataRecord(state.data.filteredRecords[0], true);
      } else if (!selected) {
        state.data.detail = null;
        renderDataDetail();
      }
      updateDataStats();
    } catch (e) { toast(e.message, true); }
  }

  function renderNewCatalogOptions() {
    const select = $("#dataNewCatalog");
    const button = $("#dataAddCatalogBtn");
    if (!select) return;
    const items = state.data.availableCatalogs || [];
    select.innerHTML = items.length
      ? items.map((name) => `<option value="${escapeHtml(name)}">${escapeHtml(name)}</option>`).join("")
      : '<option value="">（标准 Catalog 均已存在）</option>';
    if (button) button.disabled = !items.length;
  }

  async function addDataCatalog() {
    const fileName = $("#dataNewCatalog").value;
    if (!fileName) { toast("没有可新建的标准 Catalog", true); return; }
    const info = await dataEdit({ action: "add_catalog", fileName });
    if (!info) return;
    state.data.selectedCatalog = "Base.SC2Data\\GameData\\" + fileName;
    state.data.selectedRecord = null;
    state.data.detail = null;
    await refreshData();
    toast(`已新建 Catalog 文件 ${fileName}`);
  }

  function renderDataRecordList() {
    const query = (state.data.recordQuery || "").trim().toLowerCase();
    const catalog = state.data.selectedCatalog;
    const filtered = state.data.records.filter((item) => {
      if (catalog && item.member !== catalog) return false;
      if (!query) return true;
      return [item.id, item.tag, item.parent, item.filename, item.member]
        .some((value) => String(value || "").toLowerCase().includes(query));
    });
    state.data.filteredRecords = filtered;
    const list = $("#dataRecordList");
    if (!filtered.length) {
      list.innerHTML = state.data.records.length ? "没有匹配的记录。" : "地图内没有 GameData Catalog 记录。";
      return;
    }
    const selected = state.data.selectedRecord;
    const shown = filtered.slice(0, 400);
    list.innerHTML = shown.map((item, index) => {
      const isSelected = selected && selected.member === item.member
        && selected.tag === item.tag && selected.id === item.id;
      return `<button data-data-record="${index}" class="${isSelected ? "selected" : ""}">
        <span>${escapeHtml(item.tag)}:${escapeHtml(item.id)}</span>
        <span class="tag">${escapeHtml(item.filename.replace(/\.xml$/i, ""))}</span>
      </button>`;
    }).join("") + (filtered.length > shown.length
      ? `<div class="muted">仅显示前 400 条（共 ${filtered.length} 条），请用搜索缩小范围。</div>` : "");
    $$("#dataRecordList [data-data-record]").forEach((btn) => {
      btn.onclick = () => {
        const item = shown[Number(btn.dataset.dataRecord)];
        if (item) loadDataRecord(item);
      };
    });
  }

  async function loadDataRecord(record, silent = false) {
    try {
      const query = new URLSearchParams({ member: record.member, tag: record.tag, id: record.id });
      const detail = await api(`/api/data/record?${query.toString()}`, undefined, "GET");
      state.data.selectedRecord = { member: detail.member, tag: detail.tag, id: detail.id };
      state.data.detail = detail;
      renderDataDetail();
      renderDataRecordList();
      if (!$("#dataNewTag").value.trim()) $("#dataNewTag").value = detail.tag;
    } catch (e) {
      if (!silent) toast(e.message, true);
    }
  }

  function renderDataDetail() {
    const detail = state.data.detail;
    const header = $("#dataRecordHeader");
    const actions = $("#dataRecordActions");
    const fieldsBox = $("#dataFields");
    const parentSelect = $("#dataFieldParent");
    if (!detail) {
      header.textContent = "选择左侧记录查看字段。";
      actions.innerHTML = "";
      fieldsBox.innerHTML = "";
      if (parentSelect) parentSelect.innerHTML = "";
      return;
    }
    header.innerHTML = `<div><strong>${escapeHtml(detail.tag)}:${escapeHtml(detail.id)}</strong></div>
      <div class="muted">${escapeHtml(detail.member)}${detail.parent ? " · parent=" + escapeHtml(detail.parent) : ""}</div>`;
    actions.innerHTML = `<input id="dataCloneId" placeholder="克隆后的新 ID">
      <button id="dataCloneBtn">克隆记录</button>
      <button id="dataDeleteRecordBtn">删除记录</button>`;
    $("#dataCloneBtn").onclick = async () => {
      const newId = $("#dataCloneId").value.trim();
      if (!newId) { toast("请输入克隆后的新 ID", true); return; }
      const info = await dataEdit({ action: "clone_record", member: detail.member,
        tag: detail.tag, id: detail.id, new_id: newId });
      if (!info) return;
      state.data.selectedRecord = { member: detail.member, tag: detail.tag, id: newId };
      await refreshData();
      toast(`已克隆为 ${newId}`);
    };
    $("#dataDeleteRecordBtn").onclick = async () => {
      if (!confirm(`确定删除记录 ${detail.tag}:${detail.id}？`)) return;
      const info = await dataEdit({ action: "remove_record", member: detail.member,
        tag: detail.tag, id: detail.id });
      if (!info) return;
      state.data.selectedRecord = null;
      state.data.detail = null;
      await refreshData();
      renderDataDetail();
      toast("记录已删除");
    };
    const fields = detail.fields || [];
    fieldsBox.innerHTML = fields.map((field, index) =>
      `<div class="data-field-row">
        <span class="field-name" title="${escapeHtml(field.label)}">${escapeHtml(field.label)}${field.valueAttr === "#text" ? " · 文本" : ""}</span>
        <input data-field-input="${index}" value="${escapeHtml(field.value ?? "")}">
        <button data-field-save="${index}">保存</button>
        <button data-field-del="${index}" title="删除字段">×</button>
      </div>`).join("") || '<span class="muted">该记录没有子字段。</span>';
    $$("[data-field-save]").forEach((btn) => {
      btn.onclick = async () => {
        const index = Number(btn.dataset.fieldSave);
        const field = fields[index];
        const input = document.querySelector(`[data-field-input="${index}"]`);
        const info = await dataEdit({ action: "set_field", member: detail.member,
          tag: detail.tag, id: detail.id, path: field.path,
          attr: field.valueAttr, value: input ? input.value : "" });
        if (!info) return;
        await loadDataRecord(state.data.selectedRecord, true);
        toast("字段已保存");
      };
    });
    $$("[data-field-del]").forEach((btn) => {
      btn.onclick = async () => {
        const field = fields[Number(btn.dataset.fieldDel)];
        if (!confirm(`确定删除字段 ${field.label}？`)) return;
        const info = await dataEdit({ action: "remove_field", member: detail.member,
          tag: detail.tag, id: detail.id, path: field.path });
        if (!info) return;
        await loadDataRecord(state.data.selectedRecord, true);
        toast("字段已删除");
      };
    });
    const parents = detail.parents || [{ path: [], label: "记录根" }];
    parentSelect.innerHTML = parents.map((item, index) =>
      `<option value="${index}">${escapeHtml(item.label)}</option>`).join("");
  }

  async function dataEdit(payload) {
    state.sync.mutation = true;
    try {
      const info = await api("/api/data/edit", payload);
      setInfo(info);
      return info;
    } catch (e) { toast(e.message, true); return null; }
    finally { state.sync.mutation = false; }
  }

  async function addDataRecord() {
    const member = state.data.selectedCatalog || state.data.detail?.member || "";
    if (!member) { toast("请先选择左侧 Catalog 文件", true); return; }
    const recordTag = $("#dataNewTag").value.trim() || state.data.detail?.tag || "";
    const id = $("#dataNewId").value.trim();
    const parent = $("#dataNewParent").value.trim();
    if (!recordTag || !id) { toast("请填写记录 Tag 和 ID", true); return; }
    const info = await dataEdit({ action: "add_record", member, recordTag, id,
      parent: parent || undefined });
    if (!info) return;
    state.data.selectedRecord = { member, tag: recordTag, id };
    state.data.selectedCatalog = member;
    await refreshData();
    $("#dataNewId").value = "";
    $("#dataNewParent").value = "";
    toast(`已新建记录 ${recordTag}:${id}`);
  }

  async function addDataField() {
    const detail = state.data.detail;
    if (!detail) { toast("请先选择记录", true); return; }
    const fieldTag = $("#dataFieldTag").value.trim();
    const value = $("#dataFieldValue").value;
    const index = $("#dataFieldIndex").value.trim();
    const attr = $("#dataFieldAttr").value.trim() || "value";
    if (!fieldTag) { toast("请填写字段 Tag", true); return; }
    const parentIndex = Number($("#dataFieldParent").value || 0);
    const parent = (detail.parents || [{ path: [] }])[parentIndex] || { path: [] };
    const info = await dataEdit({ action: "add_field", member: detail.member,
      tag: detail.tag, id: detail.id, parentPath: parent.path,
      fieldTag, index: index || undefined, attr, value });
    if (!info) return;
    await loadDataRecord(state.data.selectedRecord, true);
    $("#dataFieldTag").value = "";
    $("#dataFieldIndex").value = "";
    $("#dataFieldValue").value = "";
    toast("字段已添加");
  }

  async function loadDataRaw() {
    const member = $("#dataCatalogFilter").value || state.data.detail?.member
      || state.data.selectedCatalog || "";
    if (!member) { toast("请先选择 Catalog 文件", true); return; }
    try {
      const query = new URLSearchParams({ member });
      const raw = await api(`/api/data/raw?${query.toString()}`, undefined, "GET");
      $("#dataRawXml").value = raw.text || "";
      toast(`已加载 ${raw.member}`);
    } catch (e) { toast(e.message, true); }
  }

  async function saveDataRaw() {
    const member = $("#dataCatalogFilter").value || state.data.detail?.member
      || state.data.selectedCatalog || "";
    if (!member) { toast("请先选择 Catalog 文件", true); return; }
    const text = $("#dataRawXml").value;
    const info = await dataEdit({ action: "replace_xml", member, text });
    if (!info) return;
    state.data.selectedRecord = null;
    state.data.detail = null;
    await refreshData();
    toast("Catalog XML 已保存");
  }

  async function refreshAssets() {
    try {
      const data = await api("/api/assets", undefined, "GET");
      state.data.assets = data.assets || [];
      if (state.data.selectedAsset && !state.data.assets.some(
        (item) => item.name === state.data.selectedAsset)) {
        state.data.selectedAsset = null;
      }
      renderAssetList();
      renderAssetDetail();
      updateDataStats();
    } catch (e) { toast(e.message, true); }
  }

  function renderAssetList() {
    const list = $("#assetList");
    const assets = state.data.assets || [];
    if (!assets.length) {
      list.innerHTML = '<span class="muted">地图内暂无 Assets\\ 资产；可从上方导入或生成提示音。</span>';
      return;
    }
    list.innerHTML = assets.map((item) => {
      const selected = state.data.selectedAsset === item.name;
      const kb = (item.size / 1024).toFixed(1);
      return `<button data-asset="${escapeHtml(item.name)}" class="${selected ? "selected" : ""}">
        <span title="${escapeHtml(item.name)}">${escapeHtml(item.name)}</span>
        <span class="tag">${escapeHtml(item.kind)} · ${kb}KB${item.refCount ? " · 引用" + item.refCount : ""}${item.preloaded ? " · Preload" : ""}</span>
      </button>`;
    }).join("");
    $$("#assetList [data-asset]").forEach((btn) => {
      btn.onclick = () => selectAsset(btn.dataset.asset);
    });
  }

  function selectAsset(name) {
    state.data.selectedAsset = name;
    renderAssetList();
    renderAssetDetail();
  }

  function renderAssetDetail() {
    const asset = (state.data.assets || []).find((item) => item.name === state.data.selectedAsset);
    const header = $("#assetHeader");
    const preview = $("#assetPreview");
    const refs = $("#assetRefs");
    const preloadBtn = $("#assetPreloadBtn");
    if (!asset) {
      header.textContent = "选择左侧资产预览。";
      preview.innerHTML = "";
      refs.textContent = "";
      $("#assetRenameInput").value = "";
      if (preloadBtn) preloadBtn.textContent = "加入 Preload.xml";
      return;
    }
    header.innerHTML = `<div><strong>${escapeHtml(asset.name)}</strong></div>
      <div class="muted">${asset.size} 字节 · ${escapeHtml(asset.kind)} · sha=${escapeHtml(asset.sha256)}</div>`;
    const encoded = encodeURIComponent(asset.name);
    const stamp = Date.now();
    if (asset.kind === "image") {
      preview.innerHTML = `<img src="/api/asset/preview?name=${encoded}&t=${stamp}" alt="${escapeHtml(asset.filename)}">`;
    } else if (asset.kind === "audio") {
      preview.innerHTML = `<audio controls src="/api/asset/raw?name=${encoded}&t=${stamp}"></audio>`;
    } else if (asset.kind === "model") {
      preview.innerHTML = '<div class="muted">模型文件（.m3）不支持网页预览；可在原生编辑器或游戏中查看。</div>';
    } else {
      preview.innerHTML = '<div class="muted">二进制资产，无网页预览。</div>';
    }
    if ((asset.refs || []).length) {
      refs.innerHTML = "被引用：" + asset.refs.map((ref) =>
        `<span class="tag">${escapeHtml(String(ref.member).split(/[\\/]/).pop())}:${escapeHtml(ref.id || ref.tag)}</span>`).join(" ");
    } else {
      refs.textContent = "未被本地 Catalog / Preload 引用（可能是外部依赖或尚未接线）。";
    }
    $("#assetRenameInput").value = asset.name;
    if (preloadBtn) {
      preloadBtn.textContent = asset.preloaded ? "移出 Preload.xml" : "加入 Preload.xml";
      preloadBtn.onclick = toggleAssetPreload;
    }
  }

  async function toggleAssetPreload() {
    const asset = (state.data.assets || []).find((item) => item.name === state.data.selectedAsset);
    if (!asset) { toast("请先选择资产", true); return; }
    const action = asset.preloaded ? "preload_remove" : "preload_add";
    const info = await assetAction({ action, name: asset.name });
    if (!info) return;
    const wasPreloaded = asset.preloaded;
    await refreshAssets();
    selectAsset(asset.name);
    toast(wasPreloaded ? "已移出 Preload.xml" : "已加入 Preload.xml");
  }

  async function assetAction(payload) {
    state.sync.mutation = true;
    try {
      const info = await api("/api/asset/action", payload);
      setInfo(info);
      return info;
    } catch (e) { toast(e.message, true); return null; }
    finally { state.sync.mutation = false; }
  }

  function bindAssetFileInput() {
    const input = $("#assetFile");
    if (!input) return;
    input.onchange = () => {
      const file = input.files && input.files[0];
      if (!file) { state.data.pendingFile = null; return; }
      const reader = new FileReader();
      reader.onload = () => {
        const result = String(reader.result || "");
        const base64 = result.includes(",") ? result.slice(result.indexOf(",") + 1) : result;
        state.data.pendingFile = { name: file.name, base64 };
        if (!$("#assetImportName").value.trim()) {
          const ext = (file.name.split(".").pop() || "").toLowerCase();
          const dir = ["m3"].includes(ext) ? "Models"
            : ["wav", "ogg", "mp3"].includes(ext) ? "Sounds" : "Textures";
          $("#assetImportName").value = `Assets\\${dir}\\${file.name}`;
        }
      };
      reader.readAsDataURL(file);
    };
  }

  async function importAssetFromPanel() {
    const name = $("#assetImportName").value.trim().replace(/\//g, "\\");
    if (!name) { toast("请填写目标资产路径", true); return; }
    if (!state.data.pendingFile || !state.data.pendingFile.base64) {
      toast("请先选择本地文件", true); return;
    }
    const overwrite = $("#assetOverwrite").checked;
    const addPreload = $("#assetAddPreload") ? $("#assetAddPreload").checked : true;
    const info = await assetAction({ action: "import", name,
      data_base64: state.data.pendingFile.base64, overwrite, addPreload });
    if (!info) return;
    state.data.selectedAsset = name;
    await refreshAssets();
    selectAsset(state.data.assets.find(
      (item) => item.name.toLowerCase() === name.toLowerCase())?.name || name);
    toast(`已导入 ${name}`);
  }

  async function generateAssetWav() {
    let name = $("#assetImportName").value.trim().replace(/\//g, "\\");
    if (!/\.wav$/i.test(name)) name = "Assets\\Sounds\\beep.wav";
    const addPreload = $("#assetAddPreload") ? $("#assetAddPreload").checked : true;
    const info = await assetAction({ action: "generate_wav", name, overwrite: true, addPreload });
    if (!info) return;
    state.data.selectedAsset = name;
    await refreshAssets();
    selectAsset(state.data.assets.find((item) => item.name.toLowerCase() === name.toLowerCase())?.name || name);
    toast(`已生成提示音 ${name}`);
  }

  async function renameSelectedAsset() {
    const oldName = state.data.selectedAsset;
    if (!oldName) { toast("请先选择资产", true); return; }
    const newName = $("#assetRenameInput").value.trim().replace(/\//g, "\\");
    if (!newName || newName === oldName) { toast("请输入新的资产路径", true); return; }
    const updateRefs = $("#assetUpdateRefs") ? $("#assetUpdateRefs").checked : true;
    const info = await assetAction({ action: "rename", name: oldName, newName, updateRefs });
    if (!info) return;
    state.data.selectedAsset = newName;
    await refreshAssets();
    selectAsset(state.data.assets.find((item) => item.name.toLowerCase() === newName.toLowerCase())?.name || newName);
    const entries = info.history?.entries || [];
    const label = entries.length ? entries[entries.length - 1].label : "";
    toast(label || (updateRefs ? `已重命名并同步引用 ${newName}` : `已重命名为 ${newName}`));
  }

  async function deleteSelectedAsset() {
    const name = state.data.selectedAsset;
    if (!name) { toast("请先选择资产", true); return; }
    const asset = (state.data.assets || []).find((item) => item.name === name);
    const refs = asset?.refs || [];
    let force = false;
    if (refs.length) {
      const detail = refs.slice(0, 8).map((ref) =>
        `${String(ref.member).split(/[\\/]/).pop()}:${ref.id || ref.tag}`).join("\n");
      if (!confirm(`资产仍被 ${refs.length} 处引用：\n${detail}\n\n关联引用不会自动删除，删除后这些引用将失效。确定强制删除？`)) return;
      force = true;
    } else if (!confirm(`确定删除资产 ${name}？`)) return;
    const info = await assetAction({ action: "delete", name, force });
    if (!info) return;
    state.data.selectedAsset = null;
    await refreshAssets();
    toast(refs.length ? `已强制删除资产（${refs.length} 处引用未清理）` : "资产已删除");
  }

  async function openData() {
    state.data.tab = "catalog";
    $("#dataDialog").classList.remove("hidden");
    switchDataTab("catalog");
    await refreshData();
    await refreshAssets();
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
      state.triggerGraphQuery = "";
      const search = $("#triggerGraphSearch");
      if (search) search.value = "";
      $("#triggerGraph").innerHTML = renderTriggerGraph();
      $("#triggerGraphDialog").classList.remove("hidden");
    };
    const triggerGraphSearch = $("#triggerGraphSearch");
    if (triggerGraphSearch) triggerGraphSearch.oninput = () => {
      state.triggerGraphQuery = triggerGraphSearch.value;
      $("#triggerGraph").innerHTML = renderTriggerGraph();
    };
    bindTriggerGraph();
    const triggerLibBtn = $("#triggerLibBtn");
    if (triggerLibBtn) triggerLibBtn.onclick = openTriggerLib;
    const triggerMapScriptMode = $("#triggerMapScriptMode");
    if (triggerMapScriptMode) triggerMapScriptMode.onchange = updateTriggerMode;
    const newTriggerBtn = $("#newTriggerBtn");
    if (newTriggerBtn) newTriggerBtn.onclick = () => {
      const name = $("#newTriggerName").value.trim();
      if (!name) { toast("请输入新触发器名称", true); return; }
      const event = $("#newTriggerEvent").value;
      triggerAction({ action: "add_trigger", name, event: event || undefined });
      $("#newTriggerName").value = "";
    };
    const newVarBtn = $("#newVarBtn");
    if (newVarBtn) newVarBtn.onclick = addTriggerVariable;
    const newVarScope = $("#newVarScope");
    if (newVarScope) newVarScope.onchange = () => {
      const owner = $("#newVarOwner");
      if (owner) owner.disabled = newVarScope.value !== "local";
    };
    const newFuncBtn = $("#newFuncBtn");
    if (newFuncBtn) newFuncBtn.onclick = addTriggerFunction;
    const newFuncKind = $("#newFuncKind");
    if (newFuncKind) newFuncKind.onchange = () => {
      const ret = $("#newFuncReturn");
      if (ret) {
        ret.disabled = newFuncKind.value !== "Function";
        if (ret.disabled) ret.value = "void";
      }
      const retVal = $("#newFuncReturnValue");
      if (retVal) retVal.disabled = newFuncKind.value !== "Function" || $("#newFuncReturn").value === "void";
    };
    const newFuncReturn = $("#newFuncReturn");
    if (newFuncReturn) newFuncReturn.onchange = () => {
      const retVal = $("#newFuncReturnValue");
      if (retVal) retVal.disabled = newFuncKind.value !== "Function" || newFuncReturn.value === "void";
    };
    const triggerSearch = $("#triggerSearch");
    if (triggerSearch) triggerSearch.oninput = () => { state.triggerQuery = triggerSearch.value; updateTriggers(); };
    const objectSearch = $("#objectSearch");
    if (objectSearch) objectSearch.oninput = () => { state.objectQuery = objectSearch.value; updateObjectList(); };
    $("#logicBtn").onclick = openLogic;
    $("#unitBtn").onclick = openUnitDialog;
    $("#unitParseBtn").onclick = parseUnitBrief;
    $("#unitPreviewBtn").onclick = previewUnit;
    $("#unitBuildBtn").onclick = buildUnit;
    bindUnitFile("model", "#unitModelFile", "#unitModelPath", "Models");
    bindUnitFile("portrait", "#unitPortraitFile", "#unitPortraitPath", "Portraits");
    bindUnitFile("icon", "#unitIconFile", "#unitIconPath", "Textures");
    $("#unitId").addEventListener("input", () => {
      const id = $("#unitId").value.trim() || "AgentDeepBeast";
      const out = $("#unitOut");
      if (!out.value.trim() || /^build\/visual_editor\/unit_.*\.SC2Map$/.test(out.value.trim())) {
        out.value = `build/visual_editor/unit_${id}.SC2Map`;
      }
    });
    $("#dataBtn").onclick = openData;
    $$("[data-datatab]").forEach((btn) => {
      btn.onclick = () => switchDataTab(btn.dataset.datatab);
    });
    $("#dataCatalogFilter").onchange = () => {
      state.data.selectedCatalog = $("#dataCatalogFilter").value;
      state.data.selectedRecord = null;
      state.data.detail = null;
      renderDataDetail();
      renderDataRecordList();
      const first = state.data.filteredRecords[0];
      if (first) {
        $("#dataNewTag").value = first.tag;
        loadDataRecord(first, true);
      }
    };
    $("#dataRecordSearch").oninput = () => {
      state.data.recordQuery = $("#dataRecordSearch").value;
      renderDataRecordList();
    };
    $("#dataAddCatalogBtn").onclick = addDataCatalog;
    $("#dataAddRecordBtn").onclick = addDataRecord;
    $("#dataAddFieldBtn").onclick = addDataField;
    $("#dataRawLoadBtn").onclick = loadDataRaw;
    $("#dataRawSaveBtn").onclick = saveDataRaw;
    $("#assetImportBtn").onclick = importAssetFromPanel;
    $("#assetWavBtn").onclick = generateAssetWav;
    $("#assetRenameBtn").onclick = renameSelectedAsset;
    $("#assetDeleteBtn").onclick = deleteSelectedAsset;
    bindAssetFileInput();
    $("#logicSearch").oninput = () => {
      state.logicQuery = $("#logicSearch").value;
      $("#logicGraph").innerHTML = renderLogicGraph();
    };
    bindLogicGraph();
    $("#nativeBtn").onclick = openNative;
    $("#nativeOpenBtn").onclick = startNative;
    $("#nativeCloseBtn").onclick = closeNative;
    $("#nativeReloadBtn").onclick = reloadNative;
    $("#nativeRefreshBtn").onclick = refreshNative;
    $("#nativeWritebackBtn").onclick = writebackNative;
    const nativeCloseX = document.querySelector('[data-close="nativeDialog"]');
    if (nativeCloseX) nativeCloseX.addEventListener("click", stopNativePoll);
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
    $("#syncReloadBtn").onclick = async () => {
      try {
        const info = await api("/api/reload", { force: true });
        setInfo(info);
        hideSyncBanner();
        toast("已重载外部版本（可撤销找回编辑）");
      } catch (e) { toast(e.message, true); }
    };
    $("#syncOpenBtn").onclick = async () => {
      const ev = state.sync.bannerEvent;
      hideSyncBanner();
      if (ev?.path) await openMap(ev.path);
    };
    $("#syncDismissBtn").onclick = hideSyncBanner;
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
    { label: "单位深度定制（模型/图标导入）", shortcut: "", run: () => $("#unitBtn").click() },
    { label: "游戏内 UI 设计", shortcut: "", run: () => $("#uiBtn").click() },
    { label: "单位/技能逻辑图", shortcut: "", run: () => $("#logicBtn").click() },
    { label: "数据/资产面板（GameData / Assets）", shortcut: "", run: () => $("#dataBtn").click() },
    { label: "原生编辑器画面", shortcut: "", run: () => $("#nativeBtn").click() },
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
    loadNativeFunctions().then(refreshInfo).then(() => {
      pollSync();
      clearInterval(state.sync.timer);
      state.sync.timer = setInterval(pollSync, 1500);
    });
  }

  boot();
})();
