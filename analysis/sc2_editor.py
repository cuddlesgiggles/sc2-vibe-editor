# -*- coding: utf-8 -*-
"""SC2 地图编辑器 · Agent 统一入口（容器 + 组件 + 运行时验证）。

设计原则：
- 所有命令输出 JSON，方便 agent 直接消费；
- 写操作走 analysis.editor_agent（块偏移不动的原地路径）；
- 运行时判定走 analysis.gui.ab_probe（只认游戏客户端窗口 + Bank 回写）。

命令：
  capabilities                         能力清单（含已知边界）
  bank <name|path>                     读 .SC2Bank
  new  --template T --out M            从模板创建新图（元数据/槽位/脚本）
  terrain-info <map>                   只读地形概况（tileset/尺寸/纹理/悬崖）
  map-preview <map> <out.png>          俯视 PNG（地形 + 单位/装饰物/点）
  terrain-set  <map> <out>             安全写 t3Terrain.xml（纹理名/uvtiling；拒绝 dim 等）
  import-asset <map> <file> <out>      导入资源到 MPQ（可选 --preload Kind:Id）
  run   <map> [--bank NAME]            启动地图并判定是否进图
  probe <map> <galaxy> [--bank NAME]   临时替换 MapScript 后启动并判定
  verify <map> [--script G]            连跑两次（默认 tries=2）做验收
  galaxy-preflight <map>               外部 GalaxyScriptCompiler 静态编译预检
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "gui"))

from editor_agent import AgentMapEditor, editor_capabilities  # noqa: E402
import ab_probe  # noqa: E402
import galaxy_preflight  # noqa: E402

DOCS = Path(os.environ.get("SC2_DOCS", r"C:\Users\cuddl\Documents\StarCraft II"))
VERDICT_LOADED = "已进图"
VERDICT_BLACK = "无法打开地图"
VERDICT_CRASH = "崩溃/无窗口"
VERDICT_INVALID = "判据无效（窗口不在前台）"
VERDICT_SCRIPT = "脚本错误（Galaxy 编译失败）"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bank_candidates(name: str) -> list[Path]:
    raw = Path(name)
    if raw.is_absolute():
        return [raw]
    filename = name if name.lower().endswith(".sc2bank") else name + ".SC2Bank"
    out = [DOCS / "Banks" / filename]
    accounts = DOCS / "Accounts"
    if accounts.is_dir():
        out += sorted(accounts.glob("*/*/Banks/" + filename))
    return out


def read_bank(name: str) -> dict:
    """读取 SC2 Bank（XML）。找不到返回 {"found": False, "searched": [...]}。"""
    candidates = _bank_candidates(name)
    for path in candidates:
        if not path.is_file():
            continue
        root = ET.parse(path).getroot()
        sections = {}
        for section in root.findall("Section"):
            values = {}
            for key in section.findall("Key"):
                value = key.find("Value")
                if value is None:
                    values[key.get("name")] = None
                else:
                    values[key.get("name")] = dict(value.attrib)
            sections[section.get("name")] = values
        return {
            "found": True,
            "file": str(path),
            "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(path.stat().st_mtime)),
            "sections": sections,
        }
    return {"found": False, "searched": [str(p) for p in candidates]}


def _verdict(im) -> tuple[str, float | None, int | None]:
    if im is None:
        return VERDICT_CRASH, None, None
    black, colors = ab_probe.metrics(im)
    # 脚本编译失败时游戏仍会进图，只在左上角盖红字错误框；必须先于黑占比判定。
    if ab_probe.script_error(im):
        return VERDICT_SCRIPT, black, colors
    # 两个条件都坏才算打不开：夜间/深色地图的 HUD 颜色很丰富（colors 200+），
    # 但 black 可能 >0.85，不能单凭黑占比判死。
    if black > 0.85 and colors < 80:
        return VERDICT_BLACK, black, colors
    return VERDICT_LOADED, black, colors


def run_once(map_path: Path, wait: float, melee: str | None, bank: str | None) -> dict:
    try:
        im, shot = ab_probe.run(str(map_path), wait, melee=melee)
    except ab_probe.NotForeground:
        return {"verdict": VERDICT_INVALID}
    verdict, black, colors = _verdict(im)
    result = {
        "verdict": verdict,
        "black": None if black is None else round(black, 4),
        "colors": colors,
        "screenshot": shot,
    }
    if bank:
        result["bank"] = read_bank(bank)
    return result


def cmd_capabilities(_args) -> int:
    payload = {
        "schema_version": 1,
        "entrypoint": "python -m analysis.sc2_editor",
        "editor": editor_capabilities(),
        "runtime": {
            "operations": ["new", "terrain-info", "map-preview", "terrain-set",
                           "import-asset", "run", "probe", "verify", "bank",
                           "galaxy-preflight", "visual-editor"],
            "verdicts": [VERDICT_LOADED, VERDICT_BLACK, VERDICT_CRASH, VERDICT_INVALID,
                         VERDICT_SCRIPT],
            "rule": "只有游戏客户端窗口的像素算已进图；失败条件是 black>0.85 且 colors<80"
                    "（深色地图 HUD 颜色丰富，单看黑占比会误判）。"
                    "左上角出现 Galaxy 编译错误红字浮层一律判脚本错误，不算进图。"
                    "verify 连跑 N 次且每次都必须是已进图；Bank 只能作为脚本执行证据",
            "capture": "优先 PrintWindow(PW_RENDERFULLCONTENT)；返回纯黑时 Alt 解锁前台 + "
                       "ddagrab 桌面裁剪（窗口 TOPMOST 时后台也可裁）",
            "bank_dirs": [str(DOCS / "Banks"), str(DOCS / "Accounts" / "*" / "*" / "Banks")],
        },
        "launch_paths": {
            "-run": "SC2Switcher -run Test\\<name>.SC2Map（本地唯一可用）",
            "editor-test-document": "与 -run 等价（编辑器先复制地图到 Maps\\Test\\EditorTest.SC2Map）",
            "-testmod-components": "SC2Switcher -run Test\\<map>.SC2Map -testmod "
                                   "Mods\\<name>.SC2Components;ComponentList.SC2Components"
                                   "（未打包 mod 目录会真正合并 GameData；归档 .SC2Mod 无效）",
            "lobby-local-maps": "当前客户端已关闭本地未发布地图入口；需发布到 Arcade 才能走大厅",
        },
        "semantics": {
            "adopted": "B（2026-12-20 用户确认）",
            "add_file": "容器层新增：新块追加到块区末尾、原地改表；纯新名字只保证 "
                        "listfile/第三方工具可见，不保证游戏读取",
            "delete_file": "容器层删除：哈希表条目标 0xFFFFFFFE，块不动",
            "engine_visible_write": "只有 replace（同索引、新偏移/新内容，走 grow_tail）；"
                                    "需要新数据参与玩法时覆盖已有成员或把逻辑放进 Galaxy+Bank",
        },
        "limits": [
            "本地 -run / 编辑器 Test Document 不合并地图内 GameData；"
            "-testmod 只对未打包 .SC2Components 目录合并 mod GameData（归档 .SC2Mod 无效）",
            "引擎按打开容器时的块索引读核心组件；新增名字只保证容器层可见，不保证游戏读",
            "块偏移绝对不能移动；增删走追加 + 原地改表",
            "块后 16B MD5 并非只属于 SINGLE_UNIT：t3Terrain 的 0x84000200 也有，"
            "且游戏读它时会校验（HandleMD5BlockError）",
            "0x04000000(SECTOR_CRC) 的扇区表必须有 n+2 项、最后两项相等（空 CRC 槽）",
            "terrain-set 只写 tileSet/纹理名/uvtiling；高度/纹理/悬崖二进制用 "
            "editor_agent terrain-plan，dim/offset/scale 仍拒绝修改",
        ],
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_bank(args) -> int:
    result = read_bank(args.name)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("found") else 1


def cmd_run(args) -> int:
    map_path = Path(args.map).resolve()
    if not map_path.is_file():
        raise SystemExit("地图不存在: %s" % map_path)
    tries = []
    require_all = getattr(args, "require_all", False)
    attempts = 0
    max_attempts = args.tries * 3 if require_all else args.tries
    while len(tries) < args.tries and attempts < max_attempts:
        attempts += 1
        result = run_once(map_path, args.wait, args.melee, args.bank)
        # “窗口不在前台”是采集判据失效，不是地图失败；验收时重试而不是计入。
        if require_all and result["verdict"] == VERDICT_INVALID:
            time.sleep(2.0)
            continue
        tries.append(result)
        if result["verdict"] == VERDICT_LOADED and not require_all:
            break
        if len(tries) < args.tries:
            time.sleep(2.0)
    if not tries:
        verdict = VERDICT_INVALID
    elif any(t["verdict"] == VERDICT_SCRIPT for t in tries):
        verdict = VERDICT_SCRIPT
    elif require_all:
        verdict = VERDICT_LOADED if all(t["verdict"] == VERDICT_LOADED for t in tries) else \
            VERDICT_INVALID if all(t["verdict"] == VERDICT_INVALID for t in tries) else \
            VERDICT_CRASH if all(t["verdict"] == VERDICT_CRASH for t in tries) else \
            VERDICT_BLACK
    else:
        verdict = VERDICT_INVALID if all(t["verdict"] == VERDICT_INVALID for t in tries) else \
            VERDICT_LOADED if any(t["verdict"] == VERDICT_LOADED for t in tries) else \
            VERDICT_CRASH if all(t["verdict"] == VERDICT_CRASH for t in tries) else VERDICT_BLACK
    payload = {"map": str(map_path), "sha256": _sha256(map_path), "verdict": verdict,
               "tries": tries}
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if verdict == VERDICT_LOADED else 1


def cmd_probe(args) -> int:
    source = Path(args.map).resolve()
    galaxy = Path(args.galaxy).resolve()
    if not source.is_file() or not galaxy.is_file():
        raise SystemExit("地图或脚本不存在")
    out = Path(args.out).resolve() if args.out else \
        PROJ / "build" / "ab" / (source.stem + "_probe.SC2Map")
    out.parent.mkdir(parents=True, exist_ok=True)
    AgentMapEditor(source).replace("MapScript.galaxy", galaxy.read_bytes(), out)
    args.map = str(out)
    return cmd_run(args)


def cmd_verify(args) -> int:
    if args.script:
        source = Path(args.map).resolve()
        out = PROJ / "build" / "ab" / (source.stem + "_verify.SC2Map")
        AgentMapEditor(source).replace("MapScript.galaxy", Path(args.script).read_bytes(), out)
        args.map = str(out)
    args.tries = max(2, args.tries)
    args.require_all = True   # 验收口径：连跑 N 次，每次都必须是「已进图」
    return cmd_run(args)


def cmd_map_preview(args) -> int:
    import atmosphere
    result = atmosphere.render_map_png(
        args.map, args.out, palette=args.palette, size=args.width)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def cmd_visual_editor(args) -> int:
    import visual_editor
    visual_editor.serve(args.map, args.host, args.port, not args.no_browser)
    return 0


def cmd_galaxy_preflight(args) -> int:
    result = galaxy_preflight.run_preflight(
        args.map, compiler=args.compiler, mode=args.mode,
        timeout=args.timeout, extra_args=args.extra_args)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["status"] in ("passed", "off"):
        return 0
    if result["status"] == "unavailable" and args.mode != "strict":
        return 0
    return 1 if result["status"] == "failed" else 2


TEMPLATES = {
    "arcade": PROJ / "mod" / "runtime_acceptance" / "arcade_baseline.SC2Map",
    "base5": PROJ / "build" / "ab" / "base5.SC2Map",
    "melee": PROJ / "build" / "ab" / "base5.SC2Map",
    # 带可用内部 GameData/GameData.xml 的运行时模板。base5 没有 GameData.xml，
    # 补上后游戏会去读它那些旧 catalog 块并报 AbilData e_fileCorrupt。
    "runtime": PROJ / "mod" / "coop_melee_exp.SC2Map",
}


def _template_path(name: str) -> Path:
    return Path(TEMPLATES.get(name, name)).resolve()


def cmd_new(args) -> int:
    """从模板复制一张新图，再按参数叠加元数据/槽位/脚本（每一步都走原地写入）。"""
    source = _template_path(args.template)
    if not source.is_file():
        raise SystemExit("模板不存在: %s" % source)
    out = Path(args.out).resolve()
    if out == source:
        raise SystemExit("输出不能覆盖模板")
    if out.exists() and not args.force:
        raise SystemExit("输出已存在（加 --force 覆盖）: %s" % out)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, out)

    operations = ["copy:%s" % source]
    step = [0]

    def stage(action) -> None:
        step[0] += 1
        tmp = out.parent / ("%s.step%d.SC2Map" % (out.stem, step[0]))
        try:
            action(tmp)
            os.replace(tmp, out)
        finally:
            if tmp.exists():
                tmp.unlink()

    def stage_metadata(tmp):
        with AgentMapEditor(out) as editor:
            editor.set_metadata(tmp, name=args.name, author=args.author,
                                description=args.description)

    def stage_players(tmp):
        with AgentMapEditor(out) as editor:
            editor.set_map_player_slots(args.players, tmp,
                                        remove_computer_players=args.remove_computers)

    def stage_script(tmp):
        with AgentMapEditor(out) as editor:
            editor.replace("MapScript.galaxy", script.read_bytes(), tmp)

    try:
        if args.name or args.author or args.description:
            stage(stage_metadata)
            operations.append("metadata")
        if args.players:
            stage(stage_players)
            operations.append("players:%d" % args.players)
        if args.script:
            script = Path(args.script).resolve()
            if not script.is_file():
                raise SystemExit("脚本不存在: %s" % script)
            stage(stage_script)
            operations.append("script:%s" % script.name)
        with AgentMapEditor(out) as validator:
            validation = validator.validate()
    except BaseException:
        try:
            out.unlink()
        except FileNotFoundError:
            pass
        raise

    payload = {
        "output": str(out),
        "template": str(source),
        "sha256": _sha256(out),
        "operations": operations,
        "validation": {
            "attributes": validation.get("attributes"),
            "bet": validation.get("bet"),
            "het": validation.get("het"),
            "unit_data": validation.get("unit_data"),
            "objects": validation.get("objects"),
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_terrain_info(args) -> int:
    """只读地形概况：tileset/尺寸/纹理集/悬崖格 + 地形二进制成员大小。"""
    editor = AgentMapEditor(args.map)
    data = editor.read("t3Terrain.xml")
    root = ET.fromstring(data)
    if root.tag != "terrain":
        raise SystemExit("t3Terrain.xml 根元素不是 terrain")
    height_map = root.find("heightMap")
    if height_map is None:
        raise SystemExit("t3Terrain.xml 缺少 heightMap")
    textures = [item.get("name") for item in height_map.findall("textureList/texture")
                if item.get("name")]
    texture_sets = [item.get("name") for item in height_map.findall("textureSetList/textureSet")
                    if item.get("name")]
    cliffs = height_map.find("cliffCellList")
    members = {}
    for name in ("t3HeightMap", "t3TextureMasks", "t3CellFlags", "t3HardTile",
                 "t3SyncHeightMap", "t3SyncTextureInfo", "t3Water", "t3VertCol",
                 "t3FluffDoodad", "t3SyncCliffLevel", "t3Terrain.xml"):
        index = editor.map._find_named_block(name)
        if index is not None:
            members[name] = editor.map.blocks[index][2]
    payload = {
        "map": str(Path(args.map).resolve()),
        "version": root.get("version"),
        "tileSet": height_map.get("tileSet"),
        "dim": height_map.get("dim"),
        "offset": height_map.get("offset"),
        "scale": height_map.get("scale"),
        "textureSets": texture_sets,
        "textures": textures[:24],
        "texture_count": len(textures),
        "cliffCells": {
            "num": None if cliffs is None else cliffs.get("num"),
            "occupied": None if cliffs is None else cliffs.get("numOccupied"),
        },
        "members": members,
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_terrain_set(args) -> int:
    """安全写 t3Terrain.xml：只改与地形二进制无耦合的字段。

    允许：heightMap@tileSet、heightMap@uvtiling、textureList/texture[i]@name、
          textureSetList/textureSet[i]@name（i=0 时同步 tileSet）。
    拒绝：dim / offset / scale —— 这些改完必须同步 t3HeightMap 等二进制成员，
          当前写入器不做地形二进制重采样。
    """
    source = Path(args.map).resolve()
    out = Path(args.out).resolve()
    if not source.is_file():
        raise SystemExit("地图不存在: %s" % source)
    if out == source:
        raise SystemExit("输出不能覆盖源图")
    if out.exists() and not args.force:
        raise SystemExit("输出已存在（加 --force 覆盖）: %s" % out)

    binary_coupled = [flag for flag in ("dim", "offset", "scale") if getattr(args, flag, None)]
    if binary_coupled:
        raise SystemExit(
            "拒绝修改 %s：这些字段与 t3HeightMap/t3TextureMasks 等二进制成员强耦合，"
            "单独改 XML 会让游戏读到不一致的地形。当前只支持 tileSet/uvtiling/纹理名。"
            % "/".join(binary_coupled))

    with AgentMapEditor(source) as reader:
        data = reader.read("t3Terrain.xml")
    root = ET.fromstring(data)
    if root.tag != "terrain":
        raise SystemExit("t3Terrain.xml 根元素不是 terrain")
    height_map = root.find("heightMap")
    if height_map is None:
        raise SystemExit("t3Terrain.xml 缺少 heightMap")
    cliff_list = height_map.find("cliffCellList")
    texture_list = height_map.find("textureList")
    texture_set_list = height_map.find("textureSetList")

    before = {
        "version": root.get("version"),
        "tileSet": height_map.get("tileSet"),
        "dim": height_map.get("dim"),
        "offset": height_map.get("offset"),
        "scale": height_map.get("scale"),
        "uvtiling": height_map.get("uvtiling"),
        "cliff_num": None if cliff_list is None else (cliff_list.get("num"),
                                                      cliff_list.get("numOccupied")),
        "texture_count": 0 if texture_list is None else len(texture_list.findall("texture")),
        "texture_set_count": (0 if texture_set_list is None
                              else len(texture_set_list.findall("textureSet"))),
    }
    before_attrs = [(element, dict(element.attrib)) for element in root.iter()]

    changes = []

    def _indexed(list_tag: str, list_element, index: int, label: str):
        if list_element is None:
            raise SystemExit("%s 不存在" % list_tag)
        for element in list_element.findall(list_tag):
            if element.get("i") == str(index):
                return element
        raise SystemExit("%s 下标越界: %d（共 %d 项）"
                         % (list_tag, index, len(list_element.findall(list_tag))))

    def _name(value: str, label: str) -> str:
        value = value.strip()
        if not re.fullmatch(r"[A-Za-z0-9_]+", value):
            raise SystemExit("%s 名字非法（只允许字母/数字/下划线）: %r" % (label, value))
        return value

    def _index_spec(spec: str, label: str):
        matched = re.fullmatch(r"(\d+)=(.+)", spec)
        if not matched:
            raise SystemExit("%s 格式必须是 INDEX=NAME: %r" % (label, spec))
        return int(matched.group(1)), _name(matched.group(2), label)

    if args.tile_set:
        new_tile_set = _name(args.tile_set, "tileSet")
        height_map.set("tileSet", new_tile_set)
        changes.append({"field": "heightMap@tileSet",
                        "old": before["tileSet"], "new": new_tile_set})

    if args.texture_set:
        for spec in args.texture_set:
            index, name = _index_spec(spec, "textureSet")
            element = _indexed("textureSet", texture_set_list, index, "textureSet")
            old = element.get("name")
            element.set("name", name)
            changes.append({"field": "textureSet[%d]@name" % index,
                            "old": old, "new": name})
            if index == 0:
                old_tile_set = height_map.get("tileSet")
                height_map.set("tileSet", name)
                changes.append({"field": "heightMap@tileSet（textureSet[0] 同步）",
                                "old": old_tile_set, "new": name})

    if args.texture:
        for spec in args.texture:
            index, name = _index_spec(spec, "texture")
            element = _indexed("texture", texture_list, index, "texture")
            old = element.get("name")
            element.set("name", name)
            changes.append({"field": "texture[%d]@name" % index,
                            "old": old, "new": name})

    if args.uv_tiling:
        parts = args.uv_tiling.split()
        if len(parts) != 4:
            raise SystemExit('--uv-tiling 需要 4 个数字，例如 "12 12 0 0"')
        try:
            values = [float(part) for part in parts]
        except ValueError:
            raise SystemExit("--uv-tiling 含非数字: %r" % args.uv_tiling)
        if any(not math.isfinite(value) for value in values):
            raise SystemExit("--uv-tiling 含非有限值")
        new_uv = "%f %f %f %f " % tuple(values)
        old_uv = height_map.get("uvtiling")
        height_map.set("uvtiling", new_uv)
        changes.append({"field": "heightMap@uvtiling", "old": old_uv, "new": new_uv})

    if not changes:
        raise SystemExit("没有任何修改；至少给 --tile-set/--texture-set/--texture/--uv-tiling")

    # 自检 1：结构不变量
    if root.tag != "terrain" or root.get("version") != before["version"]:
        raise SystemExit("结构自检失败：根元素或 version 变了")
    for field in ("dim", "offset", "scale"):
        if height_map.get(field) != before[field]:
            raise SystemExit("结构自检失败：%s 被意外修改" % field)
    if (0 if texture_list is None else len(texture_list.findall("texture"))) != before["texture_count"]:
        raise SystemExit("结构自检失败：纹理数量变了")
    if (0 if texture_set_list is None else len(texture_set_list.findall("textureSet"))) \
            != before["texture_set_count"]:
        raise SystemExit("结构自检失败：纹理集数量变了")
    if cliff_list is not None and (cliff_list.get("num"), cliff_list.get("numOccupied")) \
            != before["cliff_num"]:
        raise SystemExit("结构自检失败：cliffCellList 变了")

    # 自检 2：除目标属性外，任何元素的任何属性都不许变
    allowed = set()
    for change in changes:
        field = change["field"].split("（")[0]
        element_tag, _, attr = field.partition("@")
        allowed.add("%s@%s" % (element_tag.split("[")[0], attr))
    touched = set()
    for element, attrs in before_attrs:
        for key, old_value in attrs.items():
            if element.get(key) != old_value:
                touched.add("%s@%s" % (element.tag, key))
        for key in element.attrib:
            if key not in attrs:
                touched.add("%s@%s" % (element.tag, key))
    unexpected = {item for item in touched if item not in allowed}
    if unexpected:
        raise SystemExit("属性自检失败：出现未请求的改动 %s" % sorted(unexpected))

    # 序列化：保留原文件的声明行、CRLF 与 `<x/>` 自闭合风格
    body = ET.tostring(root, encoding="utf-8", xml_declaration=False)
    body = body.replace(b" />\r\n", b"/>\r\n").replace(b" />\n", b"/>\n")
    declaration = b'<?xml version="1.0" encoding="utf-8"?>'
    if data.lstrip().startswith(b"<?xml"):
        decl_end = data.find(b"?>")
        line_end = data.find(b"\n", decl_end)
        if decl_end != -1 and line_end != -1:
            declaration = data[:line_end + 1].rstrip(b"\r\n")
    new_data = declaration + b"\r\n" + body.replace(b"\n", b"\r\n")
    new_data = new_data.replace(b"\r\r\n", b"\r\n")
    if not new_data.endswith(b"\r\n"):
        new_data += b"\r\n"

    out.parent.mkdir(parents=True, exist_ok=True)
    with AgentMapEditor(source) as writer:
        writer.replace("t3Terrain.xml", new_data, out)

    # 回读校验：目标值确实写进去了，结构仍一致
    with AgentMapEditor(out) as check_editor:
        check_root = ET.fromstring(check_editor.read("t3Terrain.xml"))
    check_map = check_root.find("heightMap")
    for change in changes:
        field = change["field"].split("（")[0]
        element_tag, _, attr = field.partition("@")
        if element_tag.startswith("textureSet["):
            index = int(element_tag[len("textureSet["):-1])
            actual = _indexed("textureSet", check_map.find("textureSetList"),
                              index, "textureSet").get(attr)
        elif element_tag.startswith("texture["):
            index = int(element_tag[len("texture["):-1])
            actual = _indexed("texture", check_map.find("textureList"),
                              index, "texture").get(attr)
        else:
            actual = check_map.get(attr)
        if actual != change["new"]:
            raise SystemExit("回读校验失败：%s 期望 %r 实际 %r"
                             % (field, change["new"], actual))

    try:
        with AgentMapEditor(out) as validator:
            validation = validator.validate()
        validation_payload = {"attributes": validation.get("attributes"),
                              "bet": validation.get("bet"),
                              "het": validation.get("het")}
    except Exception as exc:  # 外部来源容器的 HET 版本可能超出本机校验器认识范围
        validation_payload = {"error": "%s: %s" % (type(exc).__name__, exc)}
    payload = {
        "output": str(out),
        "changes": changes,
        "t3Terrain": {"size_before": len(data), "size_after": len(new_data),
                      "sha256": hashlib.sha256(new_data).hexdigest()},
        "invariants": {"version": before["version"], "dim": before["dim"],
                       "offset": before["offset"], "scale": before["scale"],
                       "texture_count": before["texture_count"],
                       "texture_set_count": before["texture_set_count"],
                       "cliffCells": before["cliff_num"]},
        "validation": validation_payload,
        "sha256": _sha256(out),
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def cmd_import_asset(args) -> int:
    """把本地文件加进地图 MPQ，可选写入 Preload.xml。"""
    source = Path(args.map).resolve()
    local = Path(args.file).resolve()
    out = Path(args.out).resolve()
    if not source.is_file() or not local.is_file():
        raise SystemExit("地图或资源文件不存在")
    if out == source:
        raise SystemExit("输出不能覆盖源图")
    if out.exists() and not args.force:
        raise SystemExit("输出已存在（加 --force 覆盖）: %s" % out)
    member = args.member or ("Assets\\" + local.name)
    out.parent.mkdir(parents=True, exist_ok=True)
    step = out.parent / (out.stem + ".asset1.SC2Map")
    try:
        AgentMapEditor(source).add_file(member, local.read_bytes(), step)
        current = step
        operations = ["add:%s" % member]
        if args.preload:
            kind, _, resource_id = args.preload.partition(":")
            if not kind or not resource_id:
                raise SystemExit("--preload 格式必须是 Kind:Id（Actor/Terrain/Unit）")
            step2 = out.parent / (out.stem + ".asset2.SC2Map")
            AgentMapEditor(current).add_preload(kind, resource_id, step2)
            if current.exists():
                current.unlink()
            current = step2
            operations.append("preload:%s:%s" % (kind, resource_id))
        os.replace(current, out)
    finally:
        for tmp in (step, out.parent / (out.stem + ".asset2.SC2Map")):
            if tmp.exists() and tmp != out:
                tmp.unlink()
    validation = AgentMapEditor(out).validate()
    payload = {
        "output": str(out),
        "member": member,
        "size": local.stat().st_size,
        "operations": operations,
        "sha256": _sha256(out),
        "validation": {"attributes": validation.get("attributes"),
                       "bet": validation.get("bet"),
                       "het": validation.get("het")},
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SC2 地图编辑器 · Agent 统一入口")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("capabilities", help="输出能力清单（含已知边界）")

    bank = sub.add_parser("bank", help="读取 .SC2Bank")
    bank.add_argument("name")

    def add_runtime_options(p, default_tries=1):
        p.add_argument("--wait", type=float, default=45.0,
                       help="窗口出现后的等待秒数（Battle.net 在线启动时客户端壳先起，建议 >=40）")
        p.add_argument("--melee", default="Void", help="-meleeMod 值；传 none 表示不带该参数")
        p.add_argument("--bank", default=None, help="运行后读取的 Bank 名（不含扩展名）")
        p.add_argument("--tries", type=int, default=default_tries)

    run = sub.add_parser("run", help="启动地图并判定是否进图")
    run.add_argument("map")
    add_runtime_options(run)

    probe = sub.add_parser("probe", help="替换 MapScript 后启动并判定")
    probe.add_argument("map")
    probe.add_argument("galaxy")
    probe.add_argument("--out", default=None)
    add_runtime_options(probe)

    verify = sub.add_parser("verify", help="连跑两次做验收")
    verify.add_argument("map")
    verify.add_argument("--script", default=None)
    add_runtime_options(verify, default_tries=2)

    preflight = sub.add_parser(
        "galaxy-preflight",
        help="用外部 GalaxyScriptCompiler 做静态编译预检（不启动编辑器/游戏）")
    preflight.add_argument("map")
    preflight.add_argument("--mode", choices=("off", "warn", "strict"), default="warn")
    preflight.add_argument("--compiler", default=None,
                           help="编译器命令；路径或 JSON 数组，默认读 SC2_GALAXY_COMPILER")
    preflight.add_argument("--timeout", type=float, default=180.0)
    preflight.add_argument("--extra-args", nargs="*", default=None,
                           help="透传给编译器的额外参数")

    new = sub.add_parser("new", help="从模板创建新地图（元数据/槽位/脚本）")
    new.add_argument("--template", default="arcade",
                     help="arcade | base5 | melee | 任意 .SC2Map 路径")
    new.add_argument("--out", required=True)
    new.add_argument("--name", default=None)
    new.add_argument("--author", default=None)
    new.add_argument("--description", default=None)
    new.add_argument("--players", type=int, default=None, help="人类槽位数 1..14")
    new.add_argument("--remove-computers", action="store_true")
    new.add_argument("--script", default=None, help="替换 MapScript.galaxy 的 .galaxy 文件")
    new.add_argument("--force", action="store_true", help="允许覆盖已存在的输出")

    terrain = sub.add_parser("terrain-info", help="只读地形概况（tileset/尺寸/纹理/悬崖）")
    terrain.add_argument("map")

    preview = sub.add_parser("map-preview", help="俯视 PNG（地形 + 单位/装饰物/点）")
    preview.add_argument("map")
    preview.add_argument("out")
    preview.add_argument("--width", type=int, default=512)
    preview.add_argument("--palette", default="auto")

    terrain_set = sub.add_parser(
        "terrain-set",
        help="安全写 t3Terrain.xml（tileSet/纹理名/uvtiling；拒绝动 dim/offset/scale）")
    terrain_set.add_argument("map")
    terrain_set.add_argument("out")
    terrain_set.add_argument("--tile-set", default=None, help="heightMap@tileSet 新值")
    terrain_set.add_argument("--texture", action="append", default=None,
                             metavar="INDEX=NAME", help="改 textureList/texture[i]@name，可重复")
    terrain_set.add_argument("--texture-set", action="append", default=None,
                             metavar="INDEX=NAME",
                             help="改 textureSetList/textureSet[i]@name；i=0 时同步 tileSet")
    terrain_set.add_argument("--uv-tiling", default=None, metavar='"A B C D"',
                             help="heightMap@uvtiling，4 个数字")
    terrain_set.add_argument("--dim", default=None, help="（拒绝）会与二进制地形成员失配")
    terrain_set.add_argument("--offset", default=None, help="（拒绝）同上")
    terrain_set.add_argument("--scale", default=None, help="（拒绝）同上")
    terrain_set.add_argument("--force", action="store_true", help="允许覆盖已存在的输出")

    asset = sub.add_parser("import-asset", help="导入资源到 MPQ（可选 Preload）")
    asset.add_argument("map")
    asset.add_argument("file")
    asset.add_argument("out")
    asset.add_argument("--member", default=None, help="MPQ 内路径；默认 Assets\\<文件名>")
    asset.add_argument("--preload", default=None, help="Kind:Id，例如 Terrain:MyTexture")
    asset.add_argument("--force", action="store_true")

    visual = sub.add_parser("visual-editor", help="启动本地 Web 交互式可视化编辑器")
    visual.add_argument("--map", default=str(PROJ / "mod" / "coop_melee_exp.SC2Map"))
    visual.add_argument("--host", default="127.0.0.1")
    visual.add_argument("--port", type=int, default=8765)
    visual.add_argument("--no-browser", action="store_true")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if getattr(args, "melee", None) in ("", "none", "None"):
        args.melee = None
    return {
        "capabilities": cmd_capabilities,
        "bank": cmd_bank,
        "run": cmd_run,
        "probe": cmd_probe,
        "verify": cmd_verify,
        "galaxy-preflight": cmd_galaxy_preflight,
        "new": cmd_new,
        "terrain-info": cmd_terrain_info,
        "map-preview": cmd_map_preview,
        "terrain-set": cmd_terrain_set,
        "import-asset": cmd_import_asset,
        "visual-editor": cmd_visual_editor,
    }[args.command](args)


if __name__ == "__main__":
    raise SystemExit(main())
