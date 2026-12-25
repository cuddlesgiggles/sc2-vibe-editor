# -*- coding: utf-8 -*-
"""字段级 XML 语义 diff（不依赖第三方代码）。

目标：对 SC2 的 Catalog/MapInfo/DocumentInfo/Triggers 等 XML，按“对象身份键 →
字段”比较，输出可读的字段变化；非 XML/二进制成员只报哈希与大小。
"""
from __future__ import annotations

import difflib
import hashlib
import xml.etree.ElementTree as ET
from pathlib import Path

MAX_DETAILS = 200


def _identity(element: ET.Element) -> str:
    """给一个元素生成稳定身份键：标签 + 最像 ID 的属性。"""
    tag = element.tag
    for key in ("id", "Id", "ID", "index", "Index", "Name", "name",
                "Player", "player", "Type", "type", "Locale", "locale"):
        value = element.get(key)
        if value is not None:
            return f"{tag}[{key}={value}]"
    return tag


def _canonical(element: ET.Element, path: str = "") -> dict[str, tuple]:
    """把 XML 子树压成 {路径: (属性字典, 文本)}，路径含对象身份键。"""
    here = f"{path}/{_identity(element)}" if path else _identity(element)
    fields: dict[str, tuple] = {
        here + "/@": (dict(element.attrib), (element.text or "").strip()),
    }
    counts: dict[str, int] = {}
    for child in list(element):
        key = _identity(child)
        counts[key] = counts.get(key, 0) + 1
        suffix = f"[{counts[key]}]" if counts[key] > 1 else ""
        fields.update(_canonical(child, here + suffix))
    return fields


def diff_xml(left: bytes, right: bytes) -> dict:
    """比较两份 XML；返回对象/字段级变化。"""
    try:
        left_root = ET.fromstring(left)
        right_root = ET.fromstring(right)
    except ET.ParseError as exc:
        return {"format": "xml-invalid", "error": str(exc)}
    left_fields = _canonical(left_root)
    right_fields = _canonical(right_root)
    added = sorted(set(right_fields) - set(left_fields))
    removed = sorted(set(left_fields) - set(right_fields))
    changed = []
    for path in sorted(set(left_fields) & set(right_fields)):
        left_attrs, left_text = left_fields[path]
        right_attrs, right_text = right_fields[path]
        attr_changes = []
        for key in sorted(set(left_attrs) | set(right_attrs)):
            old = left_attrs.get(key)
            new = right_attrs.get(key)
            if old != new:
                attr_changes.append({"attribute": key, "old": old, "new": new})
        if attr_changes:
            changed.append({"path": path, "attributes": attr_changes})
        if left_text != right_text:
            changed.append({"path": path, "text": {"old": left_text, "new": right_text}})
    return {
        "format": "xml",
        "root": left_root.tag,
        "objects_added": added[:MAX_DETAILS],
        "objects_removed": removed[:MAX_DETAILS],
        "fields_changed": changed[:MAX_DETAILS],
        "truncated": (len(added) + len(removed) + len(changed)) > MAX_DETAILS,
    }


def diff_text(left: bytes, right: bytes) -> dict:
    """文本成员：行级 unified diff，限制行数。"""
    try:
        left_text = left.decode("utf-8-sig")
        right_text = right.decode("utf-8-sig")
    except UnicodeDecodeError:
        return diff_binary(left, right)
    lines = list(difflib.unified_diff(left_text.splitlines(),
                                      right_text.splitlines(),
                                      fromfile="left", tofile="right", n=3))
    return {
        "format": "text",
        "changed_lines": sum(1 for line in lines
                             if line[:1] in "+-" and not line.startswith(("+++", "---"))),
        "diff": lines[:MAX_DETAILS],
        "truncated": len(lines) > MAX_DETAILS,
    }


def diff_binary(left: bytes, right: bytes) -> dict:
    return {
        "format": "binary",
        "left_sha256": hashlib.sha256(left).hexdigest(),
        "right_sha256": hashlib.sha256(right).hexdigest(),
        "left_size": len(left),
        "right_size": len(right),
    }


def diff_member(name: str, left: bytes, right: bytes) -> dict:
    """按成员类型选择 XML/文本/二进制比较。"""
    suffixes = (".xml", ".sc2components", ".galaxy")
    is_xml = name.lower().endswith(".xml") or name in {
        "MapInfo", "DocumentInfo", "Triggers", "Objects", "Preload.xml",
        "BankList.xml",
    }
    if is_xml:
        return diff_xml(left, right)
    if name.lower().endswith(suffixes) or name in {
        "MapScript.galaxy", "ComponentList.SC2Components",
    }:
        return diff_text(left, right)
    return diff_binary(left, right)
