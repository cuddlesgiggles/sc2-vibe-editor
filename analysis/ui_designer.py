# -*- coding: utf-8 -*-
"""游戏内 UI 设计：结构化 spec -> SVG 静态预览 + Galaxy 代码 + 运行时探针。"""
from __future__ import annotations

import html
import re
import secrets

CONTROL_TYPES = ("label", "button", "image")
ANCHORS = {
    "top-left": "c_anchorTopLeft", "top": "c_anchorTop",
    "top-right": "c_anchorTopRight", "center": "c_anchorCenter",
    "bottom-left": "c_anchorBottomLeft", "bottom": "c_anchorBottom",
    "bottom-right": "c_anchorBottomRight", "left": "c_anchorLeft",
    "right": "c_anchorRight",
}


def default_spec() -> dict:
    return {
        "title": "星海指挥台",
        "width": 900,
        "height": 600,
        "modal": True,
        "controls": [
            {"type": "label", "x": 30, "y": 24, "width": 520, "height": 40,
             "text": "选择你的指挥官", "color": "#62cdeb", "fontSize": 24},
            {"type": "image", "x": 40, "y": 90, "width": 260, "height": 200,
             "texture": "Assets\\Textures\\white32.dds"},
            {"type": "button", "x": 40, "y": 320, "width": 220, "height": 44,
             "text": "确认部署"},
            {"type": "button", "x": 290, "y": 320, "width": 220, "height": 44,
             "text": "查看详情"},
            {"type": "label", "x": 40, "y": 390, "width": 760, "height": 32,
             "text": "提示：选择后 10 秒自动部署", "color": "#dde4ec", "fontSize": 16},
        ],
        "board": {
            "title": "战场状态",
            "columns": 2,
            "rows": [["指挥官", "Mengsk"], ["波次", "3 / 8"], ["晶体矿", "680"]],
        },
        "textTags": [
            {"text": "+100", "x": 64, "y": 64, "size": 20},
            {"text": "ONLINE", "x": 80, "y": 80, "size": 24},
        ],
    }


def _int(value, default, low, high, label):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ValueError(f"{label} 必须是整数: {value!r}")
    return max(low, min(high, number))


def normalize_spec(raw: dict | None) -> dict:
    raw = dict(raw or {})
    title = str(raw.get("title") or "UI 面板")[:120]
    width = _int(raw.get("width", 900), 900, 64, 2560, "width")
    height = _int(raw.get("height", 600), 600, 64, 1440, "height")
    controls = []
    for index, item in enumerate(raw.get("controls") or []):
        if not isinstance(item, dict):
            raise ValueError(f"controls[{index}] 必须是对象")
        kind = str(item.get("type") or "label").lower()
        if kind not in CONTROL_TYPES:
            raise ValueError(f"控件类型不支持: {kind}")
        control = {
            "type": kind,
            "x": _int(item.get("x", 0), 0, -4096, 4096, "x"),
            "y": _int(item.get("y", 0), 0, -4096, 4096, "y"),
            "width": _int(item.get("width", 120), 120, 1, 2560, "width"),
            "height": _int(item.get("height", 36), 36, 1, 1440, "height"),
            "text": str(item.get("text") or "")[:200],
            "color": str(item.get("color") or "#dde4ec")[:20],
            "fontSize": _int(item.get("fontSize", 18), 18, 8, 96, "fontSize"),
            "texture": str(item.get("texture") or "Assets\\Textures\\white32.dds")[:200],
        }
        controls.append(control)
    board_raw = raw.get("board") or {}
    rows = []
    for row in board_raw.get("rows") or []:
        if isinstance(row, (list, tuple)):
            rows.append([str(cell)[:80] for cell in row[:2]])
    board = {
        "title": str(board_raw.get("title") or "状态")[:100],
        "columns": 2,
        "rows": rows[:64],
    }
    text_tags = []
    for item in raw.get("textTags") or []:
        if not isinstance(item, dict):
            raise ValueError("textTags 项必须是对象")
        text_tags.append({
            "text": str(item.get("text") or "")[:80],
            "x": _int(item.get("x", 64), 64, 0, 512, "textTag.x"),
            "y": _int(item.get("y", 64), 64, 0, 512, "textTag.y"),
            "size": _int(item.get("size", 20), 20, 8, 72, "textTag.size"),
        })
    return {
        "title": title, "width": width, "height": height,
        "modal": bool(raw.get("modal", True)),
        "controls": controls, "board": board, "textTags": text_tags[:32],
    }


def _hex_color(value: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"#?([0-9a-fA-F]{6})", str(value))
    if not match:
        return (221, 228, 236)
    raw = match.group(1)
    return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))


def render_svg(spec: dict) -> str:
    spec = normalize_spec(spec)
    width, height = spec["width"], spec["height"]
    board = spec["board"]
    board_w = 320 if board["rows"] else 0
    total_w = width + (board_w + 40 if board_w else 0) + 80
    total_h = max(height, 520) + 80
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{total_w}" height="{total_h}" '
        f'viewBox="0 0 {total_w} {total_h}">',
        f'<rect width="{total_w}" height="{total_h}" fill="#101820"/>',
        f'<rect x="40" y="40" width="{width}" height="{height}" rx="8" '
        f'fill="#1b232d" stroke="#33404f" stroke-width="2"/>',
        f'<rect x="40" y="40" width="{width}" height="44" rx="8" fill="#252f3b"/>',
        f'<text x="60" y="69" fill="#dde4ec" font-family="Segoe UI, Microsoft YaHei" '
        f'font-size="18" font-weight="600">{html.escape(spec["title"])}</text>',
    ]
    for control in spec["controls"]:
        x, y = 40 + control["x"], 40 + control["y"]
        w, h = control["width"], control["height"]
        kind = control["type"]
        if kind == "label":
            color = "#" + "".join(f"{c:02x}" for c in _hex_color(control["color"]))
            parts.append(
                f'<text x="{x}" y="{y + control["fontSize"]}" fill="{color}" '
                f'font-family="Segoe UI, Microsoft YaHei" '
                f'font-size="{control["fontSize"]}">{html.escape(control["text"])}</text>')
        elif kind == "button":
            parts.extend([
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" '
                f'fill="#252f3b" stroke="#62cdeb" stroke-width="1.5"/>',
                f'<text x="{x + w / 2}" y="{y + h / 2 + 6}" fill="#dde4ec" '
                f'text-anchor="middle" font-family="Segoe UI, Microsoft YaHei" '
                f'font-size="16">{html.escape(control["text"])}</text>',
            ])
        else:
            parts.extend([
                f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="4" '
                f'fill="#131920" stroke="#33404f" stroke-width="1.5"/>',
                f'<text x="{x + w / 2}" y="{y + h / 2 + 5}" fill="#8a98a8" '
                f'text-anchor="middle" font-family="Segoe UI, Microsoft YaHei" '
                f'font-size="13">图片 {html.escape(control["texture"].split("\\")[-1])}</text>',
            ])
    if board["rows"]:
        bx = 40 + width + 40
        by = 40
        rows = board["rows"]
        bh = 56 + len(rows) * 30
        parts.extend([
            f'<rect x="{bx}" y="{by}" width="{board_w}" height="{bh}" rx="6" '
            f'fill="#1b232d" stroke="#33404f" stroke-width="2"/>',
            f'<text x="{bx + 14}" y="{by + 26}" fill="#62cdeb" '
            f'font-family="Segoe UI, Microsoft YaHei" font-size="15" '
            f'font-weight="600">{html.escape(board["title"])}</text>',
        ])
        for index, row in enumerate(rows):
            y = by + 48 + index * 30
            left = row[0] if row else ""
            right = row[1] if len(row) > 1 else ""
            parts.extend([
                f'<text x="{bx + 14}" y="{y + 16}" fill="#dde4ec" '
                f'font-family="Segoe UI, Microsoft YaHei" font-size="12">{html.escape(left)}</text>',
                f'<text x="{bx + board_w - 14}" y="{y + 16}" fill="#8a98a8" '
                f'text-anchor="end" font-family="Segoe UI, Microsoft YaHei" '
                f'font-size="12">{html.escape(right)}</text>',
            ])
            parts.append(f'<line x1="{bx + 10}" y1="{y + 24}" x2="{bx + board_w - 10}" '
                         f'y2="{y + 24}" stroke="#33404f"/>')
    for index, tag in enumerate(spec["textTags"]):
        tx = 40 + width + 40 + (index % 2) * 160
        ty = 60 + len(board["rows"]) * 30 + 80 + (index // 2) * 40
        parts.append(
            f'<text x="{tx}" y="{ty}" fill="#e6b450" '
            f'font-family="Segoe UI, Microsoft YaHei" '
            f'font-size="{tag["size"]}">{html.escape(tag["text"])}</text>')
    parts.append("</svg>")
    return "\n".join(parts)


def _gq(value: str) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ") + '"'


def generate_galaxy(spec: dict, *, bank: str = "VibeUIProbe") -> dict:
    """生成可在 MapScript 中 include 的 Galaxy 库 + Bank 探针。"""
    spec = normalize_spec(spec)
    lines = [
        "// Generated by SC2 Vibe UI designer",
        "bank gv_uiBank;",
        "int gv_uiDialog;",
        "int gv_uiBoard;",
        "int gv_uiControls;",
        "int gv_uiButtons;",
        "int gv_uiLabels;",
        "int gv_uiBoardRows;",
        "int gv_uiTextTags;",
        "",
        "void uiBuild()",
        "{",
        f'    gv_uiBank = BankLoad({_gq(bank)}, 1);',
        f'    gv_uiDialog = DialogCreate({spec["width"]}, {spec["height"]}, '
        f'c_anchorCenter, 0, 0, {"true" if spec["modal"] else "false"});',
        f'    DialogSetTitle(gv_uiDialog, StringToText({_gq(spec["title"])}));',
        "    gv_uiControls = 0;",
        "    gv_uiButtons = 0;",
        "    gv_uiLabels = 0;",
    ]
    for control in spec["controls"]:
        r, g, b = _hex_color(control["color"])
        cr, cg, cb = r / 255.0 * 100.0, g / 255.0 * 100.0, b / 255.0 * 100.0
        if control["type"] == "label":
            lines.append(
                "    libNtve_gf_CreateDialogItemLabel(gv_uiDialog, "
                f'{control["width"]}, {control["height"]}, c_anchorTopLeft, '
                f'{control["x"]}, {control["y"]}, StringToText({_gq(control["text"])}), '
                f"Color({cr:.2f}, {cg:.2f}, {cb:.2f}), false, 2.0);")
            lines.append("    gv_uiControls += 1;")
            lines.append("    gv_uiLabels += 1;")
        elif control["type"] == "button":
            lines.append(
                "    libNtve_gf_CreateDialogItemButton(gv_uiDialog, "
                f'{control["width"]}, {control["height"]}, c_anchorTopLeft, '
                f'{control["x"]}, {control["y"]}, StringToText({_gq(control["text"])}), '
                f'StringToText({_gq(control["text"])}), "");')
            lines.append("    gv_uiControls += 1;")
            lines.append("    gv_uiButtons += 1;")
        else:
            lines.append(
                "    libNtve_gf_CreateDialogItemImage(gv_uiDialog, "
                f'{control["width"]}, {control["height"]}, c_anchorTopLeft, '
                f'{control["x"]}, {control["y"]}, StringToText(""), '
                f'{_gq(control["texture"])}, c_triggerImageTypeNormal, false, '
                f"Color(100.00, 100.00, 100.00), c_triggerBlendModeNormal);")
            lines.append("    gv_uiControls += 1;")
    board = spec["board"]
    lines.extend(["    gv_uiBoard = 0;", "    gv_uiBoardRows = 0;"])
    if board["rows"]:
        board_rows = len(board["rows"])
        lines.append(
            f'    gv_uiBoard = BoardCreate(2, {board_rows}, '
            f'StringToText({_gq(board["title"])}), Color(100.00, 100.00, 100.00));')
        for row_index, row in enumerate(board["rows"], 1):
            left = row[0] if row else ""
            right = row[1] if len(row) > 1 else ""
            lines.append(
                f"    BoardItemSetText(gv_uiBoard, 1, {row_index}, "
                f"StringToText({_gq(left)}));")
            lines.append(
                f"    BoardItemSetText(gv_uiBoard, 2, {row_index}, "
                f"StringToText({_gq(right)}));")
        lines.append(f"    gv_uiBoardRows = {board_rows};")
    lines.append("    gv_uiTextTags = 0;")
    for tag in spec["textTags"]:
        lines.append(
            "    TextTagCreate(StringToText(" + _gq(tag["text"]) + "), "
            f'{tag["size"]}, Point({float(tag["x"])}, {float(tag["y"])}), '
            "2.0, true, false, PlayerGroupAll());")
        lines.append("    gv_uiTextTags += 1;")
    lines.extend([
        "    DialogSetVisible(gv_uiDialog, PlayerGroupAll(), true);",
        '    BankValueSetFromInt(gv_uiBank, "ui", "dialog", 1);',
        '    BankValueSetFromInt(gv_uiBank, "ui", "controls", gv_uiControls);',
        '    BankValueSetFromInt(gv_uiBank, "ui", "buttons", gv_uiButtons);',
        '    BankValueSetFromInt(gv_uiBank, "ui", "labels", gv_uiLabels);',
        '    BankValueSetFromInt(gv_uiBank, "ui", "boardRows", gv_uiBoardRows);',
        '    BankValueSetFromInt(gv_uiBank, "ui", "textTags", gv_uiTextTags);',
        "    BankSave(gv_uiBank);",
        "}",
        "",
    ])
    return {
        "library_name": "UIDesignLib",
        "galaxy": "\n".join(lines),
        "bank": bank,
        "counts": {
            "controls": len(spec["controls"]),
            "buttons": sum(1 for c in spec["controls"] if c["type"] == "button"),
            "labels": sum(1 for c in spec["controls"] if c["type"] == "label"),
            "board_rows": len(board["rows"]),
            "text_tags": len(spec["textTags"]),
        },
    }


def probe_map_script() -> str:
    return (
        'include "TriggerLibs/NativeLib"\n'
        'include "UIDesignLib"\n\n'
        "void InitLibs () {\n    libNtve_InitLib();\n}\n\n"
        "void InitTriggers () {\n}\n\n"
        "void InitMap () {\n    InitLibs();\n    uiBuild();\n}\n"
    )
