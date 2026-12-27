# -*- coding: utf-8 -*-
"""SC2 地形二进制编辑：t3HeightMap / t3SyncHeightMap / t3CellFlags /
t3TextureMasks / t3SyncTextureInfo / t3SyncCliffLevel 与 t3Terrain.xml 同事务更新。

口径：
- 只做有界原语编辑（顶点高度、格子 flags、8 层纹理权重/同步纹理索引、悬崖格），
  不做程序化地形生成或语义水体。
- 所有尺寸/版本/魔数先验证；坐标越界、权重越界、不可量化高度直接拒绝。
- 写入走 AgentMapEditor 的原位替换路径，不移动既有块偏移。
"""
from __future__ import annotations

import base64
from pathlib import Path
import re
import struct
import xml.etree.ElementTree as ET

TERRAIN_XML = "t3Terrain.xml"
HEIGHT_MAP = "t3HeightMap"
SYNC_HEIGHT_MAP = "t3SyncHeightMap"
CELL_FLAGS = "t3CellFlags"
TEXTURE_MASKS = "t3TextureMasks"
SYNC_TEXTURE_INFO = "t3SyncTextureInfo"
SYNC_CLIFF_LEVEL = "t3SyncCliffLevel"
TERRAIN_MEMBERS = (TERRAIN_XML, HEIGHT_MAP, SYNC_HEIGHT_MAP, CELL_FLAGS,
                   TEXTURE_MASKS, SYNC_TEXTURE_INFO, SYNC_CLIFF_LEVEL)
ADVANCED_MEMBERS = ("t3VertCol", "t3Water", "t3HardTile", "t3FluffDoodad")


class TerrainError(ValueError):
    pass


def _u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def _f32_list(text: str | None, count: int, label: str) -> list[float]:
    if not text:
        raise TerrainError(f"{label} 缺失")
    parts = text.split()
    if len(parts) != count:
        raise TerrainError(f"{label} 需要 {count} 个数，实际 {len(parts)}")
    try:
        return [float(item) for item in parts]
    except ValueError:
        raise TerrainError(f"{label} 含非数字: {text!r}")


def _int_text(value: str | None, label: str) -> int:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        raise TerrainError(f"{label} 不是整数: {value!r}")


def _magic(data: bytes, expected: str, member: str) -> None:
    if len(data) < 8:
        raise TerrainError(f"{member} 短于 8 字节头")
    if data[:4] != expected.encode("ascii"):
        raise TerrainError(f"{member} 魔数无效: {data[:4]!r}")


def _exact(data: bytes, expected: int, member: str) -> None:
    if len(data) != expected:
        raise TerrainError(f"{member} 长度 {len(data)}，应为 {expected}")


def parse_descriptor(data: bytes) -> dict:
    """解析 t3Terrain.xml 的尺寸/变换/纹理表/悬崖格。"""
    root = ET.fromstring(data)
    if root.tag != "terrain":
        raise TerrainError("t3Terrain.xml 根元素不是 terrain")
    height_map = root.find("heightMap")
    if height_map is None:
        raise TerrainError("t3Terrain.xml 缺少 heightMap")
    dim = (height_map.get("dim") or "").split()
    if len(dim) < 2:
        raise TerrainError("heightMap.dim 缺失")
    width, height = int(dim[0]), int(dim[1])
    if not (2 <= width <= 1025 and 2 <= height <= 1025):
        raise TerrainError(f"地形尺寸异常: {width}x{height}")
    offset = _f32_list(height_map.get("offset"), 3, "heightMap.offset")
    scale = _f32_list(height_map.get("scale"), 3, "heightMap.scale")
    if scale[2] == 0:
        raise TerrainError("heightMap.scale[2] 不能为 0")
    vert_data = height_map.find("vertData")
    if vert_data is None:
        raise TerrainError("heightMap 缺少 vertData")
    quantize_bias = float(vert_data.get("quantizeBias") or "0")
    quantize_scale = float(vert_data.get("quantizeScale") or "0")
    if quantize_scale <= 0:
        raise TerrainError("vertData.quantizeScale 必须大于 0")

    def named_list(tag: str, index_attr: str = "i") -> list[dict]:
        result = []
        container = height_map.find(tag)
        if container is None:
            return result
        for item in container:
            result.append({
                "index": _int_text(item.get(index_attr), f"{tag}.{index_attr}"),
                "name": item.get("name") or "",
                "tileSet": item.get("tileSet"),
            })
        return result

    textures = named_list("textureList")
    texture_sets = named_list("textureSetList")
    block_sets = named_list("blockTextureSetList")
    cliff_list = height_map.find("cliffCellList")
    cliffs = []
    cliff_num = None
    cliff_occupied = None
    if cliff_list is not None:
        cliff_num = _int_text(cliff_list.get("num") or "0", "cliffCellList.num")
        cliff_occupied = _int_text(
            cliff_list.get("numOccupied") or "0", "cliffCellList.numOccupied")
        for cell in cliff_list.findall("cc"):
            cliffs.append({
                "index": _int_text(cell.get("i"), "cc.i"),
                "flags": _int_text(cell.get("f") or "0", "cc.f"),
                "cliffId": _int_text(cell.get("cid") or "0", "cc.cid"),
                "variation": _int_text(cell.get("cvar") or "0", "cc.cvar"),
            })
    return {
        "width": width,
        "height": height,
        "cellWidth": width - 1,
        "cellHeight": height - 1,
        "cliffWidth": (width - 1) // 2,
        "cliffHeight": (height - 1) // 2,
        "offset": offset,
        "scale": scale,
        "quantizeBias": quantize_bias,
        "quantizeScale": quantize_scale,
        "standardHeight": float(vert_data.get("standardHeight") or "0"),
        "tileSet": height_map.get("tileSet") or "",
        "uvtiling": height_map.get("uvtiling") or "",
        "textures": textures,
        "textureSets": texture_sets,
        "blockTextureSets": block_sets,
        "cliffs": cliffs,
        "cliffNum": cliff_num,
        "cliffOccupied": cliff_occupied,
    }


def parse_heightmap(data: bytes, descriptor: dict) -> dict:
    _magic(data, "HMAP", HEIGHT_MAP)
    if _u32(data, 4) != 101:
        raise TerrainError(f"{HEIGHT_MAP} 版本不是 101: {_u32(data, 4)}")
    if len(data) < 32:
        raise TerrainError(f"{HEIGHT_MAP} 短于 32 字节头")
    width, height = _u32(data, 8), _u32(data, 12)
    if (width, height) != (descriptor["width"], descriptor["height"]):
        raise TerrainError(f"{HEIGHT_MAP} 尺寸 {width}x{height} 与 XML 不一致")
    _exact(data, 32 + 6 * width * height, HEIGHT_MAP)
    return {"width": width, "height": height, "dataOffset": 32}


def parse_sync_height(data: bytes, descriptor: dict) -> dict:
    _magic(data, "SMAP", SYNC_HEIGHT_MAP)
    if _u32(data, 4) != 102:
        raise TerrainError(f"{SYNC_HEIGHT_MAP} 版本不是 102: {_u32(data, 4)}")
    if len(data) < 64:
        raise TerrainError(f"{SYNC_HEIGHT_MAP} 短于 64 字节头")
    width, height = _u32(data, 8), _u32(data, 12)
    if (width, height) != (descriptor["width"], descriptor["height"]):
        raise TerrainError(f"{SYNC_HEIGHT_MAP} 尺寸与 XML 不一致")
    _exact(data, 64 + 4 * width * height, SYNC_HEIGHT_MAP)
    return {"width": width, "height": height, "dataOffset": 64}


def parse_cell_flags(data: bytes, descriptor: dict) -> dict:
    _magic(data, "LFCT", CELL_FLAGS)
    version = _u32(data, 4)
    if version not in (101, 102):
        raise TerrainError(f"{CELL_FLAGS} 版本不受支持: {version}")
    if len(data) < 32:
        raise TerrainError(f"{CELL_FLAGS} 短于 32 字节头")
    width, height = _u32(data, 24), _u32(data, 28)
    if (width, height) != (descriptor["cellWidth"], descriptor["cellHeight"]):
        raise TerrainError(f"{CELL_FLAGS} 尺寸与地形格子不一致")
    _exact(data, 32 + width * height, CELL_FLAGS)
    return {"width": width, "height": height, "dataOffset": 32}


def parse_texture_masks(data: bytes, descriptor: dict) -> dict:
    _magic(data, "MASK", TEXTURE_MASKS)
    if _u32(data, 4) != 102:
        raise TerrainError(f"{TEXTURE_MASKS} 只支持版本 102")
    if _u32(data, 8) != 0:
        raise TerrainError(f"{TEXTURE_MASKS} 保留字段不为 0")
    width, height = _u32(data, 12), _u32(data, 16)
    if (width == 0 or height == 0 or width > 2048 or height > 2048
            or width % 64 or height % 64):
        raise TerrainError(f"{TEXTURE_MASKS} 尺寸异常: {width}x{height}")
    tiles_x = (width + 63) // 64
    tiles_y = (height + 63) // 64
    layer_size = tiles_x * tiles_y * 2048
    _exact(data, 64 + 8 * layer_size, TEXTURE_MASKS)
    if width % descriptor["cellWidth"] or height % descriptor["cellHeight"]:
        raise TerrainError(f"{TEXTURE_MASKS} 尺寸不是地形格子的整数倍")
    return {
        "width": width, "height": height, "dataOffset": 64,
        "tilesX": tiles_x, "tilesY": tiles_y, "layerSize": layer_size,
    }


def parse_sync_texture(data: bytes, descriptor: dict) -> dict:
    _magic(data, "RTXT", SYNC_TEXTURE_INFO)
    version = _u32(data, 4)
    if version > 101:
        raise TerrainError(f"{SYNC_TEXTURE_INFO} 版本不受支持: {version}")
    width, height = _u32(data, 8), _u32(data, 12)
    if (width, height) != (descriptor["cellWidth"], descriptor["cellHeight"]):
        raise TerrainError(f"{SYNC_TEXTURE_INFO} 尺寸与地形格子不一致")
    set_count = _u32(data, 16) if version >= 101 else 1
    if set_count > 8:
        raise TerrainError(f"{SYNC_TEXTURE_INFO} textureSet 数量 {set_count} 超过 8")
    cursor = 20 if version >= 101 else 16
    names = []
    for _ in range(set_count * 8):
        end = data.find(b"\x00", cursor)
        if end < 0:
            raise TerrainError(f"{SYNC_TEXTURE_INFO} 纹理名未以 NUL 结尾")
        names.append(data[cursor:end].decode("utf-8", "replace"))
        cursor = end + 1
    cell_size = 8 if version >= 101 else 4
    _exact(data, cursor + cell_size * width * height, SYNC_TEXTURE_INFO)
    return {
        "width": width, "height": height, "version": version,
        "setCount": set_count, "names": names, "dataOffset": cursor,
        "cellSize": cell_size,
    }


def parse_sync_cliff(data: bytes, descriptor: dict) -> dict:
    _magic(data, "CLIF", SYNC_CLIFF_LEVEL)
    if len(data) < 32:
        raise TerrainError(f"{SYNC_CLIFF_LEVEL} 短于 32 字节头")
    width, height = descriptor["cellWidth"], descriptor["cellHeight"]
    _exact(data, 32 + 2 * width * height, SYNC_CLIFF_LEVEL)
    return {"width": width, "height": height, "dataOffset": 32}


def validate_terrain(editor) -> dict:
    descriptor = parse_descriptor(editor.read(TERRAIN_XML))
    parse_heightmap(editor.read(HEIGHT_MAP), descriptor)
    parse_sync_height(editor.read(SYNC_HEIGHT_MAP), descriptor)
    parse_cell_flags(editor.read(CELL_FLAGS), descriptor)
    parse_texture_masks(editor.read(TEXTURE_MASKS), descriptor)
    parse_sync_texture(editor.read(SYNC_TEXTURE_INFO), descriptor)
    parse_sync_cliff(editor.read(SYNC_CLIFF_LEVEL), descriptor)
    for member in ADVANCED_MEMBERS:
        try:
            data = editor.read(member)
        except KeyError:
            continue
        validate_advanced(member, data)
    return descriptor


def validate_advanced(member: str, data: bytes) -> None:
    """校验 t3VertCol/t3Water/t3HardTile/t3FluffDoodad 的头。"""
    rules = {
        "t3VertCol": (b"VTCL", 32, (103, 104)),
        "t3Water": (b"WATR", 32, (104, 105, 106, 107, 108, 109, 110)),
        "t3HardTile": (b"HRDT", 28, None),
        "t3FluffDoodad": (b"DLFT", 28, None),
    }
    if member not in rules:
        raise TerrainError(f"不是可 raw patch 的地形组件: {member}")
    magic, minimum, versions = rules[member]
    if len(data) < 8 or data[:4] != magic:
        raise TerrainError(f"{member} 魔数无效")
    if len(data) < minimum:
        raise TerrainError(f"{member} 短于 {minimum} 字节头")
    if versions is not None:
        version = _u32(data, 4)
        if version not in versions:
            raise TerrainError(f"{member} 版本不受支持: {version}")


def patch_raw(member: str, data: bytes, offset: int, patch: bytes,
              allow_header: bool = False) -> dict:
    """同长度 raw patch 高级地形组件；默认拒绝改头部。"""
    validate_advanced(member, data)
    if not isinstance(offset, int) or offset < 0:
        raise TerrainError(f"{member} patch offset 无效: {offset!r}")
    if not patch:
        raise TerrainError(f"{member} patch 不能为空")
    header_len = {"t3VertCol": 32, "t3Water": 32,
                  "t3HardTile": 28, "t3FluffDoodad": 28}[member]
    if offset < header_len and not allow_header:
        raise TerrainError(f"{member} 默认拒绝修改头部；如确需改请 allow_header")
    if offset + len(patch) > len(data):
        raise TerrainError(f"{member} patch 越界: {offset}+{len(patch)}>{len(data)}")
    next_data = bytearray(data)
    next_data[offset:offset + len(patch)] = patch
    return {
        member: bytes(next_data),
        "summary": {"op": "patch-raw", "member": member,
                    "offset": offset, "length": len(patch)},
    }


def _check_vertex(header: dict, x: int, y: int) -> None:
    if not (0 <= x < header["width"] and 0 <= y < header["height"]):
        raise TerrainError(
            f"顶点坐标越界: ({x},{y})，范围 0..{header['width'] - 1}")


def _check_cell(header: dict, x: int, y: int) -> None:
    if not (0 <= x < header["width"] and 0 <= y < header["height"]):
        raise TerrainError(
            f"格子坐标越界: ({x},{y})，范围 0..{header['width'] - 1}")


def _clamp_u16(value: int, label: str) -> int:
    if value < 0 or value > 0xFFFF:
        raise TerrainError(f"{label} 超出 uint16: {value}")
    return value


def set_vertex_height(descriptor: dict, height_data: bytes, sync_data: bytes,
                      x: int, y: int, world_height: float,
                      sync_height: float | None = None) -> dict:
    height_header = parse_heightmap(height_data, descriptor)
    sync_header = parse_sync_height(sync_data, descriptor)
    _check_vertex(height_header, x, y)
    if sync_height is None:
        sync_height = world_height
    # 量化：base = (world - offsetZ - adjustment) / scaleZ
    # raw = (base + bias) / quantizeScale
    adjustment_raw = _clamp_u16(
        round(descriptor["quantizeBias"] / descriptor["quantizeScale"]),
        "adjustmentRaw")
    adjustment = adjustment_raw * descriptor["quantizeScale"] - descriptor["quantizeBias"]
    base_world = ((world_height - descriptor["offset"][2] - adjustment)
                  / descriptor["scale"][2])
    base_raw = _clamp_u16(
        round((base_world + descriptor["quantizeBias"])
              / descriptor["quantizeScale"]),
        "heightRaw")
    sync_raw = _clamp_u16(round(sync_height * 256.0), "syncHeightRaw")
    offset = height_header["dataOffset"] + 6 * (y * height_header["width"] + x)
    next_heights = bytearray(height_data)
    struct.pack_into("<HH", next_heights, offset, base_raw, adjustment_raw)
    sync_offset = sync_header["dataOffset"] + 4 * (y * sync_header["width"] + x)
    next_sync = bytearray(sync_data)
    struct.pack_into("<H", next_sync, sync_offset, sync_raw)
    return {
        HEIGHT_MAP: bytes(next_heights),
        SYNC_HEIGHT_MAP: bytes(next_sync),
        "summary": {
            "op": "set-height", "x": x, "y": y,
            "worldHeight": world_height, "syncHeight": sync_height,
            "heightRaw": base_raw, "syncRaw": sync_raw,
        },
    }


def set_cell_flags(descriptor: dict, data: bytes, x: int, y: int,
                   flags: int) -> dict:
    header = parse_cell_flags(data, descriptor)
    _check_cell(header, x, y)
    if not isinstance(flags, int) or not 0 <= flags <= 0xFF:
        raise TerrainError(f"cell flags 必须是 0..255 的整数: {flags!r}")
    next_data = bytearray(data)
    next_data[header["dataOffset"] + y * header["width"] + x] = flags
    return {
        CELL_FLAGS: bytes(next_data),
        "summary": {"op": "set-flags", "x": x, "y": y, "flags": flags},
    }


def _mask_offset(header: dict, layer: int, x: int, y: int) -> tuple[int, bool]:
    if not 0 <= layer < 8:
        raise TerrainError(f"纹理层必须是 0..7: {layer}")
    tile_x = x // 64
    tile_y = y // 64
    in_x = x % 64
    in_y = y % 64
    offset = (header["dataOffset"] + layer * header["layerSize"]
              + (tile_y * header["tilesX"] + tile_x) * 2048
              + in_y * 32 + in_x // 2)
    return offset, in_x % 2 == 0


def _write_weight(data: bytearray, header: dict, layer: int,
                  x: int, y: int, value: int) -> None:
    offset, high = _mask_offset(header, layer, x, y)
    current = data[offset]
    if high:
        data[offset] = ((value & 0x0F) << 4) | (current & 0x0F)
    else:
        data[offset] = (current & 0xF0) | (value & 0x0F)


def _read_weight(data: bytes, header: dict, layer: int,
                 x: int, y: int) -> int:
    offset, high = _mask_offset(header, layer, x, y)
    packed = data[offset]
    return (packed >> 4) if high else (packed & 0x0F)


def _active_texture_set(descriptor: dict, x: int, y: int) -> int:
    block_width = descriptor["cellWidth"] // 8
    if block_width <= 0:
        return 0
    index = (y // 8) * block_width + (x // 8)
    blocks = {item["index"]: item for item in descriptor["blockTextureSets"]}
    item = blocks.get(index)
    if item is None:
        return 0
    tile_set = item.get("tileSet")
    try:
        return int(tile_set) if tile_set is not None else 0
    except ValueError:
        return 0


def set_texture_cell(descriptor: dict, masks_data: bytes, sync_data: bytes,
                     x: int, y: int, weights: list[int],
                     texture_index: int | None = None) -> dict:
    masks_header = parse_texture_masks(masks_data, descriptor)
    sync_header = parse_sync_texture(sync_data, descriptor)
    _check_cell(sync_header, x, y)
    if len(weights) != 8 or any(not isinstance(value, int)
                                or not 0 <= value <= 15 for value in weights):
        raise TerrainError("纹理权重必须是 8 个 0..15 的整数")
    scale_x = masks_header["width"] // sync_header["width"]
    scale_y = masks_header["height"] // sync_header["height"]
    strongest = max(range(8), key=lambda layer: weights[layer])
    selected = (texture_index if texture_index is not None
                else _active_texture_set(descriptor, x, y) * 8 + strongest)
    if not 0 <= selected <= 0xFF:
        raise TerrainError(f"纹理索引必须是 0..255: {selected}")
    next_masks = bytearray(masks_data)
    for mask_y in range(y * scale_y, (y + 1) * scale_y):
        for mask_x in range(x * scale_x, (x + 1) * scale_x):
            for layer in range(8):
                _write_weight(next_masks, masks_header, layer, mask_x, mask_y,
                              weights[layer])
    next_sync = bytearray(sync_data)
    offset = sync_header["dataOffset"] + sync_header["cellSize"] * (
        y * sync_header["width"] + x)
    struct.pack_into("<I", next_sync, offset, selected)
    return {
        TEXTURE_MASKS: bytes(next_masks),
        SYNC_TEXTURE_INFO: bytes(next_sync),
        "summary": {
            "op": "set-texture", "x": x, "y": y, "weights": list(weights),
            "textureIndex": selected,
        },
    }


def _serialize_descriptor(root: ET.Element) -> bytes:
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def set_texture_name(descriptor: dict, xml_data: bytes, sync_data: bytes,
                     index: int, name: str) -> dict:
    """同时更新 t3Terrain.xml textureList 与 t3SyncTextureInfo 名字表。"""
    sync_header = parse_sync_texture(sync_data, descriptor)
    if not 0 <= index < len(descriptor["textures"]):
        raise TerrainError(f"纹理槽越界: {index}")
    if not re.fullmatch(r"[A-Za-z0-9_]*", name):
        raise TerrainError(f"纹理名必须是字母/数字/下划线: {name!r}")
    root = ET.fromstring(xml_data)
    height_map = root.find("heightMap")
    texture_list = height_map.find("textureList") if height_map is not None else None
    if texture_list is None:
        raise TerrainError("t3Terrain.xml 缺少 textureList")
    target = next((item for item in texture_list
                   if item.get("i") == str(index)), None)
    if target is None:
        raise TerrainError(f"textureList 缺少 i={index}")
    target.set("name", name)
    # RTXT 只覆盖 setCount*8 个名字；槽位超出时只改 XML。
    next_sync = sync_data
    if index < len(sync_header["names"]):
        names = list(sync_header["names"])
        names[index] = name
        prefix_len = 20 if sync_header["version"] >= 101 else 16
        header = bytearray(sync_data[:prefix_len])
        for item in names:
            header.extend(item.encode("utf-8") + b"\x00")
        next_sync = bytes(header) + bytes(
            sync_data[sync_header["dataOffset"]:])
    return {
        TERRAIN_XML: _serialize_descriptor(root),
        SYNC_TEXTURE_INFO: next_sync,
        "summary": {"op": "set-texture-name", "index": index, "name": name},
    }


def set_cliff_cell(descriptor: dict, xml_data: bytes, sync_data: bytes,
                   x: int, y: int, flags: int, cliff_id: int,
                   variation: int, cliff_level: int) -> dict:
    parse_sync_cliff(sync_data, descriptor)
    cliff_width = descriptor["cliffWidth"]
    cliff_height = descriptor["cliffHeight"]
    if not (0 <= x < cliff_width and 0 <= y < cliff_height):
        raise TerrainError(
            f"悬崖格坐标越界: ({x},{y})，范围 0..{cliff_width - 1}")
    for label, value, maximum in (
            ("flags", flags, 0xFFFFFFFF), ("cliffId", cliff_id, 0xFFFF),
            ("variation", variation, 0xFFFF), ("cliffLevel", cliff_level, 15)):
        if not isinstance(value, int) or not 0 <= value <= maximum:
            raise TerrainError(f"{label} 超出范围 0..{maximum}: {value!r}")
    root = ET.fromstring(xml_data)
    height_map = root.find("heightMap")
    cliff_list = height_map.find("cliffCellList") if height_map is not None else None
    if cliff_list is None:
        raise TerrainError("t3Terrain.xml 缺少 cliffCellList")
    index = y * cliff_width + x
    existing = next((cell for cell in cliff_list.findall("cc")
                     if cell.get("i") == str(index)), None)
    should_exist = flags != 0 or cliff_id != 0
    occupied = int(cliff_list.get("numOccupied") or "0")
    if existing is not None and not should_exist:
        cliff_list.remove(existing)
        occupied -= 1
    elif existing is not None:
        existing.set("f", str(flags))
        existing.set("cid", str(cliff_id))
        existing.set("cvar", str(variation))
    elif should_exist:
        ET.SubElement(cliff_list, "cc", {
            "i": str(index), "f": str(flags), "cid": str(cliff_id),
            "cvar": str(variation)})
        occupied += 1
    cliff_list.set("numOccupied", str(max(0, occupied)))
    next_sync = bytearray(sync_data)
    raw_cliff = cliff_level * 16
    for cell_y in range(y * 2, min(descriptor["cellHeight"], y * 2 + 2)):
        for cell_x in range(x * 2, min(descriptor["cellWidth"], x * 2 + 2)):
            offset = 32 + 2 * (cell_y * descriptor["cellWidth"] + cell_x)
            struct.pack_into("<H", next_sync, offset, raw_cliff)
    return {
        TERRAIN_XML: _serialize_descriptor(root),
        SYNC_CLIFF_LEVEL: bytes(next_sync),
        "summary": {
            "op": "set-cliff", "x": x, "y": y, "index": index,
            "flags": flags, "cliffId": cliff_id,
            "variation": variation, "cliffLevel": cliff_level,
            "exists": should_exist,
        },
    }


def get_vertex(editor, x: int, y: int) -> dict:
    descriptor = parse_descriptor(editor.read(TERRAIN_XML))
    header = parse_heightmap(editor.read(HEIGHT_MAP), descriptor)
    sync_header = parse_sync_height(editor.read(SYNC_HEIGHT_MAP), descriptor)
    _check_vertex(header, x, y)
    data = editor.read(HEIGHT_MAP)
    offset = header["dataOffset"] + 6 * (y * header["width"] + x)
    base_raw, adjustment_raw, mask = struct.unpack_from("<HHH", data, offset)
    base = base_raw * descriptor["quantizeScale"] - descriptor["quantizeBias"]
    adjustment = adjustment_raw * descriptor["quantizeScale"] - descriptor["quantizeBias"]
    sync_data = editor.read(SYNC_HEIGHT_MAP)
    sync_offset = sync_header["dataOffset"] + 4 * (y * sync_header["width"] + x)
    sync_raw, sync_secondary = struct.unpack_from("<Hh", sync_data, sync_offset)
    return {
        "x": x, "y": y,
        "heightRaw": base_raw, "heightAdjustmentRaw": adjustment_raw,
        "mask": mask,
        "worldHeight": base * descriptor["scale"][2] + descriptor["offset"][2] + adjustment,
        "syncHeightRaw": sync_raw, "syncHeight": sync_raw / 256.0,
        "syncSecondary": sync_secondary,
    }


def get_cell(editor, x: int, y: int) -> dict:
    descriptor = parse_descriptor(editor.read(TERRAIN_XML))
    flags_header = parse_cell_flags(editor.read(CELL_FLAGS), descriptor)
    masks_header = parse_texture_masks(editor.read(TEXTURE_MASKS), descriptor)
    sync_header = parse_sync_texture(editor.read(SYNC_TEXTURE_INFO), descriptor)
    _check_cell(flags_header, x, y)
    masks_data = editor.read(TEXTURE_MASKS)
    sync_data = editor.read(SYNC_TEXTURE_INFO)
    scale_x = masks_header["width"] // sync_header["width"]
    scale_y = masks_header["height"] // sync_header["height"]
    mask_x = min(masks_header["width"] - 1, x * scale_x + scale_x // 2)
    mask_y = min(masks_header["height"] - 1, y * scale_y + scale_y // 2)
    weights = [_read_weight(masks_data, masks_header, layer, mask_x, mask_y)
               for layer in range(8)]
    sync_offset = sync_header["dataOffset"] + sync_header["cellSize"] * (
        y * sync_header["width"] + x)
    texture_index = struct.unpack_from("<I", sync_data, sync_offset)[0] & 0xFF
    texture_field = (struct.unpack_from("<I", sync_data, sync_offset + 4)[0]
                     if sync_header["cellSize"] == 8 else 0)
    cliff_offset = 32 + 2 * (y * descriptor["cellWidth"] + x)
    cliff_raw = struct.unpack_from("<H", editor.read(SYNC_CLIFF_LEVEL),
                                  cliff_offset)[0]
    cliff_x, cliff_y = x // 2, y // 2
    cliff = next((item for item in descriptor["cliffs"]
                  if item["index"] == cliff_y * descriptor["cliffWidth"] + cliff_x),
                 None)
    return {
        "x": x, "y": y,
        "flags": editor.read(CELL_FLAGS)[flags_header["dataOffset"]
                                         + y * flags_header["width"] + x],
        "cliffRaw": cliff_raw,
        "cliffLevel": min(15, (cliff_raw + 8) >> 4),
        "cliffCell": [cliff_x, cliff_y],
        "cliff": cliff,
        "textureWeights": weights,
        "textureIndex": texture_index,
        "textureField": texture_field,
        "activeTextureSet": _active_texture_set(descriptor, x, y),
    }


def terrain_grids(editor) -> dict:
    """一次性返回前端需要的顶点世界高度与 cell flags 网格。"""
    descriptor = parse_descriptor(editor.read(TERRAIN_XML))
    height_data = editor.read(HEIGHT_MAP)
    sync_data = editor.read(SYNC_HEIGHT_MAP)
    width, height = descriptor["width"], descriptor["height"]
    heights = []
    sync_heights = []
    for index in range(width * height):
        base_raw, adjustment_raw, _mask = struct.unpack_from(
            "<HHH", height_data, 32 + index * 6)
        base = base_raw * descriptor["quantizeScale"] - descriptor["quantizeBias"]
        adjustment = adjustment_raw * descriptor["quantizeScale"] - descriptor["quantizeBias"]
        heights.append(round(
            base * descriptor["scale"][2] + descriptor["offset"][2] + adjustment, 4))
        sync_heights.append(
            struct.unpack_from("<H", sync_data, 64 + index * 4)[0] / 256.0)
    flags_header = parse_cell_flags(editor.read(CELL_FLAGS), descriptor)
    flags_data = editor.read(CELL_FLAGS)
    flags = list(flags_data[flags_header["dataOffset"]:
                           flags_header["dataOffset"]
                           + flags_header["width"] * flags_header["height"]])
    cliff_data = editor.read(SYNC_CLIFF_LEVEL)
    cliff_levels = []
    for index in range(flags_header["width"] * flags_header["height"]):
        raw = struct.unpack_from("<H", cliff_data, 32 + 2 * index)[0]
        cliff_levels.append(min(15, (raw + 8) >> 4))
    return {
        "width": width, "height": height,
        "cellWidth": flags_header["width"], "cellHeight": flags_header["height"],
        "cliffWidth": descriptor["cliffWidth"],
        "cliffHeight": descriptor["cliffHeight"],
        "heights": heights, "syncHeights": sync_heights, "flags": flags,
        "cliffLevels": cliff_levels,
    }


def terrain_summary(editor) -> dict:
    descriptor = validate_terrain(editor)
    height_data = editor.read(HEIGHT_MAP)
    width, height = descriptor["width"], descriptor["height"]
    values = [struct.unpack_from("<H", height_data, 32 + index * 6)[0]
              for index in range(width * height)]
    flags_data = editor.read(CELL_FLAGS)
    flag_hist = {}
    for value in flags_data[32:]:
        flag_hist[value] = flag_hist.get(value, 0) + 1
    sync_data = editor.read(SYNC_HEIGHT_MAP)
    sync_values = [struct.unpack_from("<H", sync_data, 64 + index * 4)[0]
                   for index in range(width * height)]
    cliffs = sorted(descriptor["cliffs"], key=lambda item: item["index"])
    return {
        "width": width, "height": height,
        "cellWidth": descriptor["cellWidth"],
        "cellHeight": descriptor["cellHeight"],
        "cliffWidth": descriptor["cliffWidth"],
        "cliffHeight": descriptor["cliffHeight"],
        "tileSet": descriptor["tileSet"],
        "uvtiling": descriptor["uvtiling"],
        "quantizeBias": descriptor["quantizeBias"],
        "quantizeScale": descriptor["quantizeScale"],
        "heightRaw": {"min": min(values), "max": max(values),
                      "range": max(values) - min(values)},
        "syncHeightRange": {"min": min(sync_values), "max": max(sync_values)},
        "flagHistogram": flag_hist,
        "textures": [item for item in descriptor["textures"] if item["name"]],
        "textureSets": [item for item in descriptor["textureSets"] if item["name"]],
        "cliffCount": len(cliffs),
        "cliffs": cliffs[:16],
        "advanced": [member for member in ADVANCED_MEMBERS
                     if member in editor.members],
        "members": list(TERRAIN_MEMBERS),
    }


def apply_terrain_plan(editor, plan: dict, out_path) -> dict:
    operations = plan.get("operations")
    if not isinstance(operations, list) or not operations:
        raise TerrainError("terrain plan.operations 必须是非空数组")
    descriptor = parse_descriptor(editor.read(TERRAIN_XML))
    state = {name: editor.read(name) for name in TERRAIN_MEMBERS}
    changed = set()
    summaries = []
    for number, op in enumerate(operations, 1):
        if not isinstance(op, dict):
            raise TerrainError(f"地形操作 {number} 不是对象")
        kind = op.get("op")
        if kind == "set-height":
            try:
                x, y = int(op["x"]), int(op["y"])
                height = float(op["height"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(f"地形操作 {number} 的 x/y/height 无效")
            sync = op.get("sync")
            result = set_vertex_height(
                descriptor, state[HEIGHT_MAP], state[SYNC_HEIGHT_MAP],
                x, y, height, None if sync is None else float(sync))
        elif kind == "raise-area":
            try:
                x0, y0 = int(op["x0"]), int(op["y0"])
                x1, y1 = int(op["x1"]), int(op["y1"])
                height = float(op["height"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(f"地形操作 {number} 的 x0/y0/x1/y1/height 无效")
            if x0 > x1 or y0 > y1:
                raise TerrainError(f"地形操作 {number} 的区域坐标顺序错误")
            heights = state[HEIGHT_MAP]
            synced = state[SYNC_HEIGHT_MAP]
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    result = set_vertex_height(
                        descriptor, heights, synced, x, y, height, height)
                    heights = result[HEIGHT_MAP]
                    synced = result[SYNC_HEIGHT_MAP]
            result = {HEIGHT_MAP: heights, SYNC_HEIGHT_MAP: synced,
                      "summary": {"op": "raise-area",
                                  "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                                  "height": height}}
        elif kind == "set-flags":
            try:
                x, y, flags = int(op["x"]), int(op["y"]), int(op["flags"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(f"地形操作 {number} 的 x/y/flags 无效")
            result = set_cell_flags(descriptor, state[CELL_FLAGS], x, y, flags)
        elif kind == "set-flags-area":
            try:
                x0, y0 = int(op["x0"]), int(op["y0"])
                x1, y1 = int(op["x1"]), int(op["y1"])
                flags = int(op["flags"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(
                    f"地形操作 {number} 的 x0/y0/x1/y1/flags 无效")
            if x0 > x1 or y0 > y1:
                raise TerrainError(f"地形操作 {number} 的区域坐标顺序错误")
            cell_data = state[CELL_FLAGS]
            for y in range(y0, y1 + 1):
                for x in range(x0, x1 + 1):
                    cell_data = set_cell_flags(
                        descriptor, cell_data, x, y, flags)[CELL_FLAGS]
            result = {CELL_FLAGS: cell_data,
                      "summary": {"op": "set-flags-area",
                                  "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                                  "flags": flags}}
        elif kind == "set-texture":
            try:
                x, y = int(op["x"]), int(op["y"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(f"地形操作 {number} 的 x/y 无效")
            weights = op.get("weights")
            if not isinstance(weights, list):
                raise TerrainError(f"地形操作 {number} 缺少 weights 数组")
            texture_index = op.get("texture")
            result = set_texture_cell(
                descriptor, state[TEXTURE_MASKS], state[SYNC_TEXTURE_INFO],
                x, y, [int(value) for value in weights],
                None if texture_index is None else int(texture_index))
        elif kind == "set-texture-name":
            try:
                index = int(op["index"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(f"地形操作 {number} 的 index 无效")
            name = str(op.get("name", ""))
            result = set_texture_name(
                descriptor, state[TERRAIN_XML], state[SYNC_TEXTURE_INFO],
                index, name)
        elif kind == "set-cliff":
            try:
                x, y = int(op["x"]), int(op["y"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(f"地形操作 {number} 的 x/y 无效")
            result = set_cliff_cell(
                descriptor, state[TERRAIN_XML], state[SYNC_CLIFF_LEVEL],
                x, y, int(op.get("flags", 1)), int(op.get("cliffId", 1)),
                int(op.get("variation", 0)), int(op.get("cliffLevel", 0)))
        elif kind == "patch-raw":
            member = str(op.get("member", ""))
            try:
                offset = int(op["offset"])
            except (KeyError, TypeError, ValueError):
                raise TerrainError(f"地形操作 {number} 的 offset 无效")
            if member not in state:
                try:
                    state[member] = editor.read(member)
                except KeyError:
                    raise TerrainError(f"地形操作 {number} 的成员不存在: {member}")
            raw = op.get("hex")
            if raw is not None:
                try:
                    patch = bytes.fromhex(str(raw))
                except ValueError:
                    raise TerrainError(f"地形操作 {number} 的 hex 无效")
            else:
                try:
                    patch = base64.b64decode(str(op["base64"]), validate=True)
                except (KeyError, TypeError, ValueError):
                    raise TerrainError(f"地形操作 {number} 需要 hex 或 base64")
            result = patch_raw(member, state[member], offset, patch,
                               bool(op.get("allow_header", False)))
        else:
            raise TerrainError(f"地形操作 {number} 不支持: {kind}")
        for member, value in result.items():
            if member == "summary":
                continue
            state[member] = value
            changed.add(member)
        summaries.append(result["summary"])
    replacements = {member: state[member] for member in changed}
    result = editor._replace_many(replacements, out_path)
    result["terrain_operations"] = summaries
    result["terrain_members"] = sorted(changed)
    return result
