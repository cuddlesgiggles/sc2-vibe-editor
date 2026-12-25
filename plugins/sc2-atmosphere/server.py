#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SC2 Atmosphere MCP server（stdio，零第三方依赖）。

工具：
  sc2_atmosphere_info    读地图氛围信息（tileset/纹理/uv/缩略图/主题）
  sc2_presets            列出氛围预设
  sc2_atmosphere_apply   应用预设或显式修改（地形 + 大厅缩略图 + 元数据）
  sc2_minimap_render     只重渲染大厅缩略图
  sc2_verify             连跑 N 次游戏运行时验收
  sc2_capabilities       能力与边界

协议：newline-delimited JSON-RPC 2.0（MCP stdio）。
"""
from __future__ import annotations

import io
import json
import os
import sys
from contextlib import redirect_stdout
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
PROJ = Path(os.environ.get("SC2_PROJECT", PLUGIN_DIR.parents[1])).resolve()
for path in (PROJ / "analysis", PROJ / "analysis" / "gui"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import atmosphere  # noqa: E402
import sc2_editor  # noqa: E402

SERVER_INFO = {"name": "sc2-atmosphere", "version": "1.0.0"}
PROTOCOL_VERSION = "2024-11-05"

TOOLS = [
    {
        "name": "sc2_atmosphere_info",
        "description": "读取 SC2 地图的氛围信息：tileset、主题、非空纹理槽、uvtiling、"
                       "Minimap.tga 尺寸/哈希、可用氛围预设。只读。",
        "inputSchema": {
            "type": "object",
            "properties": {"map": {"type": "string", "description": ".SC2Map 路径"}},
            "required": ["map"],
        },
    },
    {
        "name": "sc2_presets",
        "description": "列出内置氛围预设（按 tileset 限定），含标签与说明。",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "sc2_atmosphere_apply",
        "description": "应用氛围预设或显式修改：tileSet/纹理名/uvtiling + 地图名/作者/描述 + "
                       "由 t3HeightMap 渲染的大厅缩略图。所有写入走偏移不动/块 MD5 重算的安全路径。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "map": {"type": "string"},
                "out": {"type": "string"},
                "preset": {"type": "string", "description": "例如 char-detail / rust"},
                "tile_set": {"type": "string"},
                "textures": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "纹理槽下标 -> 纹理名，例如 {\"0\":\"CharDirtLight\"}",
                },
                "texture_sets": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "纹理集下标 -> 名字；0 会同步 heightMap@tileSet",
                },
                "uv_tiling": {"type": "string", "description": "四个数字，例如 \"24 24 0 0\""},
                "name": {"type": "string"},
                "author": {"type": "string"},
                "description": {"type": "string"},
                "minimap": {"type": "string", "enum": ["keep", "none", "heightmap"],
                            "default": "keep"},
                "minimap_palette": {
                    "type": "string",
                    "enum": ["auto", "char", "rust", "clean", "wreck", "rocky", "mono"],
                    "default": "auto",
                },
                "dry_run": {"type": "boolean", "default": False,
                            "description": "只返回计划，不写文件"},
                "force": {"type": "boolean", "default": False},
            },
            "required": ["map", "out"],
        },
    },
    {
        "name": "sc2_minimap_render",
        "description": "只把大厅缩略图 Minimap.tga 重渲染为 128x128 24-bit TGA（t3HeightMap 高度着色）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "map": {"type": "string"},
                "out": {"type": "string"},
                "palette": {
                    "type": "string",
                    "enum": ["auto", "char", "rust", "clean", "wreck", "rocky", "mono"],
                    "default": "auto",
                },
                "force": {"type": "boolean", "default": False},
            },
            "required": ["map", "out"],
        },
    },
    {
        "name": "sc2_verify",
        "description": "启动 SC2 连跑 N 次，每次都必须是「已进图」才算通过；"
                       "会抢游戏前台，耗时约 1-2 分钟/次。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "map": {"type": "string"},
                "tries": {"type": "integer", "minimum": 2, "default": 2},
                "wait": {"type": "number", "default": 45},
                "bank": {"type": "string"},
            },
            "required": ["map"],
        },
    },
    {
        "name": "sc2_capabilities",
        "description": "返回氛围插件的操作、判据、硬约束与已知边界。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _json_tail(text: str) -> dict:
    start = text.rfind("\n{")
    if start < 0:
        start = text.find("{")
    if start < 0:
        raise ValueError("输出里没有 JSON: %r" % text[:400])
    return json.loads(text[start:] if text[start] == "{" else text[start + 1:])


def _normalize_textures(raw) -> dict[int, str] | None:
    if not raw:
        return None
    return {int(key): str(value) for key, value in raw.items()}


def _run_verify(arguments: dict) -> dict:
    argv = ["verify", str(arguments["map"]),
            "--tries", str(int(arguments.get("tries", 2))),
            "--wait", str(float(arguments.get("wait", 45)))]
    if arguments.get("bank"):
        argv += ["--bank", str(arguments["bank"])]
    buffer = io.StringIO()
    try:
        with redirect_stdout(buffer):
            code = sc2_editor.main(argv)
    except SystemExit as exc:
        detail = exc.code if isinstance(exc.code, str) else "exit=%s" % exc.code
        raise RuntimeError("verify 失败: %s" % detail)
    payload = _json_tail(buffer.getvalue())
    payload["exit_code"] = code
    return payload


def call_tool(name: str, arguments: dict) -> dict:
    if name == "sc2_atmosphere_info":
        return atmosphere.atmosphere_info(arguments["map"])
    if name == "sc2_presets":
        return {"presets": atmosphere.load_presets()}
    if name == "sc2_atmosphere_apply":
        return atmosphere.apply_atmosphere(
            arguments["map"], arguments["out"],
            preset=arguments.get("preset"),
            tile_set=arguments.get("tile_set"),
            textures=_normalize_textures(arguments.get("textures")),
            texture_sets=_normalize_textures(arguments.get("texture_sets")),
            uv_tiling=arguments.get("uv_tiling"),
            name=arguments.get("name"),
            author=arguments.get("author"),
            description=arguments.get("description"),
            minimap=arguments.get("minimap", "keep"),
            minimap_palette=arguments.get("minimap_palette", "auto"),
            force=bool(arguments.get("force", False)),
            dry_run=bool(arguments.get("dry_run", False)),
        )
    if name == "sc2_minimap_render":
        return atmosphere.apply_atmosphere(
            arguments["map"], arguments["out"],
            minimap="heightmap",
            minimap_palette=arguments.get("palette", "auto"),
            force=bool(arguments.get("force", False)),
        )
    if name == "sc2_verify":
        return _run_verify(arguments)
    if name == "sc2_capabilities":
        return {
            "server": SERVER_INFO,
            "operations": ["sc2_atmosphere_info", "sc2_presets", "sc2_atmosphere_apply",
                           "sc2_minimap_render", "sc2_verify"],
            "writes": {
                "terrain": "t3Terrain.xml 的 tileSet/纹理名/uvtiling；dim/offset/scale 拒绝",
                "minimap": "128x128 24-bit TGA，由 t3HeightMap 渲染，替换 Minimap.tga",
                "metadata": "地图名/作者/描述（DocumentHeader 本地化键值）",
            },
            "guarantees": {
                "block_offsets_fixed": True,
                "trailing_block_md5_recomputed": True,
                "sector_crc_slot_preserved": True,
                "atomic_staged_write": True,
            },
            "verification": "只有游戏运行时 PrintWindow/桌面像素 + 连续 N 次已进图算数；"
                            "Bank 只能作为脚本执行证据",
            "limits": [
                "不做高度图/纹理掩码/悬崖/水体二进制写入",
                "不做 DDS/TGA/M3 资源转换；Minimap 之外的新贴图只入库不保证被游戏读取",
                "不替换光照资产；MapInfo.theme 只读展示",
                "纹理名必须是当前 tileset 已有的合法名字（预设只使用本机实测名字）",
            ],
        }
    raise ValueError("未知工具: %s" % name)


def _response(request_id, result=None, error=None) -> dict:
    payload = {"jsonrpc": "2.0", "id": request_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    return payload


def handle(request: dict):
    method = request.get("method")
    request_id = request.get("id")
    if method == "initialize":
        params = request.get("params") or {}
        return _response(request_id, {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return _response(request_id, {})
    if method == "tools/list":
        return _response(request_id, {"tools": TOOLS})
    if method == "tools/call":
        params = request.get("params") or {}
        name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            result = call_tool(name, arguments)
            return _response(request_id, {
                "content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                "isError": False,
            })
        except (Exception, SystemExit) as exc:  # 把失败原样交给 agent，别让服务器退出
            return _response(request_id, {
                "content": [{"type": "text",
                             "text": "%s: %s" % (type(exc).__name__, exc)}],
                "isError": True,
            })
    if method in ("shutdown", "exit"):
        return _response(request_id, {})
    return _response(request_id, error={"code": -32601, "message": "未知方法: %s" % method})


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(request)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
