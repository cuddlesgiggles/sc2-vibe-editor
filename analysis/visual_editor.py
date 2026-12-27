# -*- coding: utf-8 -*-
"""本地交互式 SC2 地图可视化编辑器（Strata 风格，零第三方依赖）。

启动：
    python analysis/visual_editor.py --map mod/coop_melee_exp.SC2Map --port 8765

设计：
- 工作副本 + 全量快照历史；原图永远不被覆盖。
- 地形编辑复用 terrain_editor；对象/区域复用 editor_agent。
- 预览图复用 atmosphere.render_map_png；前端叠加可交互对象/区域标记。
- 可选 Runtime Verify：后台调用 vibe_editor verify 做两轮进图 + Bank 验收。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "gui"))

from editor_agent import AgentMapEditor, _native_api  # noqa: E402
import atmosphere  # noqa: E402
import terrain_editor  # noqa: E402
import ui_designer  # noqa: E402

DEFAULT_MAP = PROJ / "mod" / "coop_melee_exp.SC2Map"
WEB_ROOT = HERE / "gui" / "visual_editor"
BUILD_ROOT = PROJ / "build" / "visual_editor"
MAX_HISTORY = 64


class VisualEditorError(ValueError):
    pass


class VisualEditorSession:
    def __init__(self, map_path: str | os.PathLike[str]):
        source = Path(map_path)
        if not source.is_absolute():
            source = (PROJ / source).resolve()
        if not source.is_file():
            raise FileNotFoundError(f"地图不存在: {source}")
        self.id = secrets.token_hex(6)
        self.source = source
        self.workdir = BUILD_ROOT / self.id
        self.workdir.mkdir(parents=True, exist_ok=True)
        self.current = self.workdir / "working.SC2Map"
        shutil.copyfile(source, self.current)
        self.history: list[dict] = []
        self.index = -1
        self.revision = 0
        self.preview_path = self.workdir / "preview.png"
        self.preview_revision = -1
        self.generated_acceptance = None
        self.generated_plan = None
        self.ui_spec = ui_designer.default_spec()
        self.lock = threading.RLock()
        self._push("打开地图")

    # ---------- history ----------
    def _push(self, label: str) -> None:
        if self.index + 1 < len(self.history):
            self.history = self.history[:self.index + 1]
        self.history.append({
            "label": label,
            "bytes": self.current.read_bytes(),
            "time": time.strftime("%H:%M:%S"),
        })
        if len(self.history) > MAX_HISTORY:
            self.history = self.history[-MAX_HISTORY:]
        self.index = len(self.history) - 1
        self.revision += 1

    def _commit(self, output: str | os.PathLike[str], label: str) -> None:
        output = Path(output)
        if not output.is_file():
            raise VisualEditorError(f"编辑没有产生输出: {output}")
        os.replace(output, self.current)
        self._push(label)

    def _next_path(self, stem: str = "next") -> Path:
        return self.workdir / f"{stem}-{secrets.token_hex(4)}.SC2Map"

    def _history_payload(self) -> dict:
        return {
            "index": self.index,
            "length": len(self.history),
            "entries": [{"label": item["label"], "time": item["time"]}
                        for item in self.history],
            "canUndo": self.index > 0,
            "canRedo": self.index + 1 < len(self.history),
        }

    def undo(self) -> dict:
        with self.lock:
            if self.index <= 0:
                raise VisualEditorError("没有可撤销的步骤")
            self.index -= 1
            self.current.write_bytes(self.history[self.index]["bytes"])
            self.revision += 1
            self.preview_revision = -1
            return self.info()

    def redo(self) -> dict:
        with self.lock:
            if self.index + 1 >= len(self.history):
                raise VisualEditorError("没有可重做的步骤")
            self.index += 1
            self.current.write_bytes(self.history[self.index]["bytes"])
            self.revision += 1
            self.preview_revision = -1
            return self.info()

    def jump(self, index: int) -> dict:
        with self.lock:
            if not 0 <= index < len(self.history):
                raise VisualEditorError("历史索引越界")
            self.index = index
            self.current.write_bytes(self.history[index]["bytes"])
            self.revision += 1
            self.preview_revision = -1
            return self.info()

    # ---------- info / preview ----------
    def info(self) -> dict:
        with self.lock, AgentMapEditor(self.current) as editor:
            terrain = terrain_editor.terrain_summary(editor)
            grids = terrain_editor.terrain_grids(editor)
            objects = editor.objects_list()["objects"]
            for item in objects:
                try:
                    parts = [float(value) for value in (item.get("position") or "").split(",")]
                    item["x"], item["y"], item["z"] = parts[:3]
                except (TypeError, ValueError):
                    item["x"] = item["y"] = item["z"] = None
            try:
                regions = editor.regions_list()["regions"]
            except Exception:
                regions = []
            trigger_calls = []
            try:
                trigger_listing = editor.trigger_list()
                triggers = trigger_listing["triggers"]
                calls = {call["id"]: call for call in trigger_listing.get("calls", [])}
                trigger_calls = list(calls.values())
                for trigger in triggers:
                    name_keys = {"events": "eventNames", "conditions": "conditionNames",
                                 "actions": "actionNames"}
                    for key, name_key in name_keys.items():
                        ids = trigger.get(key) or []
                        trigger[name_key] = [
                            (calls.get(element_id) or {}).get("name") or element_id
                            for element_id in ids
                        ]
            except Exception:
                triggers = []
            try:
                document_info = editor.document_info()
                dependencies = document_info["dependencies"]
                document_fields = document_info["fields"]
            except Exception:
                dependencies = []
                document_fields = {}
            try:
                metadata = editor.document_metadata()
            except Exception:
                metadata = {"name": "", "author": "", "description": "", "all": {}}
            try:
                validation = editor.validate(self.current)
            except Exception as exc:
                validation = {"error": f"{type(exc).__name__}: {exc}"}
            return {
                "session": self.id,
                "source": str(self.source),
                "current": str(self.current),
                "revision": self.revision,
                "map": editor.map_info(),
                "metadata": metadata,
                "document": document_fields,
                "terrain": terrain,
                "grid": grids,
                "objects": objects,
                "regions": regions,
                "triggers": triggers,
                "triggerCalls": trigger_calls,
                "dependencies": dependencies,
                "members": editor.members,
                "validation": validation,
                "history": self._history_payload(),
                "generatedAcceptance": self.generated_acceptance,
                "generatedPlan": self.generated_plan,
                "uiSpec": self.ui_spec,
                "previewUrl": f"/api/preview.png?rev={self.revision}",
            }

    def preview_bytes(self) -> bytes:
        with self.lock:
            if (not self.preview_path.is_file()
                    or self.preview_revision != self.revision):
                atmosphere.render_map_png(
                    self.current, self.preview_path, size=1024,
                    include_objects=False)
                self.preview_revision = self.revision
            return self.preview_path.read_bytes()

    def generate_mod(self, payload: dict) -> dict:
        """自然语言 brief -> vibe plan -> apply -> 新会话（自定义单位/塔防/酒馆/合作等）。"""
        import vibe_editor
        brief = str(payload.get("brief") or "").strip()
        if not brief:
            raise VisualEditorError("brief 不能为空")
        name = str(payload.get("name") or "").strip() or None
        out_raw = str(payload.get("out") or "").strip()
        if not out_raw:
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (name or "ai_mod"))[:32] or "ai_mod"
            out_raw = f"build/visual_editor/{safe}.SC2Map"
        out = Path(out_raw)
        if not out.is_absolute():
            out = (PROJ / out).resolve()
        if out.exists() and not payload.get("force"):
            raise VisualEditorError(f"输出已存在: {out}")
        plan = vibe_editor.plan_from_brief(
            brief, name=name, template=payload.get("template"),
            players=payload.get("players"), waves=payload.get("waves"),
            rounds=payload.get("rounds"), income=payload.get("income"),
            mode=payload.get("mode") or None)
        result = vibe_editor.apply_plan(plan, out, force=bool(payload.get("force")),
                                        backup=True)
        new_session = VisualEditorSession(out)
        new_session.generated_acceptance = dict(plan.get("acceptance") or {})
        new_session.generated_plan = {
            "mode": plan.get("mode"), "template": plan.get("template"),
            "name": plan.get("lobby", {}).get("name"),
            "bank": plan.get("script", {}).get("bank"),
            "operations": result.get("operations"),
            "output": str(out),
        }
        return new_session

    # ---------- terrain ----------
    def edit_terrain(self, payload: dict) -> dict:
        with self.lock:
            op = str(payload.get("op") or "")
            x = int(payload.get("x", 0))
            y = int(payload.get("y", 0))
            radius = max(0, int(payload.get("radius", 1)))
            plan = []
            if op in ("height", "height-brush"):
                delta = float(payload.get("delta", 0.25))
                if abs(delta) > 2.0:
                    raise VisualEditorError("height delta 单次不能超过 2.0")
                with AgentMapEditor(self.current) as editor:
                    grids = terrain_editor.terrain_grids(editor)
                    descriptor = terrain_editor.parse_descriptor(
                        editor.read(terrain_editor.TERRAIN_XML))
                width, height = grids["width"], grids["height"]
                qscale = descriptor["quantizeScale"]
                qbias = descriptor["quantizeBias"]
                min_height = (-qbias) * descriptor["scale"][2] + descriptor["offset"][2]
                max_height = (65535 * qscale - qbias) * descriptor["scale"][2] + descriptor["offset"][2]
                for vy in range(max(0, y - radius), min(height, y + radius + 1)):
                    for vx in range(max(0, x - radius), min(width, x + radius + 1)):
                        if (vx - x) ** 2 + (vy - y) ** 2 > radius * radius + radius:
                            continue
                        value = grids["heights"][vy * width + vx] + delta
                        value = max(min_height, min(max_height, value))
                        plan.append({"op": "set-height", "x": vx, "y": vy,
                                     "height": value})
                label = f"高度 {'+' if delta >= 0 else ''}{delta:g} @ {x},{y}"
            elif op == "flags":
                value = int(payload.get("value", 0))
                if not 0 <= value <= 255:
                    raise VisualEditorError("flags 必须是 0..255")
                width = int(payload.get("cellWidth", 0)) or None
                grid = None
                with AgentMapEditor(self.current) as editor:
                    grid = terrain_editor.terrain_grids(editor)
                cw, ch = grid["cellWidth"], grid["cellHeight"]
                for cy in range(max(0, y - radius), min(ch, y + radius + 1)):
                    for cx in range(max(0, x - radius), min(cw, x + radius + 1)):
                        if (cx - x) ** 2 + (cy - y) ** 2 > radius * radius + radius:
                            continue
                        plan.append({"op": "set-flags", "x": cx, "y": cy,
                                     "flags": value})
                label = f"路径标记 {value} @ {x},{y}"
            elif op == "texture":
                layer = int(payload.get("layer", 0))
                if not 0 <= layer < 8:
                    raise VisualEditorError("texture layer 必须是 0..7")
                weights = [0] * 8
                weights[layer] = 15
                with AgentMapEditor(self.current) as editor:
                    grid = terrain_editor.terrain_grids(editor)
                cw, ch = grid["cellWidth"], grid["cellHeight"]
                for cy in range(max(0, y - radius), min(ch, y + radius + 1)):
                    for cx in range(max(0, x - radius), min(cw, x + radius + 1)):
                        if (cx - x) ** 2 + (cy - y) ** 2 > radius * radius + radius:
                            continue
                        plan.append({"op": "set-texture", "x": cx, "y": cy,
                                     "weights": weights,
                                     "texture": int(payload.get("texture", layer))})
                label = f"纹理 层{layer} #{int(payload.get('texture', layer))} @ {x},{y}"
            elif op == "cliff":
                level = int(payload.get("level", 4))
                if not 0 <= level <= 15:
                    raise VisualEditorError("悬崖等级必须是 0..15")
                with AgentMapEditor(self.current) as editor:
                    grid = terrain_editor.terrain_grids(editor)
                cliff_w, cliff_h = grid["cliffWidth"], grid["cliffHeight"]
                center_x, center_y = x // 2, y // 2
                cliff_radius = max(1, (radius + 1) // 2)
                for cy in range(max(0, center_y - cliff_radius),
                                min(cliff_h, center_y + cliff_radius + 1)):
                    for cx in range(max(0, center_x - cliff_radius),
                                    min(cliff_w, center_x + cliff_radius + 1)):
                        plan.append({
                            "op": "set-cliff", "x": cx, "y": cy,
                            "flags": 1, "cliffId": 1, "variation": 0,
                            "cliffLevel": level,
                        })
                label = f"悬崖 等级{level} @ {x},{y}"
            else:
                raise VisualEditorError(f"未知地形操作: {op}")
            if not plan:
                raise VisualEditorError("编辑区域为空")
            next_path = self._next_path("terrain")
            with AgentMapEditor(self.current) as editor:
                terrain_editor.apply_terrain_plan(editor, {"operations": plan}, next_path)
            self._commit(next_path, label)
            self.preview_revision = -1
            return self.info()

    # ---------- objects / regions ----------
    def edit_object(self, payload: dict) -> dict:
        action = str(payload.get("action") or "")
        next_path = self._next_path("object")
        with AgentMapEditor(self.current) as editor:
            if action == "place":
                kind = str(payload.get("kind") or "ObjectUnit")
                if kind not in ("ObjectUnit", "ObjectDoodad", "ObjectPoint"):
                    raise VisualEditorError("kind 必须是 ObjectUnit/ObjectDoodad/ObjectPoint")
                position = "%s,%s,%s" % (
                    payload.get("x", 0), payload.get("y", 0), payload.get("z", 0))
                result = editor.place_object(
                    kind, str(payload.get("type") or ""), position, next_path,
                    rotation=None if payload.get("rotation") is None else str(payload["rotation"]),
                    scale=None if payload.get("scale") is None else str(payload["scale"]),
                    player=None if payload.get("player") is None else int(payload["player"]))
                label = f"放置 {payload.get('type')} @ {payload.get('x')},{payload.get('y')}"
            elif action == "delete":
                result = editor.remove_object(str(payload.get("id") or ""), next_path)
                label = f"删除对象 {payload.get('id')}"
            elif action == "move":
                position = None
                if payload.get("x") is not None and payload.get("y") is not None:
                    position = "%s,%s,%s" % (
                        payload.get("x"), payload.get("y"),
                        payload.get("z", 0))
                result = editor.move_object(
                    str(payload.get("id") or ""), position, next_path,
                    rotation=None if payload.get("rotation") is None else str(payload["rotation"]),
                    scale=None if payload.get("scale") is None else str(payload["scale"]),
                    player=None if payload.get("player") is None else int(payload["player"]))
                label = f"移动/修改 {payload.get('id')}"
            else:
                raise VisualEditorError(f"未知对象操作: {action}")
        self._commit(next_path, label)
        self.preview_revision = -1
        return self.info()

    def edit_region(self, payload: dict) -> dict:
        action = str(payload.get("action") or "")
        next_path = self._next_path("region")
        with AgentMapEditor(self.current) as editor:
            if action == "create":
                center = "%s,%s" % (payload.get("x", 0), payload.get("y", 0))
                result = editor.create_region(
                    str(payload.get("name") or "Region"),
                    center, str(payload.get("radius") or "4"), next_path)
                label = f"创建区域 {payload.get('name')}"
            elif action == "delete":
                result = editor.remove_region(str(payload.get("id") or ""), next_path)
                label = f"删除区域 {payload.get('id')}"
            else:
                raise VisualEditorError(f"未知区域操作: {action}")
        self._commit(next_path, label)
        self.preview_revision = -1
        return self.info()

    # ---------- triggers ----------
    def trigger_action(self, payload: dict) -> dict:
        action = str(payload.get("action") or "")
        trigger_id = str(payload.get("trigger") or "")
        kind = str(payload.get("kind") or "Action")
        if kind not in ("Action", "Condition"):
            raise VisualEditorError("kind 必须是 Action 或 Condition")
        next_path = self._next_path("trigger")
        with AgentMapEditor(self.current) as editor:
            if action == "add":
                function = str(payload.get("function") or "")
                if not function:
                    raise VisualEditorError("缺少函数名")
                matches = [dict(item, function_id=fid)
                           for fid, item in _native_api()["functions"].items()
                           if item.get("name") == function and not item.get("event")]
                if len(matches) != 1:
                    raise VisualEditorError(f"原生函数无法唯一匹配: {function}")
                spec = matches[0]
                if kind == "Condition" and spec.get("return_type") != "bool":
                    raise VisualEditorError(f"条件函数必须返回 bool: {function}")
                if kind == "Action" and spec.get("return_type") != "void":
                    raise VisualEditorError(f"动作函数必须返回 void: {function}")
                call_id = secrets.token_hex(4).upper()
                operations = [{"op": "add_call", "id": call_id, "function": function}]
                values = payload.get("parameters") or []
                spec_params = spec.get("parameters") or []
                if len(values) != len(spec_params):
                    raise VisualEditorError(
                        f"{function} 需要 {len(spec_params)} 个参数，实际 {len(values)}")
                for index, value in enumerate(values):
                    param_type = str(spec_params[index]).split()[0]
                    if param_type not in ("int", "fixed", "float", "bool", "string", "text"):
                        raise VisualEditorError(
                            f"当前 UI 不支持参数类型 {param_type} ({spec_params[index]})")
                    operations.append({
                        "op": "add_parameter",
                        "id": secrets.token_hex(4).upper(),
                        "call": call_id, "library": "Ntve",
                        "parameter_index": index,
                        "value": str(value), "value_type": param_type,
                    })
                operations.append({"op": "add_ref", "trigger": trigger_id,
                                   "call": call_id, "kind": kind})
                editor.apply_trigger_plan({"operations": operations}, next_path,
                                          regenerate=True)
                label = f"添加触发器{'条件' if kind == 'Condition' else '动作'} {function}"
            elif action == "remove":
                call_id = str(payload.get("call") or "")
                plan = {"operations": [
                    {"op": "remove_ref", "trigger": trigger_id, "call": call_id,
                     "kind": kind},
                    {"op": "remove_call", "id": call_id},
                ]}
                editor.apply_trigger_plan(plan, next_path, regenerate=True)
                label = f"删除触发器{'条件' if kind == 'Condition' else '动作'} {call_id}"
            else:
                raise VisualEditorError(f"未知触发器操作: {action}")
        self._commit(next_path, label)
        self.preview_revision = -1
        return self.info()

    @staticmethod
    def native_search(query: str = "", kind: str = "action", limit: int = 80) -> list[dict]:
        rows = []
        query = str(query or "").lower()
        for fid, item in _native_api()["functions"].items():
            if item.get("event"):
                continue
            if kind == "action" and item.get("return_type") != "void":
                continue
            if kind == "condition" and item.get("return_type") != "bool":
                continue
            name = item.get("name") or ""
            if query and query not in name.lower():
                continue
            rows.append({
                "library": "Ntve", "function_id": fid, "name": name,
                "parameters": item.get("parameters") or [],
                "return_type": item.get("return_type"),
            })
        return sorted(rows, key=lambda row: row["name"])[:max(1, min(2000, int(limit)))]

    @staticmethod
    def native_actions() -> list[str]:
        rows = [item["name"] for item in _native_api()["functions"].values()
                if item.get("return_type") == "void"
                and not item.get("parameters") and not item.get("event")]
        return sorted(set(rows))

    # ---------- in-game UI designer ----------
    def ui_preview(self, payload: dict | None = None) -> dict:
        if payload and payload.get("reset"):
            self.ui_spec = ui_designer.default_spec()
        if payload and payload.get("spec") is not None:
            self.ui_spec = ui_designer.normalize_spec(payload["spec"])
        spec = ui_designer.normalize_spec(self.ui_spec)
        galaxy = ui_designer.generate_galaxy(spec)
        return {"spec": spec, "svg": ui_designer.render_svg(spec),
                "galaxy": galaxy["galaxy"], "counts": galaxy["counts"]}

    def ui_build(self, payload: dict) -> dict:
        if payload.get("spec") is not None:
            self.ui_spec = ui_designer.normalize_spec(payload["spec"])
        spec = ui_designer.normalize_spec(self.ui_spec)
        galaxy = ui_designer.generate_galaxy(spec)
        out_raw = str(payload.get("out") or "build/visual_editor/ui_probe.SC2Map")
        out = Path(out_raw)
        if not out.is_absolute():
            out = (PROJ / out).resolve()
        if out.exists() and not payload.get("force"):
            raise VisualEditorError(f"输出已存在: {out}")
        out.parent.mkdir(parents=True, exist_ok=True)
        import shutil
        shutil.copyfile(PROJ / "mod" / "coop_melee_exp.SC2Map", out)
        stage = out.with_name(out.name + ".stage.SC2Map")
        try:
            with AgentMapEditor(out) as editor:
                editor.add_file("UIDesignLib.galaxy",
                                galaxy["galaxy"].encode("utf-8"), stage)
            with AgentMapEditor(stage) as editor:
                editor.replace("MapScript.galaxy",
                               ui_designer.probe_map_script().encode("utf-8"), out)
        finally:
            if stage.exists():
                stage.unlink()
        new_session = VisualEditorSession(out)
        new_session.ui_spec = spec
        counts = galaxy["counts"]
        new_session.generated_acceptance = {
            "mode": "ui", "section": "ui", "bank": galaxy["bank"],
            "min_controls": counts["controls"], "min_buttons": counts["buttons"],
            "min_labels": counts["labels"], "min_board_rows": counts["board_rows"],
            "min_text_tags": counts["text_tags"], "require_tick": False,
        }
        new_session.generated_plan = {
            "mode": "ui", "template": "runtime", "name": spec["title"],
            "bank": galaxy["bank"], "output": str(out),
            "operations": ["ui:probe_map"],
        }
        return new_session

    def compile_map(self, payload: dict | None = None) -> dict:
        import galaxy_preflight
        payload = payload or {}
        result = galaxy_preflight.run_preflight(
            self.current, compiler=payload.get("compiler"), mode=payload.get("mode") or "warn",
            extra_args=["--compile-mode", "saved", "--expected-source", "saved"])
        return result

    # ---------- save ----------
    def save_as(self, out_path: str | os.PathLike[str], *, force: bool = False) -> dict:
        out = Path(out_path)
        if not out.is_absolute():
            out = (PROJ / out).resolve()
        if out == self.current or out == self.source:
            raise VisualEditorError("输出不能覆盖工作副本或原图")
        if out.exists() and not force:
            raise VisualEditorError(f"输出已存在: {out}")
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(self.current, out)
        with AgentMapEditor(out) as editor:
            validation = editor.validate(out)
        return {"output": str(out), "validation": validation,
                "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}

    def update_metadata(self, payload: dict) -> dict:
        fields = {}
        for key in ("name", "author", "description"):
            if payload.get(key) is not None:
                fields[key] = str(payload[key])
        if not fields:
            raise VisualEditorError("至少提供名称/作者/描述之一")
        next_path = self._next_path("metadata")
        with AgentMapEditor(self.current) as editor:
            editor.set_metadata(next_path, **fields)
        self._commit(next_path, "地图属性")
        self.preview_revision = -1
        return self.info()


class JobManager:
    def __init__(self):
        self.jobs: dict[str, dict] = {}
        self.lock = threading.Lock()

    def start_verify(self, session: VisualEditorSession, payload: dict) -> dict:
        job_id = "job_" + secrets.token_hex(5)
        if payload.get("use_plan") and getattr(session, "generated_acceptance", None):
            acceptance = dict(session.generated_acceptance)
        else:
            acceptance = dict(payload.get("acceptance") or {})
        bank = str(payload.get("bank") or (acceptance.get("bank") if acceptance else None) or "VibeVisual")
        tries = max(2, int(payload.get("tries", 2)))
        wait = max(10.0, float(payload.get("wait", 45)))
        plan_path = session.workdir / f"accept-{job_id}.json"
        plan_path.write_text(json.dumps({"acceptance": acceptance},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
        command = [sys.executable, str(HERE / "vibe_editor.py"), "verify",
                   str(session.current), "--bank", bank, "--plan", str(plan_path),
                   "--tries", str(tries), "--wait", str(wait)]
        job = {"id": job_id, "status": "running", "command": command,
               "started": time.strftime("%H:%M:%S"), "log": ""}
        with self.lock:
            self.jobs[job_id] = job
        thread = threading.Thread(target=self._run, args=(job, command), daemon=True)
        thread.start()
        return job

    def _run(self, job: dict, command: list[str]) -> None:
        proc = subprocess.run(command, cwd=str(PROJ), capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        raw = proc.stdout or ""
        payload = None
        try:
            payload = json.loads(raw[raw.index("{"):])
        except (ValueError, json.JSONDecodeError):
            pass
        job["returncode"] = proc.returncode
        job["result"] = payload
        job["log"] = (raw + ("\n" + proc.stderr if proc.stderr else ""))[-12000:]
        if payload is not None:
            job["status"] = "passed" if payload.get("passed") else "failed"
        else:
            job["status"] = "failed"

    def get(self, job_id: str) -> dict | None:
        with self.lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None


class SessionStore:
    def __init__(self):
        self.session: VisualEditorSession | None = None
        self.lock = threading.RLock()

    def open(self, path: str | os.PathLike[str]) -> VisualEditorSession:
        with self.lock:
            self.session = VisualEditorSession(path)
            return self.session

    def new(self, payload: dict) -> VisualEditorSession:
        name = str(payload.get("name") or "新地图").strip() or "新地图"
        safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in name)[:40]
        out_raw = str(payload.get("out") or f"build/visual_editor/{safe}.SC2Map").strip()
        out = Path(out_raw)
        if not out.is_absolute():
            out = (PROJ / out).resolve()
        if out.exists():
            raise VisualEditorError(f"输出已存在: {out}")
        template = str(payload.get("template") or "runtime")
        if template not in ("runtime", "base5", "arcade"):
            raise VisualEditorError("template 必须是 runtime/base5/arcade")
        command = [sys.executable, str(HERE / "sc2_editor.py"), "new",
                   "--template", template, "--out", str(out),
                   "--name", name, "--author", str(payload.get("author") or "Agent"),
                   "--force"]
        players = payload.get("players")
        if players:
            command += ["--players", str(int(players))]
        proc = subprocess.run(command, cwd=str(PROJ), capture_output=True,
                              text=True, encoding="utf-8", errors="replace")
        if proc.returncode != 0:
            raise VisualEditorError(f"新建地图失败: {(proc.stderr or proc.stdout)[-500:]}")
        with self.lock:
            self.session = VisualEditorSession(out)
            return self.session

    def generate(self, payload: dict) -> VisualEditorSession:
        with self.lock:
            if self.session is None:
                self.session = VisualEditorSession(DEFAULT_MAP)
            new_session = self.session.generate_mod(payload)
            self.session = new_session
            return self.session

    def ui_build(self, payload: dict) -> VisualEditorSession:
        with self.lock:
            if self.session is None:
                self.session = VisualEditorSession(DEFAULT_MAP)
            self.session = self.session.ui_build(payload)
            return self.session

    def get(self) -> VisualEditorSession:
        with self.lock:
            if self.session is None:
                raise VisualEditorError("尚未打开地图")
            return self.session


STORE = SessionStore()
JOBS = JobManager()


def _json_response(handler, payload: dict, status: int = 200) -> None:
    data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Content-Length", str(len(data)))
    handler.end_headers()
    handler.wfile.write(data)


def _error(handler, exc: Exception, status: int = 400) -> None:
    _json_response(handler, {"error": type(exc).__name__, "message": str(exc),
                             "trace": traceback.format_exc()[-4000:]}, status)


class Handler(BaseHTTPRequestHandler):
    server_version = "SC2VisualEditor/0.1"

    def log_message(self, fmt, *args):
        # 保持 stdout 干净；服务端错误由 UI/CLI 显示。
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            if path == "/":
                return self._serve_file(WEB_ROOT / "index.html", "text/html; charset=utf-8")
            if path == "/app.js":
                return self._serve_file(WEB_ROOT / "app.js", "application/javascript; charset=utf-8")
            if path == "/style.css":
                return self._serve_file(WEB_ROOT / "style.css", "text/css; charset=utf-8")
            if path == "/api/health":
                return _json_response(self, {"ok": True, "version": "1.60.0"})
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if path == "/api/info":
                return _json_response(self, STORE.get().info())
            if path == "/api/preview.png":
                data = STORE.get().preview_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/ui":
                return _json_response(self, STORE.get().ui_preview())
            if path == "/api/native/actions":
                return _json_response(self, {"actions": VisualEditorSession.native_actions()})
            if path == "/api/native/search":
                query = urllib.parse.parse_qs(parsed.query)
                q = (query.get("q") or [""])[0]
                kind = (query.get("kind") or ["action"])[0]
                limit = (query.get("limit") or ["200"])[0]
                return _json_response(self, {"functions": VisualEditorSession.native_search(q, kind, int(limit))})
            if path.startswith("/api/jobs/"):
                job = JOBS.get(path.rsplit("/", 1)[-1])
                if job is None:
                    raise VisualEditorError("任务不存在")
                return _json_response(self, job)
            raise VisualEditorError(f"未知路径: {path}")
        except Exception as exc:
            _error(self, exc, 500 if path.startswith("/api/") else 404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            payload = json.loads(raw.decode("utf-8") or "{}")
            if path == "/api/open":
                session = STORE.open(payload.get("path") or DEFAULT_MAP)
                return _json_response(self, session.info())
            if path == "/api/new":
                session = STORE.new(payload)
                return _json_response(self, session.info())
            if path == "/api/generate":
                session = STORE.generate(payload)
                return _json_response(self, session.info())
            if path == "/api/terrain":
                return _json_response(self, STORE.get().edit_terrain(payload))
            if path == "/api/object":
                return _json_response(self, STORE.get().edit_object(payload))
            if path == "/api/region":
                return _json_response(self, STORE.get().edit_region(payload))
            if path == "/api/undo":
                return _json_response(self, STORE.get().undo())
            if path == "/api/redo":
                return _json_response(self, STORE.get().redo())
            if path == "/api/jump":
                return _json_response(self, STORE.get().jump(int(payload.get("index", 0))))
            if path == "/api/save":
                return _json_response(self, STORE.get().save_as(
                    payload.get("out") or "", force=bool(payload.get("force"))))
            if path == "/api/metadata":
                return _json_response(self, STORE.get().update_metadata(payload))
            if path == "/api/trigger/action":
                return _json_response(self, STORE.get().trigger_action(payload))
            if path == "/api/ui/preview":
                return _json_response(self, STORE.get().ui_preview(payload))
            if path == "/api/ui/build":
                session = STORE.ui_build(payload)
                return _json_response(self, session.info())
            if path == "/api/compile":
                return _json_response(self, STORE.get().compile_map(payload))
            if path == "/api/verify":
                return _json_response(self, JOBS.start_verify(STORE.get(), payload))
            raise VisualEditorError(f"未知路径: {path}")
        except Exception as exc:
            _error(self, exc)

    def _serve_file(self, path: Path, content_type: str) -> None:
        if not path.is_file():
            raise FileNotFoundError(path)
        data = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def serve(map_path: str | os.PathLike[str] | None = None, host: str = "127.0.0.1",
          port: int = 8765, open_browser: bool = True) -> None:
    if map_path:
        STORE.open(map_path)
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(json.dumps({"url": url, "map": str(STORE.session.source) if STORE.session else None},
                     ensure_ascii=False))
    if open_browser:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SC2 本地交互式可视化编辑器")
    parser.add_argument("--map", default=str(DEFAULT_MAP), help="启动时打开的地图")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    serve(args.map, args.host, args.port, not args.no_browser)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
