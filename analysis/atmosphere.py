# -*- coding: utf-8 -*-
"""SC2 游戏大厅氛围编辑核心（地形外观 + 大厅缩略图 + 元数据）。

只使用已验证的安全写入路径：
- t3Terrain.xml：tileSet/纹理名/uvtiling（analysis.sc2_editor terrain-set）；
- Minimap.tga：128x128 24-bit TGA，由 t3HeightMap 渲染；
- 地图元数据：AgentMapEditor.set_metadata。

不做：高度图/纹理掩码/悬崖二进制写入、DDS/M3 转换、光照资产替换。
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import os
import struct
import sys
import xml.etree.ElementTree as ET
from contextlib import redirect_stdout
from pathlib import Path
HERE = Path(__file__).resolve().parent
PROJ = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
if str(HERE / "gui") not in sys.path:
    sys.path.insert(0, str(HERE / "gui"))

from editor_agent import AgentMapEditor  # noqa: E402
import sc2_editor  # noqa: E402

PRESETS_PATH = PROJ / "plugins" / "sc2-atmosphere" / "presets.json"
MINIMAP_SIZE = 128
TGA_FOOTER = b"\x00" * 8 + b"TRUEVISION-XFILE.\x00"
PALETTES = {
    "char": ((24, 28, 18), (150, 140, 105)),
    "rust": ((35, 18, 10), (190, 110, 55)),
    "clean": ((15, 28, 32), (150, 185, 185)),
    "wreck": ((22, 18, 26), (140, 120, 130)),
    "rocky": ((28, 26, 24), (150, 145, 135)),
    "mono": ((0, 0, 0), (255, 255, 255)),
}


def load_presets() -> dict:
    if not PRESETS_PATH.is_file():
        return {}
    return json.loads(PRESETS_PATH.read_text(encoding="utf-8"))


def _terrain_info(editor: AgentMapEditor) -> dict:
    root = ET.fromstring(editor.read("t3Terrain.xml"))
    if root.tag != "terrain":
        raise ValueError("t3Terrain.xml 根元素不是 terrain")
    height_map = root.find("heightMap")
    if height_map is None:
        raise ValueError("t3Terrain.xml 缺少 heightMap")
    textures = [{"index": int(item.get("i", -1)), "name": item.get("name") or ""}
                for item in height_map.findall("textureList/texture")]
    texture_sets = [{"index": int(item.get("i", -1)), "name": item.get("name") or ""}
                    for item in height_map.findall("textureSetList/textureSet")]
    return {
        "version": root.get("version"),
        "tileSet": height_map.get("tileSet"),
        "dim": height_map.get("dim"),
        "offset": height_map.get("offset"),
        "scale": height_map.get("scale"),
        "uvtiling": height_map.get("uvtiling"),
        "textures": textures,
        "textureSets": texture_sets,
    }


def _map_info(editor: AgentMapEditor) -> dict:
    try:
        return editor.map_info()
    except Exception:
        return {}


def _tga_info(data: bytes) -> dict:
    if len(data) < 18:
        return {"error": "TGA 太小"}
    id_length, cmap_type, image_type = data[0], data[1], data[2]
    width, height = struct.unpack_from("<HH", data, 12)
    bpp = data[16]
    return {
        "image_type": image_type,
        "width": width,
        "height": height,
        "bpp": bpp,
        "id_length": id_length,
        "cmap_type": cmap_type,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }


def atmosphere_info(map_path: str | os.PathLike[str]) -> dict:
    path = Path(map_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f"地图不存在: {path}")
    with AgentMapEditor(path) as editor:
        terrain = _terrain_info(editor)
        map_info = _map_info(editor)
        metadata = {}
        try:
            strings = AgentMapEditor._document_header_strings(editor.read("DocumentHeader"))
            metadata = {
                "name": strings.get("DocInfo/Name"),
                "author": strings.get("DocInfo/Author"),
                "description": strings.get("DocInfo/DescLong"),
            }
        except Exception:
            metadata = {}
        minimap = None
        if editor.map._find_named_block("Minimap.tga") is not None:
            minimap = _tga_info(editor.read("Minimap.tga"))
    tileset = map_info.get("tileset") or terrain.get("tileSet")
    presets = {name: {"label": item.get("label", name),
                      "description": item.get("description", "")}
               for name, item in load_presets().items()
               if tileset in item.get("tilesets", [])}
    return {
        "map": str(path),
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "tileset": tileset,
        "theme": map_info.get("theme"),
        "dim": terrain["dim"],
        "uvtiling": terrain["uvtiling"],
        "textures": [item for item in terrain["textures"] if item["name"]],
        "textureSets": [item for item in terrain["textureSets"] if item["name"]],
        "metadata": metadata,
        "minimap": minimap,
        "presets": presets,
        "limits": [
            "只写 t3Terrain.xml 的 tileSet/纹理名/uvtiling；高度图/纹理掩码/悬崖二进制"
            "请走 editor_agent terrain-plan，不在氛围层改",
            "Minimap.tga 固定 128x128 24-bit TGA，由 t3HeightMap 渲染；"
            "游戏内小地图是运行时重绘的，不读这个资产（它是大厅/选图缩略图）",
            "不替换光照资产；theme 字符串只读展示",
        ],
    }


def _percentile(values: list[int], fraction: float) -> int:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(len(ordered) * fraction)))
    return ordered[index]


def _heightmap(editor: AgentMapEditor, dim: str | None) -> tuple[int, int, list[int]] | None:
    if not dim:
        return None
    parts = dim.split()
    if len(parts) < 2:
        return None
    width, height = int(parts[0]), int(parts[1])
    if width <= 0 or height <= 0 or width * height > 4_000_000:
        return None
    data = editor.read("t3HeightMap")
    if len(data) < 32 + width * height * 6:
        return None
    values = [struct.unpack_from("<h", data, 32 + index * 6)[0]
              for index in range(width * height)]
    return width, height, values


def render_minimap_tga(map_path: str | os.PathLike[str], palette: str = "auto",
                       size: int = MINIMAP_SIZE) -> bytes:
    """从 t3HeightMap 渲染 128x128 24-bit TGA（含 TGA 2.0 footer）。"""
    from PIL import Image

    path = Path(map_path).resolve()
    with AgentMapEditor(path) as editor:
        terrain = _terrain_info(editor)
        heightmap = _heightmap(editor, terrain["dim"])
    palette_name = palette if palette in PALETTES else "char"
    low, high = PALETTES[palette_name]

    if heightmap is None:
        colors = [tuple((low[i] + high[i]) // 2 for i in range(3))] * (size * size)
        width = height = size
    else:
        width, height, values = heightmap
        floor = _percentile(values, 0.02)
        ceiling = _percentile(values, 0.98)
        span = max(1, ceiling - floor)
        flat = ceiling <= floor
        rgb = bytearray(width * height * 3)
        for y in range(height):
            row = y * width
            for x in range(width):
                value = 0.5 if flat else (values[row + x] - floor) / span
                value = max(0.0, min(1.0, value))
                # 简单 hillshade：西北方向光，让平坦地图也有层次
                left = values[row + max(0, x - 1)]
                right = values[row + min(width - 1, x + 1)]
                up = values[max(0, y - 1) * width + x]
                down = values[min(height - 1, y + 1) * width + x]
                shade = 0.75 + (right - left + down - up) / (span * 8.0)
                shade = max(0.55, min(1.35, shade))
                pos = (row + x) * 3
                for channel in range(3):
                    color = low[channel] + (high[channel] - low[channel]) * value
                    rgb[pos + channel] = max(0, min(255, int(color * shade)))
        image = Image.frombytes("RGB", (width, height), bytes(rgb))
        image = image.resize((size, size), Image.LANCZOS)
        width = height = size
        rgb = bytearray(image.tobytes())

    header = struct.pack("<BBBHHBHHHHBB", 0, 0, 2, 0, 0, 0, 0, 0,
                         width, height, 24, 0x20)
    bgr = bytearray(width * height * 3)
    for index in range(width * height):
        r, g, b = rgb[index * 3:index * 3 + 3]
        bgr[index * 3:index * 3 + 3] = bytes((b, g, r))
    return header + bytes(bgr) + TGA_FOOTER


def render_map_png(map_path: str | os.PathLike[str], out_path: str | os.PathLike[str],
                   *, palette: str = "auto", size: int = 512,
                   include_objects: bool = True) -> dict:
    """俯视 PNG：地形高度 hillshade + 单位/装饰物/点叠加。

    不是资产级渲染，只给模型/用户判断布局：资源点、基地、路径、单位分布。
    include_objects=False 时只渲染地形，Web 编辑器会自己叠加可交互标记。
    """
    from PIL import Image, ImageDraw

    path = Path(map_path).resolve()
    out = Path(out_path).resolve()
    size = max(64, min(2048, int(size)))
    with AgentMapEditor(path) as editor:
        terrain = _terrain_info(editor)
        heightmap = _heightmap(editor, terrain["dim"])
        objects_root = None
        if include_objects:
            try:
                objects_root = ET.fromstring(editor.read("Objects"))
            except (KeyError, ET.ParseError):
                objects_root = None
    palette_name = palette if palette in PALETTES else "char"
    low, high = PALETTES[palette_name]
    if heightmap is None:
        width = height = 128
        values = [0] * (width * height)
    else:
        width, height, values = heightmap
    floor = _percentile(values, 0.02)
    ceiling = _percentile(values, 0.98)
    span = max(1, ceiling - floor)
    flat = ceiling <= floor
    rgb = bytearray(width * height * 3)
    for y in range(height):
        row = y * width
        for x in range(width):
            value = 0.5 if flat else (values[row + x] - floor) / span
            value = max(0.0, min(1.0, value))
            left = values[row + max(0, x - 1)]
            right = values[row + min(width - 1, x + 1)]
            up = values[max(0, y - 1) * width + x]
            down = values[min(height - 1, y + 1) * width + x]
            shade = 0.75 + (right - left + down - up) / (span * 8.0)
            shade = max(0.55, min(1.35, shade))
            pos = (row + x) * 3
            for channel in range(3):
                color = low[channel] + (high[channel] - low[channel]) * value
                rgb[pos + channel] = max(0, min(255, int(color * shade)))
    image = Image.frombytes("RGB", (width, height), bytes(rgb))
    image = image.resize((size, size), Image.LANCZOS)
    draw = ImageDraw.Draw(image)
    colors = {1: (220, 70, 60), 2: (70, 130, 220), 3: (80, 190, 120),
              4: (220, 190, 70), 5: (180, 100, 220), 6: (230, 130, 60),
              7: (90, 210, 210), 8: (230, 120, 180)}
    counts = {"units": 0, "doodads": 0, "points": 0}
    if objects_root is not None:
        for item in objects_root:
            if item.tag not in ("ObjectUnit", "ObjectDoodad", "ObjectPoint"):
                continue
            raw = item.get("Position") or ""
            try:
                x_text, y_text = raw.split(",")[:2]
                x = float(x_text)
                y = float(y_text)
            except (TypeError, ValueError):
                continue
            px = int(x / max(1, width) * size)
            py = int((1.0 - y / max(1, height)) * size)
            if not (0 <= px < size and 0 <= py < size):
                continue
            if item.tag == "ObjectUnit":
                counts["units"] += 1
                color = colors.get(int(item.get("Player") or 0), (240, 240, 240))
                radius = 2
            elif item.tag == "ObjectDoodad":
                counts["doodads"] += 1
                color = (160, 120, 80)
                radius = 1
            else:
                counts["points"] += 1
                color = (240, 240, 240)
                radius = 1
            draw.ellipse((px - radius, py - radius, px + radius, py + radius),
                         fill=color)
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out, format="PNG")
    return {"output": str(out), "width": size, "height": size,
            "source_width": width, "source_height": height,
            "palette": palette_name, **counts}


def _run_terrain_set(current: Path, target: Path, *, tile_set: str | None,
                     textures: dict[int, str] | None, texture_sets: dict[int, str] | None,
                     uv_tiling: str | None) -> dict:
    argv = ["terrain-set", str(current), str(target), "--force"]
    if tile_set:
        argv += ["--tile-set", tile_set]
    for index, name in sorted((textures or {}).items()):
        argv += ["--texture", "%d=%s" % (index, name)]
    for index, name in sorted((texture_sets or {}).items()):
        argv += ["--texture-set", "%d=%s" % (index, name)]
    if uv_tiling:
        argv += ["--uv-tiling", uv_tiling]
    buffer = io.StringIO()
    try:
        with redirect_stdout(buffer):
            code = sc2_editor.main(argv)
    except SystemExit as exc:
        detail = exc.code if isinstance(exc.code, str) else "exit=%s" % exc.code
        raise RuntimeError("terrain-set 失败: %s" % detail)
    if code != 0:
        raise RuntimeError("terrain-set 失败（exit=%d）" % code)
    text = buffer.getvalue().strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise RuntimeError("terrain-set 输出不是 JSON: %r" % text[:400])


def apply_atmosphere(map_path: str | os.PathLike[str], out_path: str | os.PathLike[str], *,
                     preset: str | None = None, tile_set: str | None = None,
                     textures: dict[int, str] | None = None,
                     texture_sets: dict[int, str] | None = None,
                     uv_tiling: str | None = None,
                     name: str | None = None, author: str | None = None,
                     description: str | None = None,
                     minimap: str = "keep", minimap_palette: str = "auto",
                     force: bool = False, dry_run: bool = False) -> dict:
    source = Path(map_path).resolve()
    out = Path(out_path).resolve()
    if not source.is_file():
        raise FileNotFoundError(f"地图不存在: {source}")
    if out == source:
        raise ValueError("输出不能覆盖源图")
    if out.exists() and not force:
        raise ValueError(f"输出已存在（加 force 覆盖）: {out}")
    if minimap not in ("keep", "none", "heightmap"):
        raise ValueError(f"未知 minimap 模式: {minimap}（keep/none/heightmap）")

    info = atmosphere_info(source)
    merged_textures = dict(textures or {})
    merged_sets = dict(texture_sets or {})
    merged_uv = uv_tiling
    merged_tile_set = tile_set
    palette = minimap_palette
    preset_payload = None
    if preset:
        presets = load_presets()
        if preset not in presets:
            raise ValueError("未知氛围预设: %s（可用: %s）" % (preset, ", ".join(sorted(presets))))
        preset_payload = presets[preset]
        if info["tileset"] not in preset_payload.get("tilesets", []):
            raise ValueError("预设 %s 只适用于 %s，当前地图是 %s"
                             % (preset, "/".join(preset_payload.get("tilesets", [])),
                                info["tileset"]))
        if merged_uv is None:
            merged_uv = preset_payload.get("uv_tiling")
        if not merged_textures and preset_payload.get("textures"):
            names = preset_payload["textures"]
            available = len(info["textures"])
            if available:
                merged_textures = {index: names[index]
                                   for index in range(min(available, len(names)))}
        if palette == "auto":
            palette = preset_payload.get("palette", "auto")
    if palette == "auto":
        palette = "rust" if info["tileset"] == "BraxisAlpha" else "char"

    terrain_requested = bool(merged_tile_set or merged_textures or merged_sets or merged_uv)
    metadata_requested = any(value is not None for value in (name, author, description))
    minimap_requested = minimap not in ("keep", "none", None)
    warnings = (["只改 tileSet 不同步纹理/悬崖，可能失配；优先用纹理或 uvtiling"]
                if merged_tile_set and not merged_textures else [])
    if minimap_requested:
        with AgentMapEditor(source) as editor:
            minimap_available = editor.map._find_named_block("Minimap.tga") is not None
        if not minimap_available:
            warnings.append("地图没有 Minimap.tga，跳过缩略图")
            minimap_requested = False
    if not (terrain_requested or metadata_requested or minimap_requested):
        raise ValueError("没有请求任何修改")

    planned_operations = []
    if terrain_requested:
        planned_operations.append("terrain-set")
    if metadata_requested:
        planned_operations.append("metadata")
    if minimap_requested:
        planned_operations.append("minimap:%s" % (palette if palette in PALETTES else "auto"))
    if dry_run:
        return {
            "dry_run": True,
            "source": str(source),
            "preset": preset,
            "preset_meta": preset_payload,
            "tileset": info["tileset"],
            "operations": planned_operations,
            "textures": merged_textures,
            "uv_tiling": merged_uv,
            "tile_set": merged_tile_set,
            "metadata": {"name": name, "author": author, "description": description},
            "minimap": ({"mode": "heightmap", "width": MINIMAP_SIZE,
                         "height": MINIMAP_SIZE, "palette": palette}
                        if minimap_requested else None),
            "warnings": warnings,
        }

    out.parent.mkdir(parents=True, exist_ok=True)
    token = "%d-%d" % (os.getpid(), int.from_bytes(os.urandom(4), "little"))
    stage = out.parent / (out.stem + ".atmo" + token + ".SC2Map")
    current = out.parent / (out.stem + ".atmo" + token + ".base.SC2Map")
    operations = []
    result = {}
    try:
        current.write_bytes(source.read_bytes())
        if terrain_requested:
            _run_terrain_set(current, stage, tile_set=merged_tile_set,
                             textures=merged_textures, texture_sets=merged_sets,
                             uv_tiling=merged_uv)
            os.replace(stage, current)
            operations.append("terrain-set")
        if metadata_requested:
            with AgentMapEditor(current) as editor:
                editor.set_metadata(stage, name=name, author=author, description=description)
            os.replace(stage, current)
            operations.append("metadata")
        if minimap_requested:
            palette_name = palette if palette in PALETTES else "auto"
            tga = render_minimap_tga(current, palette=palette_name)
            with AgentMapEditor(current) as editor:
                editor.replace("Minimap.tga", tga, stage)
            os.replace(stage, current)
            operations.append("minimap:%s" % palette_name)
            result["minimap"] = _tga_info(tga)
        os.replace(current, out)
        try:
            with AgentMapEditor(out) as editor:
                validation = editor.validate()
            validation_payload = {key: validation.get(key)
                                  for key in ("attributes", "bet", "het", "mapscript")}
        except Exception as exc:  # 外部来源容器的 HET 版本可能超出本机校验器认识范围
            validation_payload = {"error": "%s: %s" % (type(exc).__name__, exc)}
        result.update({
            "output": str(out),
            "operations": operations,
            "preset": preset,
            "preset_meta": preset_payload,
            "tileset": info["tileset"],
            "textures": merged_textures,
            "uv_tiling": merged_uv,
            "tile_set": merged_tile_set,
            "metadata": {"name": name, "author": author, "description": description},
            "warnings": warnings,
            "validation": validation_payload,
            "sha256": hashlib.sha256(out.read_bytes()).hexdigest(),
        })
        return result
    finally:
        for temp in (stage, current):
            try:
                if temp.exists() and temp != out:
                    temp.unlink()
            except OSError:
                # Windows 上句柄未释放时不要用清理异常掩盖原始错误
                pass


def _texture_specs(values) -> dict[int, str] | None:
    if not values:
        return None
    result = {}
    for value in values:
        index, separator, name = value.partition("=")
        if not separator or not index.isdigit():
            raise SystemExit("纹理格式必须是 INDEX=NAME: %r" % value)
        result[int(index)] = name
    return result


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SC2 游戏大厅氛围编辑（地形外观/缩略图/文案）")
    sub = parser.add_subparsers(dest="command", required=True)

    info = sub.add_parser("info", help="只读氛围信息")
    info.add_argument("map")

    presets = sub.add_parser("presets", help="列出预设")
    presets.add_argument("--tileset", default=None)

    minimap = sub.add_parser("minimap", help="只重渲染 Minimap.tga")
    minimap.add_argument("map")
    minimap.add_argument("out")
    minimap.add_argument("--palette", default="auto",
                         choices=["auto", "char", "rust", "clean", "wreck", "rocky", "mono"])
    minimap.add_argument("--force", action="store_true")

    apply = sub.add_parser("apply", help="应用预设或显式修改")
    apply.add_argument("map")
    apply.add_argument("out")
    apply.add_argument("--preset", default=None)
    apply.add_argument("--tile-set", default=None)
    apply.add_argument("--texture", action="append", default=None, metavar="INDEX=NAME")
    apply.add_argument("--texture-set", action="append", default=None, metavar="INDEX=NAME")
    apply.add_argument("--uv-tiling", default=None, metavar='"A B C D"')
    apply.add_argument("--name", default=None)
    apply.add_argument("--author", default=None)
    apply.add_argument("--description", default=None)
    apply.add_argument("--minimap", default="keep", choices=["keep", "none", "heightmap"])
    apply.add_argument("--palette", default="auto",
                       choices=["auto", "char", "rust", "clean", "wreck", "rocky", "mono"])
    apply.add_argument("--dry-run", action="store_true", help="只输出计划，不写文件")
    apply.add_argument("--force", action="store_true")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "info":
        payload = atmosphere_info(args.map)
    elif args.command == "presets":
        presets = load_presets()
        if args.tileset:
            presets = {name: item for name, item in presets.items()
                       if args.tileset in item.get("tilesets", [])}
        payload = {"presets": presets}
    elif args.command == "minimap":
        payload = apply_atmosphere(args.map, args.out, minimap="heightmap",
                                   minimap_palette=args.palette, force=args.force)
    else:
        payload = apply_atmosphere(
            args.map, args.out, preset=args.preset, tile_set=args.tile_set,
            textures=_texture_specs(args.texture),
            texture_sets=_texture_specs(args.texture_set),
            uv_tiling=args.uv_tiling, name=args.name, author=args.author,
            description=args.description, minimap=args.minimap,
            minimap_palette=args.palette, force=args.force, dry_run=args.dry_run)
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
