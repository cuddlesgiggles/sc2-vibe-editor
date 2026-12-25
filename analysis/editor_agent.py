from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import struct
import subprocess
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "gui"))
sys.path.insert(0, str(HERE))

from inplace_patch import E, MPQInPlace, _read_bits, _write_bits, het_name_hash
from make_cost0_map import validate_attributes, validate_raw_md5, validate_tables
from mapscript_generator import generate_mapscript
import terrain_editor


INTERNAL_FILES = ("(attributes)", "(listfile)", "(signature)")
COMPONENT_VERSIONS = {
    "GameData.version": ("Base.SC2Data\\GameData\\", ".xml"),
    "GameText.version": ("enUS.SC2Data\\LocalizedData\\", ".txt"),
    "t3Terrain.version": ("t3Terrain.xml",),
    "DocumentInfo.version": ("DocumentInfo",),
    "MapInfo.version": ("MapInfo",),
    "Objects.version": ("Objects",),
    "Triggers.version": ("Triggers",),
}
NATIVE_API_PATH = HERE / "data" / "ntve_native_api.json"
PRESET_API_PATH = HERE / "data" / "ntve_preset_api.json"
_native_api_cache = None
_preset_api_cache = None


def _native_api() -> dict:
    global _native_api_cache
    if _native_api_cache is None:
        _native_api_cache = json.loads(NATIVE_API_PATH.read_text(encoding="utf-8"))
    return _native_api_cache


def _ntve_presets() -> dict[tuple[str, str], dict]:
    global _preset_api_cache
    if _preset_api_cache is None:
        data = json.loads(PRESET_API_PATH.read_text(encoding="utf-8"))
        _preset_api_cache = {("Ntve", value_id): spec
                             for value_id, spec in data["values"].items()}
    return _preset_api_cache


def _native_spec(library: str | None, function_id: str | None) -> dict | None:
    if library != "Ntve" or function_id is None:
        return None
    return _native_api()["functions"].get(str(function_id).upper())


def _find_native_function(name: str, library: str | None = None) -> dict | None:
    matches = []
    for function_id, spec in _native_api()["functions"].items():
        if spec["name"] == name and (library is None or library == "Ntve"):
            matches.append((function_id, spec))
    if len(matches) != 1:
        return None
    function_id, spec = matches[0]
    return {"library": "Ntve", "function_id": function_id, **spec}


def normalize_member(name: str) -> str:
    return name.replace("/", "\\")


def _trigger_function_return_type(definition: ET.Element | None,
                                  elements: dict[tuple[str, str], ET.Element]) -> str | None:
    if definition is None:
        return None
    library = definition.get("Library")
    function_id = definition.get("Id")
    if library == "Ntve":
        spec = _native_spec(library, function_id)
        return spec.get("return_type") if spec else None
    if not library:
        function = elements.get(("FunctionDef", function_id))
        return_type = function.find("ReturnType/Type") if function is not None else None
        return return_type.get("Value") if return_type is not None else None
    return None


class _MapInfoReader:
    def __init__(self, data: bytes):
        self.data = data
        self.position = 0

    def take(self, length: int) -> bytes:
        if length < 0 or self.position + length > len(self.data):
            raise ValueError(f"MapInfo 数据在偏移 {self.position} 意外结束")
        result = self.data[self.position:self.position + length]
        self.position += length
        return result

    def u8(self) -> int:
        return self.take(1)[0]

    def u16(self) -> int:
        return struct.unpack("<H", self.take(2))[0]

    def u32(self) -> int:
        return struct.unpack("<I", self.take(4))[0]

    def i32(self) -> int:
        return struct.unpack("<i", self.take(4))[0]

    def cstring(self) -> str:
        end = self.data.find(b"\0", self.position)
        if end < 0:
            raise ValueError("MapInfo 字符串缺少结束符")
        result = self.data[self.position:end].decode("utf-8", "replace")
        self.position = end + 1
        return result

    def lpstring(self) -> str:
        return self.take(self.u16()).decode("utf-8", "replace")


def _dependency_parts(value: str) -> tuple[str | None, str | None]:
    name = None
    file_path = None
    for part in value.split(","):
        if part.startswith("bnet:") and name is None:
            name = part[5:]
        elif part.startswith("file:"):
            file_path = part[5:]
    return name, file_path


def list_members(m: MPQInPlace) -> list[str]:
    raw = m.read_file("(listfile)")
    names = []
    if raw:
        names = [normalize_member(x) for x in raw.decode("utf-8", "replace").splitlines() if x.strip()]
    # 删除成员是在哈希表里打删除标记，(listfile) 仍可能留着旧名。
    # members 只返回"当前能按名查到"的成员，否则删除后的下一步写入会把旧名当缺失。
    members = []
    seen = set()
    for name in names:
        if name in seen or m._find_named_block(name) is None:
            continue
        seen.add(name)
        members.append(name)
    for name in INTERNAL_FILES:
        if name not in seen and m._find_named_block(name) is not None:
            seen.add(name)
            members.append(name)
    return members


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _attrs_content(m: MPQInPlace, contents: list[bytes], attr_idx: int | None = None) -> bytes:
    attr_idx = m.attr_idx if attr_idx is None else attr_idx
    original = contents[attr_idx]
    if len(original) < 8:
        raise ValueError("attributes 块过短")
    version, flags = struct.unpack_from("<II", original, 0)
    if version != 100:
        raise ValueError(f"不支持的 attributes 版本: {version}")
    buf = bytearray(struct.pack("<II", version, flags))
    if flags & 0x1:
        for i, data in enumerate(contents):
            value = 0 if i == attr_idx else zlib_crc32(data)
            buf.extend(struct.pack("<I", value))
    if flags & 0x4:
        for i, data in enumerate(contents):
            digest = b"\x00" * 16 if i == attr_idx else hashlib.md5(data).digest()
            buf.extend(digest)
    return bytes(buf)


def zlib_crc32(data: bytes) -> int:
    import zlib
    return zlib.crc32(data) & 0xFFFFFFFF


def _rol32(value: int, count: int) -> int:
    return ((value << count) | (value >> (32 - count))) & 0xFFFFFFFF


def _ror32(value: int, count: int) -> int:
    return ((value >> count) | (value << (32 - count))) & 0xFFFFFFFF


def _u32(data: bytes) -> int:
    return int.from_bytes(data, "little")


def _het_hash(name: str) -> int:
    raw = bytes((ch + 32 if 65 <= ch <= 90 else 92 if ch == 47 else ch)
                for ch in name.encode("utf-8")[:259])
    length = len(raw)
    a = (length - 0x21524111 + 3) & 0xFFFFFFFF
    b = (length - 0x21524111 + 2) & 0xFFFFFFFF
    c = b
    pos = 0
    blocks = (length - 1) // 12 if length > 12 else 0
    for _ in range(blocks):
        w0 = _u32(raw[pos:pos + 4])
        w1 = _u32(raw[pos + 4:pos + 8])
        w2 = _u32(raw[pos + 8:pos + 12])
        pos += 12
        a = (a + w2) & 0xFFFFFFFF
        b = (b + w1) & 0xFFFFFFFF
        e = (w0 - a + c) & 0xFFFFFFFF
        d = _rol32(a, 4)
        a = (a + b) & 0xFFFFFFFF
        d ^= e
        b = (b - d) & 0xFFFFFFFF
        e = d
        d = (d + a) & 0xFFFFFFFF
        e = _rol32(e, 6) ^ b
        a = (a - e) & 0xFFFFFFFF
        f = _rol32(e, 8)
        e = (e + d) & 0xFFFFFFFF
        f ^= a
        d = (d - f) & 0xFFFFFFFF
        c = _rol32(f, 16)
        f = (f + e) & 0xFFFFFFFF
        c ^= d
        e = (e - c) & 0xFFFFFFFF
        b = _ror32(c, 13)
        c = (c + f) & 0xFFFFFFFF
        b ^= e
        f = (f - b) & 0xFFFFFFFF
        a = _rol32(b, 4)
        b = (b + c) & 0xFFFFFFFF
        a ^= f
    tail = raw[pos:]
    if len(tail) > 8:
        a = (a + _u32(tail[8:])) & 0xFFFFFFFF
    if len(tail) > 4:
        b = (b + _u32(tail[4:8])) & 0xFFFFFFFF
    if tail:
        c = (c + _u32(tail[:4])) & 0xFFFFFFFF
    a ^= b
    e = _rol32(b, 14)
    a = (a - e) & 0xFFFFFFFF
    e = a
    d = a
    e = _rol32(e, 11)
    d ^= c
    d = (d - e) & 0xFFFFFFFF
    b ^= d
    e = _ror32(d, 7)
    b = (b - e) & 0xFFFFFFFF
    a ^= b
    e = _rol32(b, 16)
    a = (a - e) & 0xFFFFFFFF
    e = a
    f = a
    e = _rol32(e, 4)
    f ^= d
    f = (f - e) & 0xFFFFFFFF
    b ^= f
    e = _rol32(f, 14)
    b = (b - e) & 0xFFFFFFFF
    e = b
    a ^= b
    e = _ror32(e, 8)
    a = (a - e) & 0xFFFFFFFF
    return ((b << 32) | a) & 0xFFFFFFFFFFFFFFFF


def _build_het(name_to_block: dict[str, int], max_count: int) -> bytes:
    index_bits = max_count.bit_length()
    hash_bytes = (max_count * 100 * 0x1B4E81B5) >> 35
    if hash_bytes <= 0:
        raise ValueError("HET 哈希表大小无效")
    fingerprints = bytearray(hash_bytes)
    indices = bytearray((hash_bytes * index_bits + 7) // 8)
    empty = (1 << index_bits) - 1
    for i in range(hash_bytes):
        _write_bits(indices, i * index_bits, index_bits, empty)
    for name, block_index in name_to_block.items():
        value = _het_hash(name)
        bucket = value % hash_bytes
        start = bucket
        while _read_bits(indices, bucket * index_bits, index_bits) != empty:
            bucket = (bucket + 1) % hash_bytes
            if bucket == start:
                raise ValueError("HET 哈希表已满")
        fingerprints[bucket] = value >> 56
        _write_bits(indices, bucket * index_bits, index_bits, block_index)
    plain = struct.pack("<8I", 32 + hash_bytes + len(indices), max_count,
                        hash_bytes, 64, index_bits, 0, index_bits, max_count)
    plain += fingerprints + indices
    return b"HET\x1a" + struct.pack("<II", 1, len(plain)) + E.encrypt(plain, E.hash("(hash table)", "TABLE"))


def _build_bet(m: MPQInPlace, blocks: list[tuple[int, int, int, int]]) -> bytes:
    base = getattr(m, "base_off", 0)
    pos = struct.unpack_from("<I", m.raw, base + 0x34)[0] + base
    size = struct.unpack_from("<I", m.raw, base + 0x64)[0]
    table = bytes(m.raw[pos:pos + size])
    if table[:4] != b"BET\x1a":
        raise ValueError("BET 表签名无效")
    plain = bytearray(E.decrypt(table[12:], E.hash("(block table)", "TABLE")))
    old_count = struct.unpack_from("<I", plain, 4)[0]
    entry_bits = struct.unpack_from("<I", plain, 0x0C)[0]
    flag_count = struct.unpack_from("<I", plain, 0x48)[0]
    flags_off = 0x4C
    old_table_off = flags_off + flag_count * 4
    old_table_len = (old_count * entry_bits + 7) // 8
    tail = bytes(plain[old_table_off + old_table_len:])
    if len(blocks) > old_count and tail and len(tail) % old_count == 0:
        # 尾部是每文件固定长度的 BET 哈希（本机样本为 7 字节/文件）。算法未知，
        # 新增成员的槽位补零——游戏不校验它，但长度必须与文件数对齐。
        per_file = len(tail) // old_count
        tail += b"\x00" * (per_file * (len(blocks) - old_count))
    masks = [struct.unpack_from("<I", plain, flags_off + i * 4)[0] for i in range(flag_count)]
    for _, _, _, flags in blocks:
        if flags not in masks:
            masks.append(flags)
    struct.pack_into("<I", plain, 0x48, len(masks))
    mask_data = b"".join(struct.pack("<I", value) for value in masks)
    idx_pos, idx_size, idx_cmp, idx_flag = struct.unpack_from("<4I", plain, 0x10)
    cnt_pos, cnt_size, cnt_cmp, cnt_flag = struct.unpack_from("<4I", plain, 0x24)
    # 原位追加会让后面的块偏移越过 15 位。BET 位域可以加宽：只要在写入前
    # 同步调整 entry_bits / 各字段起点，_sync_bet 后面就不会再试图在原地
    # 扩容（那会覆盖紧跟在 BET 后面的经典哈希表）。
    off_bits = max(1, cnt_pos, *(off.bit_length() for off, _, _, _ in blocks))
    size_bits = max(1, cnt_size, *(usize.bit_length() for _, _, usize, _ in blocks))
    cmp_bits = max(1, cnt_cmp, *(csize.bit_length() for _, csize, _, _ in blocks))
    if (off_bits, size_bits, cmp_bits) != (cnt_pos, cnt_size, cnt_cmp):
        entry_bits = off_bits + size_bits + cmp_bits + cnt_flag
        idx_pos, idx_size, idx_cmp, idx_flag = 0, off_bits, off_bits + size_bits, off_bits + size_bits + cmp_bits
        struct.pack_into("<I", plain, 0x0C, entry_bits)
        struct.pack_into("<4I", plain, 0x10, idx_pos, idx_size, idx_cmp, idx_flag)
        struct.pack_into("<4I", plain, 0x24, off_bits, size_bits, cmp_bits, cnt_flag)
        struct.pack_into("<I", plain, 0x20, idx_flag + cnt_flag)
    header = bytearray(plain[:flags_off])
    file_table = bytearray((len(blocks) * entry_bits + 7) // 8)
    for i, (off, csize, usize, flags) in enumerate(blocks):
        base = i * entry_bits
        for value, bitpos, nbits in ((off, idx_pos, off_bits),
                                     (usize, idx_size, size_bits),
                                     (csize, idx_cmp, cmp_bits)):
            if value >= (1 << nbits):
                raise ValueError("BET 字段超宽: block=%d field_bits=%d value=%d" % (i, nbits, value))
            _write_bits(file_table, base + bitpos, nbits, value)
        _write_bits(file_table, base + idx_flag, cnt_flag, masks.index(flags))
    new_plain = header + mask_data + file_table + tail
    struct.pack_into("<I", new_plain, 0, len(new_plain))
    struct.pack_into("<I", new_plain, 4, len(blocks))
    return b"BET\x1a" + struct.pack("<II", 1, len(new_plain)) + E.encrypt(new_plain, E.hash("(block table)", "TABLE"))


def _validate_het(m: MPQInPlace) -> None:
    base = getattr(m, "base_off", 0)
    pos = struct.unpack_from("<I", m.raw, base + 0x3C)[0] + base
    size = struct.unpack_from("<I", m.raw, base + 0x5C)[0]
    table = bytes(m.raw[pos:pos + size])
    if table[:4] != b"HET\x1a":
        raise ValueError("HET 表签名无效")
    plain = E.decrypt(table[12:], E.hash("(hash table)", "TABLE"))
    table_size, max_count, hash_bytes, hash_bits, entry_count, reserved, index_bits, file_count = struct.unpack_from("<8I", plain, 0)
    # 注意：max_count 只表示 HET 的容量，不要求等于块数。增删成员时 HET 必须
    # 原样保留（实测：改写 HET 计数/插桶会让游戏报"无法打开地图"，而块表 37 条、
    # HET 仍是 36 条时正常进图），所以这里只校验"容量不小于已用条目数"。
    if max_count < 1 or max_count > m.nblocks + 4096:
        raise ValueError("HET 头部块数异常")
    if hash_bits != 64:
        raise ValueError("HET 哈希位宽异常")
    # 注意：部分地图（如星际酒馆）file_count 会大于块数（同一块被多条
    # 哈希记录引用），因此不再强制 file_count <= max_count；结构合法性
    # 由下方的指纹长度与块索引越界检查保证。
    if entry_count > hash_bytes:
        raise ValueError("HET 文件/条目数量异常")
    fingerprints = plain[32:32 + hash_bytes]
    indices = plain[32 + hash_bytes:]
    empty = (1 << index_bits) - 1
    if len(fingerprints) != hash_bytes or len(indices) < (hash_bytes * index_bits + 7) // 8:
        raise ValueError("HET 表长度无效")
    for bucket in range(hash_bytes):
        block_index = _read_bits(indices, bucket * index_bits, index_bits)
        if block_index != empty and block_index >= m.nblocks:
            raise ValueError("HET 块索引越界")


def _het_lookup(m: MPQInPlace, name: str) -> int | None:
    return m.het_lookup_exact(name)


class AgentMapEditor:
    def __init__(self, path: str | os.PathLike[str]):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(self.path)
        self.map = MPQInPlace(str(self.path))
        self.members = list_members(self.map)
        self.source_hash = _sha(self.path.read_bytes())

    def close(self) -> None:
        file_obj = getattr(self.map.a, "file", None)
        if file_obj is not None and not file_obj.closed:
            file_obj.close()

    def __enter__(self) -> "AgentMapEditor":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def inspect(self) -> dict:
        rows = []
        for name in self.members:
            idx = self.map._find_named_block(name)
            if idx is None:
                continue
            data = self.map.read_file(name)
            off, csize, size, flags = self.map.blocks[idx]
            rows.append({
                "name": name,
                "block": idx,
                "offset": off,
                "stored_size": csize,
                "size": size,
                "flags": f"0x{flags:08X}",
                "sha256": _sha(data),
            })
        return {
            "path": str(self.path),
            "sha256": self.source_hash,
            "file_size": self.path.stat().st_size,
            "block_count": self.map.nblocks,
            "member_count": len(rows),
            "members": rows,
        }

    def read(self, name: str) -> bytes:
        name = normalize_member(name)
        if self.map._find_named_block(name) is None:
            raise KeyError(f"地图成员不存在: {name}")
        return self.map.read_file(name)

    def het_lookup(self, name: str) -> int | None:
        return _het_lookup(self.map, normalize_member(name))

    @staticmethod
    def _parse_map_info(data: bytes) -> dict:
        reader = _MapInfoReader(data)
        if reader.take(4) != b"IpaM":
            raise ValueError("MapInfo 标识错误")
        version = reader.u32()
        if version != 39:
            raise ValueError(f"暂不支持 MapInfo version {version}")
        reader.take(8)
        width = reader.u32()
        height = reader.u32()
        locale_mode = reader.u32()
        if locale_mode == 2:
            reader.cstring()
        preview_type = reader.u32()
        if preview_type == 2:
            reader.cstring()
        first_string = reader.cstring()
        second_string = reader.cstring()
        reader.take(8)
        theme = reader.cstring()
        tileset = reader.cstring()
        reader.take(20)
        reader.u32()
        reader.cstring()
        reader.lpstring()
        reader.take(24)
        reader.cstring()
        reader.lpstring()
        reader.lpstring()
        reader.take(24)
        reader.take(1)
        author_count = reader.u32()
        if author_count > 999:
            raise ValueError("MapInfo author 数量异常")
        for _ in range(author_count):
            reader.cstring()
            reader.take(12)
        reader.lpstring()
        player_count_offset = reader.position
        player_count = reader.u32()
        if player_count > 16:
            raise ValueError("MapInfo player 数量异常")
        players = []
        for _ in range(player_count):
            start = reader.position
            controller = reader.u8()
            control_type = reader.i32()
            if not 0 <= control_type <= 4:
                raise ValueError("MapInfo controlType 异常")
            team = reader.i32()
            ai_name = reader.cstring()
            color_index = reader.i32()
            start_location = reader.i32()
            resource_flags = reader.u32()
            ai_personality = reader.cstring()
            players.append({
                "start": start, "end": reader.position, "controller": controller,
                "control_type": control_type, "team": team, "ai_name": ai_name,
                "color_index": color_index, "start_location": start_location,
                "resource_flags": resource_flags, "ai_personality": ai_personality,
            })
        players_end = reader.position

        def skip_dwords() -> None:
            count = reader.u32()
            if count > 256:
                raise ValueError("MapInfo 数组数量异常")
            reader.take(count * 4)

        def skip_bitset() -> None:
            reader.u32()
            count = reader.u32()
            if count > 256:
                raise ValueError("MapInfo bitset 数量异常")
            reader.take((count + 7) // 8)

        skip_dwords()
        skip_bitset()
        skip_dwords()
        team_count = reader.u32()
        if team_count > 255:
            raise ValueError("MapInfo team 数量异常")
        reader.take(team_count * 4)
        skip_bitset()
        lighting = reader.u32()
        lighting_extra = b""
        if lighting in (1, 3):
            lighting_extra = reader.take(8)
        elif lighting == 2:
            lighting_extra = reader.take(4)
        reader.take(20)
        if reader.position != len(data):
            raise ValueError(f"MapInfo 有 {len(data) - reader.position} 个尾随字节")
        return {
            "version": version, "width": width, "height": height,
            "first_string": first_string, "second_string": second_string,
            "theme": theme, "tileset": tileset,
            "lighting": lighting, "lighting_extra": lighting_extra,
            "player_count_offset": player_count_offset, "players_end": players_end,
            "players": players,
        }

    @staticmethod
    def _document_info_root(data: bytes) -> ET.Element:
        root = ET.fromstring(data)
        if root.tag != "DocInfo":
            raise ValueError("DocumentInfo 根元素不是 DocInfo")
        return root

    @staticmethod
    def _add_dependency_bytes(data: bytes, dependency: str) -> bytes:
        dependency = str(dependency).strip()
        if not dependency or _dependency_parts(dependency)[1] is None:
            raise ValueError("dependency 必须包含 file: 路径")
        root = ET.fromstring(data)
        if root.tag != "DocInfo":
            raise ValueError("DocumentInfo 根元素不是 DocInfo")
        container = root.find("Dependencies")
        if container is None:
            container = ET.SubElement(root, "Dependencies")
        ET.SubElement(container, "Value").text = dependency
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    @staticmethod
    def _remove_dependency_bytes(data: bytes, dependency: str) -> bytes:
        wanted_file = _dependency_parts(str(dependency))[1]
        root = ET.fromstring(data)
        if root.tag != "DocInfo":
            raise ValueError("DocumentInfo 根元素不是 DocInfo")
        container = root.find("Dependencies")
        if container is not None:
            for value in list(container.findall("Value")):
                raw = value.text or ""
                if raw == str(dependency) or (wanted_file is not None and _dependency_parts(raw)[1] == wanted_file):
                    container.remove(value)
                    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
        raise KeyError(f"依赖不存在: {dependency}")

    @staticmethod
    def _document_header_dependencies(data: bytes) -> tuple[int, int, list[str]]:
        if len(data) < 48 or data[:4] != b"H2CS":
            raise ValueError("DocumentHeader 不是 H2CS 格式")
        count = struct.unpack_from("<I", data, 44)[0]
        if count > 1024:
            raise ValueError("DocumentHeader 依赖数量异常")
        position = 48
        dependencies = []
        for _ in range(count):
            end = data.find(b"\x00", position)
            if end < 0:
                raise ValueError("DocumentHeader 依赖字符串未终止")
            dependencies.append(data[position:end].decode("utf-8"))
            position = end + 1
        return count, position, dependencies

    @classmethod
    def _add_dependency_header_bytes(cls, data: bytes, dependency: str) -> bytes:
        dependency = str(dependency).strip()
        if not dependency or _dependency_parts(dependency)[1] is None:
            raise ValueError("dependency 必须包含 file: 路径")
        count, position, dependencies = cls._document_header_dependencies(data)
        if dependency in dependencies:
            raise ValueError(f"DocumentHeader 依赖已存在: {dependency}")
        dependencies.append(dependency)
        payload = b"".join(value.encode("utf-8") + b"\x00" for value in dependencies)
        return data[:44] + struct.pack("<I", count + 1) + payload + data[position:]

    @classmethod
    def _remove_dependency_header_bytes(cls, data: bytes, dependency: str) -> bytes:
        wanted_file = _dependency_parts(str(dependency))[1]
        count, position, dependencies = cls._document_header_dependencies(data)
        kept = [value for value in dependencies
                if value != str(dependency)
                and not (wanted_file is not None and _dependency_parts(value)[1] == wanted_file)]
        if len(kept) == count:
            raise KeyError(f"DocumentHeader 依赖不存在: {dependency}")
        payload = b"".join(value.encode("utf-8") + b"\x00" for value in kept)
        return data[:44] + struct.pack("<I", len(kept)) + payload + data[position:]

    @staticmethod
    def _document_header_strings(data: bytes) -> dict[str, str]:
        if len(data) < 48 or data[:4] != b"H2CS":
            raise ValueError("DocumentHeader 不是 H2CS 格式")
        count = struct.unpack_from("<I", data, 44)[0]
        position = 48
        for _ in range(count):
            end = data.index(0, position)
            position = end + 1
        string_count = struct.unpack_from("<I", data, position)[0]
        position += 4
        strings = {}
        for _ in range(string_count):
            key_length = struct.unpack_from("<H", data, position)[0]
            position += 2
            key = data[position:position + key_length].decode("utf-8")
            position += key_length + 4
            value_length = struct.unpack_from("<H", data, position)[0]
            position += 2
            strings[key] = data[position:position + value_length].decode("utf-8")
            position += value_length
        return strings

    @classmethod
    def _set_document_header_strings(cls, data: bytes, updates: dict[str, str]) -> bytes:
        if len(data) < 48 or data[:4] != b"H2CS":
            raise ValueError("DocumentHeader 不是 H2CS 格式")
        dependency_count = struct.unpack_from("<I", data, 44)[0]
        position = 48
        for _ in range(dependency_count):
            position = data.index(0, position) + 1
        prefix = data[:position]
        strings = cls._document_header_strings(data)
        strings.update({str(key): str(value) for key, value in updates.items()})
        output = bytearray(prefix)
        output.extend(struct.pack("<I", len(strings)))
        for key, value in strings.items():
            key_bytes = key.encode("utf-8")
            value_bytes = value.encode("utf-8")
            if len(key_bytes) > 0xFFFF or len(value_bytes) > 0xFFFF:
                raise ValueError("DocumentHeader 元数据过长")
            output.extend(struct.pack("<H", len(key_bytes)))
            output.extend(key_bytes)
            output.extend(b"SUne")
            output.extend(struct.pack("<H", len(value_bytes)))
            output.extend(value_bytes)
        return bytes(output)

    def set_metadata(self, out_path: str | os.PathLike[str], *,
                     name: str | None = None, author: str | None = None,
                     description: str | None = None) -> dict:
        updates = {}
        if name is not None:
            updates["DocInfo/Name"] = name
        if author is not None:
            updates["DocInfo/Author"] = author
        if description is not None:
            updates["DocInfo/DescLong"] = description
        if not updates:
            raise ValueError("至少提供一个元数据字段")
        data = self._set_document_header_strings(self.read("DocumentHeader"), updates)
        result = self._replace_many({"DocumentHeader": data}, out_path)
        member = result["members"][0]
        return {
            "output": result["output"], "member": member["name"], "size": member["size"],
            "sha256": member["sha256"], "map_sha256": result["map_sha256"],
            "block_count": result["block_count"], "metadata": updates,
        }

    def document_info(self) -> dict:
        root = self._document_info_root(self.read("DocumentInfo"))
        fields = {}
        for child in root:
            if child.tag == "Dependencies":
                continue
            value = child.find("Value")
            fields[child.tag] = value.text if value is not None else None
        dependencies = []
        container = root.find("Dependencies")
        if container is not None:
            for value in container.findall("Value"):
                raw = value.text or ""
                name, file_path = _dependency_parts(raw)
                dependencies.append({"raw": raw, "name": name, "file": file_path})
        return {"fields": fields, "dependencies": dependencies}

    def add_dependency(self, dependency: str, out_path: str | os.PathLike[str]) -> dict:
        dependency = str(dependency).strip()
        data = self._add_dependency_bytes(self.read("DocumentInfo"), dependency)
        header = self._add_dependency_header_bytes(self.read("DocumentHeader"), dependency)
        result = self._replace_many({"DocumentInfo": data, "DocumentHeader": header}, out_path)
        member = next(item for item in result["members"] if item["name"] == "DocumentInfo")
        return {
            "output": result["output"], "member": member["name"], "size": member["size"],
            "sha256": member["sha256"], "map_sha256": result["map_sha256"],
            "block_count": result["block_count"], "dependency": dependency,
        }

    def remove_dependency(self, dependency: str, out_path: str | os.PathLike[str]) -> dict:
        data = self._remove_dependency_bytes(self.read("DocumentInfo"), dependency)
        header = self._remove_dependency_header_bytes(self.read("DocumentHeader"), dependency)
        result = self._replace_many({"DocumentInfo": data, "DocumentHeader": header}, out_path)
        member = next(item for item in result["members"] if item["name"] == "DocumentInfo")
        return {
            "output": result["output"], "member": member["name"], "size": member["size"],
            "sha256": member["sha256"], "map_sha256": result["map_sha256"],
            "block_count": result["block_count"], "dependency": str(dependency),
        }

    def map_info(self) -> dict:
        parsed = self._parse_map_info(self.read("MapInfo"))
        return {
            "version": parsed["version"], "width": parsed["width"], "height": parsed["height"],
            "theme": parsed.get("theme"), "tileset": parsed.get("tileset"),
            "lighting": parsed.get("lighting"),
            "players": [{key: value for key, value in player.items() if key not in ("start", "end")}
                        for player in parsed["players"]],
        }

    def set_map_player_slots(self, max_players: int, out_path: str | os.PathLike[str], *,
                             remove_computer_players: bool = False) -> dict:
        if not isinstance(max_players, int) or not 1 <= max_players <= 14:
            raise ValueError("max_players 必须是 1..14 的整数")
        data = self.read("MapInfo")
        parsed = self._parse_map_info(data)
        players = parsed["players"]
        template = next((player for player in players if player["control_type"] == 1), None)
        neutral = [player for player in players if player["control_type"] == 3]
        computers = [] if remove_computer_players else [player for player in players if player["control_type"] == 2]
        hostile = [player for player in players if player["control_type"] == 4]
        entries = [data[player["start"]:player["end"]] for player in neutral]
        for controller in range(1, max_players + 1):
            if template is None:
                entry = bytearray(23)
                entry[0] = controller
                struct.pack_into("<i", entry, 1, 1)
                struct.pack_into("<i", entry, 5, -1)
            else:
                entry = bytearray(data[template["start"]:template["end"]])
                entry[0] = controller
                struct.pack_into("<i", entry, 1, 1)
                struct.pack_into("<i", entry, 5, -1)
            entries.append(bytes(entry))
        entries.extend(data[player["start"]:player["end"]] for player in computers)
        entries.extend(data[player["start"]:player["end"]] for player in hostile)
        if len(entries) > 16:
            raise ValueError("MapInfo 玩家槽总数超过 16")
        output = (data[:parsed["player_count_offset"]]
                  + struct.pack("<I", len(entries)) + b"".join(entries)
                  + data[parsed["players_end"]:])
        result = self.replace("MapInfo", output, out_path)
        result["max_players"] = max_players
        result["player_count"] = len(entries)
        return result

    @staticmethod
    def _create_region_bytes(data: bytes, name: str, center: str, radius: str,
                             region_id: str | None = None) -> tuple[bytes, str]:
        if not name:
            raise ValueError("region name 不能为空")
        try:
            coordinates = [float(value) for value in center.split(",")]
        except ValueError:
            raise ValueError("center 必须是 x,y 两个数值")
        if len(coordinates) != 2:
            raise ValueError("center 必须是 x,y 两个数值")
        try:
            radius_value = float(radius)
        except ValueError:
            raise ValueError("radius 必须是数值")
        if radius_value < 0:
            raise ValueError("radius 不能为负数")
        root = ET.fromstring(data)
        if root.tag != "Regions":
            raise ValueError("Regions 根元素不是 Regions")
        existing_ids = {region.get("id") for region in root.findall("region")}
        if region_id is None:
            numeric_ids = [int(value) for value in existing_ids if value and value.isdigit()]
            region_id = str(max(numeric_ids, default=0) + 1)
        region_id = str(region_id)
        if not region_id.isdigit() or region_id in existing_ids:
            raise ValueError(f"Regions ID 无效或重复: {region_id}")
        region = ET.SubElement(root, "region", {"id": region_id})
        ET.SubElement(region, "name", {"value": str(name)})
        shape = ET.SubElement(region, "shape", {"type": "circle"})
        ET.SubElement(shape, "center", {"value": str(center)})
        ET.SubElement(shape, "radius", {"value": str(radius)})
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n", region_id

    @staticmethod
    def _place_object_bytes(data: bytes, kind: str, object_type: str, position: str,
                            object_id: str | None = None, rotation: str | None = None,
                            scale: str | None = None, player: int | None = None,
                            flags: list[dict[str, str]] | None = None) -> tuple[bytes, str]:
        if kind not in ("ObjectUnit", "ObjectDoodad", "ObjectPoint"):
            raise ValueError("kind 必须为 ObjectUnit/ObjectDoodad/ObjectPoint")
        if not object_type:
            raise ValueError("object_type 不能为空")
        try:
            coordinates = [float(value) for value in position.split(",")]
        except ValueError:
            raise ValueError("position 必须是 x,y,z 三个数值")
        if len(coordinates) != 3:
            raise ValueError("position 必须是 x,y,z 三个数值")
        if scale is not None:
            try:
                scale_values = [float(value) for value in scale.split(",")]
            except ValueError:
                raise ValueError("scale 必须是 x,y,z 三个数值")
            if len(scale_values) != 3:
                raise ValueError("scale 必须是 x,y,z 三个数值")
        if rotation is not None:
            try:
                float(rotation)
            except ValueError:
                raise ValueError("rotation 必须是数值")
        if player is not None:
            if kind != "ObjectUnit":
                raise ValueError("只有 ObjectUnit 支持 player")
            try:
                player = int(player)
            except (TypeError, ValueError):
                raise ValueError("player 必须是整数")
            if not 0 <= player <= 15:
                raise ValueError("player 必须在 0..15 之间")
        root = ET.fromstring(data)
        if root.tag != "PlacedObjects":
            raise ValueError("Objects 根元素不是 PlacedObjects")
        existing_ids = {element.get("Id") for element in root
                        if element.tag in ("ObjectUnit", "ObjectDoodad", "ObjectPoint")}
        if object_id is None:
            numeric_ids = [int(value) for value in existing_ids if value and value.isdigit()]
            object_id = str(max(numeric_ids, default=0) + 1)
        object_id = str(object_id)
        if not object_id.isdigit():
            raise ValueError("Objects ID 必须是十进制数字")
        if object_id in existing_ids:
            raise ValueError(f"Objects ID 已存在: {object_id}")
        type_attribute = "UnitType" if kind == "ObjectUnit" else "Type"
        attributes = {"Id": object_id, "Position": position, type_attribute: str(object_type)}
        if player is not None:
            attributes["Player"] = str(player)
        if rotation is not None:
            attributes["Rotation"] = str(rotation)
        if scale is not None:
            attributes["Scale"] = str(scale)
        element = ET.SubElement(root, kind, attributes)
        for flag in flags or []:
            ET.SubElement(element, "Flag", {str(key): str(value) for key, value in flag.items()})
        for element in root.iter():
            element.text = None
            element.tail = None
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n", object_id

    @staticmethod
    def _remove_object_bytes(data: bytes, object_id: str) -> bytes:
        root = ET.fromstring(data)
        if root.tag != "PlacedObjects":
            raise ValueError("Objects 根元素不是 PlacedObjects")
        for element in list(root):
            if element.tag in ("ObjectUnit", "ObjectDoodad", "ObjectPoint") and element.get("Id") == str(object_id):
                root.remove(element)
                return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
        raise KeyError(f"Objects ID 不存在: {object_id}")

    @staticmethod
    def _remove_region_bytes(data: bytes, region_id: str) -> bytes:
        root = ET.fromstring(data)
        if root.tag != "Regions":
            raise ValueError("Regions 根元素不是 Regions")
        for region in list(root.findall("region")):
            if region.get("id") == str(region_id):
                root.remove(region)
                return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
        raise KeyError(f"Regions ID 不存在: {region_id}")

    @staticmethod
    def _validate_preload_document(data: bytes) -> None:
        root = ET.fromstring(data)
        if root.tag != "Preload":
            raise ValueError("Preload.xml 根元素不是 Preload")
        seen = set()
        for element in root:
            # 两种合法写法：<Model id="..."/> 与 <Asset path="..." Type="..."/>
            resource_id = element.get("id") or element.get("path")
            if not resource_id:
                raise ValueError("Preload 项缺少 id")
            key = (element.tag, resource_id.lower())
            if key in seen:
                raise ValueError(f"Preload 项重复: {element.tag}/{resource_id}")
            seen.add(key)

    @staticmethod
    def _validate_document_info_document(data: bytes) -> None:
        root = ET.fromstring(data)
        if root.tag != "DocInfo":
            raise ValueError("DocumentInfo 根元素不是 DocInfo")
        container = root.find("Dependencies")
        if container is not None:
            for value in container.findall("Value"):
                text = (value.text or "").strip()
                if _dependency_parts(text)[1] is None and not text.startswith("bnet:"):
                    # 战网已发布依赖（bnet:名称/版本/ID）本身没有本地 file: 路径，
                    # 属于合法形式；其它依赖仍要求给出 file: 路径。
                    raise ValueError("DocumentInfo 依赖缺少 file: 路径")

    @staticmethod
    def _validate_regions_document(data: bytes) -> None:
        root = ET.fromstring(data)
        if root.tag != "Regions":
            raise ValueError("Regions 根元素不是 Regions")
        seen = set()
        for region in root.findall("region"):
            region_id = region.get("id")
            if not region_id or not region_id.isdigit() or region_id in seen:
                raise ValueError(f"Regions ID 无效或重复: {region_id}")
            seen.add(region_id)
            if region.find("name") is None:
                raise ValueError(f"Region name 缺失: {region_id}")
            shape = region.find("shape")
            if shape is None or not shape.get("type"):
                raise ValueError(f"Region shape 缺失: {region_id}")
            if shape.get("type") == "circle":
                center = shape.find("center")
                radius = shape.find("radius")
                try:
                    coordinates = [float(value) for value in center.get("value").split(",")] if center is not None else []
                    radius_value = float(radius.get("value")) if radius is not None else -1
                except (AttributeError, ValueError):
                    raise ValueError(f"Region circle 参数无效: {region_id}")
                if len(coordinates) != 2 or radius_value < 0:
                    raise ValueError(f"Region circle 参数无效: {region_id}")

    @staticmethod
    def _validate_objects_document(data: bytes) -> None:
        root = ET.fromstring(data)
        if root.tag != "PlacedObjects":
            raise ValueError("Objects 根元素不是 PlacedObjects")
        seen = set()
        for element in root:
            if element.tag not in ("ObjectUnit", "ObjectDoodad", "ObjectPoint"):
                continue
            object_id = element.get("Id")
            if not object_id or not object_id.isdigit() or object_id in seen:
                raise ValueError(f"Objects ID 无效或重复: {object_id}")
            seen.add(object_id)
            position = element.get("Position")
            try:
                coordinates = [float(value) for value in position.split(",")] if position else []
            except ValueError:
                coordinates = []
            if len(coordinates) != 3:
                raise ValueError(f"Objects Position 无效: {object_id}")
            type_attribute = "UnitType" if element.tag == "ObjectUnit" else "Type"
            if not element.get(type_attribute):
                raise ValueError(f"Objects {type_attribute} 缺失: {object_id}")

    @staticmethod
    def _validate_trigger_document(data: bytes) -> None:
        root = ET.fromstring(data)
        if root.tag != "TriggerData":
            raise ValueError("Triggers 根元素不是 TriggerData")
        root_items = root.findall("Root")
        if len(root_items) != 1:
            raise ValueError("Triggers 必须恰好包含一个 Root")
        elements = root.findall("Element")
        element_ids = {element.get("Id") for element in elements}
        if None in element_ids or len(element_ids) != len(elements):
            raise ValueError("Triggers 元素 ID 缺失或重复")
        typed_elements = {(element.get("Type"), element.get("Id")) for element in elements}
        element_map = {(element.get("Type"), element.get("Id")): element for element in elements}
        called_parameter_ids = {
            ref.get("Id") for element in elements if element.get("Type") == "FunctionCall"
            for ref in element.findall("Parameter")
        }
        for item in root_items[0].findall("Item"):
            if (item.get("Type"), item.get("Id")) not in typed_elements:
                raise ValueError(f"Triggers Root 引用缺失: {item.get('Id')}")
        for element in elements:
            for ref in element:
                if ref.tag == "ValueId" or ref.get("Library") is not None or ref.get("Id") is None:
                    continue
                if ref.get("Id") not in element_ids:
                    raise ValueError(f"Triggers 引用缺失: {ref.get('Id')}")
            if element.get("Type") == "Trigger":
                for ref in element.findall("Condition"):
                    call = element_map.get(("FunctionCall", ref.get("Id")))
                    definition = call.find("FunctionDef") if call is not None else None
                    if _trigger_function_return_type(definition, element_map) != "bool":
                        raise ValueError(f"Condition 返回类型不是 bool: {ref.get('Id')}")
            if element.get("Type") == "FunctionCall" and element.find("FunctionDef") is None:
                raise ValueError(f"FunctionCall 缺少 FunctionDef: {element.get('Id')}")
            if (element.get("Type") == "Param" and element.get("Id") in called_parameter_ids
                    and element.find("ParameterDef") is None):
                raise ValueError(f"Param 缺少 ParameterDef: {element.get('Id')}")

    @staticmethod
    def _validate_unit_data_document(data: bytes) -> ET.Element:
        root = ET.fromstring(data)
        if root.tag != "Catalog":
            raise ValueError("UnitData XML 根元素不是 Catalog")
        record_ids = [element.get("id") for element in root if element.get("id") is not None]
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("UnitData.xml Catalog ID 重复")
        resource_indexes = {"Unknown", "Minerals", "Vespene", "Terrazine", "Custom"}
        numeric_indexes = {-1: "Unknown", 0: "Minerals", 1: "Vespene",
                           2: "Terrazine", 3: "Custom"}
        for unit in root.findall("CUnit"):
            seen_indexes = set()
            for cost in unit.findall("CostResource"):
                index = cost.get("index")
                value = cost.get("value")
                if index is None:
                    canonical_index = "Minerals"
                elif index in resource_indexes:
                    canonical_index = index
                else:
                    try:
                        canonical_index = numeric_indexes.get(int(index))
                    except ValueError:
                        canonical_index = None
                if canonical_index not in resource_indexes:
                    raise ValueError(
                        f"CUnit {unit.get('id')} 的 CostResource 索引无效: {index}")
                if canonical_index in seen_indexes:
                    raise ValueError(
                        f"CUnit {unit.get('id')} 的 CostResource 索引重复: {canonical_index}")
                seen_indexes.add(canonical_index)
                try:
                    numeric_value = int(value)
                except (TypeError, ValueError):
                    raise ValueError(
                        f"CUnit {unit.get('id')} 的 CostResource value 不是 int32: {value}")
                if not -(1 << 31) <= numeric_value < (1 << 31):
                    raise ValueError(
                        f"CUnit {unit.get('id')} 的 CostResource value 超出 int32: {value}")
        return root

    @staticmethod
    def _validate_catalog_document(data: bytes, label: str) -> ET.Element:
        root = ET.fromstring(data)
        if root.tag != "Catalog":
            raise ValueError(f"{label} XML 根元素不是 Catalog")
        record_ids = [element.get("id") for element in root if element.get("id") is not None]
        if len(record_ids) != len(set(record_ids)):
            raise ValueError(f"{label} Catalog ID 重复")
        return root

    @staticmethod
    def _validate_gamedata_includes_document(data: bytes) -> ET.Element:
        """Base.SC2Data\\GameData.xml：数据空间清单，根是 <Includes> 而不是 <Catalog>。

        引擎只加载清单里登记的 GameData XML；地图里的 UnitData.xml 没有这条登记时
        会被静默忽略（生命值等覆盖读回仍是模组默认值）。
        """
        root = ET.fromstring(data)
        if root.tag != "Includes":
            raise ValueError("GameData.xml 根元素不是 Includes")
        for catalog in root:
            if catalog.tag != "Catalog":
                raise ValueError(f"GameData.xml 含未知元素: {catalog.tag}")
            path = catalog.get("path")
            normalized = (path or "").replace("\\", "/")
            if (not path or normalized.startswith("/")
                    or ".." in normalized.split("/")):
                raise ValueError(f"GameData.xml Catalog path 无效: {path!r}")
        return root

    @staticmethod
    def _validate_ability_data_document(data: bytes) -> ET.Element:
        root = ET.fromstring(data)
        if root.tag != "Catalog":
            raise ValueError("AbilData XML 根元素不是 Catalog")
        record_ids = [element.get("id") for element in root if element.get("id") is not None]
        if len(record_ids) != len(set(record_ids)):
            raise ValueError("AbilData.xml Catalog ID 重复")
        for ability in root.findall("CAbilTrain"):
            if ability.find("IgnoreUnitCost") is not None:
                raise ValueError(f"CAbilTrain {ability.get('id')} 不允许根级 IgnoreUnitCost")
            seen_indexes = set()
            for info in ability.findall("InfoArray"):
                index = info.get("index")
                if not index:
                    raise ValueError(f"CAbilTrain {ability.get('id')} 的 InfoArray 缺少 index")
                if index in seen_indexes:
                    raise ValueError(f"CAbilTrain {ability.get('id')} 的 InfoArray index 重复: {index}")
                seen_indexes.add(index)
                if info.get("Unit") is not None:
                    raise ValueError(f"CAbilTrain {ability.get('id')}/{index} 的 Unit 必须使用子元素")
                seen_units = set()
                next_implicit = 0
                for unit in info.findall("Unit"):
                    unit_index = unit.get("index")
                    if unit_index is None:
                        # 省略 index 时按出现顺序隐式编号（0,1,2...），
                        # 不能一律当成 0，否则多条目会被误判为重复。
                        while str(next_implicit) in seen_units:
                            next_implicit += 1
                        unit_index = str(next_implicit)
                        next_implicit += 1
                    if unit_index in seen_units:
                        raise ValueError(f"CAbilTrain {ability.get('id')}/{index} 的 Unit index 重复")
                    seen_units.add(unit_index)
                    if not unit.get("value") and unit.get("removed") != "1":
                        raise ValueError(f"CAbilTrain {ability.get('id')}/{index} 的 Unit 缺少 value")
        return root

    @staticmethod
    def _validate_mapscript_native_calls(script: bytes) -> None:
        text = script.decode("utf-8", "replace")
        unit_variables = set(re.findall(r'\bunit\s+([A-Za-z_]\w*)\s*;', text))
        for variable in unit_variables:
            if re.search(rf'\b{variable}\s*=\s*UnitCreate\s*\(', text):
                raise ValueError(f"MapScript UnitCreate 返回 unitgroup，不能赋给 unit {variable}")
        if re.search(r'\bUnitIssueOrder\s*\(\s*[A-Za-z_]\w*\s*,\s*"', text):
            raise ValueError("MapScript UnitIssueOrder 第二参数必须是 order")
        if re.search(r'\bUnitSelect\s*\(\s*[A-Za-z_]\w*\s*,\s*(?:true|false)\s*\)', text):
            raise ValueError("MapScript UnitSelect 必须提供 player 参数")
        if re.search(r'\bPlayerSetResource\s*\(', text):
            raise ValueError("MapScript PlayerSetResource 不是本机可用原生函数")

    @staticmethod
    def _mapscript_status(trigger_data: bytes, trigger_strings: bytes,
                          mapscript: bytes) -> dict:
        script = mapscript.decode("utf-8", "replace")
        if "Generated Map Script" not in script[:512]:
            return {"status": "custom", "stale_triggers": [], "unchecked_triggers": []}
        names = AgentMapEditor._trigger_names_from_bytes(trigger_strings)
        root = ET.fromstring(trigger_data)
        stale = []
        unchecked = []
        checked = 0
        for item in root.findall("Root/Item"):
            if item.get("Type") != "Trigger":
                continue
            trigger_id = item.get("Id")
            name = names.get(f"Trigger/Name/{trigger_id}")
            if not name:
                unchecked.append(trigger_id)
                continue
            symbol = "gt_" + re.sub(r"[^0-9A-Za-z_]", "", name)
            if not symbol[3:]:
                unchecked.append(trigger_id)
                continue
            checked += 1
            if symbol not in script:
                stale.append({"id": trigger_id, "name": name, "symbol": symbol})
        return {
            "status": "stale" if stale else "ok" if checked and not unchecked else "unknown",
            "stale_triggers": stale,
            "unchecked_triggers": unchecked,
        }

    def validate(self, path: str | os.PathLike[str] | None = None, *,
                 allow_header_md5_mismatch: bool = False) -> dict:
        target = Path(path) if path else self.path
        m = MPQInPlace(str(target))
        try:
            attributes = "not-present"
            if m.attr_idx is not None:
                validate_attributes(m)
                attributes = "ok"
            validate_raw_md5(m)
            header_md5 = "ok"
            try:
                validate_tables(m)
            except Exception as exc:
                # StormLib 等外部重打包器会保留/重写表，但不一定重算 SC2 头部的
                # 块表/哈希表 MD5；游戏能读，只是我们的严格口径过不了。显式放行。
                if allow_header_md5_mismatch and "头部 MD5 不匹配" in str(exc):
                    header_md5 = "mismatch"
                else:
                    raise
            het = "ok"
            try:
                _validate_het(m)
            except Exception as exc:
                if "HET 表" in str(exc):
                    het = "not-present"
                else:
                    raise
            bet_pos = struct.unpack_from("<I", m.raw, m.base_off + 0x34)[0]
            bet_size = struct.unpack_from("<I", m.raw, m.base_off + 0x64)[0]
            abs_bet = m.base_off + bet_pos
            bet = ("ok" if bet_pos and bet_size
                   and abs_bet + bet_size <= len(m.raw)
                   and m.raw[abs_bet:abs_bet + 4] == b"BET\x1a"
                   else "not-present")
            unit_data = "not-present"
            try:
                unit_data_bytes = m.read_file(r"Base.SC2Data\GameData\UnitData.xml")
            except KeyError:
                unit_data_bytes = None
            if unit_data_bytes is not None:
                self._validate_unit_data_document(unit_data_bytes)
                unit_data = "ok"
            ability_data = "not-present"
            try:
                ability_data_bytes = m.read_file(r"Base.SC2Data\GameData\AbilData.xml")
            except KeyError:
                ability_data_bytes = None
            if ability_data_bytes is not None:
                self._validate_ability_data_document(ability_data_bytes)
                ability_data = "ok"
            catalog_data = {}
            for filename in ("ButtonData.xml", "EffectData.xml", "BehaviorData.xml", "ActorData.xml"):
                try:
                    catalog_bytes = m.read_file(r"Base.SC2Data\GameData" + "\\" + filename)
                except KeyError:
                    catalog_bytes = None
                if catalog_bytes is None:
                    catalog_data[filename] = "not-present"
                    continue
                self._validate_catalog_document(catalog_bytes, filename)
                catalog_data[filename] = "ok"
            triggers = "not-present"
            trigger_data = None
            try:
                trigger_data = m.read_file("Triggers")
            except KeyError:
                pass
            if trigger_data is not None:
                self._validate_trigger_document(trigger_data)
                triggers = "ok"
            mapscript_status = {"status": "not-present", "stale_triggers": [],
                                "unchecked_triggers": []}
            mapscript = m.read_file("MapScript.galaxy")
            if mapscript is not None:
                self._validate_mapscript_native_calls(mapscript)
                if trigger_data is None:
                    mapscript_status = {"status": "unknown", "stale_triggers": [],
                                        "unchecked_triggers": []}
                else:
                    try:
                        trigger_strings = m.read_file(
                            r"enUS.SC2Data\LocalizedData\TriggerStrings.txt") or b""
                    except KeyError:
                        trigger_strings = b""
                    mapscript_status = self._mapscript_status(
                        trigger_data, trigger_strings, mapscript)
            objects = "not-present"
            try:
                objects_data = m.read_file("Objects")
            except KeyError:
                objects_data = None
            if objects_data is not None:
                self._validate_objects_document(objects_data)
                objects = "ok"
            regions = "not-present"
            regions_data = m.read_file("Regions")
            if regions_data is not None:
                self._validate_regions_document(regions_data)
                regions = "ok"
            map_info = "not-present"
            map_info_data = m.read_file("MapInfo")
            if map_info_data is not None:
                self._parse_map_info(map_info_data)
                map_info = "ok"
            document_info = "not-present"
            document_info_data = m.read_file("DocumentInfo")
            if document_info_data is not None:
                self._validate_document_info_document(document_info_data)
                document_info = "ok"
            preload = "not-present"
            preload_data = m.read_file("Preload.xml")
            if preload_data is not None:
                self._validate_preload_document(preload_data)
                preload = "ok"
            return {
                "path": str(target),
                "sha256": _sha(target.read_bytes()),
                "block_count": m.nblocks,
                "attributes": attributes,
                "bet": bet,
                "het": het,
                "header_md5": header_md5,
                "unit_data": unit_data,
                "abil_data": ability_data,
                "catalog_data": catalog_data,
                "triggers": triggers,
                "mapscript": mapscript_status["status"],
                "mapscript_stale": mapscript_status["stale_triggers"],
                "mapscript_unchecked": mapscript_status["unchecked_triggers"],
                "objects": objects,
                "regions": regions,
                "map_info": map_info,
                "document_info": document_info,
                "preload": preload,
            }
        finally:
            file_obj = getattr(m.a, "file", None)
            if file_obj is not None and not file_obj.closed:
                file_obj.close()

    def replace(self, name: str, data: bytes, out_path: str | os.PathLike[str]) -> dict:
        name = normalize_member(name)
        if isinstance(data, str):
            data = data.encode("utf-8")
        result = self._replace_many({name: data}, out_path)
        member = result["members"][0]
        summary = {
            "output": result["output"],
            "member": member["name"],
            "size": member["size"],
            "sha256": member["sha256"],
            "map_sha256": result["map_sha256"],
            "block_count": result["block_count"],
        }
        if name in ("Triggers", r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"):
            summary["requires_editor_regeneration"] = ["MapScript.galaxy"]
        return summary

    def add_file(self, name: str, data: bytes, out_path: str | os.PathLike[str]) -> dict:
        result = self._replace_many({}, out_path, {normalize_member(name): data})
        member = result["members"][-1]
        return {
            "output": result["output"],
            "member": member["name"],
            "size": member["size"],
            "sha256": member["sha256"],
            "map_sha256": result["map_sha256"],
            "block_count": result["block_count"],
        }

    def delete_file(self, name: str, out_path: str | os.PathLike[str]) -> dict:
        result = self._replace_many({}, out_path, deletions={normalize_member(name)})
        return {
            "output": result["output"],
            "member": normalize_member(name),
            "map_sha256": result["map_sha256"],
            "block_count": result["block_count"],
        }

    def _replace_existing_in_place(self, replacements: dict[str, bytes],
                                   indices: dict[str, int],
                                   out_path: str | os.PathLike[str]) -> dict:
        out = Path(out_path)
        m = MPQInPlace(str(self.path))
        try:
            for name, data in replacements.items():
                # grow_tail 会整体后移表区，逐次重读，别用循环外的旧值。
                het_pos = struct.unpack_from("<I", m.raw, 0x3C)[0]
                index = indices[name]
                offset, compressed_size, _, flags = m.blocks[index]
                if data == m._decompress(index):
                    continue
                payload = m._compress(data, flags) if flags & 0x200 else data
                # 块后是否真跟着 16B MD5：不能只看 flags（antiga 的 MapScript
                # 标着 0x81000200，但后面直接是下一个块），否则会把邻居块清零。
                raw_md5 = m.has_trailing_md5(index)
                needed = len(payload) + (16 if raw_md5 else 0)
                next_offset = min((block[0] for block in m.blocks
                                   if block[0] > offset), default=het_pos)
                if (needed > next_offset - offset and flags & 0x200
                        and flags & 0x01000000):
                    compact = b"\x02" + zlib.compress(data, 9)
                    if len(compact) < len(payload):
                        payload = compact
                        needed = len(payload) + 16
                if needed <= next_offset - offset:
                    target_offset = offset
                    old_end = offset + compressed_size + (16 if raw_md5 else 0)
                    clear_end = offset + max(old_end - offset, needed)
                    m.raw[offset:clear_end] = b"\x00" * (clear_end - offset)
                else:
                    # 原图没有足够空洞：在块区末尾扩容，表区整体后移。
                    # 不复用本事务里刚被替换走的旧块区域：那块地可能仍被游戏
                    # 按原块的 SECTOR_CRC/尾部 MD5 校验，塞进新内容会让客户端
                    # 报 e_fileCorrupt。既有块偏移与块后 16B MD5 一律不动。
                    target_offset = m.grow_tail(needed)
                    old_end = offset + compressed_size + (16 if raw_md5 else 0)
                    m.raw[offset:old_end] = b"\x00" * (old_end - offset)
                m.raw[target_offset:target_offset + len(payload)] = payload
                if raw_md5:
                    m.raw[target_offset + len(payload):target_offset + needed] = \
                        hashlib.md5(payload).digest()
                m.blocks[index] = (target_offset, len(payload), len(data), flags)
            m._sync_attributes()
            m._write_block_table()

            verified = {}

            def verify_output(temp_path: Path) -> None:
                check = MPQInPlace(str(temp_path))
                try:
                    validate_attributes(check)
                    validate_raw_md5(check)
                    validate_tables(check)
                    if struct.unpack_from("<I", check.raw, 0x3C)[0]:
                        _validate_het(check)
                    for member in self.members:
                        check_index = check._find_named_block(member)
                        if check_index is None:
                            raise ValueError(f"输出缺少成员: {member}")
                        actual = check._decompress(check_index)
                        if member in replacements:
                            if actual != replacements[member]:
                                raise ValueError(f"目标成员回读不一致: {member}")
                        elif member == "(attributes)":
                            continue
                        else:
                            source_index = self.map._find_named_block(member)
                            if actual != self.map._decompress(source_index):
                                raise ValueError(f"未修改成员内容发生变化: {member}")
                    summaries = [{"name": name, "size": len(data), "sha256": _sha(data)}
                                 for name, data in replacements.items()]
                    verified.update({
                        "output": str(out), "members": summaries, "deleted": [],
                        "map_sha256": _sha(temp_path.read_bytes()),
                        "block_count": check.nblocks,
                    })
                finally:
                    file_obj = getattr(check.a, "file", None)
                    if file_obj is not None and not file_obj.closed:
                        file_obj.close()

            self._atomic_write(out, bytes(m.raw), verify_output)
            return verified
        finally:
            file_obj = getattr(m.a, "file", None)
            if file_obj is not None and not file_obj.closed:
                file_obj.close()

    def _add_members_in_place(self, additions: dict[str, bytes],
                              out_path: str | os.PathLike[str],
                              replacements: dict[str, bytes] | None = None,
                              replace_indices: dict[str, int] | None = None) -> dict:
        """新增成员：追加新块到块区末尾，表区整体后移，既有块偏移不动。

        与重建分支的区别是**不动任何既有块的偏移**，这是游戏能加载的前提。
        若同时带 replacements（例如新增 catalog 文件会连带刷新 GameData.version），
        先用原位替换路径把它们应用到一份中间图，再在中间图上追加新成员 ——
        两条路径都不重排块布局。
        """
        out = Path(out_path)
        stage = None
        source = self.path
        if replacements:
            stage = out.with_name(out.name + ".stage1.tmp")
            self._replace_existing_in_place(replacements, replace_indices or {}, stage)
            source = stage
        temp = out.with_name(out.name + ".inplace.tmp")
        temp.write_bytes(Path(source).read_bytes())
        if stage is not None and stage.exists():
            try:
                stage.unlink()
            except PermissionError:
                pass
        m = MPQInPlace(str(temp))
        try:
            m.require_writable()
            old_blocks = list(m.blocks)
            # 引擎按 HET 解析名字（实测：delete+add 同一名字后，游戏仍执行旧块）。
            # 若这个名字之前被删过、且现在恰好只有一个 HET 孤儿，就把它指到新块。
            has_het_table = bool(struct.unpack_from("<I", m.raw, 0x3C)[0])
            orphans_before = m.orphan_het_indices() if has_het_table else set()
            deleted_names = {n for n in additions if m.deleted_hash_entry(n)} if has_het_table else set()
            created = []
            # 先补 (listfile)：新成员不在 listfile 里，list_members()/diff 就看不到它。
            # 老块紧贴块区末尾、没有余量就地长大，所以把新表追加成新块并改指向,
            # 老块留作孤儿（偏移不动，游戏不读 listfile）。
            expected_contents = dict(additions)
            het_repoints = []
            list_idx = m._find_named_block("(listfile)")
            if list_idx is not None:
                old_list = m._decompress(list_idx)
                text = old_list.decode("utf-8", "replace")
                newline = "\r\n" if "\r\n" in text else "\n"
                names = [normalize_member(x) for x in text.splitlines() if x.strip()]
                for name in additions:
                    name = normalize_member(name)
                    if name not in names:
                        names.append(name)
                new_list = (newline.join(names) + newline).encode("utf-8")
                if new_list != old_list:
                    new_list_idx = m.append_block("__new_listfile__", new_list)
                    created.append(("(listfile)", new_list_idx))
                    expected_contents["(listfile)"] = new_list
                    het_repoints.append((list_idx, new_list_idx))
            for name, data in additions.items():
                created.append((name, m.append_block(name, data)))
            # (attributes) 必须覆盖新块（CRC/MD5 数组按块数排列）。老块紧贴块区
            # 末尾、装不下多出来的条目，所以把它也追加成新块并改指向，老块留孤儿。
            attr_idx = m.attr_idx
            if attr_idx is None:
                raise ValueError("缺少 (attributes)，无法新增成员")
            old_attr = m._decompress(attr_idx)
            version, attr_flags = struct.unpack_from("<II", old_attr, 0)
            contents = [m._decompress(i) for i in range(m.nblocks)]
            new_attr_idx = len(m.blocks)          # 即将追加的 (attributes) 自身
            total = new_attr_idx + 1
            buf = bytearray(struct.pack("<II", version, attr_flags))
            if attr_flags & 1:
                for i in range(total):
                    buf += struct.pack("<I", 0 if i == new_attr_idx else zlib_crc32(contents[i]))
            if attr_flags & 4:
                for i in range(total):
                    buf += (bytes(16) if i == new_attr_idx else hashlib.md5(contents[i]).digest())
            new_attr_index = m.append_block("__new_attributes__", bytes(buf))
            created.append(("(attributes)", new_attr_index))
            expected_contents["(attributes)"] = bytes(buf)
            het_repoints.append((attr_idx, new_attr_index))
            # 精确重建 HET/BET/经典哈希/块表（SC2Diff 语义）。
            # 新 listfile/attributes 取代旧块成为名字指向；旧块留作孤儿，
            # 仍在块表里但不再进 HET。
            name_to_index = {index: name for name, index in created}
            for name in list_members(m):
                if name in ("(listfile)", "(attributes)"):
                    continue
                idx = m._find_named_block(name)
                if idx is not None and idx not in name_to_index:
                    name_to_index[idx] = name
            m.rebuild_tables_exact(name_to_index)
            m.sync_header_md5()
            # 追加后的文件长度（BET/块表变长已经把 archive_size 加过，这里兜底）
            struct.pack_into("<I", m.raw, 0x08, len(m.raw))
            struct.pack_into("<I", m.raw, 0x2C, 0)
            m.sync_header_md5()
            temp.write_bytes(bytes(m.raw))
            writer_file = getattr(m.a, "file", None)
            if writer_file is not None and not writer_file.closed:
                writer_file.close()
            verify = MPQInPlace(str(temp))
            try:
                validate_tables(verify)
                if struct.unpack_from("<I", verify.raw, 0x3C)[0]:
                    _validate_het(verify)
                for index, (offset, csize, size, flags) in enumerate(old_blocks):
                    if index == attr_idx:
                        continue  # attributes 被重写成覆盖新块的数组，条目必然变
                    if verify.blocks[index] != (offset, csize, size, flags):
                        raise ValueError(
                            f"既有块 {index} 的表项被改动: {verify.blocks[index]}")
                for name, index in created:
                    found = verify._find_named_block(name)
                    if found != index:
                        raise ValueError(f"新成员 {name} 无法通过哈希表定位（得到 {found}）")
                    expected = expected_contents.get(name)
                    if expected is not None and verify._decompress(index) != expected:
                        raise ValueError(f"新成员 {name} 回读不一致")
            finally:
                file_obj = getattr(verify.a, "file", None)
                if file_obj is not None and not file_obj.closed:
                    file_obj.close()
            os.replace(temp, out)
            summaries = [{"name": name, "size": len(data), "sha256": _sha(data)}
                         for name, data in additions.items()]
            return {
                "output": str(out),
                "members": summaries,
                "deleted": [],
                "map_sha256": _sha(out.read_bytes()),
                "block_count": len(old_blocks) + len(created),
            }
        finally:
            file_obj = getattr(m.a, "file", None)
            if file_obj is not None and not file_obj.closed:
                file_obj.close()
            if temp.exists():
                try:
                    temp.unlink()
                except PermissionError:
                    pass

    def _delete_members_in_place(self, deletions: set[str],
                                 out_path: str | os.PathLike[str]) -> dict:
        """只删除成员（不增、不替换）：把名字在哈希表里标成"已删除"。

        不压缩块表、不移动任何块偏移 —— 这是游戏仍能加载的前提。块数据保留在
        原偏移（成为孤儿块），BET/HET 原样不动。
        """
        out = Path(out_path)
        temp = out.with_name(out.name + ".inplace.tmp")
        temp.write_bytes(self.path.read_bytes())
        m = MPQInPlace(str(temp))
        try:
            m.require_writable()
            removed = []
            live_names = [n for n in list_members(m) if n not in deletions]
            for name in deletions:
                if not m.mark_hash_entry_deleted(name):
                    raise KeyError(f"待删除成员在哈希表中不存在: {name}")
                removed.append(name)
            # 删除后重建 HET/BET/经典表：被删名字不再能从 HET 查到，
            # 块仍留在块表里（偏移不动），成为孤儿。
            name_to_index = {}
            for name in live_names:
                idx = m._find_named_block(name)
                if idx is not None:
                    name_to_index[idx] = name
            m.rebuild_tables_exact(name_to_index)
            temp.write_bytes(bytes(m.raw))
            writer_file = getattr(m.a, "file", None)
            if writer_file is not None and not writer_file.closed:
                writer_file.close()
            verify = MPQInPlace(str(temp))
            try:
                validate_tables(verify)
                for name in removed:
                    if verify._find_named_block(name) is not None:
                        raise ValueError(f"成员删除后仍可按名查到: {name}")
                for index, block in enumerate(m.blocks):
                    if verify.blocks[index] != block:
                        raise ValueError(f"块表被改动: {index}")
            finally:
                file_obj = getattr(verify.a, "file", None)
                if file_obj is not None and not file_obj.closed:
                    file_obj.close()
            os.replace(temp, out)
            return {
                "output": str(out),
                "members": [],
                "deleted": sorted(removed),
                "map_sha256": _sha(out.read_bytes()),
                "block_count": len(m.blocks),
            }
        finally:
            file_obj = getattr(m.a, "file", None)
            if file_obj is not None and not file_obj.closed:
                file_obj.close()
            if temp.exists():
                try:
                    temp.unlink()
                except PermissionError:
                    pass

    def _add_member_legacy_rebuild(self, new_names, normalized, indices, deletions, out):
        raise ValueError("内置的重建分支已停用：它会移动块偏移，游戏必然拒绝加载")

    def _validate_component_member(self, member: str, data: bytes) -> None:
        if member == r"Base.SC2Data\GameData\UnitData.xml":
            self._validate_unit_data_document(data)
        elif member == r"Base.SC2Data\GameData\AbilData.xml":
            self._validate_ability_data_document(data)
        elif member == r"Base.SC2Data\GameData.xml":
            self._validate_gamedata_includes_document(data)
        elif member.startswith(r"Base.SC2Data\GameData" + "\\") and member.endswith(
                (".xml", ".XML")) and member not in (
                r"Base.SC2Data\GameData\UnitData.xml",
                r"Base.SC2Data\GameData\AbilData.xml"):
            self._validate_catalog_document(data, Path(member).name)
        elif member == "Objects":
            self._validate_objects_document(data)
        elif member == "Regions":
            self._validate_regions_document(data)
        elif member == "MapInfo":
            self._parse_map_info(data)
        elif member == "DocumentInfo":
            self._validate_document_info_document(data)
        elif member == "Preload.xml":
            self._validate_preload_document(data)
        elif member == "Triggers":
            self._validate_trigger_document(data)
        elif member == "MapScript.galaxy":
            self._validate_mapscript_native_calls(data)

    def _replace_many(self, replacements: dict[str, bytes], out_path: str | os.PathLike[str],
                      additions: dict[str, bytes] | None = None,
                      deletions: set[str] | None = None) -> dict:
        out = Path(out_path)
        if out.resolve() == self.path.resolve():
            raise ValueError("输出不能覆盖源图")
        additions = additions or {}
        deletions = {normalize_member(name) for name in (deletions or set())}
        if not replacements and not additions and not deletions:
            raise ValueError("没有需要写入的成员")
        normalized = {}
        indices = {}
        m = self.map
        m.require_writable()
        old_count = m.nblocks
        for name, data in replacements.items():
            name = normalize_member(name)
            if name in normalized or name in deletions:
                raise ValueError(f"成员重复或同时删除: {name}")
            idx = m._find_named_block(name)
            if idx is None:
                raise KeyError(f"仅支持替换现有成员，成员不存在: {name}")
            if name in ("(attributes)", "(listfile)") and (additions or deletions):
                raise ValueError("增删成员时不能同时替换内部表")
            if name == "(attributes)":
                raise ValueError("attributes 由编辑器自动维护，不能直接替换")
            normalized[name] = data.encode("utf-8") if isinstance(data, str) else data
            indices[name] = idx
        delete_indices = set()
        for name in deletions:
            if name in ("(attributes)", "(listfile)", "(signature)"):
                raise ValueError("不能删除内部保留成员")
            idx = m._find_named_block(name)
            if idx is None:
                raise KeyError(f"待删除成员不存在: {name}")
            delete_indices.add(idx)
        new_names = {}
        for name, data in additions.items():
            name = normalize_member(name)
            if (not name or m._find_named_block(name) is not None
                    or name in deletions or name in new_names):
                raise ValueError(f"新增成员名称无效或已存在: {name}")
            if name in ("(attributes)", "(listfile)", "(signature)"):
                raise ValueError("不能新增内部保留成员")
            new_names[name] = data.encode("utf-8") if isinstance(data, str) else data
        for name, data in {**normalized, **new_names}.items():
            self._validate_component_member(name, data)
        changed_components = ({
            name for name, data in normalized.items()
            if data != m._decompress(indices[name])
        } | set(new_names)) - deletions
        for version_name, rules in COMPONENT_VERSIONS.items():
            if version_name in normalized or version_name in deletions:
                continue
            matched = any(
                (name.startswith(rules[0]) and name.endswith(rules[1]))
                if len(rules) == 2 else name == rules[0]
                for name in changed_components
            )
            version_index = m._find_named_block(version_name)
            if not matched or version_index is None:
                continue
            version = bytearray(m._decompress(version_index))
            if len(version) < 40 or version[:8] != b"cdesadag":
                continue
            previous = struct.unpack_from("<I", version, 36)[0]
            struct.pack_into("<I", version, 36, max(int(time.time()), previous + 1))
            normalized[version_name] = bytes(version)
            indices[version_name] = version_index
        # SC2_FORCE_REBUILD=1 仅供诊断：跳过原位写入，强制走重建分支。
        #
        # 重要结论（2026-12 实测，不可回退）：
        #   重建分支会把块区紧凑重排、改变块偏移，即使 hash table / HET / block table /
        #   块后 16B MD5 / attributes 全部与原图一致、36 个块内容逐一相同，
        #   游戏仍然直接崩溃。而"原样重建"（内容一字不改）同样崩溃，
        #   说明崩溃与内容无关，是**块偏移被移动**本身导致的。
        #   因此游戏可用的唯一路径是保住每个块的原始偏移：
        #   原位写入 → 块区末尾扩容（MPQInPlace.grow_tail）→ 表区整体后移。
        #   重建分支只保留给离线分析/不要求游戏加载的场景。
        force_rebuild = bool(os.environ.get("SC2_FORCE_REBUILD"))
        if not new_names and not deletions and not force_rebuild:
            # 替换绝不退回重建分支：重建会紧凑重排块偏移，游戏会判定地图损坏。
            return self._replace_existing_in_place(normalized, indices, out)
        if new_names and not deletions and not force_rebuild:
            # normalized 里可能带 GameData.version 之类的联动版本号更新，
            # 由 _add_members_in_place 先用原位替换路径应用，再追加新成员。
            return self._add_members_in_place(new_names, out, normalized, indices)
        if deletions and not new_names and not normalized and not force_rebuild:
            return self._delete_members_in_place(deletions, out)
        if new_names or deletions:
            list_idx = m._find_named_block("(listfile)")
            if list_idx is None:
                raise ValueError("本地图缺少 (listfile)")
            list_data = m._decompress(list_idx).decode("utf-8", "replace")
            newline = "\r\n" if "\r\n" in list_data else "\n"
            names = [normalize_member(x) for x in list_data.splitlines()
                     if x.strip() and normalize_member(x) not in deletions]
            for name in new_names:
                if name not in names:
                    names.append(name)
            normalized["(listfile)"] = (newline.join(names) + newline).encode("utf-8")
            indices["(listfile)"] = list_idx
        changed = {idx for idx in indices.values() if idx not in delete_indices}
        keep_old = [i for i in range(old_count) if i not in delete_indices]
        old_to_new = {old: new for new, old in enumerate(keep_old)}
        new_count = len(keep_old) + len(new_names)
        new_attr_idx = old_to_new[m.attr_idx]

        original_contents = [m._decompress(i) for i in range(old_count)]
        contents = [original_contents[i] for i in keep_old]
        for name, idx in indices.items():
            if idx not in delete_indices:
                contents[old_to_new[idx]] = normalized[name]
        for data in new_names.values():
            contents.append(data)
        contents[new_attr_idx] = _attrs_content(m, contents, new_attr_idx)

        original_payloads = {
            i: bytes(m.raw[m.blocks[i][0]:m.blocks[i][0] + m.blocks[i][1]])
            for i in range(old_count)
        }
        payloads = {}
        block_flags = [m.blocks[i][3] for i in keep_old] + [0x81000000] * len(new_names)
        for old_index, new_index in old_to_new.items():
            if old_index not in changed and old_index != m.attr_idx:
                payloads[new_index] = original_payloads[old_index]
                continue
            off, csize, size, flags = m.blocks[old_index]
            compressed = m._compress(contents[new_index], flags)
            if flags & 0x01000000 and len(compressed) >= len(contents[new_index]):
                # 压不动就按原始字节存（csize == size），但必须保留 COMPRESSED 位：
                # 暴雪原生地图的 (attributes) 就是 flags=0x81000200 + csize==size。
                # 一旦清掉 0x200，游戏会认为块结构不一致并报"无法打开地图"。
                payloads[new_index] = contents[new_index]
            else:
                payloads[new_index] = compressed
        for offset in range(len(new_names)):
            payloads[len(keep_old) + offset] = contents[len(keep_old) + offset]

        order = [old_to_new[i] for i in sorted(keep_old, key=lambda i: m.blocks[i][0])]
        order += list(range(len(keep_old), new_count))
        header_size = m.hdr["header_size"]
        het_pos = struct.unpack_from("<I", m.raw, 0x3C)[0]
        bet_pos = struct.unpack_from("<I", m.raw, 0x34)[0]
        if not het_pos or not bet_pos:
            raise ValueError("本地图缺少 HET/BET，当前编辑器拒绝重排")

        raw = bytearray(m.raw[:header_size])
        new_blocks = [None] * new_count
        cursor = header_size
        for i in order:
            payload = payloads[i]
            size = len(contents[i])
            new_blocks[i] = (cursor, len(payload), size, block_flags[i])
            raw.extend(payload)
            cursor += len(payload)
            if block_flags[i] & 0x01000000 and block_flags[i] & 0x200:
                raw.extend(hashlib.md5(payload).digest())
                cursor += 16

        name_to_block = {}
        for name in self.members:
            if name in deletions:
                continue
            old_index = m._find_named_block(name)
            name_to_block[name] = old_to_new[old_index]
        for offset, name in enumerate(new_names):
            name_to_block[name] = len(keep_old) + offset
        # HET 表 = "名字哈希 → 块索引" 的位压缩表。replace 不改块索引，原生 HET 可以原样沿用。
        # 必须沿用：_build_het 与暴雪原表 128B 中有 80B 不同（名字哈希与索引位表都算错），
        # 游戏按错表查不到任何文件 → 报"无法打开地图"或直接崩溃。
        # 只有新增/删除文件改变了块索引时才需要真正重建。
        if not new_names and not deletions:
            _het_pos = struct.unpack_from("<I", m.raw, 0x3C)[0]
            _het_size = struct.unpack_from("<I", m.raw, 0x5C)[0]
            het_bytes = bytes(m.raw[_het_pos:_het_pos + _het_size])
        else:
            het_bytes = _build_het(name_to_block, new_count)
        bet_bytes = _build_bet(m, new_blocks)

        # 经典哈希表同理：replace 不改文件名、不改块索引，原生表可以原样沿用。
        # _build 的插入探测与暴雪不一致（64 条 entry 里有 20 条落到不同槽位），
        # 游戏按 hashA 定位时找不到文件 → 崩溃。只有增删文件才需要真正重建。
        hash_size = m.hdr.get("hash_table_entries") or m.hdr.get("hash_table_size") or 64
        if not new_names and not deletions:
            _hash_pos = struct.unpack_from("<I", m.raw, 0x10)[0]
            _hash_len = struct.unpack_from("<I", m.raw, 0x44)[0]
            hash_bytes = bytes(m.raw[_hash_pos:_hash_pos + _hash_len])
            hash_size = _hash_len // 16
        else:
            hash_entries = [(0xFFFFFFFF, 0xFFFFFFFF, 0xFFFF, 0xFFFF, 0xFFFFFFFF)
                            for _ in range(hash_size)]
            for name, block_index in name_to_block.items():
                start = E.hash(name, "TABLE_OFFSET") & (hash_size - 1)
                ha, hb = E.hash(name, "HASH_A"), E.hash(name, "HASH_B")
                for step in range(hash_size):
                    slot = (start + step) % hash_size
                    if hash_entries[slot][4] == 0xFFFFFFFF:
                        hash_entries[slot] = (ha, hb, 0, 0, block_index)
                        break
                else:
                    raise ValueError("经典哈希表已满")
            hash_plain = b"".join(struct.pack("<IIHHI", *entry) for entry in hash_entries)
            hash_bytes = E.encrypt(hash_plain, E.hash("(hash table)", "TABLE"))
        block_plain = b"".join(struct.pack("<IIII", *block) for block in new_blocks)
        block_bytes = E.encrypt(block_plain, E.hash("(block table)", "TABLE"))

        new_het_pos = cursor
        raw.extend(het_bytes)
        cursor += len(het_bytes)
        new_bet_pos = cursor
        raw.extend(bet_bytes)
        cursor += len(bet_bytes)
        new_hash_pos = cursor
        raw.extend(hash_bytes)
        cursor += len(hash_bytes)
        new_block_pos = cursor
        raw.extend(block_bytes)
        archive_size = len(raw)

        struct.pack_into("<I", raw, 0x08, archive_size)
        struct.pack_into("<I", raw, 0x10, new_hash_pos)
        struct.pack_into("<I", raw, 0x14, new_block_pos)
        struct.pack_into("<I", raw, 0x18, hash_size)
        struct.pack_into("<I", raw, 0x1C, new_count)
        struct.pack_into("<I", raw, 0x34, new_bet_pos)
        struct.pack_into("<I", raw, 0x3C, new_het_pos)
        struct.pack_into("<I", raw, 0x5C, len(het_bytes))
        struct.pack_into("<I", raw, 0x64, len(bet_bytes))
        if len(raw) >= 0x50:
            struct.pack_into("<I", raw, 0x2C, archive_size)
            struct.pack_into("<I", raw, 0x44, len(hash_bytes))
            struct.pack_into("<I", raw, 0x4C, len(block_bytes))
        struct.pack_into("<16s", raw, 0x70, hashlib.md5(block_bytes).digest())
        struct.pack_into("<16s", raw, 0x80, hashlib.md5(hash_bytes).digest())
        struct.pack_into("<16s", raw, 0xA0, hashlib.md5(bet_bytes).digest())
        struct.pack_into("<16s", raw, 0xB0, hashlib.md5(het_bytes).digest())
        struct.pack_into("<16s", raw, 0xC0, hashlib.md5(bytes(raw[:0xC0])).digest())

        verified = {}

        def verify_output(temp_path: Path) -> None:
            check = MPQInPlace(str(temp_path))
            try:
                validate_attributes(check)
                validate_raw_md5(check)
                validate_tables(check)
                _validate_het(check)
                for member in self.members:
                    if member in deletions:
                        if check._find_named_block(member) is not None:
                            raise ValueError(f"删除后成员仍存在: {member}")
                        continue
                    if member in normalized or member == "(attributes)":
                        continue
                    if check.read_file(member) != self.read(member):
                        raise ValueError(f"重排后成员内容发生变化: {member}")
                summaries = []
                for member, data in {**normalized, **new_names}.items():
                    if check.read_file(member) != data:
                        raise ValueError("目标成员回读不一致")
                    summaries.append({"name": member, "size": len(data), "sha256": _sha(data)})
                verified.update({
                    "output": str(out),
                    "members": summaries,
                    "deleted": sorted(deletions),
                    "map_sha256": _sha(temp_path.read_bytes()),
                    "block_count": check.nblocks,
                })
            finally:
                file_obj = getattr(check.a, "file", None)
                if file_obj is not None and not file_obj.closed:
                    file_obj.close()

        self._atomic_write(out, bytes(raw), verify_output)
        return verified

    @staticmethod
    def _xml_set_bytes(data: bytes, tag: str, *, element_id: str | None = None,
                       index: str | None = None, attributes: dict[str, str] | None = None,
                       text: str | None = None, create: bool = False,
                       parent_tag: str | None = None, parent_id: str | None = None,
                       parent_index: str | None = None) -> bytes:
        root = ET.fromstring(data)
        matches = []
        for el in root.iter():
            if el.tag != tag:
                continue
            if element_id is not None and el.get("id") != element_id:
                continue
            if index is not None and el.get("index") != index:
                continue
            matches.append(el)
        if not matches:
            if not create:
                raise KeyError("没有匹配的 XML 元素")
            attrs = {}
            if element_id is not None:
                attrs["id"] = element_id
            if index is not None:
                attrs["index"] = index
            parent = root
            if parent_tag is not None:
                parents = []
                for candidate in root.iter():
                    if candidate.tag != parent_tag:
                        continue
                    if parent_id is not None and candidate.get("id") != parent_id:
                        continue
                    if parent_index is not None and candidate.get("index") != parent_index:
                        continue
                    parents.append(candidate)
                if len(parents) != 1:
                    raise ValueError(f"父元素应匹配 1 个，实际 {len(parents)} 个")
                parent = parents[0]
            el = ET.SubElement(parent, tag, attrs)
            matches = [el]
        if len(matches) != 1:
            raise ValueError(f"匹配到 {len(matches)} 个元素，请缩小选择范围")
        el = matches[0]
        if attributes:
            el.attrib.update(attributes)
        if text is not None:
            el.text = text
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    @staticmethod
    def _xml_remove_bytes(data: bytes, tag: str, *, element_id: str | None = None,
                          index: str | None = None) -> bytes:
        root = ET.fromstring(data)
        matches = []
        parents = []
        for parent in root.iter():
            for child in list(parent):
                if child.tag != tag:
                    continue
                if element_id is not None and child.get("id") != element_id:
                    continue
                if index is not None and child.get("index") != index:
                    continue
                matches.append(child)
                parents.append(parent)
        if len(matches) != 1:
            raise ValueError(f"应匹配 1 个元素，实际 {len(matches)} 个")
        parents[0].remove(matches[0])
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    def apply_plan(self, plan: dict, out_path: str | os.PathLike[str], *,
                   dry_run: bool = False) -> dict:
        operations = plan.get("operations")
        if not isinstance(operations, list) or not operations:
            raise ValueError("plan.operations 必须是非空数组")
        staged: dict[str, bytes] = {}
        additions: dict[str, bytes] = {}
        deletions: set[str] = set()
        semantic_ids = []
        for number, op in enumerate(operations, 1):
            if not isinstance(op, dict):
                raise ValueError(f"操作 {number} 不是对象")
            kind = op.get("op")
            if kind in ("place_object", "place_start_location", "create_region",
                        "remove_object", "remove_region", "add_dependency", "remove_dependency",
                        "clone_record", "remove_record"):
                if kind in ("clone_record", "remove_record"):
                    default_member = r"Base.SC2Data\GameData\UnitData.xml"
                elif kind in ("create_region", "remove_region"):
                    default_member = "Regions"
                elif kind in ("add_dependency", "remove_dependency"):
                    default_member = "DocumentInfo"
                else:
                    default_member = "Objects"
                member = normalize_member(str(op.get("member") or default_member))
                if member in deletions:
                    raise ValueError(f"操作 {number} 不能编辑已删除成员: {member}")
                if member in staged:
                    current = staged[member]
                    is_new = False
                elif member in additions:
                    current = additions[member]
                    is_new = True
                else:
                    try:
                        current = self.read(member)
                        is_new = False
                    except KeyError:
                        if member == "Regions":
                            current = b"<Regions />"
                        elif member == "DocumentInfo":
                            current = b"<DocInfo />"
                        else:
                            current = b'<PlacedObjects Version="27" />'
                        is_new = True
                if kind == "clone_record":
                    source_id = str(op.get("source_id", ""))
                    record_id = str(op.get("new_id", ""))
                    current = self._clone_catalog_record_bytes(
                        current, source_id, record_id, op.get("parent_id"))
                    semantic_ids.append({"kind": "record_cloned", "id": record_id})
                elif kind == "remove_record":
                    record_id = str(op.get("id", ""))
                    current = self._remove_catalog_record_bytes(current, record_id)
                    semantic_ids.append({"kind": "record_removed", "id": record_id})
                elif kind == "add_dependency":
                    dependency = str(op.get("dependency", ""))
                    current = self._add_dependency_bytes(current, dependency)
                    if "DocumentHeader" in deletions:
                        raise ValueError(f"操作 {number} 不能修改已删除的 DocumentHeader")
                    header = staged.get("DocumentHeader", self.read("DocumentHeader"))
                    staged["DocumentHeader"] = self._add_dependency_header_bytes(header, dependency)
                    semantic_ids.append({"kind": "dependency_added", "id": dependency})
                elif kind == "remove_dependency":
                    dependency = str(op.get("dependency", ""))
                    current = self._remove_dependency_bytes(current, dependency)
                    if "DocumentHeader" in deletions:
                        raise ValueError(f"操作 {number} 不能修改已删除的 DocumentHeader")
                    header = staged.get("DocumentHeader", self.read("DocumentHeader"))
                    staged["DocumentHeader"] = self._remove_dependency_header_bytes(header, dependency)
                    semantic_ids.append({"kind": "dependency_removed", "id": dependency})
                elif kind == "remove_object":
                    element_id = str(op.get("id", ""))
                    current = self._remove_object_bytes(current, element_id)
                    semantic_ids.append({"kind": "object_removed", "id": element_id})
                elif kind == "remove_region":
                    element_id = str(op.get("id", ""))
                    current = self._remove_region_bytes(current, element_id)
                    semantic_ids.append({"kind": "region_removed", "id": element_id})
                elif kind == "create_region":
                    current, element_id = self._create_region_bytes(
                        current, str(op.get("name", "")), str(op.get("center", "")),
                        str(op.get("radius", "")), op.get("id"))
                    semantic_ids.append({"kind": "region", "id": element_id})
                else:
                    object_kind = "ObjectPoint" if kind == "place_start_location" else str(op.get("kind", ""))
                    object_type = "StartLoc" if kind == "place_start_location" else str(op.get("type", ""))
                    current, element_id = self._place_object_bytes(
                        current, object_kind, object_type, str(op.get("position", "")),
                        op.get("id"), op.get("rotation"), op.get("scale"),
                        op.get("player"), op.get("flags"))
                    semantic_ids.append({"kind": "object", "id": element_id})
                if is_new:
                    additions[member] = current
                else:
                    staged[member] = current
                continue
            member = normalize_member(str(op.get("member", "")))
            if not member:
                raise ValueError(f"操作 {number} 缺少 member")
            if kind == "remove":
                deletions.add(member)
                continue
            if kind == "add":
                if member in additions:
                    raise ValueError(f"操作 {number} 重复新增成员: {member}")
                if member in deletions:
                    raise ValueError(f"操作 {number} 不能新增已删除成员: {member}")
                if "data_base64" in op:
                    additions[member] = base64.b64decode(op["data_base64"], validate=True)
                elif "text" in op:
                    additions[member] = str(op["text"]).encode("utf-8")
                else:
                    raise ValueError(f"操作 {number} 需要 data_base64 或 text")
                continue
            if member in additions:
                raise ValueError(f"新增成员不能再次编辑: {member}")
            current = staged.get(member)
            if current is None:
                current = self.read(member)
            if kind == "replace":
                if "data_base64" in op:
                    current = base64.b64decode(op["data_base64"], validate=True)
                elif "text" in op:
                    current = str(op["text"]).encode("utf-8")
                else:
                    raise ValueError(f"操作 {number} 需要 data_base64 或 text")
            elif kind == "xml_set":
                parent = op.get("parent") or {}
                current = self._xml_set_bytes(
                    current, str(op["tag"]), element_id=op.get("id"), index=op.get("index"),
                    attributes=op.get("attr") or op.get("attributes"), text=op.get("text"),
                    create=bool(op.get("create", False)), parent_tag=parent.get("tag"),
                    parent_id=parent.get("id"), parent_index=parent.get("index"))
            elif kind == "xml_remove":
                current = self._xml_remove_bytes(
                    current, str(op["tag"]), element_id=op.get("id"), index=op.get("index"))
            else:
                raise ValueError(f"操作 {number} 不支持: {kind}")
            staged[member] = current
        if "Objects" in staged:
            self._validate_objects_document(staged["Objects"])
        if "Regions" in staged:
            self._validate_regions_document(staged["Regions"])
        if "Regions" in additions:
            self._validate_regions_document(additions["Regions"])
        if "DocumentInfo" in staged:
            self._validate_document_info_document(staged["DocumentInfo"])
        if "DocumentInfo" in additions:
            self._validate_document_info_document(additions["DocumentInfo"])
        unit_member = r"Base.SC2Data\GameData\UnitData.xml"
        for catalog_data in (staged.get(unit_member), additions.get(unit_member)):
            if catalog_data is not None:
                self._validate_unit_data_document(catalog_data)
        ability_member = r"Base.SC2Data\GameData\AbilData.xml"
        for catalog_data in (staged.get(ability_member), additions.get(ability_member)):
            if catalog_data is not None:
                self._validate_ability_data_document(catalog_data)
        includes_member = r"Base.SC2Data\GameData.xml"
        for includes_data in (staged.get(includes_member), additions.get(includes_member)):
            if includes_data is not None:
                self._validate_gamedata_includes_document(includes_data)
        for filename in ("ButtonData.xml", "EffectData.xml", "BehaviorData.xml", "ActorData.xml"):
            member = r"Base.SC2Data\GameData" + "\\" + filename
            for catalog_data in (staged.get(member), additions.get(member)):
                if catalog_data is not None:
                    self._validate_catalog_document(catalog_data, filename)
        for trigger_data in (staged.get("Triggers"), additions.get("Triggers")):
            if trigger_data is not None:
                self._validate_trigger_document(trigger_data)
        if dry_run:
            return {
                "dry_run": True,
                "operation_count": len(operations),
                "members": [{"name": name, "action": "replace", "size": len(data),
                             "sha256": _sha(data)} for name, data in sorted(staged.items())]
                + [{"name": name, "action": "add", "size": len(data),
                    "sha256": _sha(data)} for name, data in sorted(additions.items())]
                + [{"name": name, "action": "delete"} for name in sorted(deletions)],
                "semantic_ids": semantic_ids,
            }
        result = self._replace_many(staged, out_path, additions, deletions)
        result["operation_count"] = len(operations)
        derived_members = {"Triggers", r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"}
        if derived_members.intersection(set(staged) | set(additions) | deletions):
            result["requires_editor_regeneration"] = ["MapScript.galaxy"]
        if semantic_ids:
            result["semantic_ids"] = semantic_ids
        return result

    def regions_list(self) -> dict:
        try:
            data = self.read("Regions")
        except KeyError:
            return {"regions": []}
        root = ET.fromstring(data)
        if root.tag != "Regions":
            raise ValueError("Regions 根元素不是 Regions")
        regions = []
        for region in root.findall("region"):
            name = region.find("name")
            shape = region.find("shape")
            regions.append({
                "id": region.get("id"),
                "name": name.get("value") if name is not None else None,
                "shape": shape.get("type") if shape is not None else None,
                "values": {child.tag: child.get("value") for child in shape} if shape is not None else {},
            })
        return {"regions": regions}

    def create_region(self, name: str, center: str, radius: str,
                      out_path: str | os.PathLike[str], *, region_id: str | None = None) -> dict:
        try:
            data = self.read("Regions")
            is_new = False
        except KeyError:
            data = b"<Regions />"
            is_new = True
        encoded, region_id = self._create_region_bytes(data, name, center, radius, region_id)
        result = self.add_file("Regions", encoded, out_path) if is_new else self.replace("Regions", encoded, out_path)
        result["region_id"] = region_id
        return result

    def remove_region(self, region_id: str, out_path: str | os.PathLike[str]) -> dict:
        data = self._remove_region_bytes(self.read("Regions"), region_id)
        result = self.replace("Regions", data, out_path)
        result["region_id"] = str(region_id)
        return result

    def objects_list(self) -> dict:
        root = ET.fromstring(self.read("Objects"))
        if root.tag != "PlacedObjects":
            raise ValueError("Objects 根元素不是 PlacedObjects")
        objects = []
        for element in root:
            if element.tag not in ("ObjectUnit", "ObjectDoodad", "ObjectPoint"):
                continue
            objects.append({
                "kind": element.tag,
                "id": element.get("Id"),
                "type": element.get("Type") or element.get("UnitType"),
                "position": element.get("Position"),
                "rotation": element.get("Rotation"),
                "scale": element.get("Scale"),
                "player": element.get("Player"),
                "flags": [dict(flag.attrib) for flag in element.findall("Flag")],
            })
        return {"version": root.get("Version"), "objects": objects}

    def place_object(self, kind: str, object_type: str, position: str,
                     out_path: str | os.PathLike[str], *, object_id: str | None = None,
                     rotation: str | None = None, scale: str | None = None,
                     player: int | None = None,
                     flags: list[dict[str, str]] | None = None) -> dict:
        data, object_id = self._place_object_bytes(
            self.read("Objects"), kind, object_type, position, object_id,
            rotation, scale, player, flags)
        result = self.replace("Objects", data, out_path)
        result["object_id"] = object_id
        return result

    def place_start_location(self, position: str, out_path: str | os.PathLike[str], *,
                             object_id: str | None = None) -> dict:
        return self.place_object("ObjectPoint", "StartLoc", position, out_path,
                                 object_id=object_id)

    def move_object(self, object_id: str, position: str | None,
                    out_path: str | os.PathLike[str], *, rotation: str | None = None,
                    scale: str | None = None, player: int | None = None) -> dict:
        """移动/旋转/缩放/改所属玩家的已放置对象（保持对象 Id）。"""
        root = ET.fromstring(self.read("Objects"))
        if root.tag != "PlacedObjects":
            raise ValueError("Objects 根元素不是 PlacedObjects")
        target = next((element for element in root
                       if element.tag in ("ObjectUnit", "ObjectDoodad", "ObjectPoint")
                       and element.get("Id") == str(object_id)), None)
        if target is None:
            raise KeyError(f"对象不存在: {object_id}")
        if position is not None:
            try:
                parts = [float(value) for value in str(position).split(",")]
            except ValueError:
                raise ValueError("position 必须是 x,y,z 三个数值")
            if len(parts) != 3:
                raise ValueError("position 必须是 x,y,z 三个数值")
            target.set("Position", str(position))
        if rotation is not None:
            float(rotation)
            target.set("Rotation", str(rotation))
        if scale is not None:
            parts = [float(value) for value in str(scale).split(",")]
            if len(parts) != 3:
                raise ValueError("scale 必须是 x,y,z 三个数值")
            target.set("Scale", str(scale))
        if player is not None:
            if target.tag != "ObjectUnit":
                raise ValueError("只有 ObjectUnit 支持 player")
            if not 0 <= int(player) <= 15:
                raise ValueError("player 必须在 0..15 之间")
            target.set("Player", str(int(player)))
        data = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
        result = self.replace("Objects", data, out_path)
        result["object_id"] = str(object_id)
        return result

    def remove_object(self, object_id: str, out_path: str | os.PathLike[str]) -> dict:
        data = self._remove_object_bytes(self.read("Objects"), object_id)
        result = self.replace("Objects", data, out_path)
        result["object_id"] = str(object_id)
        return result

    @staticmethod
    def _preload_root(data: bytes) -> ET.Element:
        root = ET.fromstring(data)
        if root.tag != "Preload":
            raise ValueError("Preload.xml 根元素不是 Preload")
        return root

    def preload_list(self) -> dict:
        root = self._preload_root(self.read("Preload.xml"))
        return {"entries": [{"kind": element.tag, "id": element.get("id")} for element in root]}

    def add_preload(self, kind: str, resource_id: str,
                    out_path: str | os.PathLike[str]) -> dict:
        if kind not in ("Actor", "Terrain", "Unit"):
            raise ValueError("Preload kind 必须为 Actor/Terrain/Unit")
        if not resource_id:
            raise ValueError("Preload id 不能为空")
        root = self._preload_root(self.read("Preload.xml"))
        if any(element.tag == kind and element.get("id") == str(resource_id) for element in root):
            raise ValueError(f"Preload 项已存在: {kind}/{resource_id}")
        ET.SubElement(root, kind, {"id": str(resource_id)})
        data = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
        result = self.replace("Preload.xml", data, out_path)
        result["kind"] = kind
        result["resource_id"] = str(resource_id)
        return result

    def remove_preload(self, kind: str, resource_id: str,
                       out_path: str | os.PathLike[str]) -> dict:
        root = self._preload_root(self.read("Preload.xml"))
        target = next((element for element in root
                       if element.tag == kind and element.get("id") == str(resource_id)), None)
        if target is None:
            raise KeyError(f"Preload 项不存在: {kind}/{resource_id}")
        root.remove(target)
        data = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
        result = self.replace("Preload.xml", data, out_path)
        result["kind"] = kind
        result["resource_id"] = str(resource_id)
        return result

    @staticmethod
    def _catalog_root(data: bytes) -> ET.Element:
        root = ET.fromstring(data)
        if root.tag != "Catalog":
            raise ValueError("Catalog XML 根元素不是 Catalog")
        return root

    @staticmethod
    def _clone_catalog_record_bytes(data: bytes, source_id: str, new_id: str,
                                    parent_id: str | None = None) -> bytes:
        root = ET.fromstring(data)
        if root.tag != "Catalog":
            raise ValueError("Catalog XML 根元素不是 Catalog")
        if any(element.get("id") == str(new_id) for element in root):
            raise ValueError(f"Catalog ID 已存在: {new_id}")
        source = next((element for element in root if element.get("id") == str(source_id)), None)
        if source is None:
            raise KeyError(f"Catalog ID 不存在: {source_id}")
        cloned = copy.deepcopy(source)
        cloned.set("id", str(new_id))
        if parent_id is not None:
            cloned.set("parent", str(parent_id))
        root.append(cloned)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    @staticmethod
    def _remove_catalog_record_bytes(data: bytes, record_id: str) -> bytes:
        root = ET.fromstring(data)
        if root.tag != "Catalog":
            raise ValueError("Catalog XML 根元素不是 Catalog")
        target = next((element for element in root if element.get("id") == str(record_id)), None)
        if target is None:
            raise KeyError(f"Catalog ID 不存在: {record_id}")
        root.remove(target)
        return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"

    def catalog_list(self, member: str = r"Base.SC2Data\GameData\UnitData.xml") -> dict:
        root = self._catalog_root(self.read(member))
        records = [{"tag": element.tag, "id": element.get("id"), "parent": element.get("parent")}
                   for element in root if element.get("id") is not None]
        return {"member": normalize_member(member), "records": records}

    def clone_catalog_record(self, source_id: str, new_id: str,
                             out_path: str | os.PathLike[str], *,
                             member: str = r"Base.SC2Data\GameData\UnitData.xml",
                             parent_id: str | None = None) -> dict:
        data = self._clone_catalog_record_bytes(self.read(member), source_id, new_id, parent_id)
        result = self.replace(member, data, out_path)
        result["source_id"] = str(source_id)
        result["record_id"] = str(new_id)
        return result

    def remove_catalog_record(self, record_id: str, out_path: str | os.PathLike[str], *,
                              member: str = r"Base.SC2Data\GameData\UnitData.xml") -> dict:
        data = self._remove_catalog_record_bytes(self.read(member), record_id)
        result = self.replace(member, data, out_path)
        result["record_id"] = str(record_id)
        return result

    @staticmethod
    def _trigger_names_from_bytes(raw: bytes) -> dict[str, str]:
        names = {}
        for line in raw.decode("utf-8-sig", "replace").splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            names[key] = value
        return names

    def _trigger_names(self) -> dict[str, str]:
        try:
            raw = self.read(r"enUS.SC2Data\LocalizedData\TriggerStrings.txt")
        except KeyError:
            return {}
        return self._trigger_names_from_bytes(raw)

    def set_trigger_name(self, trigger_id: str, name: str,
                         out_path: str | os.PathLike[str]) -> dict:
        member = r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"
        raw = self.read(member)
        has_bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig", "replace")
        newline = "\r\n" if "\r\n" in text else "\n"
        lines = text.splitlines()
        key = f"Trigger/Name/{trigger_id}"
        for index, line in enumerate(lines):
            if line.split("=", 1)[0] == key:
                lines[index] = key + "=" + str(name)
                break
        else:
            lines.append(key + "=" + str(name))
        encoded = (newline.join(lines) + newline).encode("utf-8")
        if has_bom:
            encoded = b"\xef\xbb\xbf" + encoded
        result = self.replace(member, encoded, out_path)
        result["trigger_id"] = str(trigger_id)
        result["name"] = str(name)
        result["requires_editor_regeneration"] = ["MapScript.galaxy"]
        return result

    def _mapscript_call_names(self, root: ET.Element) -> dict[str, str]:
        try:
            script = self.read("MapScript.galaxy").decode("utf-8", "replace")
        except KeyError:
            return {}
        if "Generated Map Script" not in script[:512]:
            return {}
        names = self._trigger_names()
        inferred = {}
        for trigger in root.findall("Element"):
            if trigger.get("Type") != "Trigger":
                continue
            name = names.get(f"Trigger/Name/{trigger.get('Id')}")
            if not name:
                continue
            symbol = "gt_" + re.sub(r"[^0-9A-Za-z_]", "", name)
            if not symbol[3:]:
                continue
            func_match = re.search(
                rf"bool\s+{re.escape(symbol)}_Func\s*\([^)]*\)\s*\{{(.*?)\n\}}",
                script, re.S)
            init_match = re.search(
                rf"void\s+{re.escape(symbol)}_Init\s*\(\)\s*\{{(.*?)\n\}}",
                script, re.S)
            if func_match is None or init_match is None:
                continue
            actions = re.findall(r"^\s*([A-Za-z_]\w*)\s*\([^;]*\);\s*$",
                                 func_match.group(1), re.M)
            events = re.findall(r"^\s*([A-Za-z_]\w*)\s*\([^;]*\);\s*$",
                                init_match.group(1), re.M)
            if events and events[0] == "TriggerCreate":
                events = events[1:]
            event_ids = [ref.get("Id") for ref in trigger.findall("Event")]
            action_ids = [ref.get("Id") for ref in trigger.findall("Action")]
            if len(events) != len(event_ids) or len(actions) != len(action_ids):
                continue
            inferred.update(zip(event_ids, events))
            inferred.update(zip(action_ids, actions))
        return inferred

    def trigger_search(self, query: str, *, regex: bool = False,
                       limit: int = 100) -> dict:
        """在 Triggers/TriggerStrings/MapScript 中做文本搜索（默认字面量）。"""
        if not str(query):
            raise ValueError("query 不能为空")
        if limit < 1 or limit > 1000:
            raise ValueError("limit 必须在 1..1000")
        try:
            pattern = re.compile(query if regex else re.escape(query), re.IGNORECASE)
        except re.error as exc:
            raise ValueError("正则无效: %s" % exc) from exc
        members = [
            "Triggers",
            "MapScript.galaxy",
            r"enUS.SC2Data\LocalizedData\TriggerStrings.txt",
            r"enUS.SC2Data\LocalizedData\GameStrings.txt",
        ]
        matches = []
        for member in members:
            data = self.read(member)
            if data is None:
                continue
            for lineno, line in enumerate(data.decode("utf-8-sig", "replace").splitlines(), 1):
                if pattern.search(line):
                    item = {"member": member, "line": lineno, "text": line[:500]}
                    trigger_id = re.search(r"Trigger/Name/([0-9A-Za-z_]+)", line)
                    if trigger_id:
                        item["trigger_id"] = trigger_id.group(1)
                    matches.append(item)
                    if len(matches) >= limit:
                        return {"query": str(query), "regex": regex,
                                "matches": matches, "truncated": True}
        return {"query": str(query), "regex": regex,
                "matches": matches, "truncated": False}

    def trigger_list(self) -> dict:
        names = self._trigger_names()
        root = ET.fromstring(self.read("Triggers"))
        inferred_names = self._mapscript_call_names(root)
        if root.tag != "TriggerData":
            raise ValueError("Triggers 根元素不是 TriggerData")
        triggers = []
        calls = []
        functions = []
        variables = []
        parameters = {}
        element_map = {(el.get("Type"), el.get("Id")): el for el in root.findall("Element")}
        for el in root.findall("Element"):
            if el.get("Type") == "FunctionDef":
                parameter_defs = []
                for ref in el.findall("Parameter"):
                    definition = element_map.get(("ParamDef", ref.get("Id")))
                    parameter_type = definition.find("ParameterType/Type") if definition is not None else None
                    parameter_defs.append({
                        "id": ref.get("Id"),
                        "name": definition.findtext("Identifier") if definition is not None else None,
                        "type": parameter_type.get("Value") if parameter_type is not None else None,
                    })
                return_type = el.find("ReturnType/Type")
                functions.append({
                    "id": el.get("Id"),
                    "name": names.get(f"FunctionDef/Name/{el.get('Id')}")
                           or el.findtext("Identifier"),
                    "kind": "Action" if el.find("FlagAction") is not None else "Function",
                    "return_type": return_type.get("Value") if return_type is not None else "void",
                    "parameters": parameter_defs,
                    "body": [ref.get("Id") for ref in el.findall("FunctionCall")],
                })
            elif el.get("Type") == "Variable":
                variable_type = el.find("VariableType/Type")
                initial_ref = el.find("Value[@Type='Param']")
                initial_element = next(
                    (item for item in root.findall("Element")
                     if initial_ref is not None and item.get("Id") == initial_ref.get("Id")),
                    None)
                initial = None
                if initial_element is not None:
                    value_type = initial_element.find("ValueType")
                    initial = {
                        "id": initial_element.get("Id"),
                        "value": initial_element.findtext("Value"),
                        "value_type": value_type.get("Type") if value_type is not None else None,
                    }
                variables.append({
                    "id": el.get("Id"),
                    "name": names.get(f"Variable/Name/{el.get('Id')}")
                           or el.findtext("Identifier"),
                    "type": variable_type.get("Value") if variable_type is not None else None,
                    "initial": initial,
                })
            elif el.get("Type") == "Param":
                definition = el.find("ParameterDef")
                value_type = el.find("ValueType")
                value_id = el.find("ValueId")
                parameters[el.get("Id")] = {
                    "id": el.get("Id"),
                    "library": definition.get("Library") if definition is not None else None,
                    "parameter_id": definition.get("Id") if definition is not None else None,
                    "value": el.findtext("Value"),
                    "value_id": value_id.get("Id") if value_id is not None else None,
                    "value_type": value_type.get("Type") if value_type is not None else None,
                }
        for el in root.findall("Element"):
            if el.get("Type") == "Trigger":
                triggers.append({
                    "id": el.get("Id"),
                    "name": names.get(f"Trigger/Name/{el.get('Id')}"),
                    "events": [x.get("Id") for x in el.findall("Event")],
                    "conditions": [x.get("Id") for x in el.findall("Condition")],
                    "actions": [x.get("Id") for x in el.findall("Action")],
                })
            elif el.get("Type") == "FunctionCall":
                function = el.find("FunctionDef")
                parameter_ids = [x.get("Id") for x in el.findall("Parameter")]
                library = function.get("Library") if function is not None else None
                function_id = function.get("Id") if function is not None else None
                spec = _native_spec(library, function_id)
                native_name = spec["name"] if spec else None
                calls.append({
                    "id": el.get("Id"),
                    "name": names.get(f"FunctionCall/Name/{el.get('Id')}")
                           or inferred_names.get(el.get("Id")) or native_name,
                    "name_source": "trigger_strings"
                                   if names.get(f"FunctionCall/Name/{el.get('Id')}")
                                   else "mapscript" if inferred_names.get(el.get("Id"))
                                   else "native_api" if native_name else None,
                    "library": library,
                    "function_id": function_id,
                    "parameters": [parameters.get(parameter_id, {"id": parameter_id, "missing": True})
                                   for parameter_id in parameter_ids],
                    "children_xml": "".join(ET.tostring(child, encoding="unicode")
                                            for child in el if child.tag != "FunctionDef"),
                })
        native_functions = {}
        for call in calls:
            key = (call["library"], call["function_id"])
            if key not in native_functions or (not native_functions[key]["name"] and call["name"]):
                native_functions[key] = {
                    "library": call["library"],
                    "function_id": call["function_id"],
                    "name": call["name"],
                    "name_source": call["name_source"],
                }
        return {
            "triggers": triggers,
            "calls": calls,
            "native_functions": list(native_functions.values()),
            "functions": functions,
            "variables": variables,
            "parameters": list(parameters.values()),
        }

    def _render_mapscript(self, trigger_data: bytes, *,
                          trigger_strings: bytes | None = None,
                          function_names: dict[str, str] | None = None,
                          map_name: str | None = None,
                          library_inits: dict[str, str] | None = None,
                          library_includes: dict[str, str] | None = None):
        if trigger_strings is None:
            trigger_strings = self.read(r"enUS.SC2Data\LocalizedData\TriggerStrings.txt")
        current = self.read("MapScript.galaxy").decode("utf-8", "replace")
        if "Generated Map Script" not in current[:512]:
            raise ValueError("拒绝覆盖自定义 MapScript.galaxy")
        inferred = {
            f"{item['library']}:{item['function_id']}": item["name"]
            for item in self.trigger_list()["native_functions"] if item["name"]
        }
        for call in ET.fromstring(trigger_data).findall("Element"):
            if call.get("Type") != "FunctionCall":
                continue
            definition = call.find("FunctionDef")
            if definition is None:
                continue
            spec = _native_spec(definition.get("Library"), definition.get("Id"))
            if spec:
                inferred[f"{definition.get('Library')}:{definition.get('Id')}"] = spec["name"]
        inferred.update(function_names or {})
        function_specs = {}
        for key in inferred:
            library, function_id = key.split(":", 1)
            spec = _native_spec(library, function_id)
            if spec:
                function_specs[key] = spec
        if map_name is None:
            match = re.search(r"^// Name:\s+(.+)$", current, re.M)
            map_name = match.group(1).strip() if match else "Just Another StarCraft II Map"
        inits = {"Ntve": "libNtve_InitLib"}
        inits.update(library_inits or {})
        includes = {"Ntve": 'include "TriggerLibs/NativeLib"'}
        includes.update(library_includes or {})
        generated = generate_mapscript(
            trigger_data, trigger_strings, function_names=inferred,
            function_specs=function_specs, preset_values=_ntve_presets(),
            map_name=map_name, library_inits=inits, library_includes=includes)
        status = self._mapscript_status(trigger_data, trigger_strings, generated)
        if status["status"] != "ok":
            raise ValueError(f"生成的 MapScript 未通过一致性检查: {status}")
        return generated, inferred, inits, includes

    def regenerate_mapscript(self, out_path: str | os.PathLike[str], *,
                             function_names: dict[str, str] | None = None,
                             map_name: str | None = None,
                             library_inits: dict[str, str] | None = None,
                             library_includes: dict[str, str] | None = None) -> dict:
        generated, inferred, inits, includes = self._render_mapscript(
            self.read("Triggers"), function_names=function_names, map_name=map_name,
            library_inits=library_inits, library_includes=library_includes)
        result = self.replace("MapScript.galaxy", generated, out_path)
        result["mapscript_regenerated"] = True
        result["function_names"] = dict(sorted(inferred.items()))
        result["library_inits"] = dict(sorted(inits.items()))
        result["library_includes"] = dict(sorted(includes.items()))
        return result

    def set_player_race(self, player: int, race: str, out_path: str | os.PathLike[str]) -> dict:
        if isinstance(player, bool) or not isinstance(player, int) or not 0 <= player <= 15:
            raise ValueError("player 必须是 0..15 的整数")
        allowed = {"Neutral", "Protoss", "Terran", "Zerg"}
        if race not in allowed:
            raise ValueError("race 必须是 Neutral/Protoss/Terran/Zerg")
        script = self.read("MapScript.galaxy").decode("utf-8")
        call = f'PlayerSetRace({player}, "{race}");'
        pattern = rf'PlayerSetRace\(\s*{player}\s*,\s*"(?:Neutral|Protoss|Terran|Zerg)"\s*\)\s*;'
        if re.search(pattern, script):
            script = re.sub(pattern, call, script, count=1)
        else:
            anchor = re.search(r'(void\s+InitMap\s*\(\s*\)\s*\{\s*InitLibs\(\s*\)\s*;)', script)
            if anchor is None:
                raise ValueError("MapScript 缺少 InitMap/InitLibs 锚点")
            script = script[:anchor.end()] + "\n    " + call + script[anchor.end():]
        result = self.replace("MapScript.galaxy", script, out_path)
        result["player"] = player
        result["race"] = race
        return result

    def configure_unit_production(self, producer_id: str, ability_id: str,
                                  base_unit_id: str, new_unit_id: str,
                                  out_path: str | os.PathLike[str], *,
                                  train_index: str = "Train4",
                                  minerals: int = 0, vespene: int = 0,
                                  power_position: str | None = None,
                                  player: int = 1,
                                  keep_alive_player: int | None = 3,
                                  issue_train_order: bool = False,
                                  select_producer: bool = False) -> dict:
        if any(not value for value in (producer_id, ability_id, base_unit_id, new_unit_id)):
            raise ValueError("生产链 ID 不能为空")
        if new_unit_id == base_unit_id:
            raise ValueError("新单位必须使用独立 ID")
        if any(isinstance(value, bool) or not isinstance(value, int) or value < 0
               for value in (minerals, vespene)):
            raise ValueError("minerals 与 vespene 必须是非负整数")
        unit_member = r"Base.SC2Data\GameData\UnitData.xml"
        ability_member = r"Base.SC2Data\GameData\AbilData.xml"
        unit_root = ET.fromstring(self.read(unit_member))
        if not any(item.get("id") == producer_id for item in unit_root.findall("CUnit")):
            raise KeyError(f"生产建筑 CUnit 不存在: {producer_id}")
        unit = next((item for item in unit_root.findall("CUnit")
                     if item.get("id") == new_unit_id), None)
        if unit is None:
            unit = ET.SubElement(unit_root, "CUnit", {"id": new_unit_id,
                                                       "parent": base_unit_id})
        for resource, value in (("Minerals", minerals), ("Vespene", vespene)):
            cost = next((item for item in unit.findall("CostResource")
                         if item.get("index") == resource), None)
            if cost is None:
                cost = ET.SubElement(unit, "CostResource", {"index": resource})
            cost.set("value", str(value))
        try:
            ability_root = ET.fromstring(self.read(ability_member))
            additions = {}
        except KeyError:
            ability_root = ET.Element("Catalog")
            additions = {ability_member: b""}
        ability = next((item for item in ability_root.findall("CAbilTrain")
                        if item.get("id") == ability_id), None)
        if ability is None:
            ability = ET.SubElement(ability_root, "CAbilTrain", {"id": ability_id})
        info = next((item for item in ability.findall("InfoArray")
                     if item.get("index") == train_index), None)
        if info is None:
            info = ET.SubElement(ability, "InfoArray", {"index": train_index})
        info.attrib.pop("Unit", None)
        produced_unit = next((item for item in info.findall("Unit")
                              if item.get("index") == "0"), None)
        if produced_unit is None:
            produced_unit = ET.SubElement(info, "Unit", {"index": "0"})
        produced_unit.set("value", new_unit_id)
        if isinstance(player, bool) or not isinstance(player, int) or not 0 <= player <= 15:
            raise ValueError("player 必须是 0..15 的整数")
        power_point = None
        selected_facility = None
        facility_point = None
        if power_position is not None:
            try:
                values = [float(value) for value in power_position.split(",")]
            except ValueError as exc:
                raise ValueError("power_position 必须是 x,y[,z]") from exc
            if len(values) not in (2, 3):
                raise ValueError("power_position 必须是 x,y[,z]")
            facilities = [item for item in self.objects_list()["objects"]
                          if item["kind"] == "ObjectUnit" and item["type"] == producer_id
                          and item.get("player") == str(player)]
            if not facilities:
                raise ValueError(f"玩家 {player} 没有 {producer_id}")
            distances = []
            for facility in facilities:
                source = [float(value) for value in facility["position"].split(",")]
                distance = sum((values[index] - source[index]) ** 2
                               for index in range(2)) ** 0.5
                distances.append((distance, facility, source))
            distance, selected_facility, source = min(distances, key=lambda item: item[0])
            if distance > 5.5:
                raise ValueError("power_position 超过 Pylon 5.5 供能半径")
            power_point = f"Point({values[0]:g}, {values[1]:g})"
            facility_point = f"Point({source[0]:g}, {source[1]:g})"
        if (issue_train_order or select_producer) and selected_facility is None:
            raise ValueError("自动下单或选中生产建筑需要同时提供 power_position")
        replacements = {
            unit_member: ET.tostring(unit_root, encoding="utf-8", xml_declaration=True) + b"\n",
        }
        if power_point is not None:
            script = self.read("MapScript.galaxy").decode("utf-8")
            script_additions = []
            if keep_alive_player is not None:
                if isinstance(keep_alive_player, bool) or not isinstance(keep_alive_player, int) \
                        or not 0 <= keep_alive_player <= 15:
                    raise ValueError("keep_alive_player 必须是 0..15 的整数或 None")
                script_additions.append(f'    UnitCreate(1, "Zergling", 0, {keep_alive_player}, '
                                        f'Point(80, 80), 0);\n')
            script_additions.append(f'    UnitCreate(1, "Pylon", 0, {player}, {power_point}, 0);\n')
            if selected_facility is not None and (issue_train_order or select_producer):
                declaration = "void InitMap () {\n"
                if declaration not in script:
                    raise ValueError("MapScript 缺少 InitMap 声明")
                script = script.replace(
                    declaration,
                    declaration + "    unitgroup agentFacilityGroup;\n    unit agentFacility;\n"
                    + ("    abilcmd agentTrainCmd;\n    order agentTrainOrder;\n"
                       if issue_train_order else ""), 1)
                script_additions.append(
                    f'    agentFacilityGroup = UnitCreate(1, "{producer_id}", 0, {player}, '
                    f'{facility_point}, 0);\n')
                script_additions.append("    agentFacility = UnitGroupUnit(agentFacilityGroup, 1);\n")
                if issue_train_order:
                    script_additions.append("    Wait(1.0, c_timeReal);\n")
                    script_additions.append(
                        f'    agentTrainCmd = StringToAbilCmd("{ability_id},{train_index}");\n')
                    script_additions.append(
                        "    agentTrainOrder = Order(agentTrainCmd);\n")
                    script_additions.append(
                        "    UnitIssueOrder(agentFacility, agentTrainOrder, 0);\n")
                if select_producer:
                    script_additions.append(f"    UnitSelect(agentFacility, {player}, true);\n")
                objects_root = ET.fromstring(self.read("Objects"))
                for element in list(objects_root):
                    if element.tag == "ObjectUnit" and element.get("Id") == selected_facility["id"]:
                        objects_root.remove(element)
                        break
                replacements["Objects"] = ET.tostring(
                    objects_root, encoding="utf-8", xml_declaration=True) + b"\n"
            anchor = "    MeleeInitOptions();\n"
            if anchor not in script:
                raise ValueError("MapScript 缺少 MeleeInitOptions 锚点")
            script = script.replace(anchor, anchor + "".join(script_additions), 1)
            replacements["MapScript.galaxy"] = script.encode("utf-8")
        ability_bytes = ET.tostring(ability_root, encoding="utf-8", xml_declaration=True) + b"\n"
        if ability_member in self.members:
            replacements[ability_member] = ability_bytes
        else:
            additions[ability_member] = ability_bytes
        result = self._replace_many(replacements, out_path, additions=additions)
        result["atomic_write"] = True
        result["write_count"] = 1
        result.update({"producer_id": producer_id, "ability_id": ability_id,
                       "base_unit_id": base_unit_id, "unit_id": new_unit_id,
                       "train_index": train_index, "minerals": minerals,
                       "vespene": vespene, "power_position": power_position,
                       "player": player, "keep_alive_player": keep_alive_player,
                       "issue_train_order": issue_train_order,
                       "select_producer": select_producer,
                       "script_producer_object_id": selected_facility["id"]
                       if selected_facility is not None and (issue_train_order or select_producer)
                       else None})
        return result

    def place_power_source(self, facility_type: str, player: int, position: str,
                           out_path: str | os.PathLike[str], *,
                           pylon_type: str = "Pylon", power_radius: float = 5.5) -> dict:
        if not facility_type or not pylon_type:
            raise ValueError("建筑类型不能为空")
        if isinstance(player, bool) or not isinstance(player, int) or not 0 <= player <= 15:
            raise ValueError("player 必须是 0..15 的整数")
        if not isinstance(power_radius, (int, float)) or isinstance(power_radius, bool) \
                or power_radius <= 0:
            raise ValueError("power_radius 必须是正数")
        try:
            values = [float(value) for value in position.split(",")]
        except ValueError as exc:
            raise ValueError("position 必须是 x,y[,z]") from exc
        if len(values) not in (2, 3):
            raise ValueError("position 必须是 x,y[,z]")
        objects = self.objects_list()["objects"]
        facilities = [item for item in objects if item["kind"] == "ObjectUnit"
                      and item["type"] == facility_type and item.get("player") == str(player)]
        if not facilities:
            raise ValueError(f"玩家 {player} 没有 {facility_type}，不能放置供能塔")
        distances = []
        for facility in facilities:
            facility_position = [float(value) for value in facility["position"].split(",")]
            distance = sum((values[index] - facility_position[index]) ** 2
                           for index in range(2)) ** 0.5
            distances.append((distance, facility))
        distance, facility = min(distances, key=lambda item: item[0])
        if distance > power_radius:
            raise ValueError(f"供能塔距离玩家 {player} 的 {facility_type} 为 {distance:.3f}，"
                             f"超过半径 {power_radius}")
        data, object_id = self._place_object_bytes(
            self.read("Objects"), "ObjectUnit", pylon_type, position,
            None, None, None, player, None)
        result = self.replace("Objects", data, out_path)
        result.update({"object_id": object_id, "player": player,
                       "facility_id": facility["id"], "distance": distance,
                       "power_radius": power_radius})
        return result

    def production_audit(self, *, facility_type: str = "RoboticsFacility",
                         unit_id: str = "Immortal",
                         ability_id: str = "RoboticsFacilityTrain",
                         train_index: str = "Train4", power_radius: float = 5.5) -> dict:
        map_info = self._parse_map_info(self.read("MapInfo"))
        local_players = [item["controller"] for item in map_info["players"]
                         if item["control_type"] == 1]
        objects = self.objects_list()["objects"]
        script = self.read("MapScript.galaxy").decode("utf-8", "replace")
        script_units = re.findall(
            r'UnitCreate\(\s*(\d+)\s*,\s*"([^"]+)"\s*,\s*([-+\d]+)\s*,\s*(\d+)\s*,\s*'
            r'Point\(\s*([-+\d.eE]+)\s*,\s*([-+\d.eE]+)', script)
        facilities = [item for item in objects if item["kind"] == "ObjectUnit"
                      and item["type"] == facility_type]
        pylons = [item for item in objects if item["kind"] == "ObjectUnit"
                  and item["type"] == "Pylon"]
        for number, (_, unit_type, _, unit_player, x, y) in enumerate(script_units):
            if unit_type == "Pylon":
                pylons.append({"id": f"script:pylon:{number}", "player": unit_player,
                               "position": f"{x},{y},0"})
        powered = []
        issues = []
        for facility in facilities:
            facility_position = [float(value) for value in facility["position"].split(",")]
            sources = []
            for pylon in pylons:
                if pylon.get("player") != facility.get("player"):
                    continue
                pylon_position = [float(value) for value in pylon["position"].split(",")]
                distance = sum((facility_position[index] - pylon_position[index]) ** 2
                               for index in range(2)) ** 0.5
                if distance <= power_radius:
                    sources.append({"id": pylon["id"], "distance": distance})
            owned_by_local = facility.get("player") in {str(value) for value in local_players}
            powered.append({"id": facility["id"], "player": facility.get("player"),
                            "local": owned_by_local, "power_sources": sources})
            if owned_by_local and not sources:
                issues.append(f"本地 {facility_type} {facility['id']} 没有同玩家供能塔")
        unit_cost = None
        unit_root = ET.fromstring(self.read(r"Base.SC2Data\GameData\UnitData.xml"))
        unit = next((item for item in unit_root.findall("CUnit")
                     if item.get("id") == unit_id), None)
        if unit is not None:
            unit_cost = {item.get("index"): int(item.get("value"))
                         for item in unit.findall("CostResource")}
        train_unit = None
        producer_ability_links = []
        try:
            ability_root = ET.fromstring(self.read(r"Base.SC2Data\GameData\AbilData.xml"))
        except KeyError:
            ability_root = None
        if ability_root is not None:
            ability = next((item for item in ability_root.findall("CAbilTrain")
                            if item.get("id") == ability_id), None)
            if ability is not None:
                info = next((item for item in ability.findall("InfoArray")
                             if item.get("index") == train_index), None)
                if info is not None:
                    produced_unit = next((item for item in info.findall("Unit")
                                          if item.get("index") == "0"), None)
                    if produced_unit is not None:
                        train_unit = produced_unit.get("value")
        producer = next((item for item in unit_root.findall("CUnit")
                         if item.get("id") == facility_type), None)
        if producer is not None:
            producer_ability_links = [item.get("Link") for item in producer.findall("AbilArray")]
        if train_unit != unit_id:
            issues.append(f"{ability_id}/{train_index} 未指向 {unit_id}")
        if producer_ability_links and ability_id not in producer_ability_links:
            issues.append(f"{facility_type} 未链接 {ability_id}")
        if unit_cost != {"Minerals": 0, "Vespene": 0}:
            issues.append(f"{unit_id} 的地图 CostResource 不是 0/0")
        races = {int(player): race for player, race in re.findall(
            r'PlayerSetRace\(\s*(\d+)\s*,\s*"(Neutral|Protoss|Terran|Zerg)"\s*\)', script)}
        object_counts = {}
        for item in objects:
            if item["kind"] == "ObjectUnit" and item.get("player") is not None:
                object_counts[item["player"]] = object_counts.get(item["player"], 0) + 1
        for _, _, _, unit_player, _, _ in script_units:
            object_counts[unit_player] = object_counts.get(unit_player, 0) + 1
        empty_computers = [item["controller"] for item in map_info["players"]
                           if item["control_type"] == 2
                           and object_counts.get(str(item["controller"]), 0) == 0]
        if empty_computers:
            issues.append(f"空电脑槽位可能立即判负: {empty_computers}")
        return {"local_players": local_players, "races": races,
                "facilities": powered, "unit_cost": unit_cost,
                "train_unit": train_unit, "producer_ability_links": producer_ability_links,
                "empty_computer_players": empty_computers, "issues": issues,
                "runtime_verified": False}

    def remove_empty_computer_players(self, out_path: str | os.PathLike[str]) -> dict:
        data = self.read("MapInfo")
        parsed = self._parse_map_info(data)
        object_counts = {}
        for item in self.objects_list()["objects"]:
            if item["kind"] == "ObjectUnit" and item.get("player") is not None:
                object_counts[item["player"]] = object_counts.get(item["player"], 0) + 1
        removed = [item["controller"] for item in parsed["players"]
                   if item["control_type"] == 2
                   and object_counts.get(str(item["controller"]), 0) == 0]
        if not removed:
            result = self.replace("MapInfo", data, out_path)
            result["removed_computer_players"] = []
            return result
        entries = [item for item in parsed["players"]
                   if item["control_type"] != 2 or item["controller"] not in removed]
        output = (data[:parsed["player_count_offset"]]
                  + struct.pack("<I", len(entries))
                  + b"".join(data[item["start"]:item["end"]] for item in entries)
                  + data[parsed["players_end"]:])
        result = self.replace("MapInfo", output, out_path)
        result["removed_computer_players"] = removed
        return result

    def apply_trigger_plan(self, plan: dict, out_path: str | os.PathLike[str], *,
                           regenerate: bool = False,
                           function_names: dict[str, str] | None = None,
                           map_name: str | None = None,
                           library_inits: dict[str, str] | None = None,
                           library_includes: dict[str, str] | None = None) -> dict:
        operations = plan.get("operations")
        if not isinstance(operations, list) or not operations:
            raise ValueError("trigger plan.operations 必须是非空数组")
        root = ET.fromstring(self.read("Triggers"))
        if root.tag != "TriggerData":
            raise ValueError("Triggers 根元素不是 TriggerData")
        root_items = root.find("Root")
        if root_items is None:
            root_items = ET.SubElement(root, "Root")

        def find_element(kind: str, element_id: str):
            for el in root.findall("Element"):
                if el.get("Type") == kind and el.get("Id") == element_id:
                    return el
            return None

        def graph_elements():
            elements = {}
            for el in root.findall("Element"):
                element_id = el.get("Id")
                if element_id in elements:
                    raise ValueError(f"TriggerData 元素 ID 重复: {element_id}")
                elements[element_id] = el
            return elements

        def local_references(container):
            return [child for child in container
                    if child.tag != "ValueId" and child.get("Id") is not None
                    and child.get("Library") is None]

        def select_incoming(elements, target_id, op, number):
            if target_id not in elements:
                raise KeyError(f"TriggerData 元素不存在: {target_id}")
            candidates = [(None, ref) for ref in local_references(root_items)
                          if ref.get("Id") == target_id]
            for parent_id, element in elements.items():
                candidates.extend((parent_id, ref) for ref in local_references(element)
                                  if ref.get("Id") == target_id)
            if "parent" in op:
                parent_id = op["parent"]
                matches = [(parent, ref) for parent, ref in candidates if parent == parent_id]
            else:
                matches = candidates
            if not matches:
                raise ValueError(f"操作 {number} 找不到 {target_id} 的入边")
            if len(matches) > 1:
                raise ValueError(f"操作 {number} 的 {target_id} 有多个入边，请指定 parent")
            return matches[0]

        def reachable(elements, starts, skip_ref=None):
            seen = set()
            pending = list(starts)
            while pending:
                element_id = pending.pop()
                if element_id in seen or element_id not in elements:
                    continue
                seen.add(element_id)
                for ref in local_references(elements[element_id]):
                    if ref is skip_ref:
                        continue
                    pending.append(ref.get("Id"))
            return seen

        def rewrite_ids(element, id_map, is_root=False):
            if is_root or (element.tag != "ValueId" and element.get("Library") is None):
                replacement = id_map.get(element.get("Id"))
                if replacement is not None:
                    element.set("Id", replacement)
            for child in element:
                rewrite_ids(child, id_map)

        def clone_call(op, number):
            elements = graph_elements()
            source_id = str(op.get("id", ""))
            source = elements.get(source_id)
            if source is None or source.get("Type") != "FunctionCall":
                raise KeyError(f"FunctionCall 不存在: {source_id}")
            trigger_id = str(op.get("trigger", ""))
            trigger = find_element("Trigger", trigger_id)
            if trigger is None:
                raise KeyError(f"Trigger 不存在: {trigger_id}")
            ref_kind = str(op.get("kind", "Action"))
            if ref_kind not in ("Event", "Condition", "Action"):
                raise ValueError(f"操作 {number} 的 kind 必须为 Event/Condition/Action")
            subtree = reachable(elements, [source_id])
            ordered = [element_id for element_id in elements if element_id in subtree]
            used = set(elements)
            used.update(ref.get("Id") for ref in local_references(root_items))
            for element in elements.values():
                used.update(ref.get("Id") for ref in local_references(element))
            requested = op.get("new_ids")
            if requested is not None and (not isinstance(requested, list) or len(requested) != len(ordered)):
                raise ValueError(f"操作 {number} 的 new_ids 数量必须为 {len(ordered)}")
            id_map = {}
            for index, old_id in enumerate(ordered):
                if requested is not None:
                    new_id = str(requested[index]).upper()
                elif old_id == source_id and op.get("new_id") is not None:
                    new_id = str(op["new_id"]).upper()
                else:
                    while True:
                        new_id = secrets.token_hex(4).upper()
                        if new_id not in used:
                            break
                if len(new_id) != 8 or any(ch not in "0123456789ABCDEF" for ch in new_id):
                    raise ValueError(f"操作 {number} 的 TriggerData ID 无效: {new_id}")
                if new_id in used:
                    raise ValueError(f"操作 {number} 的 TriggerData ID 已存在: {new_id}")
                used.add(new_id)
                id_map[old_id] = new_id
            ET.SubElement(trigger, ref_kind,
                          {"Type": "FunctionCall", "Id": id_map[source_id]})
            children = list(root)
            last_element_index = max(index for index, child in enumerate(children)
                                     if child.tag == "Element")
            for offset, old_id in enumerate(ordered):
                cloned = copy.deepcopy(elements[old_id])
                rewrite_ids(cloned, id_map, is_root=True)
                root.insert(last_element_index + 1 + offset, cloned)
            return id_map

        def clone_subgraph(op, number):
            elements = graph_elements()
            source_id = str(op.get("id", ""))
            parent_id, incoming = select_incoming(elements, source_id, op, number)
            subtree = reachable(elements, [source_id])
            ordered = [element_id for element_id in elements if element_id in subtree]
            used = set(elements)
            used.update(ref.get("Id") for ref in local_references(root_items))
            for element in elements.values():
                used.update(ref.get("Id") for ref in local_references(element))
            requested = op.get("new_ids")
            if requested is not None and (not isinstance(requested, list) or len(requested) != len(ordered)):
                raise ValueError(f"操作 {number} 的 new_ids 数量必须为 {len(ordered)}")
            id_map = {}
            for index, old_id in enumerate(ordered):
                if requested is not None:
                    new_id = str(requested[index]).upper()
                    if len(new_id) != 8 or any(ch not in "0123456789ABCDEF" for ch in new_id):
                        raise ValueError(f"操作 {number} 的 TriggerData ID 无效: {new_id}")
                    if new_id in used:
                        raise ValueError(f"操作 {number} 的 TriggerData ID 已存在: {new_id}")
                else:
                    while True:
                        new_id = secrets.token_hex(4).upper()
                        if new_id not in used:
                            break
                used.add(new_id)
                id_map[old_id] = new_id
            cloned_elements = []
            for old_id in ordered:
                cloned = copy.deepcopy(elements[old_id])
                rewrite_ids(cloned, id_map, is_root=True)
                cloned_elements.append(cloned)
            cloned_ref = copy.deepcopy(incoming)
            cloned_ref.set("Id", id_map[source_id])
            parent = root_items if parent_id is None else elements[parent_id]
            parent.insert(list(parent).index(incoming) + 1, cloned_ref)
            children = list(root)
            last_element_index = max(index for index, child in enumerate(children)
                                     if child.tag == "Element")
            for offset, cloned in enumerate(cloned_elements):
                root.insert(last_element_index + 1 + offset, cloned)
            return id_map

        def delete_subgraph(op, number):
            elements = graph_elements()
            source_id = str(op.get("id", ""))
            parent_id, incoming = select_incoming(elements, source_id, op, number)
            subtree = reachable(elements, [source_id])
            starts = [ref.get("Id") for ref in local_references(root_items) if ref is not incoming]
            starts.extend(element_id for element_id in elements if element_id not in subtree)
            preserved = reachable(elements, starts, skip_ref=incoming)
            removed = [element_id for element_id in elements
                       if element_id in subtree and element_id not in preserved]
            if parent_id is None or parent_id not in removed:
                parent = root_items if parent_id is None else elements[parent_id]
                parent.remove(incoming)
            for element_id in removed:
                root.remove(elements[element_id])
            return removed

        def prune_subtree(subtree):
            elements = graph_elements()
            starts = [ref.get("Id") for ref in local_references(root_items)]
            starts.extend(element_id for element_id in elements if element_id not in subtree)
            preserved = reachable(elements, starts)
            removed = [element_id for element_id in elements
                       if element_id in subtree and element_id not in preserved]
            for element_id in removed:
                root.remove(elements[element_id])
            return removed

        trigger_id_map = None
        call_id_map = None
        removed_trigger_ids = None
        name_updates = {}
        name_removals = set()
        added_variable_ids = []
        removed_variable_ids = []
        added_function_ids = []
        removed_function_ids = []
        for number, op in enumerate(operations, 1):
            if not isinstance(op, dict):
                raise ValueError(f"触发器操作 {number} 不是对象")
            kind = op.get("op")
            if kind == "set_name":
                element_type = str(op.get("element_type") or op.get("target_type") or "")
                prefixes = {"Trigger": "Trigger/Name/", "FunctionCall": "FunctionCall/Name/",
                            "FunctionDef": "FunctionDef/Name/", "Variable": "Variable/Name/"}
                if element_type not in prefixes:
                    raise ValueError(f"操作 {number} 的 element_type 不受支持")
                element_id = str(op.get("id", ""))
                if find_element(element_type, element_id) is None:
                    raise KeyError(f"{element_type} 不存在: {element_id}")
                name = str(op.get("name", ""))
                if not name:
                    raise ValueError(f"操作 {number} 缺少 name")
                name_updates[element_id] = (prefixes[element_type], name)
            elif kind == "add_function":
                name = str(op.get("name", ""))
                function_kind = str(op.get("kind", "Action"))
                return_type = str(op.get("return_type", "void"))
                if not name or function_kind not in ("Action", "Function"):
                    raise ValueError(f"操作 {number} 的函数 name/kind 无效")
                if function_kind == "Action":
                    return_type = "void"
                function_id = str(op.get("id") or secrets.token_hex(4).upper())
                while find_element("FunctionDef", function_id) is not None:
                    function_id = secrets.token_hex(4).upper()
                element = ET.SubElement(
                    root, "Element", {"Type": "FunctionDef", "Id": function_id})
                ET.SubElement(element, "Identifier").text = name
                ET.SubElement(element, "FlagAction" if function_kind == "Action" else "FlagCall")
                if return_type != "void":
                    return_element = ET.SubElement(element, "ReturnType")
                    ET.SubElement(return_element, "Type", {"Value": return_type})
                for parameter_spec in op.get("parameters", []):
                    if not isinstance(parameter_spec, dict):
                        raise ValueError(f"操作 {number} 的 parameters 项无效")
                    parameter_name = str(parameter_spec.get("name", ""))
                    parameter_type = str(parameter_spec.get("type", ""))
                    if not parameter_name or not re.fullmatch(r"[A-Za-z_]\w*", parameter_type):
                        raise ValueError(f"操作 {number} 的函数参数 name/type 无效")
                    parameter_id = str(parameter_spec.get("id") or secrets.token_hex(4).upper())
                    while find_element("ParamDef", parameter_id) is not None:
                        parameter_id = secrets.token_hex(4).upper()
                    definition = ET.SubElement(
                        root, "Element", {"Type": "ParamDef", "Id": parameter_id})
                    ET.SubElement(definition, "Identifier").text = parameter_name
                    type_element = ET.SubElement(definition, "ParameterType")
                    ET.SubElement(type_element, "Type", {"Value": parameter_type})
                    ET.SubElement(element, "Parameter", {"Type": "ParamDef", "Id": parameter_id})
                body_ids = [str(call_id) for call_id in op.get("body", [])]
                for call_id in body_ids:
                    if find_element("FunctionCall", call_id) is None:
                        raise KeyError(f"函数体 FunctionCall 不存在: {call_id}")
                    ET.SubElement(element, "FunctionCall", {"Type": "FunctionCall", "Id": call_id})
                if return_type != "void":
                    has_return = any(
                        (find_element("FunctionCall", call_id).find("FunctionDef") is not None
                         and find_element("FunctionCall", call_id).find("FunctionDef").get("Library") == "Ntve"
                         and find_element("FunctionCall", call_id).find("FunctionDef").get("Id") == "00000097")
                        for call_id in body_ids)
                    if not has_return:
                        raise ValueError(f"操作 {number} 的非 void 函数缺少 Return 调用")
                ET.SubElement(root_items, "Item", {"Type": "FunctionDef", "Id": function_id})
                name_updates[function_id] = ("FunctionDef/Name/", name)
                added_function_ids.append(function_id)
            elif kind == "remove_function":
                function_id = str(op.get("id", ""))
                element = find_element("FunctionDef", function_id)
                if element is None:
                    raise KeyError(f"FunctionDef 不存在: {function_id}")
                for call in root.findall("Element"):
                    if call.get("Type") != "FunctionCall":
                        continue
                    definition = call.find("FunctionDef")
                    if (definition is not None and not definition.get("Library")
                            and definition.get("Id") == function_id):
                        raise ValueError(f"FunctionDef 仍被调用: {function_id}")
                parameter_ids = {ref.get("Id") for ref in element.findall("Parameter")}
                used_parameters = set()
                for other in root.findall("Element"):
                    if other is element:
                        continue
                    for ref in other.iter():
                        if ref.tag == "Parameter" and ref.get("Type") == "ParamDef":
                            used_parameters.add(ref.get("Id"))
                root.remove(element)
                for parameter_id in parameter_ids - used_parameters:
                    definition = find_element("ParamDef", parameter_id)
                    if definition is not None:
                        root.remove(definition)
                for item in list(root_items):
                    if item.get("Type") == "FunctionDef" and item.get("Id") == function_id:
                        root_items.remove(item)
                name_updates.pop(function_id, None)
                name_removals.add("FunctionDef/Name/" + function_id)
                removed_function_ids.append(function_id)
            elif kind == "add_variable":
                name = str(op.get("name", ""))
                variable_type = str(op.get("type", ""))
                scope = str(op.get("scope", "global"))
                if not name or not re.fullmatch(r"[A-Za-z_]\w*", variable_type):
                    raise ValueError(f"操作 {number} 的变量 name/type 无效")
                if scope not in ("global", "local"):
                    raise ValueError(f"操作 {number} 的 scope 必须是 global/local")
                variable_id = str(op.get("id") or secrets.token_hex(4).upper())
                while find_element("Variable", variable_id) is not None:
                    variable_id = secrets.token_hex(4).upper()
                element = ET.SubElement(
                    root, "Element", {"Type": "Variable", "Id": variable_id})
                ET.SubElement(element, "Identifier").text = name
                variable_type_element = ET.SubElement(element, "VariableType")
                ET.SubElement(variable_type_element, "Type", {"Value": variable_type})
                if scope == "global":
                    ET.SubElement(root_items, "Item", {"Type": "Variable", "Id": variable_id})
                else:
                    owner_type = str(op.get("owner_type", "Trigger"))
                    owner_id = str(op.get("owner", ""))
                    owner = find_element(owner_type, owner_id)
                    if owner is None or owner_type not in ("Trigger", "FunctionDef"):
                        raise KeyError(f"局部 Variable owner 不存在: {owner_type}/{owner_id}")
                    ET.SubElement(owner, "Variable", {"Type": "Variable", "Id": variable_id})
                initial = op.get("initial")
                if initial is not None:
                    if not isinstance(initial, dict):
                        raise ValueError(f"操作 {number} 的 initial 必须是对象")
                    parameter_id = secrets.token_hex(4).upper()
                    parameter = ET.SubElement(
                        root, "Element", {"Type": "Param", "Id": parameter_id})
                    if initial.get("preset") is not None:
                        preset = initial["preset"]
                        if not isinstance(preset, dict) or not preset.get("id"):
                            raise ValueError(f"操作 {number} 的 initial.preset 无效")
                        attributes = {"Type": "PresetValue", "Id": str(preset["id"])}
                        if preset.get("library"):
                            attributes["Library"] = str(preset["library"])
                        ET.SubElement(parameter, "Preset", attributes)
                    elif initial.get("value") is not None:
                        ET.SubElement(parameter, "Value").text = str(initial["value"])
                        ET.SubElement(parameter, "ValueType", {
                            "Type": str(initial.get("value_type") or variable_type)})
                    else:
                        raise ValueError(f"操作 {number} 的 initial 缺少 value/preset")
                    ET.SubElement(element, "Value", {"Type": "Param", "Id": parameter_id})
                name_updates[variable_id] = ("Variable/Name/", name)
                added_variable_ids.append(variable_id)
            elif kind == "remove_variable":
                variable_id = str(op.get("id", ""))
                element = find_element("Variable", variable_id)
                if element is None:
                    raise KeyError(f"Variable 不存在: {variable_id}")
                for parameter in root.findall("Element"):
                    if parameter.get("Type") != "Param":
                        continue
                    if any(ref.tag == "Variable" and ref.get("Id") == variable_id
                           for ref in parameter.iter()):
                        raise ValueError(f"Variable 仍被引用: {variable_id}")
                initial_ref = element.find("Value[@Type='Param']")
                if initial_ref is not None:
                    initial = find_element("Param", initial_ref.get("Id"))
                    if initial is not None:
                        root.remove(initial)
                root.remove(element)
                for item in list(root_items):
                    if item.get("Type") == "Variable" and item.get("Id") == variable_id:
                        root_items.remove(item)
                for owner in root.findall("Element"):
                    for ref in list(owner.findall("Variable")):
                        if ref.get("Id") == variable_id:
                            owner.remove(ref)
                name_updates.pop(variable_id, None)
                name_removals.add("Variable/Name/" + variable_id)
                removed_variable_ids.append(variable_id)
            elif kind == "add_call":
                call_id = str(op.get("id") or secrets.token_hex(4).upper())
                if find_element("FunctionCall", call_id) is not None:
                    raise ValueError(f"FunctionCall 已存在: {call_id}")
                library = op.get("library")
                function_id = op.get("function_id")
                if not function_id and (op.get("function") or op.get("name")):
                    spec = _find_native_function(str(op.get("function") or op.get("name")),
                                                 str(library) if library else None)
                    if spec is None:
                        raise ValueError(
                            f"操作 {number} 的原生函数名无法唯一匹配: "
                            f"{op.get('function') or op.get('name')}")
                    library = spec["library"]
                    function_id = spec["function_id"]
                if not function_id:
                    raise ValueError(f"操作 {number} 缺少 library/function_id")
                definition_attrs = {"Type": "FunctionDef", "Id": str(function_id)}
                if library:
                    definition_attrs["Library"] = str(library)
                elif find_element("FunctionDef", str(function_id)) is None:
                    # 无 Library 只用于引用本图 TriggerData 里的自定义 FunctionDef；
                    # 引用不存在的本地函数会让生成的 MapScript 出现悬空调用。
                    raise ValueError(
                        f"操作 {number} 的本地 FunctionDef 不存在: {function_id}")
                el = ET.SubElement(root, "Element", {"Type": "FunctionCall", "Id": call_id})
                ET.SubElement(el, "FunctionDef", definition_attrs)
                if op.get("children_xml"):
                    wrapper = ET.fromstring("<TriggerChildren>" + str(op["children_xml"]) + "</TriggerChildren>")
                    for child in list(wrapper):
                        el.append(child)
            elif kind == "add_parameter":
                call_id = str(op.get("call", ""))
                call = find_element("FunctionCall", call_id)
                if call is None:
                    raise KeyError(f"FunctionCall 不存在: {call_id}")
                parameter_id = str(op.get("id") or secrets.token_hex(4).upper())
                if find_element("Param", parameter_id) is not None:
                    raise ValueError(f"Param 已存在: {parameter_id}")
                definition = call.find("FunctionDef")
                library = op.get("library") or (
                    definition.get("Library") if definition is not None else None)
                definition_id = op.get("parameter_id")
                if not definition_id and op.get("parameter_index") is not None:
                    spec = _native_spec(library, definition.get("Id") if definition is not None else None)
                    try:
                        index = int(op["parameter_index"])
                    except (TypeError, ValueError):
                        raise ValueError(f"操作 {number} 的 parameter_index 不是整数")
                    if (spec is None or not spec["param_def_ids_complete"]
                            or not 0 <= index < len(spec["param_def_ids"])):
                        raise ValueError(
                            f"操作 {number} 无法按序号解析 ParamDef: {index}")
                    definition_id = spec["param_def_ids"][index]
                if not library or not definition_id:
                    raise ValueError(f"操作 {number} 缺少 library/parameter_id")
                ET.SubElement(call, "Parameter", {"Type": "Param", "Id": parameter_id})
                parameter = ET.SubElement(root, "Element", {"Type": "Param", "Id": parameter_id})
                ET.SubElement(parameter, "ParameterDef", {
                    "Type": "ParamDef", "Library": str(library), "Id": str(definition_id)})
                expression = op.get("expression")
                if expression is not None:
                    if not isinstance(expression, dict):
                        raise ValueError(f"操作 {number} 的 expression 必须是对象")
                    if any(op.get(key) is not None for key in ("value", "value_id")):
                        raise ValueError(f"操作 {number} 不能同时使用 expression 和 value")
                    expression_kind = expression.get("kind")
                    expression_id = str(expression.get("id", ""))
                    if expression_kind == "function_call":
                        if find_element("FunctionCall", expression_id) is None:
                            raise KeyError(f"表达式 FunctionCall 不存在: {expression_id}")
                        ET.SubElement(parameter, "FunctionCall", {
                            "Type": "FunctionCall", "Id": expression_id})
                    elif expression_kind == "variable":
                        if find_element("Variable", expression_id) is None:
                            raise KeyError(f"表达式 Variable 不存在: {expression_id}")
                        ET.SubElement(parameter, "Variable", {
                            "Type": "Variable", "Id": expression_id})
                    elif expression_kind == "parameter":
                        if find_element("ParamDef", expression_id) is None:
                            raise KeyError(f"表达式 ParamDef 不存在: {expression_id}")
                        ET.SubElement(parameter, "Parameter", {
                            "Type": "ParamDef", "Id": expression_id})
                    elif expression_kind == "preset":
                        attributes = {"Type": "PresetValue", "Id": expression_id}
                        if expression.get("library"):
                            attributes["Library"] = str(expression["library"])
                        ET.SubElement(parameter, "Preset", attributes)
                    elif expression_kind == "trigger":
                        if find_element("Trigger", expression_id) is None:
                            raise KeyError(f"表达式 Trigger 不存在: {expression_id}")
                        ET.SubElement(parameter, "ValueType", {"Type": "trigger"})
                        ET.SubElement(parameter, "ValueElement", {
                            "Type": "Trigger", "Id": expression_id})
                    else:
                        raise ValueError(f"操作 {number} 的 expression.kind 不受支持")
                else:
                    if op.get("value") is not None:
                        ET.SubElement(parameter, "Value").text = str(op["value"])
                    if op.get("value_id") is not None:
                        ET.SubElement(parameter, "ValueId", {"Id": str(op["value_id"])})
                    if op.get("value_type") is not None:
                        ET.SubElement(parameter, "ValueType", {"Type": str(op["value_type"])})
            elif kind == "remove_parameter":
                parameter_id = str(op.get("id", ""))
                parameter = find_element("Param", parameter_id)
                if parameter is None:
                    raise KeyError(f"Param 不存在: {parameter_id}")
                root.remove(parameter)
                for el in root.findall("Element"):
                    for ref in list(el):
                        if ref.tag == "Parameter" and ref.get("Id") == parameter_id:
                            el.remove(ref)
            elif kind == "add_trigger":
                trigger_id = str(op.get("id") or secrets.token_hex(4).upper())
                if find_element("Trigger", trigger_id) is not None:
                    raise ValueError(f"Trigger 已存在: {trigger_id}")
                ET.SubElement(root_items, "Item", {"Type": "Trigger", "Id": trigger_id})
                el = ET.SubElement(root, "Element", {"Type": "Trigger", "Id": trigger_id})
                for event_id in op.get("events", []):
                    ET.SubElement(el, "Event", {"Type": "FunctionCall", "Id": str(event_id)})
                for condition_id in op.get("conditions", []):
                    ET.SubElement(el, "Condition", {"Type": "FunctionCall", "Id": str(condition_id)})
                for action_id in op.get("actions", []):
                    ET.SubElement(el, "Action", {"Type": "FunctionCall", "Id": str(action_id)})
            elif kind == "clone_call":
                call_id_map = clone_call(op, number)
            elif kind == "clone_subgraph":
                trigger_id_map = clone_subgraph(op, number)
            elif kind == "delete_subgraph":
                removed_trigger_ids = delete_subgraph(op, number)
            elif kind == "remove_trigger":
                trigger_id = str(op.get("id", ""))
                el = find_element("Trigger", trigger_id)
                if el is None:
                    raise KeyError(f"Trigger 不存在: {trigger_id}")
                subtree = reachable(graph_elements(), [trigger_id])
                root.remove(el)
                for item in list(root_items):
                    if item.get("Type") == "Trigger" and item.get("Id") == trigger_id:
                        root_items.remove(item)
                prune_subtree(subtree)
            elif kind == "remove_call":
                call_id = str(op.get("id", ""))
                el = find_element("FunctionCall", call_id)
                if el is None:
                    raise KeyError(f"FunctionCall 不存在: {call_id}")
                subtree = reachable(graph_elements(), [call_id])
                root.remove(el)
                for trigger in root.findall("Element"):
                    if trigger.get("Type") != "Trigger":
                        continue
                    for ref in list(trigger):
                        if ref.tag in ("Event", "Condition", "Action") and ref.get("Id") == call_id:
                            trigger.remove(ref)
                prune_subtree(subtree)
            elif kind in ("add_ref", "remove_ref"):
                trigger_id = str(op.get("trigger", ""))
                call_id = str(op.get("call", ""))
                ref_kind = str(op.get("kind", ""))
                if ref_kind not in ("Event", "Condition", "Action"):
                    raise ValueError(f"操作 {number} 的 kind 必须为 Event/Condition/Action")
                trigger = find_element("Trigger", trigger_id)
                if trigger is None:
                    raise KeyError(f"Trigger 不存在: {trigger_id}")
                if kind == "add_ref":
                    ET.SubElement(trigger, ref_kind, {"Type": "FunctionCall", "Id": call_id})
                else:
                    for ref in list(trigger):
                        if ref.tag == ref_kind and ref.get("Id") == call_id:
                            trigger.remove(ref)
            else:
                raise ValueError(f"触发器操作 {number} 不支持: {kind}")

        elements = {(el.get("Type"), el.get("Id")): el for el in root.findall("Element")}
        element_ids = {el.get("Id") for el in root.findall("Element")}
        called_parameter_ids = {
            ref.get("Id") for el in root.findall("Element")
            if el.get("Type") == "FunctionCall" for ref in el.findall("Parameter")
        }
        if len(element_ids) != len(root.findall("Element")):
            raise ValueError("TriggerData 元素 ID 重复")
        for item in root_items.findall("Item"):
            if (item.get("Type"), item.get("Id")) not in elements:
                raise ValueError(f"Root 引用缺失: {item.get('Id')}")
        for el in root.findall("Element"):
            for ref in local_references(el):
                if ref.get("Id") not in element_ids:
                    raise ValueError(f"TriggerData 引用缺失: {ref.get('Id')}")
            if el.get("Type") == "Trigger":
                for ref in el:
                    if ref.tag in ("Event", "Condition", "Action") and ("FunctionCall", ref.get("Id")) not in elements:
                        raise ValueError(f"触发器引用缺失: {ref.get('Id')}")
                    if ref.tag == "Condition":
                        call = elements.get(("FunctionCall", ref.get("Id")))
                        definition = call.find("FunctionDef") if call is not None else None
                        if _trigger_function_return_type(definition, elements) != "bool":
                            raise ValueError(f"Condition 返回类型不是 bool: {ref.get('Id')}")
            elif el.get("Type") == "FunctionCall":
                if el.find("FunctionDef") is None:
                    raise ValueError(f"FunctionCall 缺少 FunctionDef: {el.get('Id')}")
                for ref in el.findall("Parameter"):
                    if ("Param", ref.get("Id")) not in elements:
                        raise ValueError(f"Parameter 引用缺失: {ref.get('Id')}")
            elif (el.get("Type") == "Param" and el.get("Id") in called_parameter_ids
                  and el.find("ParameterDef") is None):
                raise ValueError(f"Param 缺少 ParameterDef: {el.get('Id')}")
        data = ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"
        replacements = {"Triggers": data}
        trigger_strings = None
        if name_updates or name_removals:
            member = r"enUS.SC2Data\LocalizedData\TriggerStrings.txt"
            try:
                raw = self.read(member)
            except KeyError:
                raw = b""
            has_bom = raw.startswith(b"\xef\xbb\xbf")
            text = raw.decode("utf-8-sig", "replace")
            newline = "\r\n" if "\r\n" in text else "\n"
            lines = text.splitlines()
            for element_id, (prefix, name) in name_updates.items():
                key = prefix + element_id
                for index, line in enumerate(lines):
                    if line.split("=", 1)[0] == key:
                        lines[index] = key + "=" + name
                        break
                else:
                    lines.append(key + "=" + name)
            lines = [line for line in lines
                     if line.split("=", 1)[0] not in name_removals]
            trigger_strings = (newline.join(lines) + newline).encode("utf-8")
            if has_bom:
                trigger_strings = b"\xef\xbb\xbf" + trigger_strings
            replacements[member] = trigger_strings
        generated_metadata = None
        if regenerate:
            generated, inferred, inits, includes = self._render_mapscript(
                data, trigger_strings=trigger_strings, function_names=function_names,
                map_name=map_name, library_inits=library_inits,
                library_includes=library_includes)
            replacements["MapScript.galaxy"] = generated
            generated_metadata = (inferred, inits, includes)
        result = self._replace_many(replacements, out_path)
        result["operation_count"] = len(operations)
        if name_updates:
            result["name_updates"] = {
                element_id: {"key": prefix + element_id, "name": name}
                for element_id, (prefix, name) in name_updates.items()
            }
        if added_variable_ids:
            result["variable_ids"] = added_variable_ids
        if added_function_ids:
            result["function_ids"] = added_function_ids
        if removed_function_ids:
            result["removed_function_ids"] = removed_function_ids
        if removed_variable_ids:
            result["removed_variable_ids"] = removed_variable_ids
        if generated_metadata is None:
            result["requires_editor_regeneration"] = ["MapScript.galaxy"]
        else:
            inferred, inits, includes = generated_metadata
            result["mapscript_regenerated"] = True
            result["function_names"] = dict(sorted(inferred.items()))
            result["library_inits"] = dict(sorted(inits.items()))
            result["library_includes"] = dict(sorted(includes.items()))
        if trigger_id_map is not None:
            result["trigger_id_map"] = trigger_id_map
        if call_id_map is not None:
            result["call_id_map"] = call_id_map
        if removed_trigger_ids is not None:
            result["removed_trigger_ids"] = removed_trigger_ids
        return result

    def xml_get(self, member: str, tag: str = "*", element_id: str | None = None,
                index: str | None = None) -> list[dict]:
        root = ET.fromstring(self.read(member))
        matches = []
        for el in root.iter():
            if tag != "*" and el.tag != tag:
                continue
            if element_id is not None and el.get("id") != element_id:
                continue
            if index is not None and el.get("index") != index:
                continue
            matches.append({
                "tag": el.tag,
                "attrib": dict(el.attrib),
                "text": el.text or "",
                "xml": ET.tostring(el, encoding="unicode"),
            })
        return matches

    def xml_set(self, member: str, tag: str, out_path: str | os.PathLike[str], *,
                element_id: str | None = None, index: str | None = None,
                attributes: dict[str, str] | None = None, text: str | None = None,
                create: bool = False, parent_tag: str | None = None,
                parent_id: str | None = None, parent_index: str | None = None) -> dict:
        data = self._xml_set_bytes(
            self.read(member), tag, element_id=element_id, index=index,
            attributes=attributes, text=text, create=create, parent_tag=parent_tag,
            parent_id=parent_id, parent_index=parent_index)
        return self.replace(member, data, out_path)

    def xml_remove(self, member: str, tag: str, out_path: str | os.PathLike[str], *,
                   element_id: str | None = None, index: str | None = None) -> dict:
        data = self._xml_remove_bytes(
            self.read(member), tag, element_id=element_id, index=index)
        return self.replace(member, data, out_path)

    @staticmethod
    def _atomic_write(path: Path, data: bytes, before_replace=None) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            if before_replace is not None:
                before_replace(Path(tmp_name))
            os.replace(tmp_name, path)
        except BaseException:
            try:
                os.unlink(tmp_name)
            except FileNotFoundError:
                pass
            raise


def diff_maps(left_path: str | os.PathLike[str], right_path: str | os.PathLike[str],
              *, semantic: bool = False) -> dict:
    left = AgentMapEditor(left_path)
    right = AgentMapEditor(right_path)
    try:
        # 成员是否存在只看"能否按名字查到"，不看 (listfile)：删除成员是在哈希表里
        # 打删除标记，(listfile) 可能仍然是旧的一行。
        def present(editor, name):
            return editor.map._find_named_block(name) is not None

        def content(editor, name):
            try:
                return editor.read(name)
            except KeyError:
                return None

        names = sorted(set(left.members) | set(right.members))
        changed, added, removed, unchanged = [], [], [], []
        for name in names:
            in_left, in_right = present(left, name), present(right, name)
            if not in_left and in_right:
                added.append(name)
            elif in_left and not in_right:
                removed.append(name)
            elif not in_left and not in_right:
                continue
            else:
                left_data, right_data = content(left, name), content(right, name)
                if left_data != right_data:
                    item = {
                        "name": name,
                        "left_size": len(left_data),
                        "right_size": len(right_data),
                        "left_sha256": _sha(left_data),
                        "right_sha256": _sha(right_data),
                    }
                    if semantic:
                        from semantic_diff import diff_member
                        item["semantic"] = diff_member(name, left_data, right_data)
                    changed.append(item)
                else:
                    unchanged.append(name)
        return {
            "left": str(left.path),
            "right": str(right.path),
            "changed": changed,
            "added": added,
            "removed": removed,
            "unchanged_count": len(unchanged),
        }
    finally:
        left.close()
        right.close()


def _unit_cost_resources(editor: AgentMapEditor, unit_id: str) -> dict[str, int]:
    root = ET.fromstring(editor.read(r"Base.SC2Data\GameData\UnitData.xml"))
    unit = next((element for element in root.findall("CUnit")
                 if element.get("id") == unit_id), None)
    if unit is None:
        raise KeyError(f"CUnit 不存在: {unit_id}")
    aliases = {"-1": "Unknown", "0": "Minerals", "1": "Vespene",
               "2": "Terrazine", "3": "Custom"}
    values = {}
    for cost in unit.findall("CostResource"):
        index = cost.get("index")
        if index is None:
            index = "0"
        index = aliases.get(index, index)
        values[index] = int(cost.get("value"))
    return values


def verify_roundtrip(left_path: str | os.PathLike[str],
                     right_path: str | os.PathLike[str], *,
                     mode: str = "test-document",
                     allow_change: list[str] | None = None,
                     require_unchanged: list[str] | None = None,
                     expect_cost_zero: str | None = None) -> dict:
    if mode not in ("test-document", "normal-save"):
        raise ValueError("mode 必须是 test-document 或 normal-save")
    if Path(left_path).resolve() == Path(right_path).resolve():
        raise ValueError("往返验收要求源图与输出图使用不同路径")
    unit_data = r"Base.SC2Data\GameData\UnitData.xml"
    allowed = {"(attributes)", "MapScript.galaxy"}
    required = {"Triggers", "Objects", "MapInfo", "DocumentInfo", "Preload.xml"}
    if mode == "normal-save":
        allowed.add(unit_data)
    else:
        required.add(unit_data)
    allowed.update(normalize_member(name) for name in (allow_change or []))
    required.update(normalize_member(name) for name in (require_unchanged or []))
    required.difference_update(allowed)
    with AgentMapEditor(left_path) as left, AgentMapEditor(right_path) as right:
        left_validation = left.validate()
        right_validation = right.validate()
        difference = diff_maps(left.path, right.path)
        changed = {item["name"] for item in difference["changed"]}
        issues = []
        if difference["added"]:
            issues.append(f"往返后新增成员: {difference['added']}")
        if difference["removed"]:
            issues.append(f"往返后删除成员: {difference['removed']}")
        unexpected = sorted(changed - allowed)
        if unexpected:
            issues.append(f"不允许变化的成员: {', '.join(unexpected)}")
        required_changed = sorted(changed & required)
        if required_changed:
            issues.append(f"要求不变但发生变化的成员: {', '.join(required_changed)}")
        for member in sorted(required):
            if member in left.members and member not in right.members:
                issues.append(f"必需成员丢失: {member}")
        if left_validation["mapscript"] == "ok" and right_validation["mapscript"] != "ok":
            issues.append(f"MapScript 一致性未通过: {right_validation['mapscript']}")
        cost_check = None
        if expect_cost_zero is not None:
            costs = _unit_cost_resources(right, expect_cost_zero)
            cost_ok = costs.get("Minerals") == 0 and costs.get("Vespene") == 0
            cost_check = {"unit_id": expect_cost_zero, "resources": costs, "ok": cost_ok}
            if not cost_ok:
                issues.append(f"零费用门槛未通过: {expect_cost_zero} {costs}")
        return {
            "ok": not issues,
            "mode": mode,
            "left": str(left.path),
            "right": str(right.path),
            "left_sha256": left_validation["sha256"],
            "right_sha256": right_validation["sha256"],
            "left_mapscript": left_validation["mapscript"],
            "right_mapscript": right_validation["mapscript"],
            "left_validation": left_validation,
            "right_validation": right_validation,
            "changed": sorted(changed),
            "added": difference["added"],
            "removed": difference["removed"],
            "allowed_change": sorted(allowed),
            "required_unchanged": sorted(required),
            "cost_check": cost_check,
            "issues": issues,
        }


def _parse_function_map(path: str | os.PathLike[str]) -> dict[str, str]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if isinstance(data, dict):
        result = {str(key): str(value) for key, value in data.items()}
    elif isinstance(data, list):
        result = {}
        for item in data:
            if not isinstance(item, dict) or not all(item.get(key) for key in
                                                      ("library", "function_id", "name")):
                raise ValueError("function-map 列表项必须包含 library/function_id/name")
            key = f"{item['library']}:{item['function_id']}"
            if key in result:
                raise ValueError(f"function-map 项重复: {key}")
            result[key] = str(item["name"])
    else:
        raise ValueError("function-map 必须是对象或列表")
    if not result:
        raise ValueError("function-map 不能为空")
    return result


def _parse_library_map(path: str | os.PathLike[str]) -> tuple[dict[str, str], dict[str, str]]:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data:
        raise ValueError("library-map 必须是非空列表")
    inits = {}
    includes = {}
    for item in data:
        if not isinstance(item, dict) or not all(item.get(key) for key in
                                                  ("library", "init", "include")):
            raise ValueError("library-map 列表项必须包含 library/init/include")
        library = str(item["library"])
        if library in inits:
            raise ValueError(f"library-map 项重复: {library}")
        inits[library] = str(item["init"])
        includes[library] = str(item["include"])
    return inits, includes


def _parse_attrs(values: list[str] | None) -> dict[str, str]:
    result = {}
    for item in values or []:
        if "=" not in item:
            raise ValueError(f"属性必须为 NAME=VALUE: {item}")
        key, value = item.split("=", 1)
        if not key:
            raise ValueError("属性名不能为空")
        result[key] = value
    return result


def audit_upload(map_path: str | os.PathLike[str], *,
                 verify_editor_open_map: bool = False,
                 editor_path: str | os.PathLike[str] = r"I:\StarCraft II\Support64\SC2Editor_x64.exe",
                 timeout: float = 45.0) -> dict:
    source = Path(map_path).resolve()
    with AgentMapEditor(source) as editor:
        validation = editor.validate()
        document = editor.document_info()
        map_info = editor.map_info()
        members = set(editor.members)
        header = editor.read("DocumentHeader")
    if len(header) < 48 or header[:4] != b"H2CS":
        raise ValueError("DocumentHeader 不是 H2CS 格式")
    dependency_count = struct.unpack_from("<I", header, 44)[0]
    position = 48
    header_dependencies = []
    for _ in range(dependency_count):
        end = header.index(0, position)
        header_dependencies.append(header[position:end].decode("utf-8"))
        position = end + 1
    string_count = struct.unpack_from("<I", header, position)[0]
    position += 4
    strings = {}
    for _ in range(string_count):
        key_length = struct.unpack_from("<H", header, position)[0]
        position += 2
        key = header[position:position + key_length].decode("utf-8")
        position += key_length + 4
        value_length = struct.unpack_from("<H", header, position)[0]
        position += 2
        strings[key] = header[position:position + value_length].decode("utf-8")
        position += value_length
    required = {"DocumentHeader", "DocumentInfo", "MapInfo", "Objects", "MapScript.galaxy",
                "Triggers", "Minimap.tga"}
    missing = sorted(required - members)
    local_dependencies = [item for item in document["dependencies"]
                          if item.get("file") and item["file"].replace("\\", "/").lower()
                          != "mods/liberty.sc2mod"]
    name = strings.get("DocInfo/Name")
    blockers = []
    if missing:
        blockers.append("缺少必需成员: " + ", ".join(missing))
    if local_dependencies:
        blockers.append("包含非内置本地 Mod 依赖: " + ", ".join(
            item["file"] for item in local_dependencies))
    if not name:
        blockers.append("缺少 DocInfo/Name")
    if validation["mapscript"] not in ("ok", "custom"):
        blockers.append("MapScript 未通过一致性检查")
    editor_open_check = None
    if verify_editor_open_map:
        editor_open_check = verify_editor_open(source, editor_path=editor_path, timeout=timeout)
        if not editor_open_check["ok"]:
            blockers.append("真实 SC2Editor 打开验证失败")
    return {
        "ready": not blockers, "path": str(source), "sha256": _sha(source.read_bytes()),
        "size": source.stat().st_size, "map_name": name,
        "author": strings.get("DocInfo/Author"),
        "description": strings.get("DocInfo/DescLong") or strings.get("DocInfo/DescShort"),
        "dependencies": document["dependencies"], "header_dependencies": header_dependencies,
        "players": map_info["players"], "missing_members": missing,
        "local_dependencies": local_dependencies, "blockers": blockers,
        "validation": validation, "editor_open_check": editor_open_check,
    }


def finalize_map(map_path: str | os.PathLike[str],
                 out_path: str | os.PathLike[str], *,
                 verify_editor_open_map: bool = False,
                 editor_path: str | os.PathLike[str] = r"I:\StarCraft II\Support64\SC2Editor_x64.exe",
                 timeout: float = 45.0) -> dict:
    source = Path(map_path).resolve()
    output = Path(out_path).resolve()
    if source == output:
        raise ValueError("输出不能覆盖源图")
    audit = audit_upload(source, verify_editor_open_map=verify_editor_open_map,
                         editor_path=editor_path, timeout=timeout)
    if not audit["ready"]:
        raise ValueError("上传审计未通过: " + "; ".join(audit["blockers"]))
    output.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=output.name + ".", suffix=".tmp",
                                     dir=str(output.parent))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(source.read_bytes())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, output)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    return {"output": str(output), "sha256": _sha(output.read_bytes()),
            "size": output.stat().st_size, "upload_audit": audit}


def launch_test_map(map_path: str | os.PathLike[str], *,
                    game_root: str | os.PathLike[str] = r"I:\StarCraft II",
                    test_name: str = "AgentMapTest.SC2Map",
                    displaymode: int = 2, windowed: bool = False,
                    melee_mod: str = "Void", difficulty: int = 2,
                    speed: int = 2) -> dict:
    source = Path(map_path).resolve()
    if Path(test_name).name != test_name or not test_name.lower().endswith(".sc2map"):
        raise ValueError("test_name 必须是不含路径的 .SC2Map 文件名")
    if displaymode not in (0, 2):
        raise ValueError("displaymode 只支持 0 或 2")
    with AgentMapEditor(source) as editor:
        validation = editor.validate()
    root = Path(game_root).resolve()
    switcher = root / "Support64" / "SC2Switcher_x64.exe"
    maps_dir = root / "Maps"
    test_dir = maps_dir / "Test"
    test_map = test_dir / test_name
    if not switcher.is_file():
        raise FileNotFoundError(f"SC2Switcher_x64.exe 不存在: {switcher}")
    if test_map.resolve() == source:
        raise ValueError("测试地图不能覆盖源图")
    test_dir.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=test_name + ".", suffix=".tmp", dir=str(test_dir))
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(source.read_bytes())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, test_map)
    except BaseException:
        try:
            os.unlink(temporary)
        except FileNotFoundError:
            pass
        raise
    arguments = ["-run", f"Test\\{test_name}", "-displaymode", str(displaymode)]
    if windowed:
        arguments.append("-windowed")
    arguments.extend(["-preload", "1", "-NoUserCheats", "-reloadcheck",
                      "-meleeMod", str(melee_mod), "-difficulty", str(difficulty),
                      "-speed", str(speed)])
    environment = os.environ.copy()
    environment["PATH"] = str(switcher.parent) + os.pathsep + environment.get("PATH", "")
    process = subprocess.Popen([str(switcher), *arguments], cwd=str(maps_dir), env=environment)
    return {
        "pid": process.pid, "switcher": str(switcher), "test_map": str(test_map),
        "map_sha256": _sha(source.read_bytes()), "arguments": arguments,
        "working_directory": str(maps_dir), "validation": validation,
    }


def verify_editor_open(map_path: str | os.PathLike[str], *,
                       editor_path: str | os.PathLike[str] = r"I:\StarCraft II\Support64\SC2Editor_x64.exe",
                       timeout: float = 45.0,
                       uid: str | None = None) -> dict:
    if os.name != "nt":
        raise OSError("verify-editor-open 仅支持 Windows")
    source = Path(map_path).resolve()
    executable = Path(editor_path).resolve()
    if not executable.is_file():
        raise FileNotFoundError(f"SC2Editor_x64.exe 不存在: {executable}")
    if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or timeout <= 0:
        raise ValueError("timeout 必须是正数")
    with AgentMapEditor(source) as editor:
        validation = editor.validate()
    # tasklist 输出走 OEM 代码页（中文 Windows 为 936），不能按 UTF-8 解码
    running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SC2Editor_x64.exe"],
                             capture_output=True)
    running_text = (running.stdout or b"").decode("mbcs", "replace")
    if "SC2Editor_x64.exe" in running_text:
        raise ValueError("检测到已有 SC2Editor_x64.exe，为避免干扰已停止")
    command = [str(executable), str(source)]
    if uid:
        # 国服编辑器不带 uid 时无法解析 bnet 依赖，会先弹 "Dependency data could not be loaded"
        command += ["-uid", str(uid)]
    process = subprocess.Popen(command, cwd=str(executable.parent))
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32

    def visible_titles():
        titles = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _):
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == process.pid and user32.IsWindowVisible(hwnd):
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, title, 512)
                if title.value:
                    titles.append(title.value)
            return True

        user32.EnumWindows(callback, 0)
        return titles

    deadline = time.monotonic() + timeout
    titles = []
    loaded = False
    crashed = False
    try:
        while time.monotonic() < deadline:
            if process.poll() is not None:
                crashed = process.returncode not in (0, 1)
                break
            titles = visible_titles()
            if any(source.name in title and "StarCraft II Editor" in title for title in titles):
                loaded = True
                break
            time.sleep(1.0)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
    result = {"ok": loaded, "path": str(source), "sha256": _sha(source.read_bytes()),
              "editor": str(executable), "pid": process.pid, "uid": uid,
              "exit_code": process.returncode, "crashed": crashed,
              "window_titles": titles, "validation": validation}
    if crashed:
        result["hint"] = ("编辑器在打开地图时自行退出（exit_code=%s），不是窗口标题超时，"
                          "应按崩溃排查" % process.returncode)
    return result


def editor_capabilities() -> dict:
    return {
        "schema_version": 1,
        "entrypoint": "python -m analysis.editor_agent",
        "operations": [
            "capabilities", "inspect", "het-lookup", "read", "replace", "add-file", "delete-file",
            "validate", "diff",
            "verify-roundtrip", "verify-editor-open", "run-map", "upload-audit", "finalize-map",
            "xml-get", "xml-set", "xml-remove", "apply-plan", "catalog-list", "clone-record",
            "remove-record", "trigger-list", "trigger-search", "set-trigger-name", "trigger-plan",
            "terrain-info", "terrain-vertex", "terrain-cell", "terrain-plan",
            "regenerate-mapscript", "objects-list", "place-object", "place-start-location",
            "remove-object", "regions-list", "create-region", "remove-region", "map-info",
            "set-map-player-slots", "document-info", "set-metadata", "add-dependency",
            "remove-dependency", "preload-list", "add-preload", "remove-preload",
            "set-player-race", "configure-unit-production", "place-power-source",
            "remove-empty-computers", "production-audit",
        ],
        "components": [
            "SC2Map/MPQ", "Catalog XML", "TriggerData", "MapScript.galaxy", "Objects",
            "Regions", "MapInfo", "DocumentInfo", "Preload",
        ],
        "guarantees": {
            "atomic_multi_member_write": True,
            "component_version_timestamp_sync": True,
            "source_overwrite_refused": True,
            "plan_dry_run": True,
            "semantic_diff": True,
            "trigger_graph_node_edit": True,
            "trigger_graph_two_load_bank_verified": True,
            "terrain_binary_edit": True,
            "editor_open_gate": True,
            "upload_audit_before_finalize": True,
        },
        "limitations": {
            "battle_net_publish": "requires-login",
            "advanced_trigger_subset": True,
            "external_live_memory_bridge": "unsupported-on-local-build",
        },
    }


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Agent 原生 SC2Map 编辑器（无 GUI）")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("capabilities", help="输出 Agent 可用的机器可读能力清单")

    inspect = sub.add_parser("inspect", help="列出地图成员与块信息")
    inspect.add_argument("map")
    inspect.add_argument("--json", action="store_true")

    het_lookup = sub.add_parser("het-lookup", help="按成员名查询 HET 块索引")
    het_lookup.add_argument("map")
    het_lookup.add_argument("member")
    het_lookup.add_argument("--json", action="store_true")

    read = sub.add_parser("read", help="读取成员")
    read.add_argument("map")
    read.add_argument("member")
    read.add_argument("--output")

    replace = sub.add_parser("replace", help="替换现有成员")
    replace.add_argument("map")
    replace.add_argument("member")
    replace.add_argument("input")
    replace.add_argument("output")

    add_file = sub.add_parser("add-file", help="新增 MPQ 成员并重建 HET/BET")
    add_file.add_argument("map")
    add_file.add_argument("member")
    add_file.add_argument("input")
    add_file.add_argument("output")

    delete_file = sub.add_parser("delete-file", help="删除 MPQ 成员并重映射块索引")
    delete_file.add_argument("map")
    delete_file.add_argument("member")
    delete_file.add_argument("output")

    validate = sub.add_parser("validate", help="校验 attributes/HET/BET/头部摘要")
    validate.add_argument("map")
    validate.add_argument("--allow-header-md5-mismatch", action="store_true",
                          help="外部重打包器未重算 SC2 头部 MD5 时只标记 mismatch")
    validate.add_argument("--json", action="store_true")

    diff = sub.add_parser("diff", help="比较两个地图的成员内容")
    diff.add_argument("left")
    diff.add_argument("right")
    diff.add_argument("--semantic", action="store_true",
                      help="字段级 XML/文本语义 diff（对象/属性/行）")
    diff.add_argument("--json", action="store_true")

    verify_roundtrip_parser = sub.add_parser(
        "verify-roundtrip", help="校验编辑器保存/Test Document 往返结果")
    verify_roundtrip_parser.add_argument("left")
    verify_roundtrip_parser.add_argument("right")
    verify_roundtrip_parser.add_argument(
        "--mode", choices=["test-document", "normal-save"], default="test-document")
    verify_roundtrip_parser.add_argument("--allow-change", action="append", default=[])
    verify_roundtrip_parser.add_argument("--require-unchanged", action="append", default=[])
    verify_roundtrip_parser.add_argument("--expect-cost-zero", metavar="UNIT_ID")
    verify_roundtrip_parser.add_argument("--json", action="store_true")

    run_map = sub.add_parser("run-map", help="校验并通过 SC2Switcher 直载地图")
    run_map.add_argument("map")
    run_map.add_argument("--game-root", default=r"I:\StarCraft II")
    run_map.add_argument("--test-name", default="AgentMapTest.SC2Map")
    run_map.add_argument("--displaymode", type=int, choices=[0, 2], default=2)
    run_map.add_argument("--windowed", action="store_true")
    run_map.add_argument("--melee-mod", default="Void")
    run_map.add_argument("--difficulty", type=int, default=2)
    run_map.add_argument("--speed", type=int, default=2)

    verify_editor_open_parser = sub.add_parser("verify-editor-open", help="无截图验证真实 SC2Editor 打开地图")
    verify_editor_open_parser.add_argument("map")
    verify_editor_open_parser.add_argument("--editor-path", default=r"I:\StarCraft II\Support64\SC2Editor_x64.exe")
    verify_editor_open_parser.add_argument("--timeout", type=float, default=45.0)
    verify_editor_open_parser.add_argument("--uid", default="s2_cn",
                                           help="国服编辑器账号标识，默认 s2_cn；传空字符串则不带")

    upload_audit = sub.add_parser("upload-audit", help="检查地图上传前的完整性、元数据和依赖")
    upload_audit.add_argument("map")
    upload_audit.add_argument("--json", action="store_true")
    upload_audit.add_argument("--verify-editor-open", action="store_true")
    upload_audit.add_argument("--editor-path", default=r"I:\StarCraft II\Support64\SC2Editor_x64.exe")
    upload_audit.add_argument("--timeout", type=float, default=45.0)

    finalize_map = sub.add_parser("finalize-map", help="上传审计通过后原子产出交付地图")
    finalize_map.add_argument("map")
    finalize_map.add_argument("output")
    finalize_map.add_argument("--verify-editor-open", action="store_true")
    finalize_map.add_argument("--editor-path", default=r"I:\StarCraft II\Support64\SC2Editor_x64.exe")
    finalize_map.add_argument("--timeout", type=float, default=45.0)

    xml_get = sub.add_parser("xml-get", help="查询 XML 元素")
    xml_get.add_argument("map")
    xml_get.add_argument("member")
    xml_get.add_argument("--tag", default="*")
    xml_get.add_argument("--id")
    xml_get.add_argument("--index")
    xml_get.add_argument("--json", action="store_true")

    xml_set = sub.add_parser("xml-set", help="设置 XML 元素属性或文本")
    xml_set.add_argument("map")
    xml_set.add_argument("member")
    xml_set.add_argument("tag")
    xml_set.add_argument("output")
    xml_set.add_argument("--id")
    xml_set.add_argument("--index")
    xml_set.add_argument("--attr", action="append", default=[])
    xml_set.add_argument("--text")
    xml_set.add_argument("--create", action="store_true")
    xml_set.add_argument("--parent-tag")
    xml_set.add_argument("--parent-id")
    xml_set.add_argument("--parent-index")

    xml_remove = sub.add_parser("xml-remove", help="删除 XML 元素")
    xml_remove.add_argument("map")
    xml_remove.add_argument("member")
    xml_remove.add_argument("tag")
    xml_remove.add_argument("output")
    xml_remove.add_argument("--id")
    xml_remove.add_argument("--index")

    apply_plan = sub.add_parser("apply-plan", help="一次提交多个编辑操作并单次落盘")
    apply_plan.add_argument("map")
    apply_plan.add_argument("plan", help="JSON 操作计划文件")
    apply_plan.add_argument("output")
    apply_plan.add_argument("--json", action="store_true")
    apply_plan.add_argument("--dry-run", action="store_true", help="只预演，不写文件")

    preload_list = sub.add_parser("preload-list", help="列出 Preload 资源")
    preload_list.add_argument("map")
    preload_list.add_argument("--json", action="store_true")

    add_preload = sub.add_parser("add-preload", help="追加 Preload 资源")
    add_preload.add_argument("map")
    add_preload.add_argument("kind", choices=["Actor", "Terrain", "Unit"])
    add_preload.add_argument("id")
    add_preload.add_argument("output")

    remove_preload = sub.add_parser("remove-preload", help="删除 Preload 资源")
    remove_preload.add_argument("map")
    remove_preload.add_argument("kind", choices=["Actor", "Terrain", "Unit"])
    remove_preload.add_argument("id")
    remove_preload.add_argument("output")

    document_info = sub.add_parser("document-info", help="读取 DocInfo 字段与依赖列表")
    document_info.add_argument("map")
    document_info.add_argument("--json", action="store_true")

    set_metadata = sub.add_parser("set-metadata", help="设置 DocumentHeader 名称/作者/描述")
    set_metadata.add_argument("map")
    set_metadata.add_argument("output")
    set_metadata.add_argument("--name")
    set_metadata.add_argument("--author")
    set_metadata.add_argument("--description")

    add_dependency = sub.add_parser("add-dependency", help="追加 DocumentInfo 依赖")
    add_dependency.add_argument("map")
    add_dependency.add_argument("dependency")
    add_dependency.add_argument("output")

    remove_dependency = sub.add_parser("remove-dependency", help="按文件路径删除 DocumentInfo 依赖")
    remove_dependency.add_argument("map")
    remove_dependency.add_argument("dependency")
    remove_dependency.add_argument("output")

    map_info = sub.add_parser("map-info", help="读取 MapInfo 版本与玩家槽位")
    map_info.add_argument("map")
    map_info.add_argument("--json", action="store_true")

    set_players = sub.add_parser("set-map-player-slots", help="设置 MapInfo 人类玩家槽位")
    set_players.add_argument("map")
    set_players.add_argument("max_players", type=int)
    set_players.add_argument("output")
    set_players.add_argument("--remove-computer-players", action="store_true")

    regions_list = sub.add_parser("regions-list", help="列出 Regions 区域")
    regions_list.add_argument("map")
    regions_list.add_argument("--json", action="store_true")

    create_region = sub.add_parser("create-region", help="创建圆形区域")
    create_region.add_argument("map")
    create_region.add_argument("name")
    create_region.add_argument("center", help="x,y")
    create_region.add_argument("radius")
    create_region.add_argument("output")
    create_region.add_argument("--id")

    remove_region = sub.add_parser("remove-region", help="删除区域")
    remove_region.add_argument("map")
    remove_region.add_argument("id")
    remove_region.add_argument("output")

    objects_list = sub.add_parser("objects-list", help="列出 Objects 中的单位、装饰物和点")
    objects_list.add_argument("map")
    objects_list.add_argument("--json", action="store_true")

    place_object = sub.add_parser("place-object", help="放置 ObjectUnit/ObjectDoodad/ObjectPoint")
    place_object.add_argument("map")
    place_object.add_argument("kind")
    place_object.add_argument("type")
    place_object.add_argument("position", help="x,y,z")
    place_object.add_argument("output")
    place_object.add_argument("--id")
    place_object.add_argument("--rotation")
    place_object.add_argument("--scale", help="x,y,z")
    place_object.add_argument("--player", type=int, help="ObjectUnit owner, 0..15")

    place_start = sub.add_parser("place-start-location", help="放置 StartLoc 出生点")
    place_start.add_argument("map")
    place_start.add_argument("position", help="x,y,z")
    place_start.add_argument("output")
    place_start.add_argument("--id")

    remove_object = sub.add_parser("remove-object", help="删除 Objects 中的单位、装饰物或点")
    remove_object.add_argument("map")
    remove_object.add_argument("id")
    remove_object.add_argument("output")

    catalog_list = sub.add_parser("catalog-list", help="列出 Catalog XML 记录")
    catalog_list.add_argument("map")
    catalog_list.add_argument("--member", default=r"Base.SC2Data\GameData\UnitData.xml")
    catalog_list.add_argument("--json", action="store_true")

    clone_record = sub.add_parser("clone-record", help="深拷贝 Catalog 记录")
    clone_record.add_argument("map")
    clone_record.add_argument("source_id")
    clone_record.add_argument("new_id")
    clone_record.add_argument("output")
    clone_record.add_argument("--member", default=r"Base.SC2Data\GameData\UnitData.xml")
    clone_record.add_argument("--parent-id")

    remove_record = sub.add_parser("remove-record", help="删除 Catalog 记录")
    remove_record.add_argument("map")
    remove_record.add_argument("id")
    remove_record.add_argument("output")
    remove_record.add_argument("--member", default=r"Base.SC2Data\GameData\UnitData.xml")

    trigger_list = sub.add_parser("trigger-list", help="列出 TriggerData 触发器和函数调用")
    trigger_list.add_argument("map")
    trigger_list.add_argument("--json", action="store_true")

    trigger_search = sub.add_parser("trigger-search", help="搜索触发器/TriggerStrings/MapScript 文本")
    trigger_search.add_argument("map")
    trigger_search.add_argument("query")
    trigger_search.add_argument("--regex", action="store_true")
    trigger_search.add_argument("--limit", type=int, default=100)
    trigger_search.add_argument("--json", action="store_true")

    set_trigger_name = sub.add_parser("set-trigger-name", help="修改 TriggerStrings 中的触发器名称")
    set_trigger_name.add_argument("map")
    set_trigger_name.add_argument("id")
    set_trigger_name.add_argument("name")
    set_trigger_name.add_argument("output")

    trigger_plan = sub.add_parser("trigger-plan", help="执行触发器级 XML 编辑计划")
    trigger_plan.add_argument("map")
    trigger_plan.add_argument("plan", help="JSON 触发器计划文件")
    trigger_plan.add_argument("output")
    trigger_plan.add_argument("--regenerate", action="store_true",
                              help="同一次原子写入中重生成 MapScript")
    trigger_plan.add_argument("--function-map", help="Library:Id 到 Galaxy 函数名的 JSON 映射")
    trigger_plan.add_argument("--library-map", help="Library 到 include/init 的 JSON 映射")
    trigger_plan.add_argument("--map-name")
    trigger_plan.add_argument("--json", action="store_true")

    terrain_info = sub.add_parser("terrain-info", help="读取并校验地形二进制概况")
    terrain_info.add_argument("map")

    terrain_vertex = sub.add_parser("terrain-vertex", help="读取单个地形顶点高度")
    terrain_vertex.add_argument("map")
    terrain_vertex.add_argument("x", type=int)
    terrain_vertex.add_argument("y", type=int)

    terrain_cell = sub.add_parser("terrain-cell", help="读取单个地形格 flags/纹理/悬崖")
    terrain_cell.add_argument("map")
    terrain_cell.add_argument("x", type=int)
    terrain_cell.add_argument("y", type=int)

    terrain_plan = sub.add_parser("terrain-plan", help="执行地形二进制编辑计划")
    terrain_plan.add_argument("map")
    terrain_plan.add_argument("plan", help="JSON 地形计划文件")
    terrain_plan.add_argument("output")
    terrain_plan.add_argument("--json", action="store_true")

    set_player_race = sub.add_parser("set-player-race", help="在 InitMap 中设置玩家种族")
    set_player_race.add_argument("map")
    set_player_race.add_argument("output")
    set_player_race.add_argument("player", type=int)
    set_player_race.add_argument("race", choices=["Neutral", "Protoss", "Terran", "Zerg"])

    configure_production = sub.add_parser("configure-unit-production", help="原子写入训练链、供能脚本与版本时间戳")
    configure_production.add_argument("map")
    configure_production.add_argument("output")
    configure_production.add_argument("producer")
    configure_production.add_argument("base_ability")
    configure_production.add_argument("base_unit")
    configure_production.add_argument("new_unit")
    configure_production.add_argument("--train-index", default="Train4")
    configure_production.add_argument("--minerals", type=int, default=0)
    configure_production.add_argument("--vespene", type=int, default=0)
    configure_production.add_argument("--power-position", help="同玩家 Pylon 的 x,y[,z]")
    configure_production.add_argument("--player", type=int, default=1)
    configure_production.add_argument("--keep-alive-player", type=int, default=3)
    configure_production.add_argument("--issue-train-order", action="store_true")
    configure_production.add_argument("--select-producer", action="store_true")

    place_power_source = sub.add_parser("place-power-source", help="为同玩家建筑放置供能塔")
    place_power_source.add_argument("map")
    place_power_source.add_argument("output")
    place_power_source.add_argument("facility_type")
    place_power_source.add_argument("player", type=int)
    place_power_source.add_argument("position", help="x,y[,z]")
    place_power_source.add_argument("--pylon-type", default="Pylon")
    place_power_source.add_argument("--power-radius", type=float, default=5.5)

    remove_empty_computers = sub.add_parser("remove-empty-computers", help="移除没有单位的电脑槽位")
    remove_empty_computers.add_argument("map")
    remove_empty_computers.add_argument("output")

    production_audit = sub.add_parser("production-audit", help="审计本地供能、种族、费用与判负规则")
    production_audit.add_argument("map")
    production_audit.add_argument("--facility-type", default="RoboticsFacility")
    production_audit.add_argument("--unit", default="Immortal")
    production_audit.add_argument("--ability", default="RoboticsFacilityTrain")
    production_audit.add_argument("--train-index", default="Train4")
    production_audit.add_argument("--power-radius", type=float, default=5.5)

    regenerate = sub.add_parser("regenerate-mapscript", help="从 TriggerData 离线重生成 MapScript")
    regenerate.add_argument("map")
    regenerate.add_argument("output")
    regenerate.add_argument("--function-map", help="Library:Id 到 Galaxy 函数名的 JSON 映射")
    regenerate.add_argument("--library-map", help="Library 到 include/init 的 JSON 映射")
    regenerate.add_argument("--map-name")
    regenerate.add_argument("--json", action="store_true")
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "capabilities":
        print(json.dumps(editor_capabilities(), ensure_ascii=False, indent=2))
        return 0
    if args.command == "inspect":
        result = AgentMapEditor(args.map).inspect()
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(f"{result['path']} | {result['block_count']} blocks | {result['member_count']} members")
            for row in result["members"]:
                print(f"{row['block']:3d} {row['size']:8d} {row['stored_size']:8d} {row['name']}")
        return 0
    if args.command == "het-lookup":
        with AgentMapEditor(args.map) as editor:
            member = normalize_member(args.member)
            result = {"member": member, "block": editor.het_lookup(member)}
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
              else json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "read":
        with AgentMapEditor(args.map) as editor:
            data = editor.read(args.member)
            if args.output:
                out = Path(args.output)
                if out.resolve() == editor.path.resolve():
                    raise ValueError("输出不能覆盖源图")
                AgentMapEditor._atomic_write(out, data)
            else:
                sys.stdout.buffer.write(data)
        return 0
    if args.command == "replace":
        result = AgentMapEditor(args.map).replace(args.member, Path(args.input).read_bytes(), args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "add-file":
        with AgentMapEditor(args.map) as editor:
            result = editor.add_file(args.member, Path(args.input).read_bytes(), args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "delete-file":
        with AgentMapEditor(args.map) as editor:
            result = editor.delete_file(args.member, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "validate":
        result = AgentMapEditor(args.map).validate(
            allow_header_md5_mismatch=args.allow_header_md5_mismatch)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else "校验通过")
        return 0
    if args.command == "diff":
        result = diff_maps(args.left, args.right, semantic=args.semantic)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "upload-audit":
        result = audit_upload(args.map, verify_editor_open_map=args.verify_editor_open,
                              editor_path=args.editor_path, timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json
              else ("上传审计通过" if result["ready"] else "上传审计未通过"))
        return 0 if result["ready"] else 1
    if args.command == "finalize-map":
        result = finalize_map(args.map, args.output,
                              verify_editor_open_map=args.verify_editor_open,
                              editor_path=args.editor_path, timeout=args.timeout)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "run-map":
        result = launch_test_map(
            args.map, game_root=args.game_root, test_name=args.test_name,
            displaymode=args.displaymode, windowed=args.windowed,
            melee_mod=args.melee_mod, difficulty=args.difficulty, speed=args.speed)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "verify-editor-open":
        result = verify_editor_open(args.map, editor_path=args.editor_path, timeout=args.timeout,
                                uid=args.uid or None)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    if args.command == "verify-roundtrip":
        result = verify_roundtrip(
            args.left, args.right, mode=args.mode,
            allow_change=args.allow_change, require_unchanged=args.require_unchanged,
            expect_cost_zero=args.expect_cost_zero)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    if args.command == "xml-get":
        result = AgentMapEditor(args.map).xml_get(args.member, args.tag, args.id, args.index)
        print(json.dumps(result, ensure_ascii=False, indent=2) if args.json else json.dumps(result, ensure_ascii=False))
        return 0
    if args.command == "xml-set":
        result = AgentMapEditor(args.map).xml_set(
            args.member, args.tag, args.output, element_id=args.id, index=args.index,
            attributes=_parse_attrs(args.attr), text=args.text, create=args.create,
            parent_tag=args.parent_tag, parent_id=args.parent_id, parent_index=args.parent_index)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "xml-remove":
        result = AgentMapEditor(args.map).xml_remove(
            args.member, args.tag, args.output, element_id=args.id, index=args.index)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "apply-plan":
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        with AgentMapEditor(args.map) as editor:
            result = editor.apply_plan(plan, args.output, dry_run=args.dry_run)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "preload-list":
        with AgentMapEditor(args.map) as editor:
            result = editor.preload_list()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "add-preload":
        with AgentMapEditor(args.map) as editor:
            result = editor.add_preload(args.kind, args.id, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "remove-preload":
        with AgentMapEditor(args.map) as editor:
            result = editor.remove_preload(args.kind, args.id, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "document-info":
        with AgentMapEditor(args.map) as editor:
            result = editor.document_info()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "set-metadata":
        with AgentMapEditor(args.map) as editor:
            result = editor.set_metadata(
                args.output, name=args.name, author=args.author,
                description=args.description)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "add-dependency":
        with AgentMapEditor(args.map) as editor:
            result = editor.add_dependency(args.dependency, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "remove-dependency":
        with AgentMapEditor(args.map) as editor:
            result = editor.remove_dependency(args.dependency, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "map-info":
        with AgentMapEditor(args.map) as editor:
            result = editor.map_info()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "set-map-player-slots":
        with AgentMapEditor(args.map) as editor:
            result = editor.set_map_player_slots(args.max_players, args.output,
                                                 remove_computer_players=args.remove_computer_players)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "regions-list":
        with AgentMapEditor(args.map) as editor:
            result = editor.regions_list()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "create-region":
        with AgentMapEditor(args.map) as editor:
            result = editor.create_region(args.name, args.center, args.radius, args.output,
                                          region_id=args.id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "remove-region":
        with AgentMapEditor(args.map) as editor:
            result = editor.remove_region(args.id, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "remove-object":
        with AgentMapEditor(args.map) as editor:
            result = editor.remove_object(args.id, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "objects-list":
        with AgentMapEditor(args.map) as editor:
            result = editor.objects_list()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "place-object":
        with AgentMapEditor(args.map) as editor:
            result = editor.place_object(args.kind, args.type, args.position, args.output,
                                         object_id=args.id, rotation=args.rotation, scale=args.scale,
                                         player=args.player)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "place-start-location":
        with AgentMapEditor(args.map) as editor:
            result = editor.place_start_location(args.position, args.output, object_id=args.id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "catalog-list":
        with AgentMapEditor(args.map) as editor:
            result = editor.catalog_list(args.member)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "clone-record":
        with AgentMapEditor(args.map) as editor:
            result = editor.clone_catalog_record(args.source_id, args.new_id, args.output,
                                                 member=args.member, parent_id=args.parent_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "remove-record":
        with AgentMapEditor(args.map) as editor:
            result = editor.remove_catalog_record(args.id, args.output, member=args.member)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "trigger-list":
        with AgentMapEditor(args.map) as editor:
            result = editor.trigger_list()
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "trigger-search":
        with AgentMapEditor(args.map) as editor:
            result = editor.trigger_search(args.query, regex=args.regex, limit=args.limit)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "set-trigger-name":
        with AgentMapEditor(args.map) as editor:
            result = editor.set_trigger_name(args.id, args.name, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "trigger-plan":
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        function_names = _parse_function_map(args.function_map) if args.function_map else None
        library_inits = library_includes = None
        if args.library_map:
            library_inits, library_includes = _parse_library_map(args.library_map)
        with AgentMapEditor(args.map) as editor:
            result = editor.apply_trigger_plan(
                plan, args.output, regenerate=args.regenerate,
                function_names=function_names, map_name=args.map_name,
                library_inits=library_inits, library_includes=library_includes)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "terrain-info":
        with AgentMapEditor(args.map) as editor:
            result = terrain_editor.terrain_summary(editor)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "terrain-vertex":
        with AgentMapEditor(args.map) as editor:
            result = terrain_editor.get_vertex(editor, args.x, args.y)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "terrain-cell":
        with AgentMapEditor(args.map) as editor:
            result = terrain_editor.get_cell(editor, args.x, args.y)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "terrain-plan":
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        with AgentMapEditor(args.map) as editor:
            result = terrain_editor.apply_terrain_plan(editor, plan, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "set-player-race":
        with AgentMapEditor(args.map) as editor:
            result = editor.set_player_race(args.player, args.race, args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "configure-unit-production":
        with AgentMapEditor(args.map) as editor:
            result = editor.configure_unit_production(
                args.producer, args.base_ability, args.base_unit, args.new_unit,
                args.output, train_index=args.train_index, minerals=args.minerals,
                vespene=args.vespene, power_position=args.power_position,
                player=args.player, keep_alive_player=args.keep_alive_player,
                issue_train_order=args.issue_train_order,
                select_producer=args.select_producer)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "place-power-source":
        with AgentMapEditor(args.map) as editor:
            result = editor.place_power_source(
                args.facility_type, args.player, args.position, args.output,
                pylon_type=args.pylon_type, power_radius=args.power_radius)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "remove-empty-computers":
        with AgentMapEditor(args.map) as editor:
            result = editor.remove_empty_computer_players(args.output)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "production-audit":
        with AgentMapEditor(args.map) as editor:
            result = editor.production_audit(
                facility_type=args.facility_type, unit_id=args.unit,
                ability_id=args.ability, train_index=args.train_index,
                power_radius=args.power_radius)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    if args.command == "regenerate-mapscript":
        function_names = _parse_function_map(args.function_map) if args.function_map else None
        library_inits = library_includes = None
        if args.library_map:
            library_inits, library_includes = _parse_library_map(args.library_map)
        with AgentMapEditor(args.map) as editor:
            result = editor.regenerate_mapscript(
                args.output, function_names=function_names, map_name=args.map_name,
                library_inits=library_inits, library_includes=library_includes)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    return 2


def cli(argv: list[str] | None = None) -> int:
    try:
        return main(argv)
    except (KeyError, ValueError, OSError, ET.ParseError) as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)},
                         ensure_ascii=False), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(cli())
