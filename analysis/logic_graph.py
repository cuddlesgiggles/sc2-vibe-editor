# -*- coding: utf-8 -*-
"""单位/技能/游戏逻辑图：从地图内 GameData Catalog 提取引用关系。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

CATALOG_PREFIX = "Base.SC2Data\\GameData\\"
KIND_BY_TAG = {
    "CUnit": "unit", "CAbilEffectTarget": "ability", "CAbilEffectInstant": "ability",
    "CAbilTrain": "ability", "CAbil": "ability", "CEffectSet": "effect",
    "CEffectDamage": "effect", "CEffectSearch": "effect", "CEffectApplyBehavior": "effect",
    "CEffectCreateUnit": "effect", "CEffectModifyUnit": "effect",
    "CEffectLaunchMissile": "effect", "CEffect": "effect",
    "CBehaviorBuff": "behavior", "CBehavior": "behavior",
    "CActorUnit": "actor", "CActorModel": "actor", "CActor": "actor",
    "CButton": "button", "CUpgrade": "upgrade", "CUser": "userdata",
    "CWeapon": "weapon", "CValidator": "validator",
}
KIND_ORDER = ["unit", "ability", "effect", "behavior", "actor", "button", "upgrade", "userdata", "other"]
REF_CHILD_TAGS = ("AbilArray", "EffectArray", "BehaviorArray", "Effect", "Behavior",
                  "Button", "Unit", "Model", "SpawnUnit", "Spawn", "AbilCmd", "Icon",
                  "Cooldown", "CooldownArray")
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,80}$")


def _kind(tag: str) -> str:
    if tag in KIND_BY_TAG:
        return KIND_BY_TAG[tag]
    if tag.startswith("CAbil"):
        return "ability"
    if tag.startswith("CEffect"):
        return "effect"
    if tag.startswith("CBehavior"):
        return "behavior"
    if tag.startswith("CActor"):
        return "actor"
    if tag.startswith("CUnit"):
        return "unit"
    if tag.startswith("CButton"):
        return "button"
    if tag.startswith("CUpgrade"):
        return "upgrade"
    if tag.startswith("CUser"):
        return "userdata"
    return "other"


def _ref_tokens(raw: str) -> list[str]:
    text = str(raw or "").strip()
    if not text:
        return []
    return [part.strip() for part in text.split(",") if part.strip()
            and ID_RE.fullmatch(part.strip())]


def _catalog_members(editor) -> list[str]:
    return sorted(member for member in editor.members
                  if member.startswith(CATALOG_PREFIX) and member.lower().endswith(".xml"))


def build_logic_graph(editor) -> dict:
    records: dict[str, dict] = {}
    record_elements: dict[str, ET.Element] = {}
    by_raw_id: dict[str, list[str]] = {}
    for member in _catalog_members(editor):
        if member.endswith("GameData.xml"):
            continue
        try:
            root = ET.fromstring(editor.read(member))
        except Exception:
            continue
        for record in root:
            raw_id = record.get("id")
            if not raw_id:
                continue
            tag = record.tag
            node_id = f"{tag}:{raw_id}"
            fields = {}
            for child in record:
                if child.tag in ("AbilArray", "EffectArray", "BehaviorArray", "CardLayouts"):
                    continue
                value = child.get("value")
                if value is not None and child.tag not in fields:
                    fields[child.tag] = value
                if len(fields) >= 12:
                    break
            node = {
                "id": node_id,
                "rawId": raw_id,
                "tag": tag,
                "kind": _kind(tag),
                "label": raw_id,
                "parent": record.get("parent") or "",
                "fields": fields,
                "member": member,
            }
            records[node_id] = node
            record_elements[node_id] = record
            by_raw_id.setdefault(raw_id, []).append(node_id)

    def resolve(raw: str, preferred_kind: str | None = None) -> str | None:
        for value in _ref_tokens(raw):
            candidates = by_raw_id.get(value) or []
            if not candidates:
                continue
            if preferred_kind:
                for candidate in candidates:
                    if records[candidate]["kind"] == preferred_kind:
                        return candidate
            return candidates[0]
        return None

    edges: list[dict] = []
    seen_edges: set[tuple[str, str, str]] = set()
    missing: list[dict] = []

    def add_edge(source: str, raw: str, label: str, preferred: str | None = None):
        target = resolve(raw, preferred)
        if target is None:
            text = str(raw or "").strip()
            if label in REF_CHILD_TAGS and _ref_tokens(text):
                missing.append({"from": source, "label": label, "target": text})
            return
        key = (source, target, label)
        if key not in seen_edges and source != target:
            seen_edges.add(key)
            edges.append({"from": source, "to": target, "label": label})

    for node_id, node in records.items():
        record = record_elements.get(node_id)
        if record is None:
            continue
        parent = record.get("parent")
        if parent:
            add_edge(node_id, parent, "parent")
        for child in record:
            tag = child.tag
            value = child.get("value")
            link = child.get("Link")
            reference = child.get("Reference")
            if link:
                add_edge(node_id, link, tag)
            if value and tag in REF_CHILD_TAGS:
                preferred = None
                if tag.startswith("Effect"):
                    preferred = "effect"
                elif tag.startswith("Abil"):
                    preferred = "ability"
                elif tag.startswith("Behavior"):
                    preferred = "behavior"
                elif tag.startswith("Button"):
                    preferred = "button"
                add_edge(node_id, value, tag, preferred)
            if reference:
                add_edge(node_id, reference, "Reference")

    kind_counts: dict[str, int] = {}
    for node in records.values():
        kind_counts[node["kind"]] = kind_counts.get(node["kind"], 0) + 1
    return {
        "nodes": list(records.values()),
        "edges": edges,
        "missing": missing[:100],
        "stats": {
            "nodes": len(records), "edges": len(edges),
            "kinds": kind_counts,
            "members": _catalog_members(editor),
        },
        "order": KIND_ORDER,
    }
