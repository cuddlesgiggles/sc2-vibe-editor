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
import re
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
import logic_graph  # noqa: E402
import data_editor  # noqa: E402
from native_editor import NativeEditorSession  # noqa: E402

DEFAULT_MAP = PROJ / "mod" / "coop_melee_exp.SC2Map"
WEB_ROOT = HERE / "gui" / "visual_editor"
BUILD_ROOT = PROJ / "build" / "visual_editor"
MAX_HISTORY = 64


class VisualEditorError(ValueError):
    pass


def _custom_unit_input(payload: dict) -> dict:
    raw = payload.get("customUnit") or payload.get("spec")
    if not isinstance(raw, dict):
        raise VisualEditorError("缺少 customUnit spec")
    spec_input = dict(raw)
    assets = list(spec_input.get("assets") or [])
    uploaded = payload.get("assets") or []
    if not isinstance(uploaded, list):
        raise VisualEditorError("assets 必须是数组")
    for index, item in enumerate(uploaded, 1):
        if not isinstance(item, dict) or not item.get("member"):
            raise VisualEditorError(f"assets[{index}] 缺少 member")
        asset = {"member": str(item["member"])}
        if item.get("data_base64") is not None:
            asset["data_base64"] = item["data_base64"]
        elif item.get("source_path"):
            asset["source_path"] = item["source_path"]
        else:
            raise VisualEditorError(f"assets[{index}] 需要 data_base64 或 source_path")
        assets.append(asset)
    if assets:
        spec_input["assets"] = assets
    return spec_input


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
        self.source_sha = hashlib.sha256(source.read_bytes()).hexdigest()
        self.source_mtime = source.stat().st_mtime_ns
        self.history: list[dict] = []
        self.index = -1
        self.revision = 0
        self.synced_revision = 0
        self.external_pending_sha: str | None = None
        self.preview_path = self.workdir / "preview.png"
        self.preview_revision = -1
        self.generated_acceptance = None
        self.generated_plan = None
        self.ui_spec = ui_designer.default_spec()
        self.lock = threading.RLock()
        self._push("打开地图")
        self.synced_revision = self.revision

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

    # ---------- external sync / reload ----------
    def _source_sha(self) -> str | None:
        try:
            return hashlib.sha256(self.source.read_bytes()).hexdigest()
        except OSError:
            return None

    def is_dirty(self) -> bool:
        with self.lock:
            return self.revision != self.synced_revision

    def external_sha(self) -> str | None:
        with self.lock:
            sha = self._source_sha()
            if sha is None or sha == self.source_sha:
                return None
            return sha

    def reload_from_source(self, label: str = "重新载入外部版本", *,
                           force: bool = False, with_info: bool = True) -> dict:
        with self.lock:
            try:
                data = self.source.read_bytes()
            except OSError as exc:
                raise VisualEditorError(f"源地图不存在或不可读: {self.source} ({exc})")
            sha = hashlib.sha256(data).hexdigest()
            if self.is_dirty() and not force:
                raise VisualEditorError(
                    "当前有未保存的本地编辑；如需覆盖请使用「重载外部版本」（force=true）")
            if sha != self.source_sha or self.is_dirty():
                next_path = self._next_path("reload")
                next_path.write_bytes(data)
                self._commit(next_path, label)
            self.source_sha = sha
            try:
                self.source_mtime = self.source.stat().st_mtime_ns
            except OSError:
                pass
            self.external_pending_sha = None
            self.synced_revision = self.revision
            self.preview_revision = -1
            return self.info() if with_info else {}

    def sync_state(self) -> dict:
        with self.lock:
            return {
                "source": str(self.source),
                "sourceSha": self.source_sha,
                "revision": self.revision,
                "dirty": self.is_dirty(),
                "externalChanged": self.external_sha() is not None,
            }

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
            trigger_functions = []
            trigger_variables = []
            try:
                trigger_listing = editor.trigger_list()
                triggers = trigger_listing["triggers"]
                calls = {call["id"]: call for call in trigger_listing.get("calls", [])}
                trigger_calls = list(calls.values())
                trigger_functions = trigger_listing.get("functions", [])
                trigger_variables = trigger_listing.get("variables", [])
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
            map_script_custom = self._mapscript_is_custom(editor)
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
                "triggerFunctions": trigger_functions,
                "triggerVariables": trigger_variables,
                "dependencies": dependencies,
                "members": editor.members,
                "validation": validation,
                "history": self._history_payload(),
                "generatedAcceptance": self.generated_acceptance,
                "generatedPlan": self.generated_plan,
                "uiSpec": self.ui_spec,
                "mapScriptCustom": map_script_custom,
                "sync": self.sync_state(),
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

    @staticmethod
    def parse_custom_unit_brief(brief: str) -> dict:
        import custom_unit_editor
        text = str(brief or "").strip()
        if not text:
            raise VisualEditorError("brief 不能为空")
        spec = custom_unit_editor.spec_from_brief(text)
        if spec is None:
            raise VisualEditorError(
                "未识别为自定义单位描述；请包含“设计一个自定义单位”或“来一个雷兽”等措辞")
        return {"brief": text, "spec": spec}

    def preview_custom_unit(self, payload: dict) -> dict:
        import custom_unit_editor
        spec = custom_unit_editor.normalize_spec(_custom_unit_input(payload))
        operations = custom_unit_editor.gamedata_operations(spec)["operations"]
        by_member = {}
        for op in operations:
            member = str(op.get("member") or "")
            if member:
                by_member[member] = op
        summary = dict(spec)
        summary["assets"] = [
            {"member": item["member"], "size": item.get("size", 0)}
            for item in spec.get("assets") or []
        ]
        stats = {
            key: spec.get(key)
            for key in ("life", "speed", "armor", "shields", "shield_regen",
                        "shield_regen_delay", "life_regen", "energy",
                        "energy_regen", "radius", "sight", "food",
                        "cost_minerals", "cost_vespene", "scale_x", "scale_y",
                        "scale_z")
            if spec.get(key) is not None
        }
        return {
            "spec": summary,
            "stats": stats,
            "operations": [op.get("member") for op in operations],
            "assetMembers": [item["member"] for item in spec.get("assets") or []],
            "unitXml": by_member.get(r"Base.SC2Data\GameData\UnitData.xml", {}).get("text", ""),
            "modelXml": by_member.get(r"Base.SC2Data\GameData\ModelData.xml", {}).get("text", ""),
            "actorXml": by_member.get(r"Base.SC2Data\GameData\ActorData.xml", {}).get("text", ""),
            "counts": {
                "skills": len(spec["skills"]),
                "assets": len(spec.get("assets") or []),
                "operations": len(operations),
            },
        }

    def build_custom_unit(self, payload: dict) -> "VisualEditorSession":
        import vibe_editor
        import custom_unit_editor
        spec = custom_unit_editor.normalize_spec(_custom_unit_input(payload))
        name = str(payload.get("name") or "").strip() or None
        brief = str(payload.get("brief") or "").strip() or f"自定义单位 {spec['id']}"
        out_raw = str(payload.get("out") or "").strip()
        if not out_raw:
            safe = "".join(ch if ch.isalnum() or ch in "-_" else "_"
                           for ch in (name or spec["id"]))[:32] or "custom_unit"
            out_raw = f"build/visual_editor/unit_{safe}.SC2Map"
        out = Path(out_raw)
        if not out.is_absolute():
            out = (PROJ / out).resolve()
        if out.exists() and not payload.get("force"):
            raise VisualEditorError(f"输出已存在: {out}")
        plan = vibe_editor.plan_from_brief(
            brief, name=name, template=payload.get("template") or "runtime",
            mode="custom_unit", custom_unit=spec)
        result = vibe_editor.apply_plan(plan, out, force=bool(payload.get("force")),
                                        backup=True)
        new_session = VisualEditorSession(out)
        new_session.generated_acceptance = dict(plan.get("acceptance") or {})
        new_session.generated_plan = {
            "mode": plan.get("mode"),
            "template": plan.get("template"),
            "name": plan.get("lobby", {}).get("name"),
            "bank": plan.get("script", {}).get("bank"),
            "unit": {
                "id": spec["id"], "parent": spec["parent"],
                "model": spec["model"], "model_path": spec["model_path"],
                "portrait": spec["portrait"], "icon": spec["icon"],
                "assets": [item["member"] for item in spec.get("assets") or []],
                "stats": {key: spec.get(key) for key in (
                    "life", "speed", "armor", "shields", "energy", "radius",
                    "sight", "food", "cost_minerals", "cost_vespene")},
            },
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
        with self.lock:
            return self._edit_object(payload)

    def _edit_object(self, payload: dict) -> dict:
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
        with self.lock:
            return self._edit_region(payload)

    def _edit_region(self, payload: dict) -> dict:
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
    @staticmethod
    def _trigger_literal_types() -> tuple[str, ...]:
        return ("int", "fixed", "float", "bool", "string", "text")

    @staticmethod
    def _mapscript_is_custom(editor) -> bool:
        try:
            script = editor.read("MapScript.galaxy").decode("utf-8", "replace")
        except KeyError:
            return False
        return "Generated Map Script" not in script[:512]

    def trigger_action(self, payload: dict) -> dict:
        with self.lock:
            return self._trigger_action(payload)

    def _trigger_action(self, payload: dict) -> dict:
        action = str(payload.get("action") or "")
        trigger_id = str(payload.get("trigger") or "")
        kind = str(payload.get("kind") or "Action")
        if action in ("add", "remove") and kind not in ("Action", "Condition"):
            raise VisualEditorError("kind 必须是 Action 或 Condition")
        next_path = self._next_path("trigger")
        literal_types = self._trigger_literal_types()
        map_script_mode = str(payload.get("mapScriptMode") or "regenerate")
        if map_script_mode not in ("regenerate", "xml-only", "overwrite"):
            raise VisualEditorError(
                "mapScriptMode 必须是 regenerate / xml-only / overwrite")
        regenerate = map_script_mode != "xml-only"
        allow_custom_mapscript = map_script_mode == "overwrite"
        mode_suffix = ("（仅触发器 XML）" if map_script_mode == "xml-only"
                       else "（覆盖 MapScript）" if map_script_mode == "overwrite" else "")
        with AgentMapEditor(self.current) as editor:
            if map_script_mode == "regenerate" and self._mapscript_is_custom(editor):
                raise VisualEditorError(
                    "当前地图的 MapScript.galaxy 是自定义脚本（非生成的触发器脚本），"
                    "不能按触发器自动重新生成；请在触发器面板选择「仅修改触发器 XML（不重生成）」，"
                    "或显式选择「覆盖并重生成 MapScript」。")
            listing = editor.trigger_list()
            triggers_by_id = {item["id"]: item for item in listing["triggers"]}
            variables_by_id = {item["id"]: item for item in listing["variables"]}
            functions = listing["functions"]
            calls_by_id = {item["id"]: item for item in listing["calls"]}

            def new_id(existing: set[str]) -> str:
                while True:
                    candidate = secrets.token_hex(4).upper()
                    if candidate not in existing:
                        return candidate

            used_call_ids = set(calls_by_id)

            def new_call_id() -> str:
                while True:
                    candidate = secrets.token_hex(4).upper()
                    if candidate not in used_call_ids:
                        used_call_ids.add(candidate)
                        return candidate

            def resolve_node_function(node_kind: str, source_payload: dict) -> dict:
                function_name = str(source_payload.get("function") or "").strip()
                source = str(source_payload.get("source") or "")
                if not function_name:
                    raise VisualEditorError("缺少函数名")
                if source != "custom":
                    matches = [dict(item, function_id=fid)
                               for fid, item in _native_api()["functions"].items()
                               if item.get("name") == function_name
                               and not item.get("event")]
                    if len(matches) == 1:
                        spec = matches[0]
                        if node_kind == "Expression" and spec.get("return_type") in (None, "void"):
                            raise VisualEditorError(f"表达式函数必须有返回值: {function_name}")
                        if node_kind == "Condition" and spec.get("return_type") != "bool":
                            raise VisualEditorError(f"条件函数必须返回 bool: {function_name}")
                        if node_kind == "Action" and spec.get("return_type") != "void":
                            raise VisualEditorError(f"动作函数必须返回 void: {function_name}")
                        params = []
                        for raw in spec.get("parameters") or []:
                            parts = str(raw).split(" ")
                            params.append({
                                "name": " ".join(parts[1:]) or "param",
                                "type": parts[0],
                            })
                        return {
                            "library": "Ntve", "function_id": spec["function_id"],
                            "name": spec["name"], "display": spec["name"],
                            "params": params, "return_type": spec.get("return_type"),
                            "event": False, "source": "native",
                        }
                    if matches or source == "native":
                        raise VisualEditorError(f"原生函数无法唯一匹配: {function_name}")
                local = next((item for item in functions
                              if item["name"] == function_name or item["id"] == function_name), None)
                if local is None:
                    if source == "custom":
                        raise VisualEditorError(f"自定义函数不存在: {function_name}")
                    raise VisualEditorError(f"原生函数无法唯一匹配: {function_name}")
                return_type = "void" if local["kind"] == "Action" else local.get("return_type")
                if node_kind == "Expression" and return_type in (None, "void"):
                    raise VisualEditorError(f"表达式函数必须有返回值: {local['name']}")
                if node_kind == "Condition" and return_type != "bool":
                    raise VisualEditorError(f"条件函数必须返回 bool: {local['name']}")
                if node_kind == "Action" and return_type != "void":
                    raise VisualEditorError(f"动作函数必须返回 void: {local['name']}")
                return {
                    "library": None, "function_id": local["id"],
                    "name": local["name"], "display": local["name"],
                    "params": [{"id": p.get("id"), "name": p.get("name") or "param",
                                "type": p.get("type") or "int"}
                               for p in local.get("parameters") or []],
                    "return_type": return_type, "event": False, "source": "custom",
                }

            def resolve_event_function(source_payload: dict) -> dict:
                function_name = str(source_payload.get("event") or "").strip()
                if not function_name:
                    return {}
                matches = [dict(item, function_id=fid)
                           for fid, item in _native_api()["functions"].items()
                           if item.get("name") == function_name and item.get("event")]
                if len(matches) != 1:
                    raise VisualEditorError(f"原生事件函数无法唯一匹配: {function_name}")
                spec = matches[0]
                params = []
                for raw in spec.get("parameters") or []:
                    parts = str(raw).split(" ")
                    params.append({"name": " ".join(parts[1:]) or "param",
                                   "type": parts[0]})
                return {
                    "library": "Ntve", "function_id": spec["function_id"],
                    "name": spec["name"], "display": spec["name"],
                    "params": params, "return_type": "void", "event": True,
                    "source": "native",
                }

            def build_param_operations(call_id: str, fn: dict,
                                       values_payload, expressions_payload) -> list[dict]:
                values = list(values_payload or [])
                expressions = list(expressions_payload or [])
                params = fn["params"]
                if len(values) != len(params) and len(expressions) != len(params):
                    raise VisualEditorError(
                        f"{fn['display']} 需要 {len(params)} 个参数，实际 {len(values)}")
                operations = []
                for index, param in enumerate(params):
                    expression = expressions[index] if index < len(expressions) else None
                    op = {
                        "op": "add_parameter",
                        "id": secrets.token_hex(4).upper(),
                        "call": call_id,
                        "parameter_index": index,
                    }
                    if fn.get("library"):
                        op["library"] = fn["library"]
                    if isinstance(expression, dict) and expression.get("kind"):
                        expr_kind = str(expression.get("kind"))
                        expr_id = str(expression.get("id") or "")
                        if expr_kind == "variable":
                            if expr_id not in variables_by_id:
                                raise VisualEditorError(f"变量不存在: {expr_id}")
                            op["expression"] = {"kind": "variable", "id": expr_id}
                        elif expr_kind == "trigger":
                            if expr_id not in triggers_by_id:
                                raise VisualEditorError(f"触发器不存在: {expr_id}")
                            op["expression"] = {"kind": "trigger", "id": expr_id}
                        elif expr_kind == "preset":
                            if not expr_id:
                                raise VisualEditorError("预设引缺少 id")
                            expr = {"kind": "preset", "id": expr_id}
                            if expression.get("library"):
                                expr["library"] = str(expression["library"])
                            op["expression"] = expr
                        elif expr_kind == "function_call":
                            if expr_id not in calls_by_id:
                                raise VisualEditorError(f"表达式 FunctionCall 不存在: {expr_id}")
                            op["expression"] = {"kind": "function_call", "id": expr_id}
                        elif expr_kind in ("call", "call_expression", "function"):
                            nested_fn = resolve_node_function("Expression", {
                                "source": expression.get("source"),
                                "function": expression.get("function")
                                or expression.get("name"),
                            })
                            nested_call_id = new_call_id()
                            if nested_fn["source"] == "custom":
                                operations.append({
                                    "op": "add_call", "id": nested_call_id,
                                    "function_id": nested_fn["function_id"]})
                            else:
                                operations.append({
                                    "op": "add_call", "id": nested_call_id,
                                    "function": nested_fn["name"],
                                    "library": nested_fn["library"]})
                            operations.extend(build_param_operations(
                                nested_call_id, nested_fn,
                                expression.get("parameters") or [],
                                expression.get("parameterExpressions") or []))
                            op["expression"] = {"kind": "function_call",
                                                "id": nested_call_id}
                        elif expr_kind == "parameter":
                            op["expression"] = {"kind": "parameter", "id": expr_id}
                        else:
                            raise VisualEditorError(f"不支持的参数引用类型: {expr_kind}")
                    else:
                        param_type = str(param["type"])
                        if param_type not in literal_types:
                            raise VisualEditorError(
                                f"当前 UI 不支持字面量参数类型 {param_type} ({param['name']})；"
                                "可改用变量/触发器引用或自定义函数")
                        if index >= len(values) or values[index] is None:
                            raise VisualEditorError(
                                f"{fn['display']} 第 {index + 1} 个参数缺少字面量值")
                        op["value"] = str(values[index])
                        op["value_type"] = param_type
                    operations.append(op)
                return operations

            def apply_plan(operations: list[dict], label: str) -> str:
                editor.apply_trigger_plan(
                    {"operations": operations}, next_path,
                    regenerate=regenerate,
                    allow_custom_mapscript=allow_custom_mapscript)
                return label + mode_suffix

            if action == "add":
                fn = resolve_node_function(kind, payload)
                call_id = new_call_id()
                operations = [{"op": "add_call", "id": call_id,
                               "function": fn["name"], **({"library": fn["library"]}
                                                           if fn.get("library") else {})}]
                if fn["source"] == "custom":
                    operations[0] = {"op": "add_call", "id": call_id,
                                     "function_id": fn["function_id"]}
                operations.extend(build_param_operations(
                    call_id, fn, payload.get("parameters"),
                    payload.get("parameterExpressions")))
                operations.append({"op": "add_ref", "trigger": trigger_id,
                                   "call": call_id, "kind": kind})
                label = apply_plan(
                    operations,
                    f"添加触发器{'条件' if kind == 'Condition' else '动作'} {fn['display']}")
            elif action == "remove":
                call_id = str(payload.get("call") or "")
                label = apply_plan(
                    [{"op": "remove_ref", "trigger": trigger_id, "call": call_id,
                      "kind": kind},
                     {"op": "remove_call", "id": call_id}],
                    f"删除触发器{'条件' if kind == 'Condition' else '动作'} {call_id}")
            elif action == "add_trigger":
                name = str(payload.get("name") or "").strip()
                if not name:
                    raise VisualEditorError("触发器名称不能为空")
                new_trigger_id = new_id(set(triggers_by_id))
                operations = []
                events = []
                event_fn = resolve_event_function(payload)
                if event_fn:
                    event_call_id = new_call_id()
                    operations.append({"op": "add_call", "id": event_call_id,
                                       "function": event_fn["name"],
                                       "library": event_fn["library"]})
                    operations.extend(build_param_operations(
                        event_call_id, event_fn, payload.get("eventParameters"),
                        payload.get("eventExpressions")))
                    events.append(event_call_id)
                operations.append({"op": "add_trigger", "id": new_trigger_id,
                                   "events": events, "conditions": [], "actions": []})
                operations.append({"op": "set_name", "element_type": "Trigger",
                                   "id": new_trigger_id, "name": name})
                label = apply_plan(operations, f"新建触发器 {name}")
            elif action == "rename_trigger":
                name = str(payload.get("name") or "").strip()
                if not name:
                    raise VisualEditorError("触发器名称不能为空")
                if trigger_id not in triggers_by_id:
                    raise VisualEditorError(f"触发器不存在: {trigger_id}")
                label = apply_plan(
                    [{"op": "set_name", "element_type": "Trigger",
                      "id": trigger_id, "name": name}],
                    f"触发器改名 {name}")
            elif action == "remove_trigger":
                if trigger_id not in triggers_by_id:
                    raise VisualEditorError(f"触发器不存在: {trigger_id}")
                label = apply_plan([{"op": "remove_trigger", "id": trigger_id}],
                                   f"删除触发器 {trigger_id}")
            elif action == "add_variable":
                name = str(payload.get("name") or "").strip()
                variable_type = str(payload.get("type") or "int").strip()
                scope = str(payload.get("scope") or "global")
                if not name or not re.fullmatch(r"[A-Za-z_]\w*", variable_type):
                    raise VisualEditorError("变量名称或类型无效")
                if scope not in ("global", "local"):
                    raise VisualEditorError("变量作用域必须是 global 或 local")
                op = {"op": "add_variable", "name": name, "type": variable_type,
                      "scope": scope}
                if scope == "local":
                    owner = str(payload.get("owner") or "")
                    if owner not in triggers_by_id and owner not in {
                            fn["id"] for fn in functions}:
                        raise VisualEditorError(f"局部变量所属触发器/函数不存在: {owner}")
                    op["owner_type"] = "FunctionDef" if owner not in triggers_by_id else "Trigger"
                    op["owner"] = owner
                initial = payload.get("initial")
                if isinstance(initial, str):
                    initial = {"value": initial} if initial != "" else None
                if isinstance(initial, dict) and initial:
                    op["initial"] = initial
                label = apply_plan([op], f"添加变量 {name}")
            elif action == "remove_variable":
                variable_id = str(payload.get("variable") or "")
                if variable_id not in variables_by_id:
                    raise VisualEditorError(f"变量不存在: {variable_id}")
                label = apply_plan([{"op": "remove_variable", "id": variable_id}],
                                   f"删除变量 {variables_by_id[variable_id].get('name') or variable_id}")
            elif action == "add_function":
                name = str(payload.get("name") or "").strip()
                function_kind = str(payload.get("kind") or "Action")
                if not name:
                    raise VisualEditorError("自定义函数名称不能为空")
                if function_kind not in ("Action", "Function"):
                    raise VisualEditorError("自定义函数 kind 必须是 Action 或 Function")
                return_type = str(payload.get("return_type") or "void") \
                    if function_kind == "Function" else "void"
                if function_kind == "Function" and return_type != "void" \
                        and return_type not in literal_types:
                    raise VisualEditorError(f"当前 UI 不支持函数返回类型: {return_type}")
                params = []
                for item in payload.get("parameters") or []:
                    if not isinstance(item, dict):
                        raise VisualEditorError("函数参数必须是 {name,type} 对象")
                    pname = str(item.get("name") or "").strip()
                    ptype = str(item.get("type") or "").strip()
                    if not re.fullmatch(r"[A-Za-z_]\w*", pname) \
                            or not re.fullmatch(r"[A-Za-z_]\w*", ptype):
                        raise VisualEditorError(f"函数参数无效: {pname}:{ptype}")
                    params.append({"name": pname, "type": ptype})
                body = [str(item) for item in (payload.get("body") or []) if str(item)]
                for call_id in body:
                    if call_id not in calls_by_id:
                        raise VisualEditorError(f"函数体 FunctionCall 不存在: {call_id}")
                operations = []
                if function_kind == "Function" and return_type != "void":
                    return_call_id = new_call_id()
                    operations.append({"op": "add_call", "id": return_call_id,
                                       "library": "Ntve", "function_id": "00000097"})
                    return_value = payload.get("return_value")
                    if return_value is None or str(return_value) == "":
                        return_value = {"bool": "false", "fixed": "0.0", "float": "0.0",
                                        "int": "0", "string": '""', "text": '""'}.get(
                                            return_type, "0")
                    operations.append({
                        "op": "add_parameter",
                        "id": secrets.token_hex(4).upper(),
                        "call": return_call_id, "library": "Ntve",
                        "parameter_id": "00000097",
                        "value": str(return_value), "value_type": return_type,
                    })
                    if return_call_id not in body:
                        body.append(return_call_id)
                function_id = new_id({fn["id"] for fn in functions})
                operations.append({
                    "op": "add_function", "id": function_id, "name": name,
                    "kind": function_kind, "return_type": return_type,
                    "parameters": params, "body": body,
                })
                label = apply_plan(operations, f"新建自定义函数 {name}")
            elif action == "remove_function":
                function_id = str(payload.get("function") or "")
                if function_id not in {fn["id"] for fn in functions}:
                    raise VisualEditorError(f"自定义函数不存在: {function_id}")
                label = apply_plan([{"op": "remove_function", "id": function_id}],
                                   f"删除自定义函数 {function_id}")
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
            if kind == "event":
                if not item.get("event"):
                    continue
            else:
                if item.get("event"):
                    continue
                if kind == "action" and item.get("return_type") != "void":
                    continue
                if kind == "condition" and item.get("return_type") != "bool":
                    continue
                if kind == "value" and item.get("return_type") in (None, "void"):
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
        with self.lock:
            return self._save_as(out_path, force=force)

    def _save_as(self, out_path: str | os.PathLike[str], *, force: bool = False) -> dict:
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

    # ---------- GameData Catalog / Assets ----------
    def data_info(self) -> dict:
        with self.lock, AgentMapEditor(self.current) as editor:
            return data_editor.build_data_panel(editor)

    def data_record(self, payload: dict) -> dict:
        with self.lock, AgentMapEditor(self.current) as editor:
            return data_editor.describe_record(
                editor, payload.get("member") or "",
                payload.get("tag") or "", payload.get("id") or "")

    def data_raw(self, payload: dict) -> dict:
        with self.lock, AgentMapEditor(self.current) as editor:
            return data_editor.raw_catalog(editor, payload.get("member") or "")

    def data_edit(self, payload: dict) -> dict:
        with self.lock:
            next_path = self._next_path("data")
            with AgentMapEditor(self.current) as editor:
                label = data_editor.apply_catalog_edit(editor, payload, next_path)
            self._commit(next_path, label)
            self.preview_revision = -1
            return self.info()

    def assets_info(self) -> dict:
        with self.lock, AgentMapEditor(self.current) as editor:
            return data_editor.list_assets(editor)

    def asset_raw(self, name: str) -> tuple[str, bytes]:
        with self.lock, AgentMapEditor(self.current) as editor:
            return data_editor.read_asset(editor, name)

    def asset_preview(self, name: str) -> bytes:
        with self.lock, AgentMapEditor(self.current) as editor:
            return data_editor.preview_png(editor, name)

    def asset_action(self, payload: dict) -> dict:
        action = str(payload.get("action") or "")
        with self.lock:
            next_path = self._next_path("asset")
            with AgentMapEditor(self.current) as editor:
                if action == "import":
                    result = data_editor.import_asset(editor, payload, next_path)
                elif action == "delete":
                    result = data_editor.delete_asset(editor, payload, next_path)
                elif action == "rename":
                    result = data_editor.rename_asset(editor, payload, next_path)
                elif action == "generate_wav":
                    result = data_editor.generate_wav(editor, payload, next_path)
                elif action in ("preload_add", "preload_remove"):
                    result = data_editor.set_asset_preload(editor, payload, next_path)
                else:
                    raise VisualEditorError(f"未知资产操作: {action}")
            self._commit(next_path, result["label"])
            return self.info()

    def apply_native_writeback(self, native, *, strategy: str = "auto",
                               auto: bool = False) -> dict:
        from native_editor import merge_native_copy
        with self.lock:
            if native.base_path is None or native.copy_path is None:
                raise VisualEditorError("原生编辑器尚未打开快照")
            if not native._copy_changed_locked():
                raise VisualEditorError("原生编辑器副本没有新的保存改动")
            next_path = self._next_path("native")
            summary = merge_native_copy(
                native.base_path, self.current, native.copy_path, next_path,
                strategy=strategy)
            if summary["changed"]:
                label = ("原生编辑器自动回写" if auto else "原生编辑器回写")
                label += f"（{summary['operations']} 项"
                if strategy != "auto":
                    label += f"，策略 {strategy}"
                label += "）"
                self._commit(next_path, label)
                self.preview_revision = -1
            native.mark_synced(session_id=self.id, session_revision=self.revision)
            return {"info": self.info(), "merge": summary}

    def update_metadata(self, payload: dict) -> dict:
        with self.lock:
            return self._update_metadata(payload)

    def _update_metadata(self, payload: dict) -> dict:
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
        self.events: list[dict] = []
        self.watcher: threading.Thread | None = None
        self._watcher_stop = False
        self._native_failed_key = None

    # ---------- livestream sync: MCP notify / file watch ----------
    def _event(self, tool: str, path: str, status: str, message: str) -> dict:
        event = {
            "id": secrets.token_hex(5),
            "time": time.strftime("%H:%M:%S"),
            "tool": tool,
            "path": path,
            "status": status,
            "message": message,
        }
        self.events.append(event)
        if len(self.events) > 60:
            self.events = self.events[-60:]
        return event

    @staticmethod
    def _resolve(path_raw: str | os.PathLike[str]) -> Path:
        path = Path(str(path_raw).strip())
        if not path.is_absolute():
            path = (PROJ / path).resolve()
        return path

    def notify(self, payload: dict) -> dict:
        tool = str(payload.get("tool") or "mcp").strip() or "mcp"
        raw_path = payload.get("path") or payload.get("output") or ""
        if not raw_path:
            raise VisualEditorError("缺少 path/output")
        path = self._resolve(raw_path)
        summary = str(payload.get("summary") or "")
        with self.lock:
            session = self.session
            if session is not None and path == session.source:
                if session.external_sha() is not None:
                    if session.is_dirty():
                        event = self._event(
                            tool, str(path), "pending",
                            f"MCP 已更新 {path.name}，但网页有未保存的本地编辑；"
                            "点击「重载外部版本」载入（会覆盖当前编辑，可用撤销找回）")
                    else:
                        session.reload_from_source(f"MCP 更新（{tool}）", with_info=False)
                        event = self._event(
                            tool, str(path), "applied",
                            f"MCP 已更新 {path.name}，网页已自动重载")
                else:
                    event = self._event(
                        tool, str(path), "applied",
                        f"MCP 完成（{tool}），地图内容无变化")
                event["summary"] = summary
                return {"ok": True, "event": dict(event), "info": None}
            exists = path.is_file()
            message = (f"MCP 通过 {tool} 生成了新地图 {path.name}；点击「打开」载入"
                       if exists else
                       f"MCP 通过 {tool} 通知了 {path.name}，但文件尚不存在；请确认输出路径")
            event = self._event(tool, str(path), "available" if exists else "info", message)
            event["summary"] = summary
            return {"ok": True, "event": dict(event), "info": None}

    def sync_native(self) -> None:
        with self.lock:
            session = self.session
            if session is None:
                return
            try:
                status = NATIVE.status()
            except Exception:
                return
            if not status.get("running") or not status.get("loaded"):
                return
            copy_changed = bool(status.get("copyChanged"))
            web_changed = (status.get("sessionId") != session.id
                           or int(status.get("sessionRevision") or 0) != session.revision)
            key = (session.id, session.revision, status.get("copySha"))
            if copy_changed and not web_changed:
                if self._native_failed_key == key:
                    return
                try:
                    result = session.apply_native_writeback(
                        NATIVE, strategy="auto", auto=True)
                    self._native_failed_key = None
                    event = self._event(
                        "native-editor", str(session.source), "applied",
                        f"原生编辑器改动已自动回写网页（{result['merge']['operations']} 项，历史可撤销）")
                    event["path"] = str(session.source)
                except Exception as exc:
                    self._native_failed_key = key
                    NATIVE.sync_notice = f"原生编辑器改动自动回写失败：{exc}"
            elif copy_changed and web_changed:
                if self._native_failed_key != key:
                    self._native_failed_key = key
                    NATIVE.sync_notice = (
                        "网页与原生编辑器都有改动：请在原生编辑器面板选择回写策略或重载")
            elif not copy_changed and web_changed:
                if self._native_failed_key == key:
                    return
                try:
                    NATIVE.reopen_current(
                        session.current, session_id=session.id,
                        session_revision=session.revision)
                    self._native_failed_key = None
                    event = self._event(
                        "native-editor", str(session.source), "applied",
                        "网页内容已更新，原生编辑器已自动重载")
                    event["path"] = str(session.source)
                except Exception as exc:
                    self._native_failed_key = key
                    NATIVE.sync_notice = f"原生编辑器自动重载失败：{exc}"

    def sync(self) -> dict:
        with self.lock:
            self.sync_native()
            session = self.session
            reloaded = False
            external_changed = False
            if session is not None:
                sha = session.external_sha()
                if sha is not None:
                    if session.is_dirty():
                        external_changed = True
                        if session.external_pending_sha != sha:
                            session.external_pending_sha = sha
                            event = self._event(
                                "file-watch", str(session.source), "pending",
                                f"检测到源地图 {session.source.name} 被外部修改；"
                                "网页有未保存的本地编辑，点击「重载外部版本」载入"
                                "（会覆盖当前编辑，可用撤销找回）")
                            event["path"] = str(session.source)
                    else:
                        session.reload_from_source("外部更新（文件监听）", with_info=False)
                        reloaded = True
                        event = self._event(
                            "file-watch", str(session.source), "applied",
                            f"检测到外部更新 {session.source.name}，已自动重载")
                        event["path"] = str(session.source)
            if session is None:
                return {
                    "session": None, "source": None, "revision": 0,
                    "dirty": False, "externalChanged": False, "reloaded": False,
                    "events": [dict(item) for item in self.events[-20:]],
                }
            return {
                "session": session.id,
                "source": str(session.source),
                "revision": session.revision,
                "dirty": session.is_dirty(),
                "externalChanged": external_changed,
                "reloaded": reloaded,
                "events": [dict(item) for item in self.events[-20:]],
            }

    def reload(self, force: bool = False) -> dict:
        with self.lock:
            return self.get().reload_from_source("重新载入外部版本", force=force)

    def start_watcher(self, interval: float = 1.0) -> None:
        with self.lock:
            if self.watcher is not None and self.watcher.is_alive():
                return
            self._watcher_stop = False

            def loop() -> None:
                while not self._watcher_stop:
                    try:
                        self.sync()
                    except Exception:
                        pass
                    time.sleep(interval)

            self.watcher = threading.Thread(target=loop, name="sc2ve-source-watch",
                                            daemon=True)
            self.watcher.start()

    def stop_watcher(self) -> None:
        self._watcher_stop = True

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

    def preview_custom_unit(self, payload: dict) -> dict:
        with self.lock:
            if self.session is None:
                self.session = VisualEditorSession(DEFAULT_MAP)
            return self.session.preview_custom_unit(payload)

    def build_custom_unit(self, payload: dict) -> VisualEditorSession:
        with self.lock:
            if self.session is None:
                self.session = VisualEditorSession(DEFAULT_MAP)
            self.session = self.session.build_custom_unit(payload)
            return self.session

    def get(self) -> VisualEditorSession:
        with self.lock:
            if self.session is None:
                raise VisualEditorError("尚未打开地图")
            return self.session


STORE = SessionStore()
JOBS = JobManager()
NATIVE = NativeEditorSession(BUILD_ROOT)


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
                return _json_response(self, {"ok": True, "version": "1.69.0"})
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if path == "/api/info":
                return _json_response(self, STORE.get().info())
            if path == "/api/sync":
                return _json_response(self, STORE.sync())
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
            if path == "/api/native/status":
                return _json_response(self, NATIVE.status())
            if path == "/api/native.png":
                data = NATIVE.capture()
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
            if path == "/api/logic":
                with AgentMapEditor(STORE.get().current) as editor:
                    return _json_response(self, logic_graph.build_logic_graph(editor))
            if path == "/api/data":
                return _json_response(self, STORE.get().data_info())
            if path == "/api/data/record":
                query = urllib.parse.parse_qs(parsed.query)
                return _json_response(self, STORE.get().data_record({
                    "member": (query.get("member") or [""])[0],
                    "tag": (query.get("tag") or [""])[0],
                    "id": (query.get("id") or [""])[0],
                }))
            if path == "/api/data/raw":
                query = urllib.parse.parse_qs(parsed.query)
                return _json_response(self, STORE.get().data_raw({
                    "member": (query.get("member") or [""])[0],
                }))
            if path == "/api/assets":
                return _json_response(self, STORE.get().assets_info())
            if path in ("/api/asset/raw", "/api/asset/preview"):
                query = urllib.parse.parse_qs(parsed.query)
                name = (query.get("name") or [""])[0]
                if path == "/api/asset/raw":
                    member, data = STORE.get().asset_raw(name)
                    content_type = mimetypes.guess_type(member)[0] \
                        or "application/octet-stream"
                    if member.lower().endswith(".m3"):
                        content_type = "application/octet-stream"
                else:
                    data = STORE.get().asset_preview(name)
                    content_type = "image/png"
                self.send_response(200)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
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
            if path == "/api/data/edit":
                return _json_response(self, STORE.get().data_edit(payload))
            if path == "/api/asset/action":
                return _json_response(self, STORE.get().asset_action(payload))
            if path == "/api/trigger/action":
                return _json_response(self, STORE.get().trigger_action(payload))
            if path == "/api/ui/preview":
                return _json_response(self, STORE.get().ui_preview(payload))
            if path == "/api/ui/build":
                session = STORE.ui_build(payload)
                return _json_response(self, session.info())
            if path == "/api/unit/parse":
                session = STORE.get()
                return _json_response(self, session.parse_custom_unit_brief(
                    payload.get("brief") or ""))
            if path == "/api/unit/preview":
                return _json_response(self, STORE.preview_custom_unit(payload))
            if path == "/api/unit/build":
                session = STORE.build_custom_unit(payload)
                return _json_response(self, session.info())
            if path == "/api/compile":
                return _json_response(self, STORE.get().compile_map(payload))
            if path == "/api/verify":
                return _json_response(self, JOBS.start_verify(STORE.get(), payload))
            if path == "/api/native/open":
                session = STORE.get()
                return _json_response(self, NATIVE.open(
                    session.current,
                    editor_path=payload.get("editor") or None,
                    uid=payload.get("uid") or "s2_cn",
                    session_id=session.id,
                    session_revision=session.revision))
            if path == "/api/native/close":
                return _json_response(self, NATIVE.close())
            if path == "/api/native/writeback":
                session = STORE.get()
                result = session.apply_native_writeback(
                    NATIVE, strategy=str(payload.get("strategy") or "auto"))
                return _json_response(self, result)
            if path == "/api/reload":
                return _json_response(self, STORE.reload(bool(payload.get("force"))))
            if path == "/api/mcp/notify":
                return _json_response(self, STORE.notify(payload))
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
    STORE.start_watcher(1.0)
    httpd = ThreadingHTTPServer((host, port), Handler)
    url = f"http://{host}:{port}/"
    print(json.dumps({"url": url, "map": str(STORE.session.source) if STORE.session else None,
                      "sync": "file-watch+http-notify"},
                     ensure_ascii=False))
    if open_browser:
        import webbrowser
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        STORE.stop_watcher()
        httpd.server_close()
        try:
            if NATIVE.status().get("running"):
                NATIVE.close()
        except Exception:
            pass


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
