# -*- coding: utf-8 -*-
"""GameData Catalog 与地图 Assets 编辑后端（零额外协议依赖，Pillow 仅用于图片预览）。"""
from __future__ import annotations

import base64
import copy
import hashlib
import re
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

CATALOG_PREFIX = "Base.SC2Data\\GameData\\"
GAMEDATA_INCLUDES_MEMBER = "Base.SC2Data\\GameData.xml"
PRELOAD_MEMBER = "Preload.xml"
CATALOG_TEMPLATES = (
    "UnitData.xml", "AbilData.xml", "EffectData.xml", "BehaviorData.xml",
    "ActorData.xml", "ButtonData.xml", "UpgradeData.xml", "SoundData.xml",
    "ModelData.xml", "UserData.xml", "WeaponData.xml",
)
PRELOAD_TYPES = {"image": "Texture", "audio": "Sound", "model": "Model"}
ASSET_PREFIX = "Assets\\"
ASSET_DIRS = ("Models", "Portraits", "Textures", "Sounds")
IMAGE_EXTS = ("dds", "png", "jpg", "jpeg", "webp", "bmp")
AUDIO_EXTS = ("wav", "ogg", "mp3")
MODEL_EXTS = ("m3",)
ALLOWED_EXTS = IMAGE_EXTS + AUDIO_EXTS + MODEL_EXTS
MAX_ASSET_BYTES = 64 * 1024 * 1024
ASSET_NAME_RE = re.compile(
    r"^Assets\\(Models|Portraits|Textures|Sounds)\\"
    r"[A-Za-z0-9_.\\-]{1,140}\.(m3|dds|png|jpe?g|webp|wav|ogg|mp3)$",
    re.IGNORECASE)
TAG_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.-]*$")
ID_RE = re.compile(r"^[A-Za-z0-9_]{2,80}$")
ATTR_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_.:-]*$")

KIND_BY_TAG = {
    "CUnit": "unit", "CAbil": "ability", "CEffect": "effect",
    "CBehavior": "behavior", "CActor": "actor", "CButton": "button",
    "CUpgrade": "upgrade", "CUser": "userdata", "CWeapon": "weapon",
    "CSound": "sound", "CModel": "model", "CValidator": "validator",
}


class DataEditorError(ValueError):
    pass


def _kind(tag: str) -> str:
    if tag in KIND_BY_TAG:
        return KIND_BY_TAG[tag]
    for prefix, kind in (("CAbil", "ability"), ("CEffect", "effect"),
                         ("CBehavior", "behavior"), ("CActor", "actor"),
                         ("CUnit", "unit"), ("CButton", "button"),
                         ("CUpgrade", "upgrade"), ("CUser", "userdata"),
                         ("CSound", "sound"), ("CModel", "model")):
        if tag.startswith(prefix):
            return kind
    return "other"


def catalog_members(editor) -> list[str]:
    return sorted(member for member in editor.members
                  if member.startswith(CATALOG_PREFIX)
                  and member.lower().endswith(".xml")
                  and not member.endswith("GameData.xml"))


def asset_members(editor) -> list[str]:
    return sorted((member for member in editor.members
                   if member.lower().startswith("assets\\")), key=str.lower)


def normalize_member(value: str) -> str:
    return str(value or "").replace("/", "\\").strip()


def _catalog_guard(member: str) -> str:
    member = normalize_member(member)
    if (not member.startswith(CATALOG_PREFIX) or not member.lower().endswith(".xml")
            or member.endswith("GameData.xml")):
        raise DataEditorError(f"不是可编辑的 Catalog 文件: {member}")
    return member


def _catalog_root(editor, member: str) -> ET.Element:
    member = _catalog_guard(member)
    try:
        data = editor.read(member)
    except KeyError:
        raise DataEditorError(f"Catalog 文件不存在: {member}")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise DataEditorError(f"{member} XML 解析失败: {exc}")
    if root.tag != "Catalog":
        raise DataEditorError(f"{member} 根元素不是 Catalog")
    return root


def _validate_catalog_root(root: ET.Element) -> None:
    if root.tag != "Catalog":
        raise DataEditorError("XML 根元素不是 Catalog")
    seen = set()
    for element in root:
        record_id = element.get("id")
        if record_id is None:
            continue
        if not ID_RE.fullmatch(record_id):
            raise DataEditorError(f"Catalog 记录 ID 无效: {record_id!r}")
        if record_id in seen:
            raise DataEditorError(f"Catalog ID 重复: {record_id}")
        seen.add(record_id)


def _find_record(root: ET.Element, tag: str, record_id: str) -> ET.Element:
    tag = str(tag or "")
    record_id = str(record_id or "")
    for element in root:
        if element.get("id") != record_id:
            continue
        if tag and element.tag != tag:
            continue
        return element
    raise DataEditorError(f"Catalog 记录不存在: {tag or '*'} / {record_id}")


def _element_at(record: ET.Element, path) -> ET.Element:
    if not isinstance(path, list):
        raise DataEditorError("path 必须是子元素索引数组")
    current = record
    for index in path:
        if isinstance(index, bool) or not isinstance(index, int):
            raise DataEditorError("path 索引必须是整数")
        children = list(current)
        if not 0 <= index < len(children):
            raise DataEditorError(f"path 越界: {index}")
        current = children[index]
    return current


def _element_label(element: ET.Element) -> str:
    attrs = []
    for key, value in element.attrib.items():
        if key in ("value",):
            continue
        attrs.append(f'{key}="{value}"')
    suffix = ("[" + " ".join(attrs) + "]") if attrs else ""
    return element.tag + suffix


def _indent_xml(element: ET.Element) -> str:
    clone = copy.deepcopy(element)
    try:
        ET.indent(clone, space="  ")
    except Exception:
        pass
    return ET.tostring(clone, encoding="unicode")


def describe_record(editor, member: str, tag: str, record_id: str) -> dict:
    root = _catalog_root(editor, member)
    record = _find_record(root, tag, record_id)
    fields = []
    elements = []

    def walk(element: ET.Element, base_path: list[int]) -> None:
        for index, child in enumerate(list(element)):
            path = base_path + [index]
            attrs = dict(child.attrib)
            has_children = len(list(child)) > 0
            label = _element_label(child)
            info = {
                "path": path, "label": label, "tag": child.tag,
                "attrs": attrs, "hasChildren": has_children,
            }
            elements.append(info)
            if not has_children:
                text = child.text or ""
                value_attr = "value"
                if "value" in attrs:
                    value = attrs.get("value", "")
                elif text.strip():
                    value_attr = "#text"
                    value = text
                elif attrs:
                    value_attr = next((key for key in attrs if key != "index"),
                                      next(iter(attrs)))
                    value = attrs.get(value_attr, "")
                else:
                    value = ""
                fields.append({
                    **info,
                    "value": value,
                    "valueAttr": value_attr,
                })
            walk(child, path)

    walk(record, [])
    parents = [{"path": [], "label": f"记录根 {record.tag}:{record.get('id')}"}]
    parents.extend({"path": item["path"], "label": item["label"]}
                   for item in elements)
    return {
        "member": normalize_member(member),
        "tag": record.tag,
        "id": record.get("id"),
        "parent": record.get("parent") or "",
        "fields": fields,
        "elements": elements,
        "parents": parents,
        "xml": _indent_xml(record),
    }


def build_data_panel(editor) -> dict:
    catalogs = []
    records = []
    errors = []
    for member in catalog_members(editor):
        try:
            root = _catalog_root(editor, member)
        except Exception as exc:
            errors.append({"member": member, "error": str(exc)})
            continue
        count = 0
        for element in root:
            record_id = element.get("id")
            if not record_id:
                continue
            records.append({
                "member": normalize_member(member),
                "filename": member.rsplit("\\", 1)[-1],
                "tag": element.tag,
                "id": record_id,
                "parent": element.get("parent") or "",
                "kind": _kind(element.tag),
            })
            count += 1
        catalogs.append({
            "member": normalize_member(member),
            "filename": member.rsplit("\\", 1)[-1],
            "count": count,
        })
    existing_names = {item["filename"].lower() for item in catalogs}
    available = [name for name in CATALOG_TEMPLATES if name.lower() not in existing_names]
    return {
        "catalogs": catalogs,
        "records": records,
        "errors": errors,
        "availableCatalogs": available,
        "stats": {"members": len(catalogs), "records": len(records)},
    }


def raw_catalog(editor, member: str) -> dict:
    member = _catalog_guard(member)
    try:
        text = editor.read(member).decode("utf-8-sig", "replace")
    except KeyError:
        raise DataEditorError(f"Catalog 文件不存在: {member}")
    return {"member": member, "text": text}


def _write_catalog(editor, member: str, root: ET.Element, out_path) -> None:
    _validate_catalog_root(root)
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    editor.apply_plan({"operations": [{
        "op": "replace", "member": member, "text": data.decode("utf-8")}]},
        out_path)


def apply_catalog_edit(editor, payload: dict, out_path) -> str:
    action = str(payload.get("action") or "")
    member = normalize_member(payload.get("member") or "")
    if action == "add_catalog":
        filename = str(payload.get("fileName") or payload.get("filename") or "").strip()
        if filename not in CATALOG_TEMPLATES:
            raise DataEditorError(
                "Catalog 文件名必须是标准 Catalog 之一: " + ", ".join(CATALOG_TEMPLATES))
        member = CATALOG_PREFIX + filename
        if any(item.lower() == member.lower() for item in editor.members):
            raise DataEditorError(f"Catalog 已存在: {filename}")
        includes_member = next((item for item in editor.members
                                if item.lower() == GAMEDATA_INCLUDES_MEMBER.lower()), None)
        if includes_member is not None:
            try:
                includes_root = ET.fromstring(editor.read(includes_member))
            except ET.ParseError as exc:
                raise DataEditorError(f"GameData.xml XML 解析失败: {exc}")
            if includes_root.tag != "Includes":
                raise DataEditorError("GameData.xml 根元素不是 Includes")
            includes_op = "replace"
        else:
            includes_root = ET.Element("Includes")
            includes_member = GAMEDATA_INCLUDES_MEMBER
            includes_op = "add"
            for name in CATALOG_TEMPLATES:
                if name == filename:
                    continue
                candidate = CATALOG_PREFIX + name
                if not any(item.lower() == candidate.lower() for item in editor.members):
                    continue
                path_value = f"GameData/{name}"
                if not any((item.get("path") or "").replace("\\", "/") == path_value
                           for item in includes_root):
                    ET.SubElement(includes_root, "Catalog", {"path": path_value})
        target_path = f"GameData/{filename}"
        if not any((item.get("path") or "").replace("\\", "/") == target_path
                   for item in includes_root):
            ET.SubElement(includes_root, "Catalog", {"path": target_path})
        catalog_xml = ('<?xml version="1.0" encoding="utf-8"?>\n'
                       '<Catalog>\n</Catalog>\n')
        includes_xml = ET.tostring(
            includes_root, encoding="utf-8", xml_declaration=True) + b"\n"
        operations = [
            {"op": "add", "member": member, "text": catalog_xml},
            {"op": includes_op, "member": includes_member,
             "text": includes_xml.decode("utf-8")},
        ]
        editor.apply_plan({"operations": operations}, out_path)
        return f"新建 Catalog 文件 {filename}"
    if action in ("set_field", "add_field", "remove_field", "add_record",
                  "clone_record", "remove_record"):
        member = _catalog_guard(member)
        root = _catalog_root(editor, member)
        tag = str(payload.get("tag") or "")
        record_id = str(payload.get("id") or "")
        if action == "set_field":
            record = _find_record(root, tag, record_id)
            element = _element_at(record, payload.get("path"))
            target_attr = str(payload.get("attr") or "value")
            value = payload.get("value")
            if value is None:
                raise DataEditorError("缺少 value")
            if target_attr in ("#text", "text"):
                element.text = str(value)
                label = f"修改字段 {_element_label(element)} 文本"
            else:
                if not ATTR_RE.fullmatch(target_attr):
                    raise DataEditorError(f"属性名无效: {target_attr}")
                element.set(target_attr, str(value))
                label = f"修改字段 {_element_label(element)}.{target_attr}={value}"
            _write_catalog(editor, member, root, out_path)
            return label
        if action == "add_field":
            record = _find_record(root, tag, record_id)
            parent = _element_at(record, payload.get("parentPath") or [])
            field_tag = str(payload.get("fieldTag") or "").strip()
            if not TAG_RE.fullmatch(field_tag):
                raise DataEditorError(f"字段 Tag 无效: {field_tag!r}")
            child = ET.SubElement(parent, field_tag)
            index = payload.get("index")
            if index is not None and str(index) != "":
                child.set("index", str(index))
            target_attr = str(payload.get("attr") or "value")
            value = payload.get("value")
            if value is not None:
                if target_attr in ("#text", "text"):
                    child.text = str(value)
                else:
                    if not ATTR_RE.fullmatch(target_attr):
                        raise DataEditorError(f"属性名无效: {target_attr}")
                    child.set(target_attr, str(value))
            _write_catalog(editor, member, root, out_path)
            return f"添加字段 {field_tag}" + (f"[{index}]" if index not in (None, "") else "")
        if action == "remove_field":
            record = _find_record(root, tag, record_id)
            path = payload.get("path")
            if not isinstance(path, list) or not path:
                raise DataEditorError("删除字段需要非空 path")
            parent = _element_at(record, path[:-1])
            child = _element_at(record, path)
            parent.remove(child)
            _write_catalog(editor, member, root, out_path)
            return f"删除字段 {_element_label(child)}"
        if action == "add_record":
            record_tag = str(payload.get("recordTag") or "").strip()
            new_id = str(payload.get("id") or "").strip()
            if not TAG_RE.fullmatch(record_tag):
                raise DataEditorError(f"记录 Tag 无效: {record_tag!r}")
            if not ID_RE.fullmatch(new_id):
                raise DataEditorError(f"记录 ID 无效: {new_id!r}")
            if any(element.get("id") == new_id for element in root):
                raise DataEditorError(f"Catalog ID 已存在: {new_id}")
            attrs = {"id": new_id}
            parent = str(payload.get("parent") or "").strip()
            if parent:
                attrs["parent"] = parent
            root.append(ET.Element(record_tag, attrs))
            _write_catalog(editor, member, root, out_path)
            return f"新建记录 {record_tag}:{new_id}"
        if action == "clone_record":
            source = _find_record(root, tag, record_id)
            new_id = str(payload.get("new_id") or "").strip()
            if not ID_RE.fullmatch(new_id):
                raise DataEditorError(f"新记录 ID 无效: {new_id!r}")
            if any(element.get("id") == new_id for element in root):
                raise DataEditorError(f"Catalog ID 已存在: {new_id}")
            cloned = copy.deepcopy(source)
            cloned.set("id", new_id)
            if "parent" in payload:
                parent_value = str(payload.get("parent") or "").strip()
                if parent_value:
                    cloned.set("parent", parent_value)
                else:
                    cloned.attrib.pop("parent", None)
            root.append(cloned)
            _write_catalog(editor, member, root, out_path)
            return f"克隆记录 {source.tag}:{record_id} -> {new_id}"
        if action == "remove_record":
            record = _find_record(root, tag, record_id)
            root.remove(record)
            _write_catalog(editor, member, root, out_path)
            return f"删除记录 {record.tag}:{record_id}"
    if action == "replace_xml":
        member = _catalog_guard(member)
        text = str(payload.get("text") or "")
        if not text.strip():
            raise DataEditorError("XML 不能为空")
        try:
            root = ET.fromstring(text)
        except ET.ParseError as exc:
            raise DataEditorError(f"XML 解析失败: {exc}")
        _validate_catalog_root(root)
        editor.apply_plan({"operations": [{
            "op": "replace", "member": member, "text": text.rstrip() + "\n"}]},
            out_path)
        return f"替换 Catalog XML {member.rsplit(chr(92), 1)[-1]}"
    raise DataEditorError(f"未知数据操作: {action}")


# ---------------- Assets ----------------

def normalize_asset_name(value) -> str:
    text = str(value or "").strip().replace("/", "\\")
    if text.startswith("\\") or re.match(r"^[A-Za-z]:", text) \
            or ".." in text.split("\\"):
        raise DataEditorError("资产路径不能是绝对路径或包含 ..")
    if not ASSET_NAME_RE.fullmatch(text):
        raise DataEditorError(
            "资产路径需为 Assets\\(Models|Portraits|Textures|Sounds)\\... "
            "且扩展名限 m3/dds/png/jpg/webp/wav/ogg/mp3（仅 ASCII）")
    return text


def _resolve_asset_member(editor, name) -> str:
    norm = normalize_asset_name(name)
    for member in editor.members:
        if member.lower() == norm.lower():
            return member
    raise DataEditorError(f"资产不存在: {norm}")


def _asset_kind(ext: str) -> str:
    if ext in IMAGE_EXTS:
        return "image"
    if ext in AUDIO_EXTS:
        return "audio"
    if ext in MODEL_EXTS:
        return "model"
    return "other"


def _preload_root(editor) -> tuple[str | None, ET.Element]:
    member = next((item for item in editor.members
                   if item.lower() == PRELOAD_MEMBER.lower()), None)
    if member is None:
        return None, ET.Element("Preload")
    try:
        root = ET.fromstring(editor.read(member))
    except ET.ParseError as exc:
        raise DataEditorError(f"Preload.xml XML 解析失败: {exc}")
    if root.tag != "Preload":
        raise DataEditorError("Preload.xml 根元素不是 Preload")
    return member, root


def _preload_asset_paths(editor) -> set[str]:
    try:
        _member, root = _preload_root(editor)
    except DataEditorError:
        return set()
    paths = set()
    for element in root:
        if element.tag != "Asset":
            continue
        path = element.get("path")
        if path:
            paths.add(path.replace("/", "\\").lower())
    return paths


def _preload_asset_operation(editor, asset_member: str, kind: str,
                             *, remove: bool = False) -> dict | None:
    member, root = _preload_root(editor)
    existing = next((element for element in root
                     if element.tag == "Asset"
                     and (element.get("path") or "").replace("/", "\\").lower()
                     == asset_member.lower()), None)
    if remove:
        if existing is None:
            return None
        root.remove(existing)
    else:
        preload_type = PRELOAD_TYPES.get(kind, "Asset")
        if existing is not None:
            if existing.get("Type") == preload_type:
                return None
            existing.set("Type", preload_type)
        else:
            ET.SubElement(root, "Asset", {"path": asset_member, "Type": preload_type})
    data = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
    return {"op": "replace" if member else "add",
            "member": member or PRELOAD_MEMBER, "text": data.decode("utf-8")}


def _asset_refs(editor, asset_names: list[str]) -> dict[str, list[dict]]:
    refs: dict[str, list[dict]] = {name.lower(): [] for name in asset_names}
    catalogs = []
    for member in catalog_members(editor):
        try:
            root = _catalog_root(editor, member)
        except Exception:
            continue
        for element in root:
            if element.get("id") is None:
                continue
            catalogs.append((member, element.tag, element.get("id"),
                             ET.tostring(element, encoding="unicode").lower()))
    preload_paths = _preload_asset_paths(editor)
    for name in asset_names:
        key = name.lower()
        for catalog_member, tag, record_id, xml_text in catalogs:
            if key in xml_text:
                refs[key].append({"member": catalog_member, "tag": tag,
                                  "id": record_id})
        if key in preload_paths:
            refs[key].append({"member": "Preload.xml", "tag": "Preload", "id": ""})
    return refs


def list_assets(editor) -> dict:
    names = asset_members(editor)
    refs = _asset_refs(editor, names)
    preload_paths = _preload_asset_paths(editor)
    rows = []
    total_size = 0
    for member in names:
        data = editor.read(member)
        total_size += len(data)
        ext = member.rsplit(".", 1)[-1].lower() if "." in member else ""
        parts = member.split("\\")
        item_refs = refs.get(member.lower(), [])
        rows.append({
            "name": member,
            "filename": parts[-1],
            "dir": parts[1] if len(parts) > 2 else "",
            "ext": ext,
            "kind": _asset_kind(ext),
            "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest()[:12],
            "refs": item_refs,
            "refCount": len(item_refs),
            "preloaded": member.lower() in preload_paths,
        })
    return {
        "assets": rows,
        "stats": {"count": len(rows), "totalSize": total_size},
    }


def read_asset(editor, name) -> tuple[str, bytes]:
    member = _resolve_asset_member(editor, name)
    return member, editor.read(member)


def preview_png(editor, name) -> bytes:
    member, data = read_asset(editor, name)
    ext = member.rsplit(".", 1)[-1].lower() if "." in member else ""
    if ext not in IMAGE_EXTS:
        raise DataEditorError(f"该资产不是图片，无法预览: {member}")
    try:
        from PIL import Image
        image = Image.open(BytesIO(data))
        image.load()
        if image.mode not in ("RGB", "RGBA"):
            image = image.convert("RGBA")
        output = BytesIO()
        image.save(output, format="PNG")
        return output.getvalue()
    except DataEditorError:
        raise
    except Exception as exc:
        raise DataEditorError(f"图片预览失败: {type(exc).__name__}: {exc}")


def _payload_bytes(payload: dict) -> bytes:
    if payload.get("data_base64") is not None:
        try:
            data = base64.b64decode(str(payload["data_base64"]), validate=True)
        except Exception as exc:
            raise DataEditorError(f"data_base64 无效: {exc}")
    elif payload.get("source_path"):
        source = Path(str(payload["source_path"]))
        if not source.is_file():
            raise DataEditorError(f"本地文件不存在: {source}")
        if source.stat().st_size > MAX_ASSET_BYTES:
            raise DataEditorError("文件超过 64MB 上限")
        data = source.read_bytes()
    else:
        raise DataEditorError("需要 data_base64 或 source_path")
    if not data:
        raise DataEditorError("资产内容为空")
    if len(data) > MAX_ASSET_BYTES:
        raise DataEditorError("资产超过 64MB 上限")
    return data


def import_asset(editor, payload: dict, out_path) -> dict:
    name = normalize_asset_name(payload.get("name"))
    overwrite = bool(payload.get("overwrite"))
    existing = next((member for member in editor.members
                     if member.lower() == name.lower()), None)
    if existing and not overwrite:
        raise DataEditorError(f"资产已存在: {existing}（勾选覆盖或改目标路径）")
    data = _payload_bytes(payload)
    target = existing or name
    operation = "replace" if existing else "add"
    operations = [{
        "op": operation, "member": target,
        "data_base64": base64.b64encode(data).decode("ascii")}]
    preloaded = False
    if payload.get("addPreload"):
        kind = _asset_kind(target.rsplit(".", 1)[-1].lower() if "." in target else "")
        preload_op = _preload_asset_operation(editor, target, kind, remove=False)
        if preload_op is not None:
            operations.append(preload_op)
            preloaded = True
    editor.apply_plan({"operations": operations}, out_path)
    label = f"导入资产 {target}" + ("（加入 Preload）" if preloaded else "")
    return {"label": label, "asset": target, "size": len(data), "preloaded": preloaded}


def set_asset_preload(editor, payload: dict, out_path) -> dict:
    member = _resolve_asset_member(editor, payload.get("name"))
    action = str(payload.get("action") or "preload_add")
    remove = action == "preload_remove"
    kind = _asset_kind(member.rsplit(".", 1)[-1].lower() if "." in member else "")
    preload_op = _preload_asset_operation(editor, member, kind, remove=remove)
    if preload_op is None:
        if remove:
            raise DataEditorError(f"资产不在 Preload.xml 中: {member}")
        raise DataEditorError(f"资产已在 Preload.xml 中: {member}")
    editor.apply_plan({"operations": [preload_op]}, out_path)
    label = (f"移出 Preload.xml {member}" if remove
             else f"加入 Preload.xml {member}")
    return {"label": label, "asset": member}


def _ref_pattern(asset_name: str) -> re.Pattern:
    return re.compile(
        r"(?<![A-Za-z0-9_.\\-])" + re.escape(asset_name) + r"(?![A-Za-z0-9_.\\-])",
        re.IGNORECASE)


def _replace_refs_in_xml(root: ET.Element, pattern: re.Pattern,
                         new_name: str) -> int:
    count = 0
    replacement = lambda _match: new_name  # noqa: E731
    for element in root.iter():
        for key, value in list(element.attrib.items()):
            replaced, hits = pattern.subn(replacement, value)
            if hits:
                element.set(key, replaced)
                count += hits
        for attr in ("text", "tail"):
            value = getattr(element, attr)
            if not value:
                continue
            replaced, hits = pattern.subn(replacement, value)
            if hits:
                setattr(element, attr, replaced)
                count += hits
    return count


def delete_asset(editor, payload: dict, out_path) -> dict:
    member = _resolve_asset_member(editor, payload.get("name"))
    refs = _asset_refs(editor, [member]).get(member.lower(), [])
    force = bool(payload.get("force"))
    if refs and not force:
        sample = "；".join(
            f"{str(item['member']).rsplit(chr(92), 1)[-1]}:{item.get('id') or item.get('tag')}"
            for item in refs[:5])
        raise DataEditorError(
            f"资产仍被 {len(refs)} 处引用（{sample}）；关联引用不会自动删除，"
            "确认强制删除请传 force=true")
    editor.apply_plan({"operations": [{"op": "remove", "member": member}]}, out_path)
    return {"label": f"删除资产 {member}", "asset": member,
            "referencesBypassed": len(refs), "forced": force}


def rename_asset(editor, payload: dict, out_path) -> dict:
    old_member = _resolve_asset_member(editor, payload.get("name"))
    new_name = normalize_asset_name(payload.get("newName"))
    existing = next((member for member in editor.members
                     if member.lower() == new_name.lower() and member != old_member), None)
    if existing:
        raise DataEditorError(f"目标资产已存在: {existing}")
    update_refs = bool(payload.get("updateRefs", True))
    data = editor.read(old_member)
    operations = [{"op": "add", "member": new_name,
                   "data_base64": base64.b64encode(data).decode("ascii")},
                  {"op": "remove", "member": old_member}]
    updated_refs = 0
    if update_refs:
        pattern = _ref_pattern(old_member)
        for catalog_member in catalog_members(editor):
            try:
                root = _catalog_root(editor, catalog_member)
            except Exception:
                continue
            hits = _replace_refs_in_xml(root, pattern, new_name)
            if hits:
                xml_bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
                operations.append({"op": "replace", "member": catalog_member,
                                   "text": xml_bytes.decode("utf-8")})
                updated_refs += hits
        if "Preload.xml" in editor.members:
            try:
                preload_root = ET.fromstring(editor.read("Preload.xml"))
            except Exception:
                preload_root = None
            if preload_root is not None:
                hits = _replace_refs_in_xml(preload_root, pattern, new_name)
                if hits:
                    xml_bytes = ET.tostring(
                        preload_root, encoding="utf-8", xml_declaration=True) + b"\n"
                    operations.append({"op": "replace", "member": "Preload.xml",
                                       "text": xml_bytes.decode("utf-8")})
                    updated_refs += hits
    editor.apply_plan({"operations": operations}, out_path)
    label = f"资产重命名 {old_member} -> {new_name}"
    if update_refs:
        label += f"（同步引用 {updated_refs} 处）" if updated_refs else "（未发现引用）"
    return {"label": label, "asset": new_name, "updatedReferences": updated_refs,
            "updateRefs": update_refs}


def generate_wav(editor, payload: dict, out_path) -> dict:
    raw_name = str(payload.get("name") or "").strip()
    if not raw_name or not raw_name.lower().replace("/", "\\").endswith(".wav"):
        raw_name = "Assets\\Sounds\\beep.wav"
    name = normalize_asset_name(raw_name)
    if not name.lower().endswith(".wav"):
        raise DataEditorError("生成提示音目标路径必须以 .wav 结尾")
    import custom_unit_editor
    data = custom_unit_editor._beep_wav()
    return import_asset(editor, {
        "name": name,
        "data_base64": base64.b64encode(data).decode("ascii"),
        "overwrite": True,
        "addPreload": payload.get("addPreload"),
    }, out_path)
