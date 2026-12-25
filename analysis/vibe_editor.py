# -*- coding: utf-8 -*-
"""SC2 氛围编程（vibe coding）主编排器。

用户给一句自然语言 brief，agent 把它编译成可执行计划：
  brief -> plan -> 建图/元数据/视觉氛围/MapScript -> 真机两次进图 + Bank 验收
  -> 根据自然语言反馈迭代。

当前内置玩法骨架：
- wave_defense：守住 N 波，每波给资源；kills 由脚本计数（无真实战斗），用于快速验证链路。
- tower_defense：真实塔防。三种现有单位塔、建造/升级/卖塔、三档难度，敌人按路径进攻，
  漏怪扣生命，Bank 记录 wave/kills/leaks/lives/spawned/resolved/status/tick。
  经验来自社区成熟项目 FarmTD（显式 SetAlliance、按波生成、死亡/漏怪触发、胜负结算）。
- tavern：酒馆战棋。商店/买/卖/刷新/升酒馆、7 格棋盘、单人对 AI 自动战斗、
  回合/生命值/Bank 探针，结构参考星际酒馆的回合/商店/卡池分层。
- single_unit：单一兵种。选一个兵种、自动产兵/升级生命、玩家/敌方核心对抗。
"""
from __future__ import annotations

import argparse
import base64
import copy
import hashlib
import io
import json
import os
import re
import shutil
import sys
import time
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJ = HERE.parent
for path in (HERE, HERE / "gui"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from editor_agent import AgentMapEditor  # noqa: E402
import atmosphere  # noqa: E402
import galaxy_preflight  # noqa: E402
import prompt_map  # noqa: E402
import sc2_editor  # noqa: E402
import custom_unit_editor  # noqa: E402
import coop_commander_editor  # noqa: E402
import single_unit_editor  # noqa: E402
import tavern_editor  # noqa: E402

DEFAULT_TEMPLATE = "base5"
DEFAULT_BANK = "VibeWaveDefense"
DEFAULT_TD_BANK = "VibeTowerDefense"
SUPPORTED_MODES = {"wave_defense", "tower_defense", "tavern", "single_unit",
                   "custom_unit", "coop_commander"}
ENEMY_UNITS = {
    "zerg": "Zergling",
    "虫": "Zergling",
    "小狗": "Zergling",
    "蟑螂": "Roach",
    "刺蛇": "Hydralisk",
    "protoss": "Zealot",
    "星灵": "Zealot",
    "叉子": "Zealot",
    "追猎": "Stalker",
    "不朽": "Immortal",
    "terran": "Marine",
    "人类": "Marine",
    "机枪": "Marine",
    "枪兵": "Marine",
    "陆战": "Marine",
    "劫掠": "Marauder",
    "坦克": "SiegeTank",
    "叉兵": "Zealot",
}

# 三种现有单位塔型：单目标/快速/重炮。全部是静态建筑，
# 避免移动单位追怪离开塔位；PhotonCannon 需要 Pylon 供电。
TD_TOWER_ORDER = ("PhotonCannon", "SpineCrawler", "PlanetaryFortress")
TD_TOWER_TYPES = {
    "PhotonCannon": {"name": "Pulse Cannon", "cost": 100, "power": True},
    "SpineCrawler": {"name": "Spine Crawler", "cost": 75, "power": False},
    "PlanetaryFortress": {"name": "Planetary Fortress", "cost": 250, "power": False},
}


def _tower_types_from_brief(brief: str, count: int) -> list[str]:
    lowered = brief.lower()
    selected = []
    if any(word in brief for word in ("三种塔", "3种塔", "多塔型", "三种防御塔")):
        selected = list(TD_TOWER_ORDER)
    else:
        if any(word in lowered for word in ("光子", "炮台", "cannon", "photon")):
            selected.append("PhotonCannon")
        if any(word in lowered for word in ("脊针", "脊刺", "地刺", "spine")):
            selected.append("SpineCrawler")
        if any(word in lowered for word in ("要塞", "fortress", "planetary")):
            selected.append("PlanetaryFortress")
    if not selected:
        selected = ["PhotonCannon"]
    return [selected[index % len(selected)] for index in range(max(1, count))]


def _normalize_tower_types(gameplay: dict) -> list[str]:
    count = max(1, int(gameplay.get("towers", 1)))
    raw = gameplay.get("tower_types")
    if not isinstance(raw, list) or not raw:
        raw = [gameplay.get("tower_unit") or "PhotonCannon"]
    result = []
    for index in range(count):
        value = raw[index % len(raw)] if index < len(raw) else raw[-1]
        value = str(value)
        if value not in TD_TOWER_TYPES:
            raise ValueError("未知塔型: %s（支持 %s）" % (value, ", ".join(TD_TOWER_ORDER)))
        result.append(value)
    return result


DIFFICULTY_ORDER = ("easy", "normal", "hard")


def _difficulty_from_brief(brief: str) -> str:
    lowered = brief.lower()
    if any(word in lowered for word in ("简单", "easy", "休闲")):
        return "easy"
    if any(word in lowered for word in ("困难", "hard", "硬核", "挑战")):
        return "hard"
    return "normal"


def _difficulty_values(gameplay: dict, difficulty: str) -> dict:
    """三档难度映射；normal 沿用计划本身的 hp_growth/enemy_scale。"""
    base_hp = max(0, min(100, int(gameplay.get("enemy_hp_growth", 10))))
    base_scale = max(1, min(10, int(gameplay.get("enemy_scale", 1))))
    if difficulty == "easy":
        return {"hp_growth": max(0, base_hp - 5), "enemy_scale": 1,
                "start_minerals": 700}
    if difficulty == "hard":
        return {"hp_growth": min(100, base_hp + 10),
                "enemy_scale": min(10, base_scale + 1),
                "start_minerals": 350}
    return {"hp_growth": base_hp, "enemy_scale": base_scale, "start_minerals": 500}


def _single_unit_from_brief(brief: str) -> str:
    lowered = brief.lower()
    for token, unit_name in (
            ("机枪", "Marine"), ("marine", "Marine"), ("陆战", "Marine"),
            ("小狗", "Zergling"), ("zergling", "Zergling"),
            ("叉子", "Zealot"), ("zealot", "Zealot"), ("星灵", "Zealot"),
            ("蟑螂", "Roach"), ("roach", "Roach"),
            ("追猎", "Stalker"), ("stalker", "Stalker"),
            ("刺蛇", "Hydralisk"), ("hydralisk", "Hydralisk")):
        if token in lowered:
            return unit_name
    return "Marine"


def _single_mode_from_brief(brief: str) -> int:
    """返回 1-5；没有模式线索时返回 0，让调用方保留默认/旧值。"""
    lowered = brief.lower()
    if any(token in lowered for token in ("闪击", "极速", "快攻", "blitz")):
        return 2
    if any(token in lowered for token in ("经济", "暴富", "发育", "economy")):
        return 3
    if any(token in lowered for token in ("攻城", "拆塔", "siege")):
        return 4
    if any(token in lowered for token in ("boss狂潮", "boss 狂潮", "首领狂潮", "首领模式",
                                           "boss模式", "boss 模式", "boss rush")):
        return 5
    if any(token in lowered for token in ("标准模式", "均衡模式", "standard mode")):
        return 1
    return 0


def _surrender_after_from_brief(brief: str) -> int:
    matched = re.search(r"(\d+)\s*秒后[^，。]{0,8}?投降", brief)
    if not matched:
        return 0
    return max(1, min(300, int(matched.group(1))))


def _tavern_hero_from_brief(brief: str) -> int:
    lowered = brief.lower()
    if any(token in lowered for token in ("凯瑞甘", "刀锋女王", "kerrigan")):
        return 2
    if any(token in lowered for token in ("阿塔尼斯", "大主教", "artanis")):
        return 3
    if any(token in lowered for token in ("斯旺", "swann")):
        return 4
    if any(token in lowered for token in ("扎加拉", "zagara")):
        return 5
    if any(token in lowered for token in ("沃拉尊", "vorazun")):
        return 6
    if any(token in lowered for token in ("阿拉纳克", "高阶领主", "alarak")):
        return 7
    return 1


def _tavern_auto_tribe_from_brief(brief: str) -> int:
    lowered = brief.lower()
    if any(token in lowered for token in ("泰伦", "人族", "terran")):
        return 1
    if any(token in lowered for token in ("虫族", "异虫", "swarm", "zerg")):
        return 2
    if any(token in lowered for token in ("星灵", "神族", "protoss")):
        return 3
    return 0


def _set_difficulty_acceptance(plan: dict) -> None:
    gameplay = plan["gameplay"]
    difficulty = gameplay.get("difficulty", "normal")
    values = _difficulty_values(gameplay, difficulty)
    plan["acceptance"]["difficulty"] = DIFFICULTY_ORDER.index(difficulty) + 1
    plan["acceptance"]["expected_hp_growth"] = values["hp_growth"]
    plan["acceptance"]["expected_enemy_scale"] = values["enemy_scale"]
    plan["acceptance"]["expected_start_minerals"] = values["start_minerals"]


def _extract_int(brief: str, patterns, default: int) -> int:
    for pattern in patterns:
        matched = re.search(pattern, brief, re.IGNORECASE)
        if matched:
            try:
                return int(matched.group(1))
            except (TypeError, ValueError):
                continue
    return default


def _quoted(brief: str) -> str | None:
    matched = re.search(r'[“"「『]([^”"」』]{1,40})[”"」』]', brief)
    if matched:
        return matched.group(1).strip()
    matched = re.search(r"标题叫\s*([^，,。；;]{1,40})", brief)
    if matched:
        return matched.group(1).strip()
    return None


def _players_from_brief(brief: str, default: int = 2) -> int:
    matched = re.search(r"(\d+)\s*(?:人|player|players)", brief, re.IGNORECASE)
    if matched:
        return int(matched.group(1))
    lowered = brief.lower()
    for token, value in (("单人", 1), ("一人", 1), ("solo", 1), ("single", 1),
                         ("双人", 2), ("两人", 2), ("二人", 2),
                         ("三人", 3), ("四人", 4)):
        if token in lowered:
            return value
    return default


def _mode(brief: str) -> tuple[str, list[str]]:
    warnings = []
    lowered = brief.lower()
    if custom_unit_editor.is_unit_brief(brief):
        return "custom_unit", warnings
    td_terms = ("塔防", "防御塔", "炮塔", "造塔", "建塔", "漏怪",
                "tower defense", "tower defence")
    if any(word in lowered for word in td_terms) or re.search(r"\btd\b", lowered):
        return "tower_defense", warnings
    if "塔" in brief and ("防" in brief or "守" in brief):
        return "tower_defense", warnings
    if any(word in lowered for word in ("单一兵种", "兵种作战", "single unit",
                                       "single-unit")):
        return "single_unit", warnings
    if any(word in lowered for word in ("合作任务", "合作指挥官", "coop commander",
                                       "coop", "cmre", "指挥官")):
        return "coop_commander", warnings
    if any(word in lowered for word in ("星际酒馆", "酒馆", "自走棋", "autobattler",
                                       "战棋", "tavern")):
        return "tavern", warnings
    if any(word in lowered for word in ("对战", "melee", "1v1", "天梯")):
        warnings.append("当前只内置 wave_defense/tower_defense；对战图请直接用 sc2_editor new 模板 + 原版脚本")
        return "wave_defense", warnings
    return "wave_defense", warnings


def _atmosphere(brief: str, tileset: str) -> tuple[str, list[str]]:
    warnings = []
    lowered = brief.lower()
    preset = "char-detail"
    if any(word in lowered for word in ("废土", "rust", "锈", "wreck", "残骸")):
        if tileset == "BraxisAlpha":
            preset = "rust" if "锈" in brief or "rust" in lowered else "wreck"
        else:
            warnings.append("当前模板 tileset=%s，rust/wreck 预设只适用于 BraxisAlpha，已回退 char-detail" % tileset)
    elif any(word in lowered for word in ("干净", "clean", "金属", "平台")):
        if tileset == "BraxisAlpha":
            preset = "clean"
        else:
            warnings.append("当前模板 tileset=%s，clean 预设只适用于 BraxisAlpha，已回退 char-detail" % tileset)
    elif any(word in lowered for word in ("岩石", "rock", "裸岩")):
        if tileset == "BraxisAlpha":
            preset = "rocky"
        else:
            warnings.append("当前模板 tileset=%s，rocky 预设只适用于 BraxisAlpha，已回退 char-detail" % tileset)
    if any(word in lowered for word in ("夜晚", "night", "暗", "黑")):
        preset = "char-detail"
        warnings.append("当前写入器没有光照/雾资产，夜晚只能体现为更细的地表纹理（P2 能力边界）")
    return preset, warnings


def _gamedata_from_brief(brief: str, unit_name: str) -> dict | None:
    """显式提到 UnitData/单位数据时，生成最小 UnitData 覆盖 + 清单登记。

    同一份操作会写入地图内 GameData（Arcade 发布用），并物化成
    `Mods/AgentVibe_<map>.SC2Components`；本地验收由 `-testmod` 加载后者。
    """
    lowered = brief.lower()
    if "unitdata" not in lowered and "单位数据" not in brief:
        return None
    matched = re.search(r"(?:lifemax|生命|血量)[^0-9]{0,12}(\d+)", brief, re.IGNORECASE)
    if not matched:
        return None
    life = max(10, min(5000, int(matched.group(1))))
    unit_member = r"Base.SC2Data\GameData\UnitData.xml"
    return {"operations": [
        {"op": "xml_set", "member": unit_member, "tag": "CUnit",
         "id": unit_name, "create": True},
        {"op": "xml_set", "member": unit_member, "tag": "LifeMax",
         "attr": {"value": str(life)}, "create": True,
         "parent": {"tag": "CUnit", "id": unit_name}},
        {"op": "xml_set", "member": unit_member, "tag": "LifeStart",
         "attr": {"value": str(life)}, "create": True,
         "parent": {"tag": "CUnit", "id": unit_name}},
        {"op": "add", "member": r"Base.SC2Data\GameData.xml",
         "text": '<Includes><Catalog path="GameData/UnitData.xml"/></Includes>'},
    ]}


def plan_from_brief(brief: str, *, name: str | None = None, template: str | None = None,
                    players: int | None = None, waves: int | None = None,
                    rounds: int | None = None, income: int | None = None,
                    atmosphere_preset: str | None = None,
                    gamedata: dict | None = None,
                    custom_unit: dict | None = None) -> dict:
    brief = " ".join(str(brief).split())
    if not brief:
        raise ValueError("brief 不能为空")
    mode, warnings = _mode(brief)
    if custom_unit is not None and mode == "wave_defense":
        mode = "custom_unit"
    is_td = mode == "tower_defense"
    is_tavern = mode == "tavern"
    is_single = mode == "single_unit"
    is_custom = mode == "custom_unit"
    if mode == "coop_commander":
        plan = coop_commander_editor.plan_from_brief(brief)
        if template:
            plan["template"] = template
        validate_plan(plan)
        return plan
    if is_custom and template is None:
        # base5 没有 Base.SC2Data/GameData.xml；补上后游戏会读旧 catalog 并报
        # AbilData e_fileCorrupt。custom_unit 默认用已验证的运行时模板。
        template = "runtime"
    template = template or DEFAULT_TEMPLATE
    parsed_players = _players_from_brief(
        brief, 1 if (is_td or is_tavern or is_single) else 2)
    parsed_waves = _extract_int(brief, [r"(\d+)\s*(?:波|wave)"], 6 if is_td else 10)
    parsed_income = _extract_int(
        brief, [r"(?:每波|wave)\s*(?:给)?\s*(\d+)\s*(?:矿|mineral|金|gold)",
                r"(\d+)\s*(?:矿|mineral|金|gold)"], 0 if is_td else 100)
    parsed_seconds = _extract_int(brief, [r"每\s*(\d+)\s*(?:秒|second)", r"(\d+)\s*(?:秒|second)"], 6 if is_td else 5)
    parsed_lives = _extract_int(brief, [r"(\d+)\s*(?:点|条)?\s*(?:生命|血量|lives?)"], 20)
    parsed_towers = _extract_int(brief, [r"(\d+)\s*(?:座|个)?\s*(?:防御塔|炮塔|塔|towers?)"], 3)
    parsed_hp_growth = _extract_int(
        brief, [r"(?:每波)?\s*(?:血量|生命|hp)\s*(?:成长|增加|\+)\s*(\d+)",
                r"hp\s*growth\s*(\d+)"], 10)
    parsed_bounty = _extract_int(
        brief, [r"(?:每杀|击杀)\s*(?:奖励|给|得)\s*(\d+)",
                r"(?:每杀|击杀)\s*(\d+)\s*(?:矿|mineral|金)",
                r"bounty\s*(\d+)"], 20)
    parsed_auto_build = _extract_int(
        brief, [r"第\s*(\d+)\s*波[^第]{0,40}?自动[^第]{0,40}?(?:补|造|建)塔",
                r"自动[^第]{0,40}?(?:补|造|建)塔[^第]{0,40}?第?\s*(\d+)\s*波"], 0)
    parsed_auto_upgrade = _extract_int(
        brief, [r"第\s*(\d+)\s*波[^第]{0,40}?自动[^第]{0,40}?升级",
                r"自动[^第]{0,40}?升级[^第]{0,40}?第?\s*(\d+)\s*波"], 0)
    parsed_auto_sell = _extract_int(
        brief, [r"第\s*(\d+)\s*波[^第]{0,40}?自动[^第]{0,40}?(?:卖|出售|拆)塔",
                r"自动[^第]{0,40}?(?:卖|出售|拆)塔[^第]{0,40}?第?\s*(\d+)\s*波"], 0)
    parsed_rounds = _extract_int(
        brief, [r"(\d+)\s*(?:回合|轮|rounds?)"], 10)
    parsed_health = _extract_int(
        brief, [r"(\d+)\s*(?:点|条)?\s*(?:生命|血量|health)"], 100)
    parsed_shop_seconds = _extract_int(
        brief, [r"(?:准备|商店|购物)\s*(\d+)\s*(?:秒|second)"], 6)
    parsed_combat_seconds = _extract_int(
        brief, [r"战斗\s*(\d+)\s*(?:秒|second)"], 6)
    parsed_spawn_seconds = _extract_int(
        brief, [r"(?:每|每隔)\s*(\d+)\s*秒.*(?:出兵|产兵|刷兵)"], 4)
    parsed_enemy_spawn_seconds = _extract_int(
        brief, [r"敌方\s*(?:每|每隔)?\s*(\d+)\s*秒.*(?:出兵|产兵)"], 12)
    parsed_max_seconds = _extract_int(
        brief, [r"(\d+)\s*秒内", r"最长\s*(\d+)\s*秒"], 90)
    parsed_boss_seconds = _extract_int(
        brief, [r"(?:每|每隔)\s*(\d+)\s*秒[^，。]{0,24}(?:boss|首领|魔王)",
                r"(?:boss|首领|魔王)[^，。]{0,24}(\d+)\s*秒"], 150)
    parsed_boss_hp = _extract_int(
        brief, [r"(?:boss|首领|魔王)[^，。]{0,16}?(?:血量|生命|hp)\s*(\d+)",
                r"(?:血量|生命|hp)\s*(\d+)[^，。]{0,8}?(?:boss|首领|魔王)"], 1200)
    boss_hp = max(100, min(10000, parsed_boss_hp))
    players = max(1, min(4, players if players is not None else parsed_players))
    if is_custom:
        players = max(3, players)
    waves = max(1, min(50, waves if waves is not None else parsed_waves))
    income = max(0, min(10000, income if income is not None else parsed_income))
    wave_seconds = max(2, min(30, parsed_seconds))
    lives = max(1, min(100, parsed_lives))
    towers = max(1, min(8, parsed_towers))
    hp_growth = max(0, min(100, parsed_hp_growth))
    bounty = max(0, min(100, parsed_bounty))
    auto_build = max(0, min(waves, parsed_auto_build))
    auto_upgrade = max(0, min(waves, parsed_auto_upgrade))
    auto_sell = max(0, min(waves, parsed_auto_sell))
    rounds = max(1, min(20, rounds if rounds is not None else parsed_rounds))
    start_health = max(1, min(100, parsed_health))
    shop_seconds = max(2, min(30, parsed_shop_seconds))
    combat_seconds = max(2, min(30, parsed_combat_seconds))
    auto_play = 0 if any(word in brief for word in ("不自动", "手动操作", "关闭自动")) else 1
    tavern_hero = _tavern_hero_from_brief(brief)
    tavern_auto_tribe = _tavern_auto_tribe_from_brief(brief)
    single_unit = _single_unit_from_brief(brief)
    single_mode = _single_mode_from_brief(brief) or 1
    surrender_after = _surrender_after_from_brief(brief)
    spawn_seconds = max(1, min(30, parsed_spawn_seconds))
    enemy_spawn_seconds = max(1, min(30, parsed_enemy_spawn_seconds))
    max_seconds = max(30, min(300, parsed_max_seconds))
    boss_seconds = max(10, min(600, parsed_boss_seconds))
    tower_types = _tower_types_from_brief(brief, towers)
    difficulty = _difficulty_from_brief(brief)
    if template == "base5":
        tileset = "Char"
    elif template == "runtime":
        tileset = "Char"
    else:
        try:
            with AgentMapEditor(PROJ / template) as editor:
                map_info = editor.map_info()
            tileset = map_info.get("tileset") or "Char"
        except Exception:
            tileset = "Char"
    preset, atmo_warnings = _atmosphere(brief, tileset)
    if atmosphere_preset:
        preset = atmosphere_preset
    warnings.extend(atmo_warnings)
    if players > 2:
        warnings.append("超过 2 人需要更多玩家槽位；当前模板保留 4 个槽位（1/2 人类，3 敌人）")

    enemy_unit = "Zergling"
    for token, unit in ENEMY_UNITS.items():
        if token.lower() in brief.lower():
            enemy_unit = unit
            break
    defender_unit = "Immortal" if ("不朽" in brief or "immortal" in brief.lower()) else "Marine"
    custom_spec = None
    if is_single:
        lobby_name = name or _quoted(brief) or "Single Unit Battle"
        bank = "VibeSingleUnit"
        if players > 1:
            warnings.append("单一兵种第一版是单人对 AI；团队占塔/多队伍 PvP 需要 Arcade 阶段")
        gameplay = {
            "unit": single_unit,
            "mode_id": single_mode,
            "start_minerals": 200,
            "spawn_seconds": spawn_seconds,
            "enemy_spawn_seconds": enemy_spawn_seconds,
            "ally_spawn_seconds": 10,
            "upgrade_cost": 100,
            "income_upgrade_cost": 150,
            "capture_points": 3,
            "max_seconds": max_seconds,
            "core_hp": 800,
            "enemy_core_hp": 500,
            "win_seconds": 2700,
            "win_points": 10000,
            "boss_seconds": boss_seconds,
            "boss_hp": boss_hp,
            "artifact_cost": 30,
            "surrender_after": surrender_after,
        }
        script = {"generator": "single_unit", "bank": bank}
        choice_index = [item[0] for item in single_unit_editor.SINGLE_UNITS].index(single_unit) + 1
        acceptance = {
            "bank": bank,
            "section": "game",
            "mode": "single_unit",
            "min_mode": single_mode,
            "mode_picked": 1,
            "min_bans": 3,
            "min_choice": choice_index,
            "min_spawns": 3,
            "min_ally_spawns": 1,
            "min_gas": 0,
            "min_gas_earned": 1,
            "min_win_points": 1,
            "min_towers_lost_b": 1,
            "min_upgrades": 1,
            "min_captures": 1,
            "min_income_level": 2,
            "min_bosses_spawned": 1 if boss_seconds <= max_seconds - 10 else 0,
            "min_boss_waves": 1 if boss_seconds <= max_seconds - 10 else 0,
            "min_artifact_casts": 1 if boss_seconds <= max_seconds - 10 else 0,
            "min_leaderboard_rows": 10,
            "min_leaderboard_top": 1,
            "min_text_tags": 1,
            "enemy_core_hp": 500,
            "two_loads": True,
        }
        if surrender_after > 0:
            acceptance["surrender_only"] = True
            acceptance["expect_surrendered"] = 1
        warnings.append("单一兵种 5v5：玩家 + 4 个 AI 队友 vs 5 个 AI 敌人；"
                        "开局先选 5 模式（标准/闪击/经济/攻城/Boss 狂潮），"
                        "再 Ban 3 个兵种后选一个兵种（本局不能换）、自动产兵、每 15 秒自动升级生命")
        warnings.append("每队 4 座防御塔保护神器，拆完防御塔才能打神器；"
                        "三路 6 座瞭望塔由团队占领，提供瓦斯收入与胜利点")
        warnings.append("团队经济是晶体矿 + 瓦斯；击杀/占塔记胜利点，"
                        "45 分钟后按 10000 胜利点判胜（本地可用 plan 覆盖秒数/点数）")
        warnings.append("中立 Boss 每 %d 秒刷新（本地可用 plan 覆盖），"
                        "奇数轮中路 1 个、偶数轮上下路 2 个；"
                        "击杀 +10/+20 瓦斯与胜利点，双方都会优先攻击" % boss_seconds)
        warnings.append("地图三路 6 座哨站：团队单位靠近即占领，哨站每秒产矿；"
                        "每 20 秒自动升级收入科技（150 矿 + 5 瓦斯，最高 3 级）")
        warnings.append("原图的真正 10 人匹配、神器能量、观战仍未做"
                        "（Boss 奇偶轮、5 模式、BanPick 已做）")
    elif is_custom:
        raw_spec = custom_unit or custom_unit_editor.spec_from_brief(brief)
        if not raw_spec:
            raise ValueError("custom_unit 模式需要 custom_unit 对象或可识别的单位描述")
        custom_spec = custom_unit_editor.normalize_spec(raw_spec)
        lobby_name = name or _quoted(brief) or custom_spec["id"]
        bank = custom_unit_editor.BANK
        gameplay = {
            "unit": custom_spec["id"],
            "parent": custom_spec["parent"],
            "model": custom_spec["model"],
            "life": custom_spec["life"],
            "speed": custom_spec["speed"],
            "attach_model": custom_spec["attach_model"],
            "ability": custom_spec["ability"],
            "skills": custom_spec["skills"],
            "upgrade": custom_spec.get("upgrade"),
            "target_unit": custom_unit_editor.TARGET_UNIT,
            "max_seconds": 180,
            "waves": 1,
            "wave_seconds": 5,
            "income_per_wave": 0,
            "enemy_scale": 1,
        }
        script = {"generator": "custom_unit", "bank": bank}
        acceptance = {
            "bank": bank,
            "section": "game",
            "mode": "custom_unit",
            "min_spawned": 1,
            "min_casts": 1,
            "target_damaged": 1,
            "min_unit_life": 1,
            "min_mount": 1 if custom_spec["attach_model"]
                           and custom_spec.get("mount_mode", "rider") == "rider" else 0,
            "min_sound_calls": 1 if custom_spec.get("sound") else 0,
            "min_cooldown": 1,
            "min_skills": len(custom_spec["skills"]),
            "min_summoned": 1 if any(
                skill["type"] == "summon" for skill in custom_spec["skills"]) else 0,
            "min_heal": 1 if any(
                skill["type"] in ("heal", "lifesteal")
                for skill in custom_spec["skills"]) else 0,
            "min_slow": 1 if any(
                skill["type"] == "slow" for skill in custom_spec["skills"]) else 0,
            "min_stun": 1 if any(
                skill["type"] == "stun" for skill in custom_spec["skills"]) else 0,
            "min_dotted": 1 if any(
                skill["type"] == "dot" for skill in custom_spec["skills"]) else 0,
            "min_dot_ticks": 3 if any(
                skill["type"] == "dot" for skill in custom_spec["skills"]) else 0,
            "min_skill_sounds": sum(
                1 for skill in custom_spec["skills"] if skill.get("sound")),
            "min_missiles": sum(
                1 for skill in custom_spec["skills"]
                if skill.get("visual") == "missile"),
            "sound_skills": [index for index, skill
                             in enumerate(custom_spec["skills"])
                             if skill.get("sound")],
            "min_shield": 1 if any(
                skill["type"] == "shield" for skill in custom_spec["skills"]) else 0,
            "min_haste": 1 if any(
                skill["type"] == "haste" for skill in custom_spec["skills"]) else 0,
            "min_leech": 1 if any(
                skill["type"] == "lifesteal"
                for skill in custom_spec["skills"]) else 0,
            "min_upgraded": 1 if custom_spec.get("upgrade") else 0,
            "min_post_upgrade_damage": (custom_spec.get("upgrade") or {})
            .get("damage_bonus", 0),
            "min_life_upgrade": (custom_spec.get("upgrade") or {})
            .get("life_bonus", 0),
            "min_cooldown_drop": 1 if (custom_spec.get("upgrade") or {})
            .get("cooldown_delta") else 0,
            "two_loads": True,
            "gamedata": True,
        }
        warnings.append("custom_unit 会生成自定义单位/技能的五份 catalog（UnitData/"
                        "AbilData/EffectData/ButtonData/ActorData），并双写地图与运行时 mod。")
        kinds = sorted({skill["type"] for skill in custom_spec["skills"]})
        warnings.append("技能 %d 个（%s）：damage=单体伤害、aoe=范围伤害、"
                        "summon=召唤、heal=自疗、slow=减速、stun=眩晕、"
                        "shield=护盾、haste=攻速、lifesteal=吸血、"
                        "dot=持续伤害；十类都走本地真机验收。"
                        % (len(custom_spec["skills"]), "/".join(kinds)))
        if any(skill.get("sound") for skill in custom_spec["skills"]):
            warnings.append("每个技能有独立音效：SoundData 一张 catalog 多个 "
                            "CSound，脚本 gv_skillSound[4] 按技能播放，"
                            "Bank skill0..3Sound 分别计数。")
        if any(skill.get("visual") == "missile"
               for skill in custom_spec["skills"]):
            warnings.append("visual=missile：CEffectLaunchMissile + "
                            "CycloneMissile/CycloneMissileLeft 发射可见弹道，"
                            "Bank missiles 统计弹体创建次数。")
        upgrade = custom_spec.get("upgrade")
        if upgrade:
            effects = []
            if upgrade["damage_bonus"]:
                effects.append("伤害 +%d" % upgrade["damage_bonus"])
            if upgrade.get("cooldown_delta"):
                effects.append("冷却 -%d 秒" % upgrade["cooldown_delta"])
            if upgrade.get("life_bonus"):
                effects.append("生命上限 +%d" % upgrade["life_bonus"])
            if upgrade.get("armor_bonus"):
                effects.append("护甲 +%d" % upgrade["armor_bonus"])
            warnings.append("技能升级 %s：%d 秒时 TechTreeUpgradeAddLevel 施加，"
                            "EffectArray 生效（%s），带 SYSTEM UPGRADE 中央弹窗、"
                            "Board Upgrade/UpgStats 行。"
                            % (upgrade["id"], upgrade["at_seconds"],
                               "、".join(effects)))
        if custom_spec.get("sound"):
            warnings.append("自定义音效 %s 生成 SoundData.xml + %s；本地由 -testmod "
                            "加载运行时 mod，SoundLink 解析失败会直接报 ScriptError。"
                            % (custom_spec["sound"]["id"], custom_spec["sound"]["file"]))
        if custom_spec["attach_model"]:
            if custom_spec.get("mount_mode") == "actor":
                warnings.append("模型挂载（%s + %s）用真 ActorData："
                                "CActorModel parent=ModelAddition + Host Subject=_Unit "
                                "+ SOpAttachOverhead + UnitBirth 事件，截图已验证第二层模型。"
                                % (custom_spec["parent"], custom_spec["attach_model"]))
            else:
                warnings.append("模型挂载（%s + %s）用 rider 单位回退：同位置生成并每 tick "
                                "跟随，截图已验证；默认应使用 ActorData 挂载。"
                                % (custom_spec["parent"], custom_spec["attach_model"]))
    elif is_tavern:
        lobby_name = name or _quoted(brief) or "Vibe Tavern"
        bank = "VibeTavern"
        if players > 1:
            warnings.append("酒馆第一版是单人对 AI；多人 PvP/组队需要 Arcade 大厅另立阶段")
        gameplay = {
            "rounds": rounds,
            "shop_seconds": shop_seconds,
            "combat_seconds": combat_seconds,
            "start_health": start_health,
            "board_size": 7,
            "auto_play": auto_play,
            "auto_upgrade_round": min(4, rounds),
            "hero": tavern_hero,
            "ai_count": 7,
            "ai_health": 100,
            "auto_tribe": tavern_auto_tribe,
            "surrender_after": surrender_after,
        }
        script = {"generator": "tavern", "bank": bank}
        acceptance = {
            "bank": bank,
            "section": "game",
            "mode": "tavern",
            "min_round": min(3, rounds),
            "min_combats": min(2, rounds),
            "min_purchases": 1,
            "min_board": 1,
            "min_board_units": 2 if auto_play else 0,
            "min_gas": 1 if auto_play else 0,
            "min_gas_spent": 0,
            "min_triples": 1 if auto_play else 0,
            "min_golden_pct": 10 if auto_play else 0,
            "min_attachments": 1 if auto_play else 0,
            "min_tasks_done": 1 if auto_play else 0,
            "min_card_upgrades": 1 if auto_play else 0,
            "min_upgrade_picks": 1 if auto_play else 0,
            "min_upgrade_offers": 3 if auto_play else 0,
            "min_text_tags": 1 if auto_play else 0,
            "min_leaderboard_rows": 7,
            "min_bonds": 1 if auto_play else 0,
            "hero": tavern_hero,
            "hero_picked": 1,
            "min_ai_eliminated": 1 if auto_play and tavern_auto_tribe == 0 and rounds >= 10 else 0,
            "min_opponent_changes": min(6, max(0, rounds - 1)),
            "min_tribe_summons": 1 if auto_play and tavern_auto_tribe in (0, 2, 3) else 0,
            "min_protoss_summons": 1 if auto_play and tavern_auto_tribe == 3 else 0,
            "min_swarm_summons": 1 if auto_play and tavern_auto_tribe == 2 else 0,
            "min_terran_gold": 1 if auto_play and tavern_auto_tribe == 1 else 0,
            "min_hero_power_uses": 1 if auto_play else 0,
            "two_loads": True,
        }
        if surrender_after > 0:
            acceptance["surrender_only"] = True
            acceptance["expect_surrendered"] = 1
        warnings.append("酒馆第一版：5 格商店、买/卖/刷新/升酒馆、7 格棋盘、"
                        "单人对 7 个 AI 对手、100 生命、回合/生命/Bank 探针")
        warnings.append("7 个 AI 各有独立血量/淘汰状态；玩家每轮换一个存活对手，"
                        "AI 之间也有背景战损")
        warnings.append("7 个英雄（Raynor/Kerrigan/Artanis/Swann/Zagara/Vorazun/Alarak）"
                        "各有被动与主动技；种族羁绊：Terran/Swarm/Protoss")
        warnings.append("Protoss 羁绊战斗开始时召唤 Zealot 援军（2 张 1 个、4 张 2 个）；"
                        "Bank 记录 tribeSummons")
        warnings.append("三族二档特效：Terran 4 张每商店 +3 金；Swarm 4 张召唤 Zergling；"
                        "Protoss 4 张召唤 2 个 Zealot")
        warnings.append("挂件：最后一张卡可花 3 金装 Reactor（+1 个单位）/TechLab（+15 HP）/"
                        "TechReactor（+1 单位 +10 HP）；任务：买 3 张 +3 金、卖 3 张 +3 瓦斯；"
                        "三连同时给该卡永久 +10 HP（卡牌合并升级）")
        warnings.append("英雄主动技每商店一次：Raynor +3 金 / Kerrigan 对当前 AI "
                        "造成 3+回合/2 伤害 / Artanis 下场战斗全体 +15 HP / "
                        "Swann +2 金并刷新 / Zagara 下场战斗 +2 Zergling / "
                        "Vorazun 对全部 AI 造成 3 伤害 / Alarak 对当前 AI 造成 6+回合 伤害")
        warnings.append("卡池 244 个条目（原图星级分布 21/31/42/46/41/43 + 20 特殊），"
                        "全部由现有单位组合而成、1–6 星；一张卡最多 3 种单位 × 数量；"
                        "经济是晶体矿 + 瓦斯，升酒馆消耗 1 瓦斯；不是自定义 UnitData，"
                        "本地 -run 不能验多人匹配")
        if auto_play:
            warnings.append("auto_play=1：无人点击时也会自动买卡/升酒馆/开战，"
                            "用于本地运行时验收")
        else:
            warnings.append("auto_play=0：需要玩家在对话框点击购买/开战")
    elif is_td:
        lobby_name = name or _quoted(brief) or "Vibe Tower Defense"
        bank = DEFAULT_TD_BANK
        if players > 1:
            warnings.append("塔防骨架目前只让玩家 1 拥有塔/生命/Bank；多人合作需要按玩家拆分后再扩展")
        if income > 0:
            warnings.append("塔防经济按击杀奖励/建塔花费结算；income_per_wave 只记录，不按波发放")
        if towers != parsed_towers:
            warnings.append("塔数已夹到 1..8；当前模板为固定塔位")
        if hp_growth != parsed_hp_growth:
            warnings.append("每波血量成长已夹到 0..100")
        if bounty != parsed_bounty:
            warnings.append("击杀奖励已夹到 0..100")
        if auto_build != parsed_auto_build:
            warnings.append("自动补塔波次已夹到 0..waves")
        if auto_upgrade != parsed_auto_upgrade:
            warnings.append("自动升级波次已夹到 0..waves")
        if auto_sell != parsed_auto_sell:
            warnings.append("自动卖塔波次已夹到 0..waves")
        min_towers = max(1, towers + (1 if auto_build > 0 else 0)
                         - (1 if auto_sell > 0 else 0))
        gameplay = {
            "waves": waves,
            "wave_seconds": wave_seconds,
            "income_per_wave": income,
            "enemy_unit": enemy_unit,
            "enemy_scale": 1,
            "lives": lives,
            "towers": towers,
            "enemy_hp_growth": hp_growth,
            "kill_bounty": bounty,
            "auto_build_wave": auto_build,
            "auto_build_type": 0,
            "auto_upgrade_wave": auto_upgrade,
            "auto_sell_wave": auto_sell,
            "difficulty": difficulty,
            "tower_types": tower_types,
            "tower_unit": tower_types[0],
            "tower_y": 60.0,
            "spawn": [20.0, 64.0],
            "defend": [60.0, 60.0],
            "path": [[40.0, 64.0], [64.0, 40.0], [64.0, 64.0], [100.0, 64.0]],
        }
        script = {"generator": "tower_defense", "bank": bank}
        acceptance = {
            "bank": bank,
            "section": "wave",
            "mode": "tower_defense",
            "min_wave": min(3, waves),
            "min_kills": 1,
            "min_resolved": 1,
            "min_text_tags": 1,
            "min_towers": min_towers,
            "min_upgrades": 1 if auto_upgrade > 0 else 0,
            "min_sold": 1 if auto_sell > 0 else 0,
            "min_types": len(set(tower_types)),
            "two_loads": True,
        }
        type_names = ", ".join(TD_TOWER_TYPES[item]["name"] for item in tower_types)
        warnings.append("塔型表：%s；PhotonCannon 自动配 Pylon，其他塔型不耗电" % type_names)
        warnings.append("建造对话框有 3 种塔；升级会把当前塔替换成 PlanetaryFortress（150 矿），"
                        "卖塔返还已投入的一半")
        if auto_build > 0:
            warnings.append("第 %d 波会自动补一座塔（仅一次，需矿≥成本）" % auto_build)
        if auto_upgrade > 0:
            warnings.append("第 %d 波会自动升级最后一座塔（用于无输入注入的运行时验收）" % auto_upgrade)
        if auto_sell > 0:
            warnings.append("第 %d 波会自动卖掉最后一座塔（用于无输入注入的运行时验收）" % auto_sell)
        warnings.append("敌人归属玩家 2，脚本用 libNtve_gf_SetAlliance 强制敌对")
    else:
        lobby_name = name or _quoted(brief) or "Vibe Wave Defense"
        bank = DEFAULT_BANK
        gameplay = {
            "waves": waves,
            "wave_seconds": wave_seconds,
            "income_per_wave": income,
            "enemy_unit": enemy_unit,
            "defender_unit": defender_unit,
            "enemy_scale": 1,
            "spawn": [20.0, 64.0],
            "defend": [64.0, 64.0],
        }
        script = {"generator": "wave_defense", "bank": bank}
        acceptance = {
            "bank": bank,
            "section": "wave",
            "mode": "wave_defense",
            "min_wave": min(3, waves),
            "min_kills": 1,
            "two_loads": True,
        }
        warnings.append("wave_defense 是计数骨架：敌人只用于画面，kills 由脚本直接累加，"
                        "不产生真实战斗；要真实塔防请用 tower_defense 关键词")
    if is_single:
        players = 10
        warnings.append("single_unit 5v5 需要 10 个 MapInfo 玩家槽（1 真人 + 9 AI）；"
                        "本地只是单机脚本控制，不是 Battle.net 多人匹配")
    plan = {
        "schema_version": 1,
        "brief": brief,
        "mode": mode,
        "template": template,
        "tileset": tileset,
        "players": players,
        "lobby": {
            "name": lobby_name,
            "author": "Agent",
            "description": brief[:120],
        },
        "atmosphere": {"preset": preset, "minimap": "heightmap"},
        "gameplay": gameplay,
        "script": script,
        "acceptance": acceptance,
        "warnings": warnings,
        "ui_features": prompt_map.match_ui_features(brief, mode),
    }
    if is_single:
        auto_gamedata = _gamedata_from_brief(brief, single_unit)
        if auto_gamedata:
            plan["gamedata"] = auto_gamedata
            acceptance["gamedata"] = True
            for op in auto_gamedata["operations"]:
                parent = op.get("parent") or {}
                if op.get("tag") == "LifeMax" and parent.get("id") == single_unit:
                    acceptance["unit_base_life"] = int(op["attr"]["value"])
            warnings.append(
                "UnitData 同时写入地图内 GameData 与运行时 mod：本地验收由 -testmod "
                "加载 .SC2Components 目录，Arcade 发布则使用地图内 GameData。")
    if is_custom and custom_spec:
        plan["custom_unit"] = custom_spec
        plan["gamedata"] = custom_unit_editor.gamedata_operations(custom_spec)
        acceptance["gamedata"] = True
    if gamedata is not None and not is_custom:
        plan["gamedata"] = gamedata
        acceptance["gamedata"] = True
    if is_td:
        _set_difficulty_acceptance(plan)
    validate_plan(plan)
    return plan


def ui_prompt_map() -> list[dict]:
    """整张“界面提示词 -> 能力”映射，供 MCP capabilities 返回。"""
    return prompt_map.ui_prompt_map()


def validate_plan(plan: dict) -> None:
    if not isinstance(plan, dict):
        raise ValueError("plan 必须是对象")
    if plan.get("mode") not in SUPPORTED_MODES:
        raise ValueError("不支持的 mode: %r（当前只支持 %s）" % (plan.get("mode"), sorted(SUPPORTED_MODES)))
    if not isinstance(plan.get("players"), int) or not 1 <= plan["players"] <= 14:
        raise ValueError("players 必须是 1..14")
    gameplay = plan.get("gameplay")
    if not isinstance(gameplay, dict):
        raise ValueError("plan.gameplay 缺失")
    gamedata = plan.get("gamedata")
    if gamedata is not None:
        if not isinstance(gamedata, dict) or not isinstance(gamedata.get("operations"), list) \
                or not gamedata["operations"]:
            raise ValueError("plan.gamedata.operations 必须是非空数组")
        allowed = {
            r"Base.SC2Data\GameData\UnitData.xml",
            r"Base.SC2Data\GameData\AbilData.xml",
            r"Base.SC2Data\GameData\EffectData.xml",
            r"Base.SC2Data\GameData\ActorData.xml",
            r"Base.SC2Data\GameData\ModelData.xml",
            r"Base.SC2Data\GameData\ButtonData.xml",
            r"Base.SC2Data\GameData\SoundData.xml",
            r"Base.SC2Data\GameData\BehaviorData.xml",
            r"Base.SC2Data\GameData\UpgradeData.xml",
            r"Base.SC2Data\GameData\UserData.xml",
            r"Base.SC2Data\GameData.xml",
        }
        for number, op in enumerate(gamedata["operations"], 1):
            if not isinstance(op, dict):
                raise ValueError("gamedata 操作 %d 不是对象" % number)
            if op.get("op") not in ("xml_set", "xml_remove", "add", "replace"):
                raise ValueError("gamedata 操作 %d 类型不支持: %r" % (number, op.get("op")))
            member = str(op.get("member") or r"Base.SC2Data\GameData\UnitData.xml")
            if member not in allowed and not re.match(
                    r"^Assets\\Sounds\\[A-Za-z0-9_]{2,64}\.wav$", member):
                raise ValueError("gamedata 操作 %d 只允许 UnitData/AbilData/EffectData/"
                                 "ActorData/ModelData/ButtonData/SoundData/BehaviorData/"
                                 "UpgradeData/UserData/GameData.xml 或 "
                                 "Assets\\Sounds\\*.wav" % number)
    if plan.get("mode") == "custom_unit":
        spec = custom_unit_editor.normalize_spec(plan.get("custom_unit") or {})
        if gameplay.get("unit") != spec["id"]:
            raise ValueError("custom_unit.gameplay.unit 必须等于 custom_unit.id")
        if plan.get("script", {}).get("generator") != "custom_unit":
            raise ValueError("custom_unit.script.generator 必须是 custom_unit")
    if plan.get("mode") == "coop_commander":
        if int(gameplay.get("commander", 0)) not in (1, 2, 3):
            raise ValueError("coop_commander.gameplay.commander 必须是 1..3")
        if int(gameplay.get("difficulty", 0)) not in (1, 2, 3):
            raise ValueError("coop_commander.gameplay.difficulty 必须是 1..3")
        if plan.get("script", {}).get("generator") != "coop_commander":
            raise ValueError("coop_commander.script.generator 必须是 coop_commander")
    if plan.get("mode") == "single_unit":
        choices = [item[0] for item in single_unit_editor.SINGLE_UNITS]
        if gameplay.get("unit") not in choices:
            raise ValueError("single_unit.gameplay.unit 必须是 %s" % "/".join(choices))
        if not 1 <= int(gameplay.get("mode_id", 0)) <= 5:
            raise ValueError("single_unit.gameplay.mode_id 必须是 1..5")
        if not 1 <= int(gameplay.get("spawn_seconds", 0)) <= 30:
            raise ValueError("single_unit.gameplay.spawn_seconds 必须是 1..30")
        if not 1 <= int(gameplay.get("enemy_spawn_seconds", 0)) <= 30:
            raise ValueError("single_unit.gameplay.enemy_spawn_seconds 必须是 1..30")
        if not 1 <= int(gameplay.get("ally_spawn_seconds", 10)) <= 30:
            raise ValueError("single_unit.gameplay.ally_spawn_seconds 必须是 1..30")
        if not 30 <= int(gameplay.get("win_seconds", 2700)) <= 5400:
            raise ValueError("single_unit.gameplay.win_seconds 必须是 30..5400")
        if not 10 <= int(gameplay.get("win_points", 10000)) <= 100000:
            raise ValueError("single_unit.gameplay.win_points 必须是 10..100000")
        if not 10 <= int(gameplay.get("boss_seconds", 150)) <= 600:
            raise ValueError("single_unit.gameplay.boss_seconds 必须是 10..600")
        if not 100 <= int(gameplay.get("boss_hp", 1200)) <= 10000:
            raise ValueError("single_unit.gameplay.boss_hp 必须是 100..10000")
        if not 5 <= int(gameplay.get("artifact_cost", 30)) <= 100:
            raise ValueError("single_unit.gameplay.artifact_cost 必须是 5..100")
        if not 0 <= int(gameplay.get("surrender_after", 0)) <= 300:
            raise ValueError("single_unit.gameplay.surrender_after 必须是 0..300")
        if not 0 <= int(gameplay.get("start_minerals", -1)) <= 10000:
            raise ValueError("single_unit.gameplay.start_minerals 必须是 0..10000")
        if not 0 <= int(gameplay.get("upgrade_cost", -1)) <= 1000:
            raise ValueError("single_unit.gameplay.upgrade_cost 必须是 0..1000")
        if not 0 <= int(gameplay.get("income_upgrade_cost", -1)) <= 1000:
            raise ValueError("single_unit.gameplay.income_upgrade_cost 必须是 0..1000")
        if not 1 <= int(gameplay.get("capture_points", 0)) <= 6:
            raise ValueError("single_unit.gameplay.capture_points 必须是 1..6")
        if not 30 <= int(gameplay.get("max_seconds", 0)) <= 300:
            raise ValueError("single_unit.gameplay.max_seconds 必须是 30..300")
        for key in ("core_hp", "enemy_core_hp"):
            if not 100 <= int(gameplay.get(key, 0)) <= 5000:
                raise ValueError("single_unit.gameplay.%s 必须是 100..5000" % key)
    elif plan.get("mode") == "tavern":
        if not 1 <= int(gameplay.get("rounds", 0)) <= 20:
            raise ValueError("tavern.gameplay.rounds 必须是 1..20")
        if not 2 <= int(gameplay.get("shop_seconds", 0)) <= 30:
            raise ValueError("tavern.gameplay.shop_seconds 必须是 2..30")
        if not 2 <= int(gameplay.get("combat_seconds", 0)) <= 30:
            raise ValueError("tavern.gameplay.combat_seconds 必须是 2..30")
        if not 1 <= int(gameplay.get("start_health", 0)) <= 100:
            raise ValueError("tavern.gameplay.start_health 必须是 1..100")
        if not 1 <= int(gameplay.get("board_size", 0)) <= 7:
            raise ValueError("tavern.gameplay.board_size 必须是 1..7")
        if int(gameplay.get("auto_upgrade_round", 0)) < 0:
            raise ValueError("tavern.gameplay.auto_upgrade_round 不能为负")
        if int(gameplay.get("hero", 1)) not in (1, 2, 3, 4, 5, 6, 7):
            raise ValueError("tavern.gameplay.hero 必须是 1..7（Raynor/Kerrigan/Artanis/"
                             "Swann/Zagara/Vorazun/Alarak）")
        if not 1 <= int(gameplay.get("ai_health", 0)) <= 100:
            raise ValueError("tavern.gameplay.ai_health 必须是 1..100")
        if int(gameplay.get("auto_tribe", 0)) not in (0, 1, 2, 3):
            raise ValueError("tavern.gameplay.auto_tribe 必须是 0/1/2/3")
        if not 0 <= int(gameplay.get("surrender_after", 0)) <= 300:
            raise ValueError("tavern.gameplay.surrender_after 必须是 0..300")
    else:
        if not 1 <= int(gameplay.get("waves", 0)) <= 50:
            raise ValueError("gameplay.waves 必须是 1..50")
        if not 2 <= int(gameplay.get("wave_seconds", 0)) <= 30:
            raise ValueError("gameplay.wave_seconds 必须是 2..30")
        if not 0 <= int(gameplay.get("income_per_wave", -1)) <= 10000:
            raise ValueError("gameplay.income_per_wave 必须是 0..10000")
        if not 1 <= int(gameplay.get("enemy_scale", 0)) <= 10:
            raise ValueError("gameplay.enemy_scale 必须是 1..10")
    if plan.get("mode") == "tower_defense":
        if not 1 <= int(gameplay.get("towers", 0)) <= 8:
            raise ValueError("tower_defense.gameplay.towers 必须是 1..8")
        if not 1 <= int(gameplay.get("lives", 0)) <= 100:
            raise ValueError("tower_defense.gameplay.lives 必须是 1..100")
        if not 0 <= int(gameplay.get("enemy_hp_growth", -1)) <= 100:
            raise ValueError("tower_defense.gameplay.enemy_hp_growth 必须是 0..100")
        if not 0 <= int(gameplay.get("kill_bounty", -1)) <= 100:
            raise ValueError("tower_defense.gameplay.kill_bounty 必须是 0..100")
        if not 0 <= int(gameplay.get("auto_build_wave", -1)) <= int(gameplay["waves"]):
            raise ValueError("tower_defense.gameplay.auto_build_wave 必须是 0..waves")
        for key in ("auto_upgrade_wave", "auto_sell_wave"):
            if not 0 <= int(gameplay.get(key, 0)) <= int(gameplay["waves"]):
                raise ValueError("tower_defense.gameplay.%s 必须是 0..waves" % key)
        if not 0 <= int(gameplay.get("auto_build_type", 0)) < len(TD_TOWER_ORDER):
            raise ValueError("tower_defense.gameplay.auto_build_type 必须是 0..%d"
                             % (len(TD_TOWER_ORDER) - 1))
        if gameplay.get("difficulty", "normal") not in DIFFICULTY_ORDER:
            raise ValueError("tower_defense.gameplay.difficulty 必须是 %s"
                             % "/".join(DIFFICULTY_ORDER))
        tower_unit = str(gameplay.get("tower_unit", "")).strip()
        if not tower_unit:
            raise ValueError("tower_defense.gameplay.tower_unit 不能为空")
        if tower_unit not in TD_TOWER_TYPES:
            raise ValueError("当前塔防模板只支持 %s" % ", ".join(TD_TOWER_ORDER))
        raw_types = gameplay.get("tower_types")
        if raw_types is not None:
            if not isinstance(raw_types, list) or not raw_types:
                raise ValueError("tower_defense.gameplay.tower_types 必须是非空数组")
            for item in raw_types:
                if item not in TD_TOWER_TYPES:
                    raise ValueError("tower_defense.gameplay.tower_types 含未知塔型: %r" % item)
        path = gameplay.get("path")
        if not isinstance(path, list) or not path:
            raise ValueError("tower_defense.gameplay.path 不能为空")
        for point in path:
            if not isinstance(point, (list, tuple)) or len(point) != 2:
                raise ValueError("tower_defense.gameplay.path 每个点必须是 [x, y]")
    if not str(plan.get("template", "")).strip():
        raise ValueError("template 不能为空")
    if not str(plan.get("lobby", {}).get("name", "")).strip():
        raise ValueError("lobby.name 不能为空")
    if plan.get("galaxy_preflight") is not None:
        _preflight_options(plan)


TD_SCRIPT_TEMPLATE = '''include "TriggerLibs/NativeLib"

const int TD_MAX_WAVES = @@MAX_WAVES@@;
const int TD_WAVE_SECONDS = @@WAVE_SECONDS@@;
const int TD_ENEMY_SCALE = @@ENEMY_SCALE@@;
const int TD_START_MINERALS = @@START_MINERALS@@;
const int TD_START_LIVES = @@START_LIVES@@;
const int TD_TOWER_COUNT = @@TOWER_COUNT@@;
const int TD_HP_GROWTH = @@HP_GROWTH@@;
const int TD_BOUNTY = @@BOUNTY@@;
const int TD_BUILD_COST = 100;
const int TD_UPGRADE_COST = 150;
const int TD_AUTO_BUILD_WAVE = @@AUTO_BUILD_WAVE@@;
const int TD_AUTO_BUILD_TYPE = @@AUTO_BUILD_TYPE@@;
const int TD_AUTO_UPGRADE_WAVE = @@AUTO_UPGRADE_WAVE@@;
const int TD_AUTO_SELL_WAVE = @@AUTO_SELL_WAVE@@;
const int TD_DIFF_EASY_HP = @@DIFF_EASY_HP@@;
const int TD_DIFF_EASY_SCALE = @@DIFF_EASY_SCALE@@;
const int TD_DIFF_EASY_MINERALS = @@DIFF_EASY_MINERALS@@;
const int TD_DIFF_NORMAL_HP = @@DIFF_NORMAL_HP@@;
const int TD_DIFF_NORMAL_SCALE = @@DIFF_NORMAL_SCALE@@;
const int TD_DIFF_NORMAL_MINERALS = @@DIFF_NORMAL_MINERALS@@;
const int TD_DIFF_HARD_HP = @@DIFF_HARD_HP@@;
const int TD_DIFF_HARD_SCALE = @@DIFF_HARD_SCALE@@;
const int TD_DIFF_HARD_MINERALS = @@DIFF_HARD_MINERALS@@;
const int TD_DEFAULT_DIFFICULTY = @@DEFAULT_DIFFICULTY@@;
const int TD_DIFF_AUTO_TICK = @@DIFF_AUTO_TICK@@;
const int TD_PLAYER = 1;
const int TD_ENEMY_PLAYER = 2;
const int TD_MAX_TOWERS = 8;

struct gs_TowerData {
    string lv_unit;
    string lv_name;
    int lv_cost;
    bool lv_power;
};

gs_TowerData[3] gs_towerData;

int gv_wave = 0;
int gv_kills = 0;
int gv_leaks = 0;
int gv_spawned = 0;
int gv_resolved = 0;
int gv_lives = TD_START_LIVES;
int gv_tick = 0;
int gv_status = 0;
int gv_enemyOwner = -1;
int gv_towerCount = 0;
int gv_issued = 0;
int gv_lastHp = 0;
int gv_nextPad = 0;
int gv_autoBuilt = 0;
int gv_textTags = 0;
int gv_upgrades = 0;
int gv_sold = 0;
int gv_autoUpgraded = 0;
int gv_autoSold = 0;
int gv_hpGrowth = TD_HP_GROWTH;
int gv_enemyScale = TD_ENEMY_SCALE;
int gv_difficulty = 0;
int gv_startMinerals = 0;
int gv_diffPicked = 0;
int gv_dlg;
int gv_diffDlg;
int gv_board;
int[3] gv_btn_build;
int[3] gv_btn_diff;
int gv_btn_upgrade;
int gv_btn_sell;
int[TD_MAX_TOWERS] gv_towerType;
int[TD_MAX_TOWERS] gv_towerLevel;
int[TD_MAX_TOWERS] gv_towerCost;
unitgroup gv_enemies;
unit[TD_MAX_TOWERS] gv_towers;
unit[TD_MAX_TOWERS] gv_targets;
trigger gt_tick;
trigger gt_kill;
trigger gt_end;
trigger gt_build;

int tdFind(unit u)
{
    int i;
    int n;
    n = UnitGroupCount(gv_enemies, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        if (UnitGroupUnit(gv_enemies, i) == u) {
            return 1;
        }
    }
    return 0;
}

bool tdInRange(unit a, unit b, fixed r)
{
    fixed dx;
    fixed dy;
    dx = PointGetX(UnitGetPosition(a)) - PointGetX(UnitGetPosition(b));
    dy = PointGetY(UnitGetPosition(a)) - PointGetY(UnitGetPosition(b));
    return (dx * dx + dy * dy) <= (r * r);
}

void tdAcquire(int ti)
{
    int i;
    int n;
    fixed dx;
    fixed dy;
    fixed d2;
    fixed bestd;
    unit best;
    unit t;
    unit e;
    t = gv_towers[ti];
    if (t == null) {
        return;
    }
    e = gv_targets[ti];
    if (e != null && UnitIsAlive(e) && tdInRange(t, e, 6.8)) {
        return;
    }
    best = null;
    bestd = 1000000.0;
    n = UnitGroupCount(gv_enemies, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        e = UnitGroupUnit(gv_enemies, i);
        if (e != null && UnitIsAlive(e)) {
            dx = PointGetX(UnitGetPosition(t)) - PointGetX(UnitGetPosition(e));
            dy = PointGetY(UnitGetPosition(t)) - PointGetY(UnitGetPosition(e));
            d2 = dx * dx + dy * dy;
            if (d2 <= 46.24 && d2 < bestd) {
                best = e;
                bestd = d2;
            }
        }
    }
    if (best != null) {
        gv_targets[ti] = best;
        if (UnitIssueOrder(t, OrderTargetingUnit(AbilityCommand("attack", 0), best), c_orderQueueReplace)) {
            gv_issued += 1;
        }
    }
    else {
        if (gv_targets[ti] != null) {
            gv_targets[ti] = null;
            UnitIssueOrder(t, Order(AbilityCommand("stop", 0)), c_orderQueueReplace);
        }
    }
}

void tdSave()
{
    bank b;
    int i;
    int n;
    int levels;
    int typeMask;
    unit first;
    unit e;
    b = BankLoad("@@BANK@@", 1);
    levels = 0;
    typeMask = 0;
    for (i = 0; i < gv_towerCount; i += 1) {
        levels += gv_towerLevel[i];
        typeMask = typeMask | (1 << gv_towerType[i]);
    }
    BankValueSetFromInt(b, "wave", "wave", gv_wave);
    BankValueSetFromInt(b, "wave", "kills", gv_kills);
    BankValueSetFromInt(b, "wave", "textTags", gv_textTags);
    BankValueSetFromInt(b, "wave", "leaks", gv_leaks);
    BankValueSetFromInt(b, "wave", "spawned", gv_spawned);
    BankValueSetFromInt(b, "wave", "resolved", gv_resolved);
    BankValueSetFromInt(b, "wave", "lives", gv_lives);
    BankValueSetFromInt(b, "wave", "towers", gv_towerCount);
    BankValueSetFromInt(b, "wave", "status", gv_status);
    BankValueSetFromInt(b, "wave", "tick", gv_tick);
    BankValueSetFromInt(b, "wave", "owner", gv_enemyOwner);
    BankValueSetFromInt(b, "wave", "ehp", gv_lastHp);
    BankValueSetFromInt(b, "wave", "minerals", PlayerGetPropertyInt(TD_PLAYER, c_playerPropMinerals));
    BankValueSetFromInt(b, "wave", "nextPad", gv_nextPad);
    BankValueSetFromInt(b, "wave", "upgrades", gv_upgrades);
    BankValueSetFromInt(b, "wave", "sold", gv_sold);
    BankValueSetFromInt(b, "wave", "levels", levels);
    BankValueSetFromInt(b, "wave", "typeMask", typeMask);
    BankValueSetFromInt(b, "wave", "difficulty", gv_difficulty);
    BankValueSetFromInt(b, "wave", "hpGrowth", gv_hpGrowth);
    BankValueSetFromInt(b, "wave", "enemyScale", gv_enemyScale);
    BankValueSetFromInt(b, "wave", "startMinerals", gv_startMinerals);
    BankValueSetFromInt(b, "wave", "diffPicked", gv_diffPicked);
    BankValueSetFromInt(b, "wave", "aliveN", UnitGroupCount(gv_enemies, c_unitCountAlive));
    first = null;
    n = UnitGroupCount(gv_enemies, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        if (first == null) {
            e = UnitGroupUnit(gv_enemies, i);
            if (e != null && UnitIsAlive(e)) {
                first = e;
            }
        }
    }
    if (first != null) {
        BankValueSetFromInt(b, "wave", "ex", FixedToInt(PointGetX(UnitGetPosition(first))));
        BankValueSetFromInt(b, "wave", "ey", FixedToInt(PointGetY(UnitGetPosition(first))));
        BankValueSetFromInt(b, "diag", "zhp", FixedToInt(UnitGetPropertyFixed(first, c_unitPropLife, c_unitPropCurrent)));
    }
    BankValueSetFromInt(b, "diag", "issued", gv_issued);
    BoardItemSetText(gv_board, 1, 1, StringToText("Wave"));
    BoardItemSetText(gv_board, 2, 1, IntToText(gv_wave));
    BoardItemSetText(gv_board, 1, 2, StringToText("Lives"));
    BoardItemSetText(gv_board, 2, 2, IntToText(gv_lives));
    BoardItemSetText(gv_board, 1, 3, StringToText("Minerals"));
    BoardItemSetText(gv_board, 2, 3, IntToText(PlayerGetPropertyInt(TD_PLAYER, c_playerPropMinerals)));
    BoardItemSetText(gv_board, 1, 4, StringToText("Kills"));
    BoardItemSetText(gv_board, 2, 4, IntToText(gv_kills));
    BoardItemSetText(gv_board, 1, 5, StringToText("Towers"));
    BoardItemSetText(gv_board, 2, 5,
                     IntToText(gv_towerCount) + StringToText(" / L") + IntToText(levels));
    BoardItemSetText(gv_board, 1, 6, StringToText("Difficulty"));
    BoardItemSetText(gv_board, 2, 6, IntToText(gv_difficulty));
    BankSave(b);
}

@@PAD_FUNCTION@@

bool tdBuildType(int type)
{
    point p;
    unitgroup ug;
    unit t;
    int cost;
    if (type < 0 || type >= 3) {
        return false;
    }
    if (gv_towerCount >= TD_MAX_TOWERS || gv_nextPad >= 8) {
        return false;
    }
    cost = gs_towerData[type].lv_cost;
    if (PlayerGetPropertyInt(TD_PLAYER, c_playerPropMinerals) < cost) {
        return false;
    }
    p = tdPad(gv_nextPad);
    if (gs_towerData[type].lv_power) {
        ug = UnitCreate(1, "Pylon", c_unitCreateIgnorePlacement, TD_PLAYER,
                        Point(PointGetX(p) - 3.0, PointGetY(p)), 270.0);
    }
    ug = UnitCreate(1, gs_towerData[type].lv_unit, c_unitCreateIgnorePlacement, TD_PLAYER, p, 270.0);
    t = UnitGroupUnit(ug, 1);
    gv_towers[gv_towerCount] = t;
    gv_targets[gv_towerCount] = null;
    gv_towerType[gv_towerCount] = type;
    gv_towerLevel[gv_towerCount] = 1;
    gv_towerCost[gv_towerCount] = cost;
    gv_towerCount += 1;
    gv_nextPad += 1;
    PlayerModifyPropertyInt(TD_PLAYER, c_playerPropMinerals, c_playerPropOperSubtract, cost);
    tdSave();
    return true;
}

bool tdBuildAt()
{
    return tdBuildType(0);
}

bool tdUpgradeLast()
{
    int i;
    unit oldUnit;
    unit newUnit;
    i = gv_towerCount - 1;
    if (i < 0 || gv_towerType[i] == 2 || gv_towerLevel[i] >= 2) {
        return false;
    }
    if (PlayerGetPropertyInt(TD_PLAYER, c_playerPropMinerals) < TD_UPGRADE_COST) {
        return false;
    }
    oldUnit = gv_towers[i];
    if (oldUnit == null || !UnitIsAlive(oldUnit)) {
        return false;
    }
    libNtve_gf_ReplaceUnit(oldUnit, UnitTypeFromString("PlanetaryFortress"),
                           libNtve_ge_ReplaceUnitOptions_OldUnitsRelative);
    newUnit = libNtve_gf_LastReplacedUnit();
    if (newUnit == null) {
        return false;
    }
    gv_towers[i] = newUnit;
    gv_targets[i] = null;
    gv_towerType[i] = 2;
    gv_towerLevel[i] += 1;
    gv_towerCost[i] += TD_UPGRADE_COST;
    PlayerModifyPropertyInt(TD_PLAYER, c_playerPropMinerals,
                            c_playerPropOperSubtract, TD_UPGRADE_COST);
    gv_upgrades += 1;
    tdSave();
    return true;
}

bool tdSellLast()
{
    int i;
    int refund;
    unit oldUnit;
    i = gv_towerCount - 1;
    if (i < 0) {
        return false;
    }
    oldUnit = gv_towers[i];
    if (oldUnit == null) {
        return false;
    }
    refund = gv_towerCost[i] / 2;
    UnitRemove(oldUnit);
    gv_towers[i] = null;
    gv_targets[i] = null;
    gv_towerCount -= 1;
    if (gv_nextPad > TD_TOWER_COUNT) {
        gv_nextPad -= 1;
    }
    gv_sold += 1;
    PlayerModifyPropertyInt(TD_PLAYER, c_playerPropMinerals, c_playerPropOperAdd, refund);
    tdSave();
    return true;
}

void tdApplyDifficulty(int d)
{
    int hp;
    int scale;
    int minerals;
    if (gv_diffPicked != 0) {
        return;
    }
    if (d == 1) {
        hp = TD_DIFF_EASY_HP;
        scale = TD_DIFF_EASY_SCALE;
        minerals = TD_DIFF_EASY_MINERALS;
    }
    else if (d == 2) {
        hp = TD_DIFF_NORMAL_HP;
        scale = TD_DIFF_NORMAL_SCALE;
        minerals = TD_DIFF_NORMAL_MINERALS;
    }
    else {
        d = 3;
        hp = TD_DIFF_HARD_HP;
        scale = TD_DIFF_HARD_SCALE;
        minerals = TD_DIFF_HARD_MINERALS;
    }
    gv_diffPicked = 1;
    gv_difficulty = d;
    gv_hpGrowth = hp;
    gv_enemyScale = scale;
    gv_startMinerals = minerals;
    PlayerModifyPropertyInt(TD_PLAYER, c_playerPropMinerals, c_playerPropOperAdd, minerals);
    DialogSetVisible(gv_diffDlg, PlayerGroupSingle(TD_PLAYER), false);
    tdSave();
}

void tdSpawnWave()
{
    int i;
    int count;
    fixed hp;
    unit u;
    unitgroup ug;
    count = gv_wave * gv_enemyScale;
    for (i = 0; i < count; i += 1) {
        ug = UnitCreate(1, "@@ENEMY@@", c_unitCreateIgnorePlacement, TD_ENEMY_PLAYER,
                   Point(@@SPAWN_X@@, @@SPAWN_Y@@), 270.0);
        u = UnitGroupUnit(ug, 1);
        hp = UnitGetPropertyFixed(u, c_unitPropLifeMax, false);
        hp = hp + IntToFixed((gv_wave - 1) * gv_hpGrowth);
        UnitSetPropertyFixed(u, c_unitPropLifeMax, hp);
        UnitSetPropertyFixed(u, c_unitPropLife, hp);
        gv_lastHp = FixedToInt(hp);
        if (gv_enemyOwner < 0) {
            gv_enemyOwner = UnitGetOwner(u);
        }
        UnitGroupAdd(gv_enemies, u);
@@PATH_ORDERS@@
        gv_spawned += 1;
    }
}

bool tdTick(bool testConds, bool runActions)
{
    int i;
    if (!runActions) {
        return true;
    }
    gv_tick += 1;
    if (gv_diffPicked == 0 && gv_tick >= TD_DIFF_AUTO_TICK) {
        tdApplyDifficulty(TD_DEFAULT_DIFFICULTY);
    }
    for (i = 0; i < gv_towerCount; i += 1) {
        tdAcquire(i);
    }
    if (gv_status == 0 && gv_wave < TD_MAX_WAVES && (gv_tick % TD_WAVE_SECONDS) == 0) {
        gv_wave += 1;
        tdSpawnWave();
    }
    if (gv_status == 0 && TD_AUTO_BUILD_WAVE > 0 && gv_wave == TD_AUTO_BUILD_WAVE
        && gv_autoBuilt == 0) {
        gv_autoBuilt = 1;
        tdBuildType(TD_AUTO_BUILD_TYPE);
    }
    if (gv_status == 0 && TD_AUTO_UPGRADE_WAVE > 0 && gv_wave == TD_AUTO_UPGRADE_WAVE
        && gv_autoUpgraded == 0) {
        gv_autoUpgraded = 1;
        tdUpgradeLast();
    }
    if (gv_status == 0 && TD_AUTO_SELL_WAVE > 0 && gv_wave == TD_AUTO_SELL_WAVE
        && gv_autoSold == 0) {
        gv_autoSold = 1;
        tdSellLast();
    }
    if (gv_status == 0 && gv_wave >= TD_MAX_WAVES && gv_spawned > 0
        && gv_resolved >= gv_spawned) {
        gv_status = 1;
        tdSave();
        GameOver(TD_PLAYER, c_gameOverVictory, true, true);
        return true;
    }
    tdSave();
    return true;
}

bool tdKill(bool testConds, bool runActions)
{
    unit u;
    if (!runActions) {
        return true;
    }
    u = EventUnit();
    if (gv_enemyOwner >= 0 && UnitGetOwner(u) == gv_enemyOwner && tdFind(u) == 1) {
        UnitGroupRemove(gv_enemies, u);
        gv_kills += 1;
        gv_resolved += 1;
        PlayerModifyPropertyInt(TD_PLAYER, c_playerPropMinerals, c_playerPropOperAdd, TD_BOUNTY);
        TextTagCreate(StringToText("+") + IntToText(TD_BOUNTY), 18,
                      UnitGetPosition(u), 1.5, true, false,
                      PlayerGroupSingle(TD_PLAYER));
        SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), TD_PLAYER,
                           PlayerGroupSingle(TD_PLAYER), 60.0, 0.0);
        gv_textTags += 1;
    }
    tdSave();
    return true;
}

bool tdEnd(bool testConds, bool runActions)
{
    unit u;
    if (!runActions) {
        return true;
    }
    u = EventUnit();
    if (gv_enemyOwner >= 0 && UnitGetOwner(u) == gv_enemyOwner && tdFind(u) == 1 && UnitIsAlive(u)) {
        UnitGroupRemove(gv_enemies, u);
        gv_leaks += 1;
        gv_resolved += 1;
        gv_lives -= 1;
        TextTagCreate(StringToText("LEAK -1"), 20, UnitGetPosition(u),
                      2.0, true, false, PlayerGroupSingle(TD_PLAYER));
        SoundPlayForPlayer(SoundLink("UI_BnetError", 0), TD_PLAYER,
                           PlayerGroupSingle(TD_PLAYER), 70.0, 0.0);
        gv_textTags += 1;
        UnitRemove(u);
        tdSave();
        if (gv_lives <= 0 && gv_status == 0) {
            gv_status = 2;
            tdSave();
            GameOver(TD_PLAYER, c_gameOverDefeat, true, true);
        }
    }
    return true;
}



bool tdBuildHandler(bool testConds, bool runActions)
{
    int c;
    if (!runActions) {
        return true;
    }
    c = EventDialogControl();
    if (c == gv_btn_build[0]) {
        tdBuildType(0);
    }
    else if (c == gv_btn_build[1]) {
        tdBuildType(1);
    }
    else if (c == gv_btn_build[2]) {
        tdBuildType(2);
    }
    else if (c == gv_btn_upgrade) {
        tdUpgradeLast();
    }
    else if (c == gv_btn_sell) {
        tdSellLast();
    }
    else if (c == gv_btn_diff[0]) {
        tdApplyDifficulty(1);
    }
    else if (c == gv_btn_diff[1]) {
        tdApplyDifficulty(2);
    }
    else if (c == gv_btn_diff[2]) {
        tdApplyDifficulty(3);
    }
    return true;
}

void tdInit()
{
    int i;
    unitgroup ug;
    gs_towerData[0].lv_unit = "PhotonCannon";
    gs_towerData[0].lv_name = "Pulse Cannon";
    gs_towerData[0].lv_cost = 100;
    gs_towerData[0].lv_power = true;
    gs_towerData[1].lv_unit = "SpineCrawler";
    gs_towerData[1].lv_name = "Spine Crawler";
    gs_towerData[1].lv_cost = 75;
    gs_towerData[1].lv_power = false;
    gs_towerData[2].lv_unit = "PlanetaryFortress";
    gs_towerData[2].lv_name = "Planetary Fortress";
    gs_towerData[2].lv_cost = 250;
    gs_towerData[2].lv_power = false;
    gv_wave = 0;
    gv_kills = 0;
    gv_leaks = 0;
    gv_spawned = 0;
    gv_resolved = 0;
    gv_textTags = 0;
    gv_lives = TD_START_LIVES;
    gv_tick = 0;
    gv_status = 0;
    gv_enemyOwner = -1;
    gv_towerCount = TD_TOWER_COUNT;
    gv_issued = 0;
    gv_lastHp = 0;
    gv_nextPad = 0;
    gv_autoBuilt = 0;
    gv_upgrades = 0;
    gv_sold = 0;
    gv_autoUpgraded = 0;
    gv_autoSold = 0;
    gv_hpGrowth = TD_HP_GROWTH;
    gv_enemyScale = TD_ENEMY_SCALE;
    gv_difficulty = 0;
    gv_startMinerals = 0;
    gv_diffPicked = 0;
    gv_enemies = UnitGroupEmpty();
    for (i = 0; i < TD_MAX_TOWERS; i += 1) {
        gv_towers[i] = null;
        gv_targets[i] = null;
        gv_towerType[i] = 0;
        gv_towerLevel[i] = 1;
        gv_towerCost[i] = 0;
    }
    for (i = 0; i <= 15; i += 1) {
        libNtve_gf_SetAlliance(TD_PLAYER, i, libNtve_ge_AllianceSetting_Enemy);
        libNtve_gf_SetAlliance(i, TD_PLAYER, libNtve_ge_AllianceSetting_Enemy);
    }
@@TOWER_BLOCKS@@
    gv_nextPad = TD_TOWER_COUNT;

    gv_board = BoardCreate(2, 6, StringToText("Tower Defense"), Color(100.0, 100.0, 100.0));
    BoardSetAnchor(gv_board, c_anchorTopLeft, 0, 0);
    BoardPlayerAdd(gv_board, TD_PLAYER);

    gv_dlg = DialogCreate(360, 280, c_anchorCenter, 312, -224, true);
    DialogSetTitle(gv_dlg, StringToText("Build / Upgrade"));
    gv_btn_build[0] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 34, c_anchorTop, 0, 35,
        StringToText("Single target, needs power"), StringToText("Pulse Cannon - 100"), "");
    gv_btn_build[1] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 34, c_anchorTop, 0, 75,
        StringToText("Fast ground attack"), StringToText("Spine Crawler - 75"), "");
    gv_btn_build[2] = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 34, c_anchorTop, 0, 115,
        StringToText("Heavy ground attack"), StringToText("Planetary Fortress - 250"), "");
    gv_btn_upgrade = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 34, c_anchorTop, 0, 155,
        StringToText("Replace last tower with a fortress"), StringToText("Upgrade Last - 150"), "");
    gv_btn_sell = libNtve_gf_CreateDialogItemButton(
        gv_dlg, 320, 34, c_anchorTop, 0, 195,
        StringToText("Refund half of invested minerals"), StringToText("Sell Last"), "");
    DialogSetVisible(gv_dlg, PlayerGroupSingle(TD_PLAYER), true);

    gv_diffDlg = DialogCreate(360, 230, c_anchorCenter, 0, 0, true);
    DialogSetTitle(gv_diffDlg, StringToText("Choose Difficulty"));
    gv_btn_diff[0] = libNtve_gf_CreateDialogItemButton(
        gv_diffDlg, 320, 34, c_anchorTop, 0, 70,
        StringToText("Lower HP growth, 700 start"), StringToText("Easy - 700"), "");
    gv_btn_diff[1] = libNtve_gf_CreateDialogItemButton(
        gv_diffDlg, 320, 34, c_anchorTop, 0, 110,
        StringToText("Base HP growth and economy"), StringToText("Normal - 500"), "");
    gv_btn_diff[2] = libNtve_gf_CreateDialogItemButton(
        gv_diffDlg, 320, 34, c_anchorTop, 0, 150,
        StringToText("Higher HP, more enemies, 350 start"), StringToText("Hard - 350"), "");
    DialogSetVisible(gv_diffDlg, PlayerGroupSingle(TD_PLAYER), true);

    CameraPan(TD_PLAYER, Point(@@CAMERA_X@@, @@CAMERA_Y@@), 0.0, -1, 10.0, false);

    gt_tick = TriggerCreate("tdTick");
    TriggerAddEventTimePeriodic(gt_tick, 1.0, c_timeGame);
    gt_kill = TriggerCreate("tdKill");
    TriggerAddEventUnitDied(gt_kill, null);
    gt_end = TriggerCreate("tdEnd");
    TriggerAddEventUnitRangePoint(gt_end, null, Point(@@LEAK_X@@, @@LEAK_Y@@), 3.0, true);
    gt_build = TriggerCreate("tdBuildHandler");
    TriggerAddEventDialogControl(gt_build, TD_PLAYER, c_invalidDialogControlId, c_triggerControlEventTypeClick);
    tdSave();
}

void InitGlobals()
{
}

void InitLibs()
{
    libNtve_InitLib();
}

void InitTriggers()
{
    tdInit();
}

void InitMap()
{
    InitLibs();
    InitGlobals();
    InitTriggers();
}
'''


TD_PAD_X = (40.0, 60.0, 80.0, 30.0, 50.0, 70.0, 90.0, 20.0)


def _tower_positions(count: int, y: float) -> list[tuple[float, float]]:
    """固定 8 个 pad：前 3 个沿 y=60，后 5 个下移到 y-3，避开 y=64 的进攻路径。"""
    result = []
    for index in range(max(0, min(8, count))):
        py = y if index < 3 else y - 3.0
        result.append((TD_PAD_X[index], py))
    return result


def _generate_td_script(plan: dict) -> str:
    gameplay = plan["gameplay"]
    path = gameplay["path"]
    tower_y = float(gameplay.get("tower_y", 60.0))
    positions = _tower_positions(int(gameplay["towers"]), tower_y)
    tower_types = _normalize_tower_types(gameplay)
    tower_blocks = []
    for index, (x, y) in enumerate(positions):
        tower_type = tower_types[index]
        type_index = TD_TOWER_ORDER.index(tower_type)
        meta = TD_TOWER_TYPES[tower_type]
        if meta["power"]:
            tower_blocks.append(
                '    ug = UnitCreate(1, "Pylon", c_unitCreateIgnorePlacement, TD_PLAYER, '
                'Point(%.1f, %.1f), 270.0);' % (x - 3.0, y))
        tower_blocks.append(
            '    ug = UnitCreate(1, "%s", c_unitCreateIgnorePlacement, TD_PLAYER, '
            'Point(%.1f, %.1f), 270.0);' % (tower_type, x, y))
        tower_blocks.append('    gv_towers[%d] = UnitGroupUnit(ug, 1);' % index)
        tower_blocks.append('    gv_towerType[%d] = %d;' % (index, type_index))
        tower_blocks.append('    gv_towerLevel[%d] = 1;' % index)
        tower_blocks.append('    gv_towerCost[%d] = %d;' % (index, int(meta["cost"])))
    path_orders = []
    for x, y in path:
        path_orders.append(
            '        UnitIssueOrder(u, OrderTargetingPoint(AbilityCommand("move", 0), '
            'Point(%.1f, %.1f)), c_orderQueueAddToEnd);' % (float(x), float(y)))
    last_x, last_y = float(path[-1][0]), float(path[-1][1])
    all_pads = _tower_positions(8, tower_y)
    pad_lines = []
    for index, (x, y) in enumerate(all_pads):
        pad_lines.append('    if (index == %d) { return Point(%.1f, %.1f); }' % (index, x, y))
    pad_function = ("point tdPad(int index)\n{\n" + "\n".join(pad_lines) +
                    "\n    return Point(%.1f, %.1f);\n}" % all_pads[0])
    difficulty = gameplay.get("difficulty", "normal")
    if difficulty not in DIFFICULTY_ORDER:
        raise ValueError("未知难度: %r" % difficulty)
    diff_values = {name: _difficulty_values(gameplay, name) for name in DIFFICULTY_ORDER}
    tokens = {
        "@@BANK@@": str(plan["script"]["bank"]),
        "@@MAX_WAVES@@": str(int(gameplay["waves"])),
        "@@WAVE_SECONDS@@": str(int(gameplay["wave_seconds"])),
        "@@ENEMY_SCALE@@": str(int(gameplay.get("enemy_scale", 1))),
        "@@START_MINERALS@@": "500",
        "@@START_LIVES@@": str(int(gameplay["lives"])),
        "@@TOWER_COUNT@@": str(int(gameplay["towers"])),
        "@@HP_GROWTH@@": str(int(gameplay.get("enemy_hp_growth", 10))),
        "@@BOUNTY@@": str(int(gameplay.get("kill_bounty", 20))),
        "@@AUTO_BUILD_WAVE@@": str(int(gameplay.get("auto_build_wave", 0))),
        "@@AUTO_BUILD_TYPE@@": str(int(gameplay.get("auto_build_type", 0))),
        "@@AUTO_UPGRADE_WAVE@@": str(int(gameplay.get("auto_upgrade_wave", 0))),
        "@@AUTO_SELL_WAVE@@": str(int(gameplay.get("auto_sell_wave", 0))),
        "@@DIFF_EASY_HP@@": str(diff_values["easy"]["hp_growth"]),
        "@@DIFF_EASY_SCALE@@": str(diff_values["easy"]["enemy_scale"]),
        "@@DIFF_EASY_MINERALS@@": str(diff_values["easy"]["start_minerals"]),
        "@@DIFF_NORMAL_HP@@": str(diff_values["normal"]["hp_growth"]),
        "@@DIFF_NORMAL_SCALE@@": str(diff_values["normal"]["enemy_scale"]),
        "@@DIFF_NORMAL_MINERALS@@": str(diff_values["normal"]["start_minerals"]),
        "@@DIFF_HARD_HP@@": str(diff_values["hard"]["hp_growth"]),
        "@@DIFF_HARD_SCALE@@": str(diff_values["hard"]["enemy_scale"]),
        "@@DIFF_HARD_MINERALS@@": str(diff_values["hard"]["start_minerals"]),
        "@@DEFAULT_DIFFICULTY@@": str(DIFFICULTY_ORDER.index(difficulty) + 1),
        "@@DIFF_AUTO_TICK@@": str(max(1, min(4, int(gameplay["wave_seconds"]) - 1))),
        "@@PAD_FUNCTION@@": pad_function,
        "@@ENEMY@@": str(gameplay["enemy_unit"]),
        "@@SPAWN_X@@": "%.1f" % float(gameplay["spawn"][0]),
        "@@SPAWN_Y@@": "%.1f" % float(gameplay["spawn"][1]),
        "@@TOWER_BLOCKS@@": "\n".join(tower_blocks),
        "@@PATH_ORDERS@@": "\n".join(path_orders),
        "@@CAMERA_X@@": "%.1f" % float(gameplay["defend"][0]),
        "@@CAMERA_Y@@": "%.1f" % float(gameplay["defend"][1]),
        "@@LEAK_X@@": "%.1f" % last_x,
        "@@LEAK_Y@@": "%.1f" % last_y,
    }
    script = TD_SCRIPT_TEMPLATE
    for token, value in tokens.items():
        script = script.replace(token, value)
    if "@@" in script:
        raise ValueError("塔防脚本模板还有未替换的占位符")
    return script


SCRIPT_TEMPLATE = '''include "TriggerLibs/NativeLib"

const int VD_MAX_WAVES = @@MAX_WAVES@@;
const int VD_WAVE_SECONDS = @@WAVE_SECONDS@@;
const int VD_INCOME = @@INCOME@@;
const int VD_ENEMY_SCALE = @@ENEMY_SCALE@@;
const int VD_PLAYER = 1;
const int VD_ENEMY_PLAYER = 3;

int gv_wave = 0;
int gv_kills = 0;
int gv_enemies = 0;
int gv_minerals = 0;
int gv_tick = 0;
int gv_status = 0;
trigger gt_tick;

void vdSave()
{
    bank b = BankLoad("@@BANK@@", 1);
    BankValueSetFromInt(b, "wave", "wave", gv_wave);
    BankValueSetFromInt(b, "wave", "kills", gv_kills);
    BankValueSetFromInt(b, "wave", "enemies", gv_enemies);
    BankValueSetFromInt(b, "wave", "minerals", gv_minerals);
    BankValueSetFromInt(b, "wave", "status", gv_status);
    BankValueSetFromInt(b, "wave", "tick", gv_tick);
    BankSave(b);
}

bool vdTick(bool testConds, bool runActions)
{
    int i;
    int count;
    if (!runActions) {
        return true;
    }
    gv_tick += 1;
    if (gv_status == 0 && (gv_tick % VD_WAVE_SECONDS) == 0) {
        gv_wave += 1;
        count = gv_wave * VD_ENEMY_SCALE;
        gv_enemies += count;
        gv_kills += count;
        gv_minerals += VD_INCOME;
        for (i = 0; i < count; i += 1) {
            UnitCreate(1, "@@ENEMY@@", c_unitCreateIgnorePlacement, VD_ENEMY_PLAYER,
                       Point(@@SPAWN_X@@ + i * 1.0, @@SPAWN_Y@@), 270.0);
        }
        if (gv_wave >= VD_MAX_WAVES) {
            gv_status = 1;
        }
    }
    vdSave();
    return true;
}

void vdInit()
{
    gv_wave = 0;
    gv_kills = 0;
    gv_enemies = 0;
    gv_minerals = 0;
    gv_tick = 0;
    gv_status = 0;
    UnitCreate(1, "@@DEFENDER@@", c_unitCreateIgnorePlacement, VD_PLAYER, Point(@@DEFEND_X@@, @@DEFEND_Y@@), 270.0);
    UnitCreate(1, "@@DEFENDER@@", c_unitCreateIgnorePlacement, VD_PLAYER, Point(@@DEFEND_X@@ - 2.0, @@DEFEND_Y@@ + 2.0), 270.0);
    UnitCreate(1, "@@DEFENDER@@", c_unitCreateIgnorePlacement, VD_PLAYER, Point(@@DEFEND_X@@ + 2.0, @@DEFEND_Y@@ - 2.0), 270.0);
    gt_tick = TriggerCreate("vdTick");
    TriggerAddEventTimePeriodic(gt_tick, 1.0, c_timeGame);
    vdSave();
}

void InitGlobals()
{
}

void InitLibs()
{
    libNtve_InitLib();
}

void InitTriggers()
{
    vdInit();
}

void InitMap()
{
    InitLibs();
    InitGlobals();
    InitTriggers();
}
'''


def generate_script(plan: dict) -> str:
    validate_plan(plan)
    if plan["mode"] == "single_unit":
        return single_unit_editor.generate_script(plan)
    if plan["mode"] == "tavern":
        return tavern_editor.generate_script(plan)
    if plan["mode"] == "tower_defense":
        return _generate_td_script(plan)
    if plan["mode"] == "custom_unit":
        return custom_unit_editor.generate_script(plan)
    if plan["mode"] == "coop_commander":
        return coop_commander_editor.generate_script(plan)
    gameplay = plan["gameplay"]
    tokens = {
        "@@MAX_WAVES@@": str(int(gameplay["waves"])),
        "@@WAVE_SECONDS@@": str(int(gameplay["wave_seconds"])),
        "@@INCOME@@": str(int(gameplay["income_per_wave"])),
        "@@ENEMY_SCALE@@": str(int(gameplay.get("enemy_scale", 1))),
        "@@BANK@@": str(plan["script"]["bank"]),
        "@@ENEMY@@": str(gameplay["enemy_unit"]),
        "@@DEFENDER@@": str(gameplay["defender_unit"]),
        "@@SPAWN_X@@": "%.1f" % float(gameplay["spawn"][0]),
        "@@SPAWN_Y@@": "%.1f" % float(gameplay["spawn"][1]),
        "@@DEFEND_X@@": "%.1f" % float(gameplay["defend"][0]),
        "@@DEFEND_Y@@": "%.1f" % float(gameplay["defend"][1]),
    }
    script = SCRIPT_TEMPLATE
    for token, value in tokens.items():
        script = script.replace(token, value)
    if "@@" in script:
        raise ValueError("脚本模板还有未替换的占位符")
    return script


def _json_tail(text: str) -> dict:
    start = text.rfind("\n{")
    if start < 0:
        start = text.find("{")
    if start < 0:
        raise ValueError("命令输出里没有 JSON: %r" % text[:300])
    return json.loads(text[start:] if text[start] == "{" else text[start + 1:])


def _run_cli(argv: list[str], *, allow_nonzero: bool = False) -> dict:
    buffer = io.StringIO()
    try:
        with redirect_stdout(buffer):
            code = sc2_editor.main(argv)
    except SystemExit as exc:
        detail = exc.code if isinstance(exc.code, str) else "exit=%s" % exc.code
        raise RuntimeError("%s 失败: %s" % (argv[0], detail))
    text = buffer.getvalue()
    if code != 0 and not allow_nonzero:
        raise RuntimeError("%s 失败（exit=%d）: %s" % (argv[0], code, text[-400:]))
    try:
        return _json_tail(text)
    except ValueError:
        if code != 0:
            raise RuntimeError("%s 失败（exit=%d）: %s" % (argv[0], code, text[-400:]))
        raise


def _stage_path(out: Path, tag: str, token: str) -> Path:
    return out.parent / ("%s.%s.%s.SC2Map" % (out.stem, tag, token))


RUNTIME_MOD_TEMPLATE = PROJ / "mod" / "runtime_mod" / "AgentVibeBase.SC2Mod"
DEFAULT_MODS_DIR = Path(r"I:\StarCraft II\Mods")


def _runtime_mod_name(out: Path) -> str:
    stem = re.sub(r"[^0-9A-Za-z_.-]+", "_", out.stem).strip("._") or "map"
    return "AgentVibe_" + stem


def _runtime_test_mod(folder: Path) -> str:
    """-testmod 的参数：路径 + 组件清单。默认安装目录用相对路径。"""
    try:
        relative = folder.resolve().relative_to(DEFAULT_MODS_DIR.resolve())
        return "Mods\\%s;ComponentList.SC2Components" % relative
    except ValueError:
        return "%s;ComponentList.SC2Components" % folder


def _gamedata_op_bytes(op: dict) -> bytes:
    if "data_base64" in op:
        return base64.b64decode(op["data_base64"], validate=True)
    if "text" in op:
        return str(op["text"]).encode("utf-8")
    raise ValueError("gamedata 操作需要 text 或 data_base64")


def _apply_gamedata_to_folder(folder: Path, operations: list[dict]) -> None:
    """把 gamedata 操作直接写进未打包目录。

    MPQ 里追加 ActorData 会触发 HET 签名问题；`.SC2Components` 目录没有表结构，
    直接按成员路径写文件即可，也正好是 `-testmod` 需要的形态。
    """
    for number, op in enumerate(operations, 1):
        kind = op.get("op")
        member = str(op.get("member", "")).replace("/", "\\")
        if not member:
            raise ValueError("gamedata 操作 %d 缺少 member" % number)
        path = folder / member
        if kind in ("add", "replace"):
            data = _gamedata_op_bytes(op)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        elif kind in ("xml_set", "xml_remove"):
            if not path.is_file():
                raise FileNotFoundError("gamedata 成员不存在: %s" % member)
            current = path.read_bytes()
            if kind == "xml_set":
                parent = op.get("parent") or {}
                current = AgentMapEditor._xml_set_bytes(
                    current, str(op["tag"]), element_id=op.get("id"),
                    index=op.get("index"),
                    attributes=op.get("attr") or op.get("attributes"),
                    text=op.get("text"), create=bool(op.get("create", False)),
                    parent_tag=parent.get("tag"), parent_id=parent.get("id"),
                    parent_index=parent.get("index"))
            else:
                current = AgentMapEditor._xml_remove_bytes(
                    current, str(op["tag"]), element_id=op.get("id"),
                    index=op.get("index"))
            path.write_bytes(current)
        else:
            raise ValueError("gamedata 操作 %d 不支持: %r" % (number, kind))


def _map_gamedata_operations(operations: list[dict]) -> list[dict]:
    """地图容器只放 XML；自定义音频资源只进运行时 mod。

    小模板的 BET 文件偏移只有 15 位，WAV 一进地图就会把文件推过 32KB；
    本地 `-run` 本来也不读地图内 GameData，音频由 `-testmod` 的 mod 目录提供。
    """
    sound_member = r"Base.SC2Data\GameData\SoundData.xml"
    result = []
    for op in operations:
        member = str(op.get("member") or "")
        if member == sound_member or member.startswith("Assets\\Sounds\\"):
            continue
        if member == r"Base.SC2Data\GameData.xml" and "text" in op:
            op = dict(op)
            op["text"] = str(op["text"]).replace(
                '<Catalog path="GameData/SoundData.xml"/>', "")
        result.append(op)
    return result


def _materialize_runtime_mod(out: Path, operations: list[dict], token: str,
                             mods_dir: Path | None = None) -> dict:
    """把 gamedata 操作写进一个可被 -testmod 加载的未打包 Data mod。

    本地 `-run` 不会合并地图内 GameData；客户端只有在 `-testmod` 指向
    `.SC2Components` 目录时才会真正加载 mod 数据链。因此这里同时保留
    地图内的 GameData（给 Arcade 发布用），再生成一份运行时 mod 目录。
    dry-run 时由调用方传一个临时 mods_dir，避免污染真实 Mods 目录。
    """
    if not RUNTIME_MOD_TEMPLATE.is_file():
        raise FileNotFoundError("运行时 mod 模板不存在: %s" % RUNTIME_MOD_TEMPLATE)
    mods_dir = Path(mods_dir) if mods_dir else Path(
        os.environ.get("SC2_MODS_DIR") or DEFAULT_MODS_DIR)
    mods_dir.mkdir(parents=True, exist_ok=True)
    name = _runtime_mod_name(out)
    folder = mods_dir / (name + ".SC2Components")
    # 模板里的成员先原样展开成目录，再把 gamedata 操作写进去。
    with AgentMapEditor(RUNTIME_MOD_TEMPLATE) as editor:
        payload = {member: editor.read(member) for member in editor.members
                   if not member.startswith("(")}
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True)
    for member, data in payload.items():
        path = folder / member
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    _apply_gamedata_to_folder(folder, operations)
    return {
        "archive": None,
        "folder": str(folder),
        "test_mod": _runtime_test_mod(folder),
        "members": sum(1 for path in folder.rglob("*") if path.is_file()),
    }


def restore_backup(backup_path: str | os.PathLike[str],
                   out_path: str | os.PathLike[str]) -> dict:
    """把 apply 生成的 .bak-<token> 复制回目标地图。"""
    backup = Path(backup_path).resolve()
    out = Path(out_path).resolve()
    if not backup.is_file():
        raise FileNotFoundError("备份不存在: %s" % backup)
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(backup, out)
    return {"output": str(out), "backup": str(backup),
            "sha256": hashlib.sha256(out.read_bytes()).hexdigest()}


def _preflight_options(container: dict) -> dict | None:
    """plan/acceptance 里的可选 galaxy_preflight 配置。"""
    raw = (container or {}).get("galaxy_preflight")
    if raw is None:
        return None
    mode = galaxy_preflight.normalize_mode(raw)
    if mode == "off":
        return None
    if isinstance(raw, dict):
        return {
            "mode": mode,
            "compiler": raw.get("compiler"),
            "timeout": float(raw.get("timeout", 180)),
            "extra_args": raw.get("extra_args"),
        }
    return {"mode": mode, "compiler": None, "timeout": 180.0, "extra_args": None}


def apply_plan(plan: dict, out_path: str | os.PathLike[str], *, force: bool = False,
               dry_run: bool = False, backup: bool = True) -> dict:
    validate_plan(plan)
    out = Path(out_path).resolve()
    if out.exists() and not force:
        raise ValueError("输出已存在（加 force 覆盖）: %s" % out)
    template = plan["template"]
    template_path = Path(template)
    if not template_path.is_absolute():
        if template in ("base5", "arcade", "melee", "runtime"):
            template_path = Path(template)
        else:
            template_path = (PROJ / template).resolve()
    if template_path.suffix == "":
        # sc2_editor new 认识 base5/arcade/melee 这些逻辑名
        template_arg = template
    else:
        if not template_path.is_file():
            raise FileNotFoundError("模板不存在: %s" % template_path)
        template_arg = str(template_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    token = "%d-%d" % (os.getpid(), int.from_bytes(os.urandom(4), "little"))
    stage1 = _stage_path(out, "vibe1", token)
    stage2 = _stage_path(out, "vibe2", token)
    stage3 = _stage_path(out, "vibe3", token)
    stage4 = _stage_path(out, "vibe4", token)
    stage4b = _stage_path(out, "vibe4b", token)
    stage5 = _stage_path(out, "vibe5", token)
    dryrun_root = (out.parent / ("%s.dryrun-%s" % (out.stem, token))
                   if dry_run else None)
    script_path = ((dryrun_root / (out.stem + ".galaxy")) if dry_run
                   else (out.parent / (out.stem + ".galaxy")))
    backup_path = None
    operations = []
    try:
        _run_cli([
            "new", "--template", template_arg, "--out", str(stage1),
            "--name", plan["lobby"]["name"], "--author", plan["lobby"].get("author", "Agent"),
            "--description", plan["lobby"].get("description", ""),
            "--players", str(int(plan["players"])), "--force",
        ])
        operations.append("new:%s" % template)
        script = generate_script(plan)
        if dry_run:
            dryrun_root.mkdir(parents=True, exist_ok=True)
        script_path.write_text(script, encoding="utf-8")
        with AgentMapEditor(stage1) as editor:
            editor.replace("MapScript.galaxy", script.encode("utf-8"), stage2)
        operations.append("mapscript:%s" % plan["mode"])
        atmosphere.apply_atmosphere(
            stage2, stage3,
            preset=plan["atmosphere"].get("preset"),
            minimap=plan["atmosphere"].get("minimap", "heightmap"),
            force=True,
        )
        operations.append("atmosphere:%s" % plan["atmosphere"].get("preset"))
        final_stage = stage3
        if plan["mode"] == "coop_commander":
            dep = "bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod"
            source = stage3
            with AgentMapEditor(stage3) as editor:
                liberty = [item["raw"] for item in editor.document_info()["dependencies"]
                           if "Liberty" in item["raw"]]
                if liberty:
                    editor.remove_dependency(liberty[0], stage4)
                    source = stage4
            with AgentMapEditor(source) as editor:
                editor.add_dependency(dep, stage4b)
            operations.append("dependency:coop_ui")
            final_stage = stage4b
        gamedata_ops = list((plan.get("gamedata") or {}).get("operations") or [])
        gamedata_mod = None
        if gamedata_ops:
            map_ops = _map_gamedata_operations(gamedata_ops)
            with AgentMapEditor(final_stage) as editor:
                editor.apply_plan({"operations": map_ops}, stage5)
            operations.append("gamedata:%d" % len(map_ops))
            final_stage = stage5
            gamedata_mod = _materialize_runtime_mod(
                out, gamedata_ops, token,
                mods_dir=(dryrun_root / "Mods") if dry_run else None)
            operations.append("gamedata_mod:%d" % gamedata_mod["members"])
        preflight_options = _preflight_options(plan)
        preflight_result = None
        if preflight_options:
            preflight_result = galaxy_preflight.run_preflight(
                final_stage,
                compiler=preflight_options.get("compiler"),
                mode=preflight_options["mode"],
                timeout=preflight_options["timeout"],
                extra_args=preflight_options.get("extra_args"),
            )
            operations.append("galaxy_preflight:%s" % preflight_result["status"])
            if (preflight_options["mode"] == "strict"
                    and preflight_result["status"] != "passed"):
                raise RuntimeError(
                    "Galaxy 预检未通过（%s）：%s" % (
                        preflight_result["status"],
                        preflight_result.get("errors") or
                        preflight_result.get("reason") or
                        preflight_result.get("output_tail", "")[:500]))
        written = final_stage
        if not dry_run:
            if out.exists() and backup:
                backup_path = out.with_name(out.name + ".bak-" + token)
                shutil.copy2(out, backup_path)
            os.replace(final_stage, out)
            written = out
        try:
            with AgentMapEditor(written) as validator:
                validation = validator.validate()
            validation_payload = {key: validation.get(key)
                                  for key in ("attributes", "bet", "het", "mapscript",
                                              "unit_data")}
            validation_payload["gamedata_operations"] = len(
                list((plan.get("gamedata") or {}).get("operations") or []))
            validation_payload["gamedata_mod"] = gamedata_mod
        except Exception as exc:
            validation_payload = {"error": "%s: %s" % (type(exc).__name__, exc)}
        if dry_run and gamedata_mod:
            gamedata_mod = {**gamedata_mod, "folder": None, "dry_run": True}
        return {
            "output": str(out),
            "written": not dry_run,
            "dry_run": dry_run,
            "would_write": str(out),
            "backup": str(backup_path) if backup_path else None,
            "operations": operations,
            "plan": plan,
            "bank": plan["script"]["bank"],
            "gamedata_mod": gamedata_mod,
            "script_file": None if dry_run else str(script_path),
            "script_sha256": hashlib.sha256(script.encode("utf-8")).hexdigest(),
            "validation": validation_payload,
            "galaxy_preflight": preflight_result,
            "sha256": hashlib.sha256(written.read_bytes()).hexdigest(),
        }
    finally:
        for temp in (stage1, stage2, stage3, stage4, stage4b, stage5):
            try:
                if temp.exists() and temp != out:
                    temp.unlink()
            except OSError:
                pass
        if dry_run:
            for temp in (script_path,):
                try:
                    if temp.exists():
                        temp.unlink()
                except OSError:
                    pass
            if dryrun_root is not None:
                try:
                    if dryrun_root.exists():
                        shutil.rmtree(dryrun_root, ignore_errors=True)
                except OSError:
                    pass


def _bank_int(sections: dict, section: str, key: str) -> int | None:
    value = sections.get(section, {}).get(key)
    if not isinstance(value, dict):
        return None
    raw = value.get("int")
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _bank_str(sections: dict, section: str, key: str) -> str | None:
    value = sections.get(section, {}).get(key)
    if not isinstance(value, dict):
        return None
    raw = value.get("string")
    return str(raw) if raw is not None else None


def _auto_runtime_test_mod(map_path: Path) -> str | None:
    mods_dir = Path(os.environ.get("SC2_MODS_DIR") or DEFAULT_MODS_DIR)
    folder = mods_dir / (_runtime_mod_name(map_path) + ".SC2Components")
    if folder.is_dir():
        return _runtime_test_mod(folder)
    return None


def verify_plan(map_path: str | os.PathLike[str], *, bank: str | None = None,
                tries: int = 2, wait: float = 45,
                acceptance: dict | None = None) -> dict:
    path = Path(map_path).resolve()
    if not path.is_file():
        raise FileNotFoundError("地图不存在: %s" % path)
    preflight_options = _preflight_options(acceptance or {})
    preflight_result = None
    if preflight_options:
        preflight_result = galaxy_preflight.run_preflight(
            path,
            compiler=preflight_options.get("compiler"),
            mode=preflight_options["mode"],
            timeout=preflight_options["timeout"],
            extra_args=preflight_options.get("extra_args"),
        )
        if (preflight_options["mode"] == "strict"
                and preflight_result["status"] != "passed"):
            raise RuntimeError(
                "Galaxy 预检未通过（%s）：%s" % (
                    preflight_result["status"],
                    preflight_result.get("errors") or
                    preflight_result.get("reason") or
                    preflight_result.get("output_tail", "")[:500]))
    bank_name = bank or (acceptance or {}).get("bank") or DEFAULT_BANK
    test_mod = (acceptance or {}).get("test_mod")
    if not test_mod and (acceptance or {}).get("gamedata"):
        test_mod = _auto_runtime_test_mod(path)
    previous_test_mod = os.environ.get("SC2_TEST_MOD")
    if test_mod:
        os.environ["SC2_TEST_MOD"] = str(test_mod)
    started_wall = time.time()
    try:
        payload = _run_cli(["verify", str(path), "--tries", str(max(2, int(tries))),
                            "--wait", str(float(wait)), "--bank", bank_name],
                           allow_nonzero=True)
    finally:
        if previous_test_mod is None:
            os.environ.pop("SC2_TEST_MOD", None)
        else:
            os.environ["SC2_TEST_MOD"] = previous_test_mod
    bank_info = None
    for attempt in reversed(payload.get("tries", [])):
        if attempt.get("bank", {}).get("found"):
            bank_info = attempt["bank"]
            break
    checks = []
    sections = (bank_info or {}).get("sections", {})
    section = (acceptance or {}).get("section", "wave")
    mode = (acceptance or {}).get("mode", "wave_defense")
    if bank_info is None:
        checks.append({"name": "bank_found", "ok": False, "detail": "Bank 未找到"})
    else:
        checks.append({"name": "bank_found", "ok": True, "detail": bank_info.get("file")})
        if mode != "basic" or (acceptance or {}).get("require_tick"):
            tick = _bank_int(sections, section, "tick")
            checks.append({"name": "tick", "ok": (tick or 0) > 0, "value": tick})
        freshness = []
        for attempt in payload.get("tries", []):
            info = attempt.get("bank") or {}
            try:
                stamp = time.mktime(time.strptime(info.get("mtime", ""),
                                                  "%Y-%m-%d %H:%M:%S"))
                freshness.append(info.get("found") is True and stamp >= started_wall - 2)
            except (TypeError, ValueError, OverflowError):
                freshness.append(False)
        checks.append({
            "name": "bank_fresh_each_load",
            "ok": bool(freshness) and all(freshness),
            "value": freshness,
        })
        if (acceptance or {}).get("surrender_only"):
            surrendered = _bank_int(sections, section, "surrendered")
            status = _bank_int(sections, section, "status")
            checks.append({"name": "surrendered",
                           "ok": surrendered == int((acceptance or {}).get(
                               "expect_surrendered", 1)),
                           "value": surrendered})
            checks.append({"name": "surrenderStatus", "ok": status == 2, "value": status})
            mode = "surrender-test"
        if mode == "surrender-test":
            pass
        elif mode == "trigger_graph":
            action_count = _bank_int(sections, section, "actionCount")
            token = _bank_int(sections, section, "token")
            mark_count = _bank_int(sections, section, "markCount")
            min_action = int((acceptance or {}).get("min_action", 0))
            checks.append({
                "name": "triggerAction",
                "ok": (action_count or 0) >= min_action,
                "value": action_count,
                "expected_min": min_action,
            })
            max_action = (acceptance or {}).get("max_action")
            if max_action is not None:
                checks.append({
                    "name": "triggerActionRemoved",
                    "ok": action_count is None or action_count <= int(max_action),
                    "value": action_count,
                    "expected_max": int(max_action),
                })
            min_marker = int((acceptance or {}).get("min_marker", 1))
            checks.append({
                "name": "triggerMarker",
                "ok": (mark_count or 0) >= min_marker,
                "value": mark_count,
                "expected_min": min_marker,
            })
            expected_token = (acceptance or {}).get("expect_token")
            if expected_token is not None:
                checks.append({
                    "name": "triggerToken",
                    "ok": token == int(expected_token),
                    "value": token,
                    "expected": int(expected_token),
                })
        elif mode == "terrain":
            ground = _bank_int(sections, section, "ground")
            cliff = _bank_int(sections, section, "cliff")
            texture = _bank_str(sections, section, "texture")
            if "min_ground" in (acceptance or {}):
                minimum = int(acceptance["min_ground"])
                checks.append({"name": "terrainGround",
                               "ok": (ground or 0) >= minimum,
                               "value": ground, "expected_min": minimum})
            if "max_ground" in (acceptance or {}):
                maximum = int(acceptance["max_ground"])
                checks.append({"name": "terrainGroundMax",
                               "ok": ground is not None and ground <= maximum,
                               "value": ground, "expected_max": maximum})
            if (acceptance or {}).get("expect_cliff") is not None:
                expected_cliff = int(acceptance["expect_cliff"])
                checks.append({"name": "terrainCliff",
                               "ok": cliff == expected_cliff,
                               "value": cliff, "expected": expected_cliff})
            if (acceptance or {}).get("expect_texture") is not None:
                expected_texture = str(acceptance["expect_texture"])
                checks.append({"name": "terrainTexture",
                               "ok": texture == expected_texture,
                               "value": texture, "expected": expected_texture})
            if (acceptance or {}).get("expect_path_cliff") is not None:
                path_cliff = _bank_int(sections, section, "pathCliff")
                expected_path_cliff = int(acceptance["expect_path_cliff"])
                checks.append({"name": "terrainPathCliff",
                               "ok": path_cliff == expected_path_cliff,
                               "value": path_cliff,
                               "expected": expected_path_cliff})
        elif mode == "basic":
            pass
        elif mode == "single_unit":
            mode_id = _bank_int(sections, section, "mode")
            mode_picked = _bank_int(sections, section, "modePicked")
            bans = _bank_int(sections, section, "bans")
            choice = _bank_int(sections, section, "choice")
            chosen = _bank_int(sections, section, "chosen")
            spawns = _bank_int(sections, section, "spawns")
            ally_spawns = _bank_int(sections, section, "allySpawns")
            enemy_spawns = _bank_int(sections, section, "enemySpawns")
            kills = _bank_int(sections, section, "kills")
            gas = _bank_int(sections, section, "gas")
            gas_income = _bank_int(sections, section, "gasIncome")
            gas_earned = _bank_int(sections, section, "gasEarned")
            win_points = _bank_int(sections, section, "winPoints")
            def_towers_a = _bank_int(sections, section, "defTowersA")
            def_towers_b = _bank_int(sections, section, "defTowersB")
            towers_lost_a = _bank_int(sections, section, "towersLostA")
            towers_lost_b = _bank_int(sections, section, "towersLostB")
            upgrades = _bank_int(sections, section, "upgrades")
            captures = _bank_int(sections, section, "captures")
            income_level = _bank_int(sections, section, "incomeLevel")
            towers_player = _bank_int(sections, section, "towersPlayer")
            towers_enemy = _bank_int(sections, section, "towersEnemy")
            bosses_spawned = _bank_int(sections, section, "bossesSpawned")
            boss_kills = _bank_int(sections, section, "bossKills")
            boss_hp = _bank_int(sections, section, "bossHp")
            boss_wave = _bank_int(sections, section, "bossWave")
            boss_spawn_x = _bank_int(sections, section, "bossSpawnX")
            boss_spawn_y = _bank_int(sections, section, "bossSpawnY")
            artifact_energy = _bank_int(sections, section, "artifactEnergy")
            artifact_casts = _bank_int(sections, section, "artifactCasts")
            artifact_heals = _bank_int(sections, section, "artifactHeals")
            artifact_boosts = _bank_int(sections, section, "artifactBoosts")
            artifact_bolts = _bank_int(sections, section, "artifactBolts")
            artifact_last = _bank_int(sections, section, "artifactLast")
            leaderboard_rows = _bank_int(sections, section, "leaderboardRows")
            leaderboard_top = _bank_int(sections, section, "leaderboardTop")
            text_tags = _bank_int(sections, section, "textTags")
            unit_base_life = _bank_int(sections, section, "unitBaseLife")
            player_core = _bank_int(sections, section, "playerCoreHp")
            enemy_core = _bank_int(sections, section, "enemyCoreHp")
            status = _bank_int(sections, section, "status")
            checks.append({"name": "mode",
                           "ok": (mode_id or 0)
                                 >= int((acceptance or {}).get("min_mode", 1)),
                           "value": mode_id})
            checks.append({"name": "modePicked",
                           "ok": mode_picked == int((acceptance or {}).get("mode_picked", 1)),
                           "value": mode_picked})
            checks.append({"name": "bans",
                           "ok": (bans or 0) >= int((acceptance or {}).get("min_bans", 0)),
                           "value": bans})
            checks.append({"name": "choice",
                           "ok": choice == int((acceptance or {}).get("min_choice", 1)),
                           "value": choice})
            checks.append({"name": "chosen", "ok": chosen == 1, "value": chosen})
            checks.append({"name": "spawns",
                           "ok": (spawns or 0) >= int((acceptance or {}).get("min_spawns", 3)),
                           "value": spawns})
            checks.append({"name": "allySpawns",
                           "ok": (ally_spawns or 0)
                                 >= int((acceptance or {}).get("min_ally_spawns", 0)),
                           "value": ally_spawns})
            checks.append({"name": "enemySpawns", "ok": (enemy_spawns or 0) > 0,
                           "value": enemy_spawns})
            checks.append({"name": "gas",
                           "ok": (gas or 0) >= int((acceptance or {}).get("min_gas", 0)),
                           "value": gas})
            checks.append({"name": "gasIncome", "ok": (gas_income or 0) > 0,
                           "value": gas_income})
            checks.append({"name": "gasEarned",
                           "ok": (gas_earned or 0)
                                 >= int((acceptance or {}).get("min_gas_earned", 0)),
                           "value": gas_earned})
            checks.append({"name": "winPoints",
                           "ok": (win_points or 0)
                                 >= int((acceptance or {}).get("min_win_points", 0)),
                           "value": win_points})
            checks.append({"name": "defTowersA", "ok": def_towers_a is not None,
                           "value": def_towers_a})
            checks.append({"name": "defTowersB", "ok": def_towers_b is not None,
                           "value": def_towers_b})
            checks.append({"name": "towersLostB",
                           "ok": (towers_lost_b or 0)
                                 >= int((acceptance or {}).get("min_towers_lost_b", 0)),
                           "value": towers_lost_b})
            checks.append({"name": "kills", "ok": kills is not None, "value": kills})
            checks.append({"name": "upgrades",
                           "ok": (upgrades or 0) >= int((acceptance or {}).get("min_upgrades", 1)),
                           "value": upgrades})
            checks.append({"name": "captures",
                           "ok": (captures or 0) >= int((acceptance or {}).get("min_captures", 0)),
                           "value": captures})
            checks.append({"name": "incomeLevel",
                           "ok": (income_level or 0) >= int((acceptance or {}).get("min_income_level", 1)),
                           "value": income_level})
            checks.append({"name": "towersPlayer", "ok": towers_player is not None,
                           "value": towers_player})
            checks.append({"name": "towersEnemy", "ok": towers_enemy is not None,
                           "value": towers_enemy})
            checks.append({"name": "bossesSpawned",
                           "ok": (bosses_spawned or 0)
                                 >= int((acceptance or {}).get("min_bosses_spawned", 0)),
                           "value": bosses_spawned})
            checks.append({"name": "bossKills", "ok": boss_kills is not None,
                           "value": boss_kills})
            checks.append({"name": "bossHp", "ok": boss_hp is not None,
                           "value": boss_hp})
            checks.append({"name": "bossSpawnX",
                           "ok": 44 <= (boss_spawn_x or 0) <= 84,
                           "value": boss_spawn_x})
            checks.append({"name": "bossSpawnY",
                           "ok": (boss_spawn_y or 0) in (52, 64, 76),
                           "value": boss_spawn_y})
            checks.append({"name": "bossWave",
                           "ok": (boss_wave or 0)
                                 >= int((acceptance or {}).get("min_boss_waves", 0)),
                           "value": boss_wave})
            checks.append({"name": "artifactCasts",
                           "ok": (artifact_casts or 0)
                                 >= int((acceptance or {}).get("min_artifact_casts", 0)),
                           "value": artifact_casts})
            checks.append({"name": "artifactEnergy",
                           "ok": artifact_energy is not None,
                           "value": artifact_energy})
            checks.append({"name": "artifactLast", "ok": artifact_last is not None,
                           "value": artifact_last})
            checks.append({"name": "artifactKinds",
                           "ok": (artifact_heals is not None
                                  and artifact_boosts is not None
                                  and artifact_bolts is not None),
                           "value": [artifact_heals, artifact_boosts, artifact_bolts]})
            checks.append({"name": "leaderboardRows",
                           "ok": (leaderboard_rows or 0)
                                 >= int((acceptance or {}).get("min_leaderboard_rows", 0)),
                           "value": leaderboard_rows})
            checks.append({"name": "leaderboardTop",
                           "ok": 1 <= (leaderboard_top or 0) <= 10,
                           "value": leaderboard_top})
            checks.append({"name": "textTags",
                           "ok": (text_tags or 0)
                                 >= int((acceptance or {}).get("min_text_tags", 0)),
                           "value": text_tags})
            if (acceptance or {}).get("unit_base_life") is not None:
                expected_base = int((acceptance or {})["unit_base_life"])
                checks.append({"name": "unitBaseLife",
                               "ok": unit_base_life == expected_base,
                               "value": unit_base_life,
                               "expected": expected_base})
            checks.append({"name": "playerCoreHp", "ok": (player_core or 0) > 0,
                           "value": player_core})
            checks.append({"name": "enemyCoreHp",
                           "ok": enemy_core is not None
                                 and (enemy_core < int((acceptance or {}).get("enemy_core_hp", 500))
                                      or (towers_lost_b or 0) >= 1),
                           "value": enemy_core})
            checks.append({"name": "status", "ok": status in (1, 3), "value": status})
        elif mode == "coop_commander":
            commander = _bank_int(sections, section, "commander")
            commander_picked = _bank_int(sections, section, "commanderPicked")
            difficulty = _bank_int(sections, section, "difficulty")
            difficulty_picked = _bank_int(sections, section, "difficultyPicked")
            mission = _bank_int(sections, section, "mission")
            phase = _bank_int(sections, section, "phase")
            trains_spawned = _bank_int(sections, section, "trainsSpawned")
            trains_destroyed = _bank_int(sections, section, "trainsDestroyed")
            trains_escaped = _bank_int(sections, section, "trainsEscaped")
            bonus_done = _bank_int(sections, section, "bonusDone")
            narrative = _bank_int(sections, section, "narrativeStep")
            wave = _bank_int(sections, section, "wave")
            kills = _bank_int(sections, section, "kills")
            ally_spawns = _bank_int(sections, section, "allySpawns")
            enemy_spawns = _bank_int(sections, section, "enemySpawns")
            calldowns = _bank_int(sections, section, "calldownCasts")
            spent = _bank_int(sections, section, "mandateSpent")
            boss_spawned = _bank_int(sections, section, "bossSpawned")
            player_core = _bank_int(sections, section, "playerCoreHp")
            ally_core = _bank_int(sections, section, "allyCoreHp")
            enemy_core = _bank_int(sections, section, "enemyCoreHp")
            status = _bank_int(sections, section, "status")
            select_screen = _bank_int(sections, section, "selectScreen")
            select_dismissed = _bank_int(sections, section, "selectDismissed")
            kit_slots = _bank_int(sections, section, "kitSlots")
            checks.append({"name": "commander",
                           "ok": commander == int((acceptance or {}).get(
                               "expected_commander", commander or 0))
                                 and commander_picked == 1,
                           "value": commander})
            checks.append({"name": "difficulty",
                           "ok": difficulty == int((acceptance or {}).get(
                               "expected_difficulty", difficulty or 0))
                                 and difficulty_picked == 1,
                           "value": difficulty})
            checks.append({"name": "mission",
                           "ok": mission == int((acceptance or {}).get(
                               "expected_mission", mission or 0)),
                           "value": mission})
            checks.append({"name": "trainsSpawned",
                           "ok": (trains_spawned or 0) >= int(
                               (acceptance or {}).get("min_trains_spawned", 1)),
                           "value": trains_spawned})
            checks.append({"name": "trainsDestroyed",
                           "ok": (trains_destroyed or 0) >= int(
                               (acceptance or {}).get("min_trains_destroyed", 1)),
                           "value": trains_destroyed, "escaped": trains_escaped})
            checks.append({"name": "phase",
                           "ok": (phase or 0) >= int(
                               (acceptance or {}).get("min_phase", 1)),
                           "value": phase})
            checks.append({"name": "narrative",
                           "ok": (narrative or 0) >= int(
                               (acceptance or {}).get("min_narrative", 1)),
                           "value": narrative, "bonusDone": bonus_done})
            checks.append({"name": "wave",
                           "ok": (wave or 0) >= int((acceptance or {}).get("min_wave", 1)),
                           "value": wave})
            checks.append({"name": "kills",
                           "ok": (kills or 0) >= int((acceptance or {}).get("min_kills", 1)),
                           "value": kills})
            checks.append({"name": "allySpawns",
                           "ok": (ally_spawns or 0) >= int(
                               (acceptance or {}).get("min_ally_spawns", 1)),
                           "value": ally_spawns})
            checks.append({"name": "enemySpawns",
                           "ok": (enemy_spawns or 0) >= int(
                               (acceptance or {}).get("min_enemy_spawns", 1)),
                           "value": enemy_spawns})
            checks.append({"name": "calldowns",
                           "ok": (calldowns or 0) >= int(
                               (acceptance or {}).get("min_calldowns", 1)),
                           "value": calldowns})
            checks.append({"name": "mandateSpent",
                           "ok": (spent or 0) >= int(
                               (acceptance or {}).get("min_mandate_spent", 1)),
                           "value": spent})
            checks.append({"name": "bossSpawned",
                           "ok": (boss_spawned or 0) >= int(
                               (acceptance or {}).get("min_boss_spawned", 1)),
                           "value": boss_spawned})
            checks.append({"name": "enemyCoreDamaged",
                           "ok": (enemy_core is not None
                                  and enemy_core < int(
                                      (acceptance or {}).get(
                                          "enemy_core_hp",
                                          coop_commander_editor.ENEMY_CORE_HP))),
                           "value": enemy_core})
            checks.append({"name": "cores",
                           "ok": (player_core or 0) > 0 or (ally_core or 0) > 0,
                           "player": player_core, "ally": ally_core})
            checks.append({"name": "status", "ok": status in (0, 1, 2),
                           "value": status})
            checks.append({"name": "selectScreen",
                           "ok": (select_screen or 0) >= int(
                               (acceptance or {}).get("min_select_screen", 1)),
                           "value": select_screen})
            checks.append({"name": "selectDismissed",
                           "ok": (select_dismissed or 0) >= 1,
                           "value": select_dismissed})
            checks.append({"name": "kitSlots",
                           "ok": (kit_slots or 0) == int(
                               (acceptance or {}).get("expected_kit_slots", 4)),
                           "value": kit_slots})
            min_level = int((acceptance or {}).get(
                "min_commander_level", 0))
            if min_level > 0:
                level = _bank_int(sections, section, "commanderLevel")
                level_actual = _bank_int(
                    sections, section, "levelUpgradeActual")
                perks = _bank_int(sections, section, "perksApplied")
                mastery = _bank_int(sections, section, "masteryPoints")
                mastery_actual = _bank_int(
                    sections, section, "masteryDamageActual")
                prestige = _bank_int(sections, section, "prestigeActive")
                checks.append({"name": "commanderLevel",
                               "ok": (level or 0) >= min_level,
                               "value": level, "expected": min_level})
                checks.append({"name": "levelUpgradeActual",
                               "ok": (level_actual or 0) >= min_level,
                               "value": level_actual, "expected": min_level})
                checks.append({"name": "perksApplied",
                               "ok": (perks or 0) >= int(
                                   (acceptance or {}).get("min_perks", 0)),
                               "value": perks})
                checks.append({"name": "masteryPoints",
                               "ok": (mastery or 0) >= int(
                                   (acceptance or {}).get(
                                       "min_mastery_points", 0)),
                               "value": mastery})
                checks.append({"name": "masteryUpgradeActual",
                               "ok": (mastery_actual or 0) > 0,
                               "value": mastery_actual})
                expected_prestige = int((acceptance or {}).get(
                    "expected_prestige", 0))
                if expected_prestige > 0:
                    checks.append({"name": "prestigeActive",
                                   "ok": prestige == expected_prestige,
                                   "value": prestige,
                                   "expected": expected_prestige})
        elif mode == "custom_unit":
            spawned = _bank_int(sections, section, "spawned")
            casts = _bank_int(sections, section, "casts")
            target_hp0 = _bank_int(sections, section, "targetHp0")
            target_hp = _bank_int(sections, section, "targetHp")
            unit_life = _bank_int(sections, section, "unitLife")
            mount = _bank_int(sections, section, "mount")
            status = _bank_int(sections, section, "status")
            skill_count = _bank_int(sections, section, "skillCount")
            summoned = _bank_int(sections, section, "summoned")
            heal_gain = _bank_int(sections, section, "healGain")
            slowed = _bank_int(sections, section, "slowed")
            stunned = _bank_int(sections, section, "stunned")
            checks.append({"name": "spawned",
                           "ok": (spawned or 0) >= int((acceptance or {}).get("min_spawned", 1)),
                           "value": spawned})
            checks.append({"name": "casts",
                           "ok": (casts or 0) >= int((acceptance or {}).get("min_casts", 1)),
                           "value": casts})
            checks.append({"name": "targetDamaged",
                           "ok": (target_hp0 or 0) > 0 and (target_hp or 0) > 0
                                 and target_hp < target_hp0,
                           "value": target_hp, "before": target_hp0})
            checks.append({"name": "unitLife",
                           "ok": (unit_life or 0) >= int((acceptance or {}).get("min_unit_life", 1)),
                           "value": unit_life})
            min_skills = int((acceptance or {}).get("min_skills", 1))
            checks.append({"name": "skillCount",
                           "ok": (skill_count or 0) >= min_skills,
                           "value": skill_count, "expected": min_skills})
            min_summoned = int((acceptance or {}).get("min_summoned", 0))
            if min_summoned > 0:
                checks.append({"name": "summoned",
                               "ok": (summoned or 0) >= min_summoned,
                               "value": summoned})
            min_heal = int((acceptance or {}).get("min_heal", 0))
            if min_heal > 0:
                checks.append({"name": "healGain",
                               "ok": (heal_gain or 0) >= min_heal,
                               "value": heal_gain})
            min_slow = int((acceptance or {}).get("min_slow", 0))
            if min_slow > 0:
                checks.append({"name": "slowed",
                               "ok": (slowed or 0) >= min_slow,
                               "value": slowed})
            min_stun = int((acceptance or {}).get("min_stun", 0))
            if min_stun > 0:
                checks.append({"name": "stunned",
                               "ok": (stunned or 0) >= min_stun,
                               "value": stunned})
            for key, bank_key in (("min_shield", "shielded"),
                                  ("min_haste", "hasted"),
                                  ("min_leech", "leeched"),
                                  ("min_dotted", "dotted")):
                wanted = int((acceptance or {}).get(key, 0))
                if wanted > 0:
                    value = _bank_int(sections, section, bank_key)
                    checks.append({"name": bank_key,
                                   "ok": (value or 0) >= wanted,
                                   "value": value})
            min_dot_ticks = int((acceptance or {}).get("min_dot_ticks", 0))
            if min_dot_ticks > 0:
                dot_ticks = _bank_int(sections, section, "dotTicks")
                checks.append({"name": "dotTicks",
                               "ok": (dot_ticks or 0) >= min_dot_ticks,
                               "value": dot_ticks})
            min_missiles = int((acceptance or {}).get("min_missiles", 0))
            if min_missiles > 0:
                missiles = _bank_int(sections, section, "missiles")
                checks.append({"name": "missiles",
                               "ok": (missiles or 0) >= min_missiles,
                               "value": missiles})
            for index in (acceptance or {}).get("sound_skills", []):
                sound_key = "skill%dSound" % int(index)
                sound_value = _bank_int(sections, section, sound_key)
                checks.append({"name": sound_key,
                               "ok": (sound_value or 0) >= 1,
                               "value": sound_value})
            min_upgraded = int((acceptance or {}).get("min_upgraded", 0))
            if min_upgraded > 0:
                upgraded = _bank_int(sections, section, "upgraded")
                checks.append({"name": "upgraded",
                               "ok": (upgraded or 0) >= min_upgraded,
                               "value": upgraded})
                min_bonus = int((acceptance or {}).get(
                    "min_post_upgrade_damage", 0))
                post_damage = _bank_int(sections, section, "postUpgradeDamage")
                checks.append({"name": "postUpgradeDamage",
                               "ok": (post_damage or 0) >= min_bonus,
                               "value": post_damage, "expected": min_bonus})
                min_life = int((acceptance or {}).get("min_life_upgrade", 0))
                if min_life > 0:
                    life_before = _bank_int(
                        sections, section, "lifeMaxBefore")
                    life_after = _bank_int(sections, section, "lifeMaxAfter")
                    checks.append({
                        "name": "lifeMaxUpgrade",
                        "ok": (life_after or 0) - (life_before or 0) >= min_life,
                        "value": life_after, "before": life_before,
                        "expected": min_life})
                min_cd = int((acceptance or {}).get("min_cooldown_drop", 0))
                if min_cd > 0:
                    cd_before = _bank_int(sections, section, "cooldownBefore")
                    cd_after = _bank_int(sections, section, "cooldownAfter")
                    checks.append({
                        "name": "cooldownDrop",
                        "ok": (cd_after or 0) > 0
                              and (cd_before or 0) > (cd_after or 0),
                        "value": cd_after, "before": cd_before})
            min_mount = int((acceptance or {}).get("min_mount", 0))
            if min_mount > 0:
                checks.append({"name": "mount",
                               "ok": (mount or 0) >= min_mount,
                               "value": mount})
            min_sound = int((acceptance or {}).get("min_sound_calls", 0))
            if min_sound > 0:
                sound_calls = _bank_int(sections, section, "soundCalls")
                checks.append({"name": "soundCalls",
                               "ok": (sound_calls or 0) >= min_sound,
                               "value": sound_calls})
            min_cooldown = int((acceptance or {}).get("min_cooldown", 0))
            if min_cooldown > 0:
                cooldown = _bank_int(sections, section, "cooldownAfterCast")
                ability_cooldown = _bank_int(
                    sections, section, "abilityCooldownAfterCast")
                cooldown_max = _bank_int(sections, section, "cooldownMax")
                ability_cooldown_max = _bank_int(
                    sections, section, "abilityCooldownMax")
                observed = max(cooldown or 0, ability_cooldown or 0,
                               cooldown_max or 0, ability_cooldown_max or 0)
                checks.append({"name": "cooldownAfterCast",
                               "ok": observed >= min_cooldown,
                               "value": cooldown, "abilityValue": ability_cooldown,
                               "max": cooldown_max,
                               "abilityMax": ability_cooldown_max})
            checks.append({"name": "status", "ok": status in (1, 2), "value": status})
        elif mode == "tavern":
            round_no = _bank_int(sections, section, "round")
            gold = _bank_int(sections, section, "gold")
            gas = _bank_int(sections, section, "gas")
            gas_spent = _bank_int(sections, section, "gasSpent")
            tier = _bank_int(sections, section, "tier")
            health = _bank_int(sections, section, "health")
            board = _bank_int(sections, section, "board")
            board_units = _bank_int(sections, section, "boardUnits")
            bought = _bank_int(sections, section, "bought")
            triples = _bank_int(sections, section, "triples")
            golden_pct = _bank_int(sections, section, "goldenPct")
            attachments = _bank_int(sections, section, "attachments")
            card_upgrades = _bank_int(sections, section, "cardUpgrades")
            upgrade_offers = _bank_int(sections, section, "upgradeOffers")
            upgrade_picks = _bank_int(sections, section, "upgradePicks")
            upgrade_last = _bank_int(sections, section, "upgradeLast")
            bonus_hp = _bank_int(sections, section, "bonusHp")
            bonus_gold = _bank_int(sections, section, "bonusGold")
            text_tags = _bank_int(sections, section, "textTags")
            leaderboard_rows = _bank_int(sections, section, "leaderboardRows")
            leaderboard_top = _bank_int(sections, section, "leaderboardTop")
            tasks_done = _bank_int(sections, section, "tasksDone")
            buy_task = _bank_int(sections, section, "buyTask")
            sell_task = _bank_int(sections, section, "sellTask")
            hero = _bank_int(sections, section, "hero")
            hero_picked = _bank_int(sections, section, "heroPicked")
            bonds = _bank_int(sections, section, "bonds")
            opponent = _bank_int(sections, section, "opponent")
            opponent_changes = _bank_int(sections, section, "opponentChanges")
            ai_defeated = _bank_int(sections, section, "aiDefeated")
            ai_alive_count = _bank_int(sections, section, "aiAliveCount")
            tribe_summons = _bank_int(sections, section, "tribeSummons")
            swarm_summons = _bank_int(sections, section, "swarmSummons")
            protoss_summons = _bank_int(sections, section, "protossSummons")
            terran_gold = _bank_int(sections, section, "terranGold")
            hero_power_uses = _bank_int(sections, section, "heroPowerUses")
            shield_bonus = _bank_int(sections, section, "shieldBonus")
            placement = _bank_int(sections, section, "placement")
            ai_health_0 = _bank_int(sections, section, "aiHealth0")
            ai_health_1 = _bank_int(sections, section, "aiHealth1")
            ai_health_2 = _bank_int(sections, section, "aiHealth2")
            ai_health_3 = _bank_int(sections, section, "aiHealth3")
            ai_health_4 = _bank_int(sections, section, "aiHealth4")
            ai_health_5 = _bank_int(sections, section, "aiHealth5")
            ai_health_6 = _bank_int(sections, section, "aiHealth6")
            hero_summon_bonus = _bank_int(sections, section, "heroSummonBonus")
            combats = _bank_int(sections, section, "combats")
            wins = _bank_int(sections, section, "wins")
            losses = _bank_int(sections, section, "losses")
            status = _bank_int(sections, section, "status")
            phase = _bank_int(sections, section, "phase")
            checks.append({"name": "round",
                           "ok": (round_no or 0) >= int((acceptance or {}).get("min_round", 3)),
                           "value": round_no})
            checks.append({"name": "board",
                           "ok": (board or 0) >= int((acceptance or {}).get("min_board", 1)),
                           "value": board})
            checks.append({"name": "boardUnits",
                           "ok": (board_units or 0)
                                 >= int((acceptance or {}).get("min_board_units", 0)),
                           "value": board_units})
            checks.append({"name": "bought",
                           "ok": (bought or 0) >= int((acceptance or {}).get("min_purchases", 1)),
                           "value": bought})
            checks.append({"name": "triples",
                           "ok": (triples or 0) >= int((acceptance or {}).get("min_triples", 0)),
                           "value": triples})
            checks.append({"name": "goldenPct",
                           "ok": (golden_pct or 0)
                                 >= int((acceptance or {}).get("min_golden_pct", 0)),
                           "value": golden_pct})
            checks.append({"name": "attachments",
                           "ok": (attachments or 0)
                                 >= int((acceptance or {}).get("min_attachments", 0)),
                           "value": attachments})
            checks.append({"name": "cardUpgrades",
                           "ok": (card_upgrades or 0)
                                 >= int((acceptance or {}).get("min_card_upgrades", 0)),
                           "value": card_upgrades})
            checks.append({"name": "upgradeOffers",
                           "ok": (upgrade_offers or 0)
                                 >= int((acceptance or {}).get("min_upgrade_offers", 0)),
                           "value": upgrade_offers})
            checks.append({"name": "upgradePicks",
                           "ok": (upgrade_picks or 0)
                                 >= int((acceptance or {}).get("min_upgrade_picks", 0)),
                           "value": upgrade_picks})
            checks.append({"name": "upgradeLast",
                           "ok": upgrade_last is None or 1 <= upgrade_last <= 5,
                           "value": upgrade_last})
            checks.append({"name": "upgradeBonuses",
                           "ok": bonus_hp is not None and bonus_gold is not None,
                           "value": [bonus_hp, bonus_gold]})
            checks.append({"name": "textTags",
                           "ok": (text_tags or 0)
                                 >= int((acceptance or {}).get("min_text_tags", 0)),
                           "value": text_tags})
            checks.append({"name": "leaderboardRows",
                           "ok": (leaderboard_rows or 0)
                                 >= int((acceptance or {}).get("min_leaderboard_rows", 0)),
                           "value": leaderboard_rows})
            checks.append({"name": "leaderboardTop",
                           "ok": leaderboard_top is not None and 1 <= leaderboard_top <= 7,
                           "value": leaderboard_top})
            checks.append({"name": "tasksDone",
                           "ok": (tasks_done or 0)
                                 >= int((acceptance or {}).get("min_tasks_done", 0)),
                           "value": tasks_done})
            checks.append({"name": "taskProgress",
                           "ok": buy_task is not None and sell_task is not None,
                           "value": [buy_task, sell_task]})
            checks.append({"name": "hero",
                           "ok": hero is not None
                                 and (acceptance or {}).get("hero", hero) == hero,
                           "value": hero})
            checks.append({"name": "heroPicked",
                           "ok": hero_picked == int((acceptance or {}).get("hero_picked", 1)),
                           "value": hero_picked})
            checks.append({"name": "bonds",
                           "ok": (bonds or 0) >= int((acceptance or {}).get("min_bonds", 0)),
                           "value": bonds})
            checks.append({"name": "opponent",
                           "ok": opponent is not None and 0 <= opponent <= 7,
                           "value": opponent})
            checks.append({"name": "opponentChanges",
                           "ok": (opponent_changes or 0)
                                 >= int((acceptance or {}).get("min_opponent_changes", 0)),
                           "value": opponent_changes})
            checks.append({"name": "aiDefeated",
                           "ok": (ai_defeated or 0)
                                 >= int((acceptance or {}).get("min_ai_eliminated", 0)),
                           "value": ai_defeated})
            checks.append({"name": "aiAliveCount",
                           "ok": ai_alive_count is not None and 0 <= ai_alive_count <= 7,
                           "value": ai_alive_count})
            checks.append({"name": "aiHealth",
                           "ok": None not in (ai_health_0, ai_health_1, ai_health_2,
                                              ai_health_3, ai_health_4, ai_health_5,
                                              ai_health_6),
                           "value": [ai_health_0, ai_health_1, ai_health_2,
                                     ai_health_3, ai_health_4, ai_health_5,
                                     ai_health_6]})
            checks.append({"name": "tribeSummons",
                           "ok": (tribe_summons or 0)
                                 >= int((acceptance or {}).get("min_tribe_summons", 0)),
                           "value": tribe_summons})
            checks.append({"name": "protossSummons",
                           "ok": (protoss_summons or 0)
                                 >= int((acceptance or {}).get("min_protoss_summons", 0)),
                           "value": protoss_summons})
            checks.append({"name": "swarmSummons",
                           "ok": (swarm_summons or 0)
                                 >= int((acceptance or {}).get("min_swarm_summons", 0)),
                           "value": swarm_summons})
            checks.append({"name": "terranGold",
                           "ok": (terran_gold or 0)
                                 >= int((acceptance or {}).get("min_terran_gold", 0)),
                           "value": terran_gold})
            checks.append({"name": "heroPowerUses",
                           "ok": (hero_power_uses or 0)
                                 >= int((acceptance or {}).get("min_hero_power_uses", 0)),
                           "value": hero_power_uses})
            checks.append({"name": "shieldBonus", "ok": shield_bonus is not None,
                           "value": shield_bonus})
            checks.append({"name": "heroSummonBonus", "ok": hero_summon_bonus is not None,
                           "value": hero_summon_bonus})
            checks.append({"name": "placement", "ok": (placement or 0) > 0,
                           "value": placement})
            checks.append({"name": "combats",
                           "ok": (combats or 0) >= int((acceptance or {}).get("min_combats", 2)),
                           "value": combats})
            checks.append({"name": "health", "ok": (health or 0) > 0, "value": health})
            checks.append({"name": "gold", "ok": gold is not None, "value": gold})
            checks.append({"name": "gas",
                           "ok": (gas or 0) >= int((acceptance or {}).get("min_gas", 0)),
                           "value": gas})
            checks.append({"name": "gasSpent",
                           "ok": (gas_spent or 0)
                                 >= int((acceptance or {}).get("min_gas_spent", 0)),
                           "value": gas_spent})
            checks.append({"name": "tier", "ok": (tier or 0) > 0, "value": tier})
            checks.append({"name": "wins", "ok": wins is not None, "value": wins})
            checks.append({"name": "losses", "ok": losses is not None, "value": losses})
            checks.append({"name": "status", "ok": status in (0, 1, 2), "value": status})
            checks.append({"name": "phase", "ok": phase in (0, 1, 2), "value": phase})
        elif mode == "tower_defense":
            spawned = _bank_int(sections, section, "spawned")
            resolved = _bank_int(sections, section, "resolved")
            lives = _bank_int(sections, section, "lives")
            leaks = _bank_int(sections, section, "leaks")
            status = _bank_int(sections, section, "status")
            ehp = _bank_int(sections, section, "ehp")
            minerals = _bank_int(sections, section, "minerals")
            towers = _bank_int(sections, section, "towers")
            upgrades = _bank_int(sections, section, "upgrades")
            sold = _bank_int(sections, section, "sold")
            levels = _bank_int(sections, section, "levels")
            type_mask = _bank_int(sections, section, "typeMask")
            difficulty = _bank_int(sections, section, "difficulty")
            hp_growth = _bank_int(sections, section, "hpGrowth")
            enemy_scale = _bank_int(sections, section, "enemyScale")
            start_minerals = _bank_int(sections, section, "startMinerals")
            diff_picked = _bank_int(sections, section, "diffPicked")
            text_tags = _bank_int(sections, section, "textTags")
            checks.append({"name": "spawned", "ok": (spawned or 0) > 0, "value": spawned})
            checks.append({"name": "resolved",
                           "ok": (resolved or 0) >= int((acceptance or {}).get("min_resolved", 1)),
                           "value": resolved})
            checks.append({"name": "lives", "ok": lives is not None, "value": lives})
            checks.append({"name": "leaks", "ok": leaks is not None, "value": leaks})
            checks.append({"name": "status", "ok": status in (0, 1, 2), "value": status})
            checks.append({"name": "ehp", "ok": (ehp or 0) > 0, "value": ehp})
            checks.append({"name": "minerals", "ok": minerals is not None, "value": minerals})
            checks.append({"name": "textTags",
                           "ok": (text_tags or 0)
                                 >= int((acceptance or {}).get("min_text_tags", 0)),
                           "value": text_tags})
            checks.append({"name": "towers",
                           "ok": (towers or 0) >= int((acceptance or {}).get("min_towers", 1)),
                           "value": towers})
            checks.append({"name": "upgrades",
                           "ok": (upgrades or 0) >= int((acceptance or {}).get("min_upgrades", 0)),
                           "value": upgrades})
            checks.append({"name": "sold",
                           "ok": (sold or 0) >= int((acceptance or {}).get("min_sold", 0)),
                           "value": sold})
            checks.append({"name": "levels", "ok": (levels or 0) > 0, "value": levels})
            checks.append({"name": "types",
                           "ok": (type_mask or 0).bit_count()
                                 >= int((acceptance or {}).get("min_types", 1)),
                           "value": type_mask})
            checks.append({"name": "diffPicked", "ok": diff_picked == 1, "value": diff_picked})
            if "expected_hp_growth" in (acceptance or {}):
                checks.append({"name": "difficulty",
                               "ok": difficulty == int(acceptance["difficulty"]),
                               "value": difficulty})
                checks.append({"name": "hpGrowth",
                               "ok": hp_growth == int(acceptance["expected_hp_growth"]),
                               "value": hp_growth})
                checks.append({"name": "enemyScale",
                               "ok": enemy_scale == int(acceptance["expected_enemy_scale"]),
                               "value": enemy_scale})
                checks.append({"name": "startMinerals",
                               "ok": start_minerals == int(acceptance["expected_start_minerals"]),
                               "value": start_minerals})
        else:
            wave = _bank_int(sections, section, "wave")
            kills = _bank_int(sections, section, "kills")
            minerals = _bank_int(sections, section, "minerals")
            checks.append({"name": "wave",
                           "ok": (wave or 0) >= int((acceptance or {}).get("min_wave", 3)),
                           "value": wave})
            checks.append({"name": "kills",
                           "ok": (kills or 0) >= int((acceptance or {}).get("min_kills", 1)),
                           "value": kills})
            checks.append({"name": "minerals", "ok": (minerals or 0) > 0, "value": minerals})
    all_loaded = all(item.get("verdict") == "已进图" for item in payload.get("tries", []))
    passed = all_loaded and all(item.get("ok") for item in checks)
    return {
        "map": str(path),
        "bank": bank_name,
        "verdict": payload.get("verdict"),
        "two_loads": all_loaded,
        "bank_file": (bank_info or {}).get("file"),
        "sections": sections,
        "checks": checks,
        "passed": passed,
        "galaxy_preflight": preflight_result,
        "tries": payload.get("tries"),
    }


def iterate_plan(plan: dict, feedback: str) -> dict:
    validate_plan(plan)
    updated = copy.deepcopy(plan)
    feedback = " ".join(str(feedback).split())
    if not feedback:
        raise ValueError("feedback 不能为空")
    existing_ui = list(updated.get("ui_features") or [])
    known_ui = {item.get("id") for item in existing_ui if isinstance(item, dict)}
    for feature in prompt_map.match_ui_features(feedback, updated.get("mode")):
        if feature["id"] not in known_ui:
            existing_ui.append(feature)
            known_ui.add(feature["id"])
    updated["ui_features"] = existing_ui
    changes = []
    warnings = list(updated.get("warnings", []))
    gameplay = updated["gameplay"]

    if updated.get("mode") == "single_unit":
        unit_name = _single_unit_from_brief(feedback)
        if unit_name != gameplay.get("unit") and any(
                word in feedback for word in ("兵种", "换成", "改成", "用")):
            gameplay["unit"] = unit_name
            updated["acceptance"]["min_choice"] = (
                [item[0] for item in single_unit_editor.SINGLE_UNITS].index(unit_name) + 1)
            changes.append("unit=%s" % unit_name)
        feedback_mode = _single_mode_from_brief(feedback)
        if feedback_mode and feedback_mode != int(gameplay.get("mode_id", 1)):
            gameplay["mode_id"] = feedback_mode
            updated["acceptance"]["min_mode"] = feedback_mode
            changes.append("mode_id=%d" % feedback_mode)
        matched = re.search(r"(?:每|每隔)\s*(\d+)\s*秒.*(?:出兵|产兵|刷兵)", feedback)
        if matched:
            seconds = max(1, min(30, int(matched.group(1))))
            if seconds != int(gameplay["spawn_seconds"]):
                gameplay["spawn_seconds"] = seconds
                changes.append("spawn_seconds=%d" % seconds)
        matched = re.search(r"(\d+)\s*秒内", feedback)
        if matched:
            seconds = max(30, min(300, int(matched.group(1))))
            if seconds != int(gameplay["max_seconds"]):
                gameplay["max_seconds"] = seconds
                changes.append("max_seconds=%d" % seconds)
        matched = re.search(r"(?:每|每隔)\s*(\d+)\s*秒[^，。]{0,24}(?:boss|首领|魔王)",
                            feedback, re.IGNORECASE)
        if matched:
            seconds = max(10, min(600, int(matched.group(1))))
            if seconds != int(gameplay["boss_seconds"]):
                gameplay["boss_seconds"] = seconds
                updated["acceptance"]["min_bosses_spawned"] = (
                    1 if seconds <= int(gameplay["max_seconds"]) - 10 else 0)
                changes.append("boss_seconds=%d" % seconds)
        name = _quoted(feedback)
        if name:
            updated["lobby"]["name"] = name
            changes.append("lobby.name=%s" % name)
        updated["warnings"] = list(dict.fromkeys(warnings))
        updated["feedback"] = feedback
        validate_plan(updated)
        return {"plan": updated, "changes": changes, "warnings": updated["warnings"]}

    if updated.get("mode") == "tavern":
        matched = re.search(r"(\d+)\s*(?:回合|轮|rounds?)", feedback, re.IGNORECASE)
        if matched:
            rounds = max(1, min(20, int(matched.group(1))))
            if rounds != int(gameplay["rounds"]):
                gameplay["rounds"] = rounds
                updated["acceptance"]["min_round"] = min(3, rounds)
                updated["acceptance"]["min_combats"] = min(2, rounds)
                changes.append("rounds=%d" % rounds)
        matched = re.search(r"(\d+)\s*(?:点|条)?\s*(?:生命|血量|health)", feedback)
        if not matched:
            matched = re.search(r"(?:生命|血量)\s*(?:改成|改为|设成|设为|到|=)?\s*(\d+)", feedback)
        if matched:
            health = max(1, min(100, int(matched.group(1))))
            if health != int(gameplay["start_health"]):
                gameplay["start_health"] = health
                changes.append("start_health=%d" % health)
        matched = re.search(r"(?:准备|商店|购物)\s*(\d+)\s*(?:秒|second)", feedback)
        if matched:
            seconds = max(2, min(30, int(matched.group(1))))
            if seconds != int(gameplay["shop_seconds"]):
                gameplay["shop_seconds"] = seconds
                changes.append("shop_seconds=%d" % seconds)
        matched = re.search(r"战斗\s*(\d+)\s*(?:秒|second)", feedback)
        if matched:
            seconds = max(2, min(30, int(matched.group(1))))
            if seconds != int(gameplay["combat_seconds"]):
                gameplay["combat_seconds"] = seconds
                changes.append("combat_seconds=%d" % seconds)
        if any(word in feedback for word in ("不自动", "手动操作", "关闭自动")):
            if int(gameplay.get("auto_play", 1)) != 0:
                gameplay["auto_play"] = 0
                changes.append("auto_play=0")
        elif "自动" in feedback:
            if int(gameplay.get("auto_play", 1)) != 1:
                gameplay["auto_play"] = 1
                changes.append("auto_play=1")
        if "auto_play" in changes or any(item.startswith("auto_play=") for item in changes):
            updated["acceptance"]["min_triples"] = 1 if int(gameplay.get("auto_play", 1)) else 0
            updated["acceptance"]["min_bonds"] = 1 if int(gameplay.get("auto_play", 1)) else 0
        lowered_feedback = feedback.lower()
        if any(token in lowered_feedback for token in
               ("雷诺", "raynor", "凯瑞甘", "刀锋女王", "kerrigan",
                "阿塔尼斯", "大主教", "artanis", "斯旺", "swann",
                "扎加拉", "zagara", "沃拉尊", "vorazun",
                "阿拉纳克", "高阶领主", "alarak")):
            hero = _tavern_hero_from_brief(feedback)
            if hero != int(gameplay.get("hero", 1)):
                gameplay["hero"] = hero
                updated["acceptance"]["hero"] = hero
                changes.append("hero=%d" % hero)
        name = _quoted(feedback)
        if name:
            updated["lobby"]["name"] = name
            changes.append("lobby.name=%s" % name)
        updated["warnings"] = list(dict.fromkeys(warnings))
        updated["feedback"] = feedback
        validate_plan(updated)
        return {"plan": updated, "changes": changes, "warnings": updated["warnings"]}

    matched = re.search(r"(\d+)\s*(?:波|wave)", feedback, re.IGNORECASE)
    if matched and int(matched.group(1)) != gameplay["waves"]:
        gameplay["waves"] = max(1, min(50, int(matched.group(1))))
        updated["acceptance"]["min_wave"] = min(3, gameplay["waves"])
        changes.append("waves=%d" % gameplay["waves"])

    matched = re.search(r"每波\s*(?:给)?\s*(\d+)\s*(?:矿|mineral|金|gold)", feedback, re.IGNORECASE)
    if matched and int(matched.group(1)) != gameplay["income_per_wave"]:
        gameplay["income_per_wave"] = max(0, min(10000, int(matched.group(1))))
        changes.append("income_per_wave=%d" % gameplay["income_per_wave"])

    if any(word in feedback for word in ("敌人更多", "更多敌人", "更难", "加强")):
        gameplay["enemy_scale"] = min(10, int(gameplay.get("enemy_scale", 1)) + 1)
        changes.append("enemy_scale=%d" % gameplay["enemy_scale"])
    if any(word in feedback for word in ("敌人更少", "更少敌人", "更简单", "削弱")):
        gameplay["enemy_scale"] = max(1, int(gameplay.get("enemy_scale", 1)) - 1)
        changes.append("enemy_scale=%d" % gameplay["enemy_scale"])

    if updated["mode"] == "tower_defense":
        matched = re.search(r"(\d+)\s*(?:座|个)?\s*(?:防御塔|炮塔|塔)", feedback)
        cn_towers = re.search(r"(?:再|加|增加|多)\s*([一两二三四五])\s*座?\s*塔", feedback)
        if matched:
            towers = max(1, min(8, int(matched.group(1))))
        elif cn_towers:
            towers = min(8, int(gameplay["towers"]) +
                         {"一": 1, "两": 2, "二": 2, "三": 3, "四": 4, "五": 5}[cn_towers.group(1)])
        elif any(word in feedback for word in ("更多塔", "加塔", "多造塔")):
            towers = min(8, int(gameplay["towers"]) + 1)
        elif any(word in feedback for word in ("少塔", "减少塔", "拆塔")):
            towers = max(1, int(gameplay["towers"]) - 1)
        else:
            towers = int(gameplay["towers"])
        if towers != gameplay["towers"]:
            gameplay["towers"] = towers
            changes.append("towers=%d" % towers)
        raw_types = gameplay.get("tower_types")
        if not isinstance(raw_types, list) or not raw_types:
            raw_types = [gameplay.get("tower_unit") or "PhotonCannon"]
        if any(word in feedback for word in ("三种塔", "3种塔", "多塔型")):
            raw_types = list(TD_TOWER_ORDER)
            changes.append("tower_types=%s" % "/".join(raw_types))
        elif any(word in feedback for word in ("脊针", "脊刺", "地刺")):
            raw_types = ["SpineCrawler"]
            changes.append("tower_types=SpineCrawler")
        elif any(word in feedback for word in ("要塞", "fortress")):
            raw_types = ["PlanetaryFortress"]
            changes.append("tower_types=PlanetaryFortress")
        while len(raw_types) < int(gameplay["towers"]):
            raw_types.append(raw_types[-1])
        raw_types = raw_types[:int(gameplay["towers"])]
        gameplay["tower_types"] = raw_types
        gameplay["tower_unit"] = raw_types[0]
        updated["acceptance"]["min_types"] = len(set(raw_types))

        matched_diff = re.search(
            r"(?:难度|模式)[^，,。；;]{0,8}(简单|普通|困难|easy|normal|hard)",
            feedback, re.IGNORECASE)
        if not matched_diff:
            matched_diff = re.search(r"(简单|普通|困难)\s*(?:难度|模式)", feedback)
        if matched_diff:
            token = matched_diff.group(1).lower()
            difficulty = ("easy" if token in ("简单", "easy")
                          else "hard" if token in ("困难", "hard") else "normal")
            if difficulty != gameplay.get("difficulty", "normal"):
                gameplay["difficulty"] = difficulty
                changes.append("difficulty=%s" % difficulty)

        matched = re.search(r"(\d+)\s*(?:点|条)?\s*(?:生命|血量|lives?)", feedback)
        if not matched:
            matched = re.search(r"(?:生命|血量)\s*(?:改成|改为|设成|设为|到|=)?\s*(\d+)", feedback)
        if matched:
            lives = max(1, min(100, int(matched.group(1))))
            if lives != gameplay["lives"]:
                gameplay["lives"] = lives
                changes.append("lives=%d" % lives)
        elif any(word in feedback for word in ("更多生命", "加生命", "更耐漏")):
            lives = min(100, int(gameplay["lives"]) + 5)
            gameplay["lives"] = lives
            changes.append("lives=%d" % lives)

        matched = re.search(r"(?:每波)?\s*(?:血量|生命|hp)\s*(?:成长|增加|\+)\s*(\d+)", feedback)
        if matched:
            growth = max(0, min(100, int(matched.group(1))))
            if growth != gameplay["enemy_hp_growth"]:
                gameplay["enemy_hp_growth"] = growth
                changes.append("enemy_hp_growth=%d" % growth)
        elif any(word in feedback for word in ("更肉", "血量更高", "血更厚")):
            growth = min(100, int(gameplay["enemy_hp_growth"]) + 5)
            gameplay["enemy_hp_growth"] = growth
            changes.append("enemy_hp_growth=%d" % growth)

        matched = re.search(r"(?:每杀|击杀)\s*(?:奖励|给|得)\s*(\d+)", feedback)
        if not matched:
            matched = re.search(r"(?:每杀|击杀)\s*(\d+)\s*(?:矿|mineral|金)", feedback)
        if matched:
            bounty = max(0, min(100, int(matched.group(1))))
            if bounty != gameplay["kill_bounty"]:
                gameplay["kill_bounty"] = bounty
                changes.append("kill_bounty=%d" % bounty)
        elif any(word in feedback for word in ("奖励更高", "更多矿", "经济更好")):
            bounty = min(100, int(gameplay["kill_bounty"]) + 10)
            gameplay["kill_bounty"] = bounty
            changes.append("kill_bounty=%d" % bounty)

        matched = re.search(r"第\s*(\d+)\s*波[^第]{0,40}?自动[^第]{0,40}?(?:补|造|建)塔", feedback)
        if not matched:
            matched = re.search(r"自动[^第]{0,40}?(?:补|造|建)塔[^第]{0,40}?第?\s*(\d+)\s*波", feedback)
        if matched:
            auto_build = max(0, min(int(gameplay["waves"]), int(matched.group(1))))
            if auto_build != gameplay["auto_build_wave"]:
                gameplay["auto_build_wave"] = auto_build
                changes.append("auto_build_wave=%d" % auto_build)
        elif any(word in feedback for word in ("关闭自动补塔", "不要自动补塔", "取消自动补塔")):
            if gameplay["auto_build_wave"] != 0:
                gameplay["auto_build_wave"] = 0
                changes.append("auto_build_wave=0")

        gameplay["auto_build_wave"] = min(int(gameplay["auto_build_wave"]),
                                          int(gameplay["waves"]))
        matched = re.search(r"第\s*(\d+)\s*波[^第]{0,40}?自动[^第]{0,40}?升级", feedback)
        if not matched:
            matched = re.search(r"自动[^第]{0,40}?升级[^第]{0,40}?第?\s*(\d+)\s*波", feedback)
        if matched:
            auto_upgrade = max(0, min(int(gameplay["waves"]), int(matched.group(1))))
            if auto_upgrade != int(gameplay.get("auto_upgrade_wave", 0)):
                gameplay["auto_upgrade_wave"] = auto_upgrade
                changes.append("auto_upgrade_wave=%d" % auto_upgrade)
        matched = re.search(r"第\s*(\d+)\s*波[^第]{0,40}?自动[^第]{0,40}?(?:卖|出售|拆)塔", feedback)
        if not matched:
            matched = re.search(r"自动[^第]{0,40}?(?:卖|出售|拆)塔[^第]{0,40}?第?\s*(\d+)\s*波", feedback)
        if matched:
            auto_sell = max(0, min(int(gameplay["waves"]), int(matched.group(1))))
            if auto_sell != int(gameplay.get("auto_sell_wave", 0)):
                gameplay["auto_sell_wave"] = auto_sell
                changes.append("auto_sell_wave=%d" % auto_sell)
        gameplay.setdefault("auto_upgrade_wave", 0)
        gameplay.setdefault("auto_sell_wave", 0)
        gameplay["auto_upgrade_wave"] = min(int(gameplay["auto_upgrade_wave"]),
                                            int(gameplay["waves"]))
        gameplay["auto_sell_wave"] = min(int(gameplay["auto_sell_wave"]),
                                         int(gameplay["waves"]))
        updated["acceptance"]["min_towers"] = max(
            1, int(gameplay["towers"])
            + (1 if int(gameplay["auto_build_wave"]) > 0 else 0)
            - (1 if int(gameplay["auto_sell_wave"]) > 0 else 0))
        updated["acceptance"]["min_upgrades"] = (
            1 if int(gameplay["auto_upgrade_wave"]) > 0 else 0)
        updated["acceptance"]["min_sold"] = (
            1 if int(gameplay["auto_sell_wave"]) > 0 else 0)
        _set_difficulty_acceptance(updated)

        if any(word in feedback for word in ("塔更强", "升级塔", "塔伤害", "射程")) and not changes:
            warnings.append("目前升级是把最后一座塔替换成 Planetary Fortress（150 矿）；"
                            "没有按塔型单独加伤害/射程的数值表")

    if any(word in feedback for word in ("更快", "节奏快")):
        gameplay["wave_seconds"] = max(2, int(gameplay["wave_seconds"]) - 1)
        changes.append("wave_seconds=%d" % gameplay["wave_seconds"])
    if any(word in feedback for word in ("更慢", "节奏慢")):
        gameplay["wave_seconds"] = min(30, int(gameplay["wave_seconds"]) + 1)
        changes.append("wave_seconds=%d" % gameplay["wave_seconds"])

    if any(word in feedback for word in ("更暗", "夜晚", "黑")):
        updated["atmosphere"]["preset"] = "char-detail"
        warnings.append("光照/雾资产未支持；只能缩小地表纹理，不能真正变暗")
        changes.append("atmosphere=char-detail")
    if any(word in feedback for word in ("更亮", "白天")):
        updated["atmosphere"]["preset"] = "char-wide"
        changes.append("atmosphere=char-wide")

    name = _quoted(feedback)
    if name:
        updated["lobby"]["name"] = name
        changes.append("lobby.name=%s" % name)

    updated["warnings"] = list(dict.fromkeys(warnings))
    updated["feedback"] = feedback
    validate_plan(updated)
    return {"plan": updated, "changes": changes, "warnings": updated["warnings"]}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="SC2 氛围编程主编排器（brief -> plan -> apply -> verify）")
    sub = parser.add_subparsers(dest="command", required=True)

    plan = sub.add_parser("plan", help="自然语言 brief -> 计划 JSON")
    plan.add_argument("brief")
    plan.add_argument("--name", default=None)
    plan.add_argument("--template", default=None)
    plan.add_argument("--players", type=int, default=None)
    plan.add_argument("--waves", type=int, default=None)
    plan.add_argument("--income", type=int, default=None)
    plan.add_argument("--atmosphere", default=None)
    plan.add_argument("--out", default=None, help="把计划写到 JSON 文件")

    apply = sub.add_parser("apply", help="执行计划 JSON")
    apply.add_argument("plan")
    apply.add_argument("out")
    apply.add_argument("--force", action="store_true")
    apply.add_argument("--dry-run", action="store_true",
                       help="完整生成并校验，但不写最终地图（临时文件会清理）")
    apply.add_argument("--no-backup", action="store_true",
                       help="覆盖已有地图时不保留 .bak-<token> 备份")

    verify = sub.add_parser("verify", help="真机两次进图 + Bank 验收")
    verify.add_argument("map")
    verify.add_argument("--bank", default=None)
    verify.add_argument("--tries", type=int, default=2)
    verify.add_argument("--wait", type=float, default=45)
    verify.add_argument("--plan", default=None, help="从计划 JSON 读 acceptance")

    iterate = sub.add_parser("iterate", help="根据自然语言反馈更新计划")
    iterate.add_argument("plan")
    iterate.add_argument("feedback")
    iterate.add_argument("--out", default=None)

    rollback = sub.add_parser("rollback", help="把 apply 的备份复制回目标地图")
    rollback.add_argument("backup")
    rollback.add_argument("out")
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "plan":
        payload = plan_from_brief(
            args.brief, name=args.name, template=args.template, players=args.players,
            waves=args.waves, income=args.income, atmosphere_preset=args.atmosphere)
        if args.out:
            Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    elif args.command == "apply":
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        payload = apply_plan(plan, args.out, force=args.force,
                             dry_run=args.dry_run, backup=not args.no_backup)
    elif args.command == "verify":
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8")) if args.plan else None
        payload = verify_plan(args.map, bank=args.bank, tries=args.tries, wait=args.wait,
                              acceptance=(plan or {}).get("acceptance"))
    elif args.command == "rollback":
        payload = restore_backup(args.backup, args.out)
    else:
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        payload = iterate_plan(plan, args.feedback)
        if args.out:
            Path(args.out).write_text(json.dumps(payload["plan"], ensure_ascii=False, indent=2),
                                      encoding="utf-8")
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
