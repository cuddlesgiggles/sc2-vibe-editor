# -*- coding: utf-8 -*-
"""合作任务指挥官模式（CMRE / 真实合作指挥官结构的第一版）。

设计来源（2026-12-23 拆 sc2xml 的 Mengsk / Stetmann 合作数据）：
- 顶栏不是“一个面板”，而是隐藏的 CoopGlobalCaster 单位：CUnit 的
  CardLayouts 固定 4 个槽（Row 0, Column 0..3），每个槽放 AbilCmd；
  未解锁时放 Type=Passive 的锁定按钮，用 Requirements 按等级/威望门禁。
- 顶栏技能统一走“能量 + 共享冷却”：Mengsk 的 Zerg Calldown 1..4 分别
  25/50/75/100 能量、共享 180s 冷却；Nuclear 100 能量/300s；
  Artillery 25 能量/30s，等级 4 解锁。
- 指挥官差异来自三件事：兵种树（Trooper/Royal Guard vs Mecha Zerg）、
  宏观资源（Imperial Mandate / Egonergy）、顶栏技能组。
- 等级 2/4/10/15 解锁槽位与升级；三系精通 + 三系威望用 CUpgrade 的
  EffectArray 改数值/冷却/成本。

本文件的第一版不依赖合作 mod 的专属单位，用 base 现有单位模拟三套
兵种树。v1.38.0 起顶栏走**真实 CoopUI**：地图先移除 Liberty 依赖，再加
`bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod`；
`ccOpenNativeTopBar` 在 `UIContainer/FullscreenUpperContainer` 里建
`TerranCasterPanelTemplate` / `TerranGlobalCommandPanelTemplate`，过场用
`FourButtons` 过滤 + `GoToBookmark("LoopStart")`，隐藏施法者
`AgentCoopCaster parent="CoopGlobalCaster"`（Sight 1000）通过
`libNtve_gf_SetDialogItemUnitGroup` 绑到命令卡；按钮来自 CardLayouts
Row0 Col0/1/2（Strike/Summon/Nuke）。旧 Dialog 顶栏逻辑保留为回退。
"""
from __future__ import annotations

import re

BANK = "VibeCoopCommander"

def _kit(*abilities: dict) -> tuple:
    return tuple(abilities)


COMMANDERS = {
    1: {"key": "mengsk", "name": "Mengsk", "resource": "Imperial Mandate",
        "resource_start": 50, "resource_max": 100, "resource_regen": 2,
        "blurb": "Royal Guard armor backed by Imperial Mandate artillery.",
        "portrait": r"Assets\Textures\btn-unit-terran-marine.dds",
        "units": ("Marine", "Marauder", "Thor"),
        "color": "Terran",
        "abilities": _kit(
            {"slot": 0, "id": "MengskStrike", "name": "Artillery Strike",
             "hotkey": "Q", "cost": 25, "cooldown": 10,
             "charge_max": 2, "charge_use": 1, "charge_time": 30,
             "damage": 300,
             "icon": r"Assets\Textures\btn-ability-terran-pointdefenselaser.dds"},
            {"slot": 1, "id": "MengskSummon", "name": "Zerg Calldown",
             "hotkey": "W", "cost": 50, "cooldown": 20,
             "charge_max": 2, "charge_use": 1, "charge_time": 60,
             "spawn": "Marine", "spawn_count": 5, "spawn_range": 4,
             "icon": r"Assets\Textures\btn-unit-terran-marine.dds"},
            {"slot": 2, "id": "MengskNuke", "name": "Nuclear Annihilation",
             "hotkey": "E", "cost": 80, "cooldown": 45,
             "charge_max": 2, "charge_use": 1, "charge_time": 120,
             "damage": 1200,
             "icon": r"Assets\Textures\btn-ability-terran-armnuke.dds"},
            {"slot": 3, "id": "MengskBunker", "name": "Bunker Drop",
             "hotkey": "R", "cost": 30, "cooldown": 30,
             "charge_max": 2, "charge_use": 1, "charge_time": 45,
             "spawn": "Bunker", "spawn_count": 1, "spawn_range": 4,
             "icon": r"Assets\Textures\btn-building-terran-bunker.dds"},
        )},
    2: {"key": "stetmann", "name": "Stetmann", "resource": "Egonergy",
        "resource_start": 40, "resource_max": 100, "resource_regen": 2,
        "blurb": "Mecha Swarm sustained by Egonergy and Stetellite uplinks.",
        "portrait": r"Assets\Textures\btn-unit-zerg-hydralisk.dds",
        "units": ("Zergling", "Hydralisk", "Ultralisk"),
        "color": "Zerg",
        "abilities": _kit(
            {"slot": 0, "id": "StetmannStrike", "name": "Gary Orb",
             "hotkey": "Q", "cost": 20, "cooldown": 8,
             "charge_max": 2, "charge_use": 1, "charge_time": 25,
             "damage": 240,
             "icon": r"Assets\Textures\btn-ability-protoss-prismaticbeam-color.dds"},
            {"slot": 1, "id": "StetmannSummon", "name": "Mecha Drop",
             "hotkey": "W", "cost": 40, "cooldown": 18,
             "charge_max": 2, "charge_use": 1, "charge_time": 50,
             "spawn": "Zergling", "spawn_count": 5, "spawn_range": 4,
             "icon": r"Assets\Textures\btn-unit-zerg-hydralisk.dds"},
            {"slot": 2, "id": "StetmannNuke", "name": "Gary Overcharge",
             "hotkey": "E", "cost": 70, "cooldown": 40,
             "charge_max": 2, "charge_use": 1, "charge_time": 100,
             "damage": 900,
             "icon": r"Assets\Textures\btn-ability-protoss-psistorm-color.dds"},
            {"slot": 3, "id": "StetmannBunker", "name": "Mecha Bunker",
             "hotkey": "R", "cost": 30, "cooldown": 30,
             "charge_max": 2, "charge_use": 1, "charge_time": 45,
             "spawn": "Bunker", "spawn_count": 1, "spawn_range": 4,
             "icon": r"Assets\Textures\btn-building-terran-bunker.dds"},
        )},
    3: {"key": "tychus", "name": "Tychus", "resource": "Gear",
        "resource_start": 40, "resource_max": 100, "resource_regen": 3,
        "blurb": "Outlaw crew with Gear-funded ordnance and orbital support.",
        "portrait": r"Assets\Textures\btn-unit-terran-reaper.dds",
        "units": ("Reaper", "Marauder", "Thor"),
        "color": "Terran",
        "abilities": _kit(
            {"slot": 0, "id": "TychusStrike", "name": "Shredder Grenade",
             "hotkey": "Q", "cost": 20, "cooldown": 8,
             "charge_max": 2, "charge_use": 1, "charge_time": 25,
             "damage": 180,
             "icon": r"Assets\Textures\btn-ability-terran-weaponsfree.dds"},
            {"slot": 1, "id": "TychusSummon", "name": "Outlaw Rally",
             "hotkey": "W", "cost": 40, "cooldown": 18,
             "charge_max": 2, "charge_use": 1, "charge_time": 50,
             "spawn": "Reaper", "spawn_count": 5, "spawn_range": 4,
             "icon": r"Assets\Textures\btn-unit-terran-reaper.dds"},
            {"slot": 2, "id": "TychusNuke", "name": "Orbital Barrage",
             "hotkey": "E", "cost": 70, "cooldown": 40,
             "charge_max": 2, "charge_use": 1, "charge_time": 100,
             "damage": 1000,
             "icon": r"Assets\Textures\btn-ability-terran-pointdefenselaser.dds"},
            {"slot": 3, "id": "TychusBunker", "name": "Turret Drop",
             "hotkey": "R", "cost": 30, "cooldown": 30,
             "charge_max": 2, "charge_use": 1, "charge_time": 45,
             "spawn": "MissileTurret", "spawn_count": 1, "spawn_range": 4,
             "icon": r"Assets\Textures\btn-building-terran-missileturret.dds"},
        )},
}

from contextlib import contextmanager


def _gq(value: str) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def normalize_custom_commander(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("custom_commander 必须是对象")
    name = str(raw.get("name") or "").strip()
    if not name:
        raise ValueError("custom_commander.name 不能为空")
    key = str(raw.get("key") or "".join(ch if ch.isalnum() else "_" for ch in name.lower())).strip("_") or "custom"
    resource = str(raw.get("resource") or "Aether")
    units = list(raw.get("units") or [])
    if len(units) != 3:
        raise ValueError("custom_commander.units 必须是 3 个单位 ID")
    abilities_raw = raw.get("abilities") or []
    if len(abilities_raw) != 4:
        raise ValueError("custom_commander.abilities 必须正好 4 个")
    abilities = []
    for index, item in enumerate(abilities_raw):
        if not isinstance(item, dict):
            raise ValueError(f"abilities[{index}] 必须是对象")
        ability = {
            "slot": int(item.get("slot", index)),
            "id": str(item.get("id") or f"{key.title()}{['Strike','Summon','Nuke','Bunker'][index]}"),
            "name": str(item.get("name") or f"Ability {index + 1}"),
            "hotkey": str(item.get("hotkey") or "QWER"[index]),
            "cost": int(item.get("cost", 25)),
            "cooldown": int(item.get("cooldown", 10)),
            "charge_max": int(item.get("charge_max", 2)),
            "charge_use": int(item.get("charge_use", 1)),
            "charge_time": int(item.get("charge_time", 30)),
            "icon": str(item.get("icon") or r"Assets\Textures\btn-ability-terran-pointdefenselaser.dds"),
        }
        if "damage" in item and item["damage"] is not None:
            ability["damage"] = int(item["damage"])
        elif "spawn" in item and item["spawn"]:
            ability["spawn"] = str(item["spawn"])
            ability["spawn_count"] = int(item.get("spawn_count", 1))
            ability["spawn_range"] = int(item.get("spawn_range", 4))
        else:
            raise ValueError(f"abilities[{index}] 需要 damage 或 spawn")
        if not re.fullmatch(r"[A-Za-z0-9_]+", ability["id"]):
            raise ValueError(f"abilities[{index}].id 无效: {ability['id']!r}")
        abilities.append(ability)
    slots = [ab["slot"] for ab in abilities]
    if sorted(slots) != [0, 1, 2, 3]:
        raise ValueError("custom_commander.abilities slot 必须覆盖 0..3")
    abilities.sort(key=lambda ab: ab["slot"])
    return {
        "key": key, "name": name, "resource": resource,
        "resource_start": int(raw.get("resource_start", 60)),
        "resource_max": int(raw.get("resource_max", 100)),
        "resource_regen": int(raw.get("resource_regen", 3)),
        "blurb": str(raw.get("blurb") or f"{name} — original co-op commander."),
        "portrait": str(raw.get("portrait") or r"Assets\Textures\btn-unit-protoss-carrier.dds"),
        "units": tuple(str(u) for u in units),
        "color": str(raw.get("color") or "Terran"),
        "abilities": tuple(abilities),
    }


@contextmanager
def _with_custom_commander(spec: dict | None):
    if not spec:
        yield
        return
    cid = 4
    previous = COMMANDERS.get(cid)
    COMMANDERS[cid] = spec
    try:
        yield cid
    finally:
        if previous is None:
            COMMANDERS.pop(cid, None)
        else:
            COMMANDERS[cid] = previous


DIFFICULTIES = {
    1: {"name": "Casual", "scale": 0.75, "wave": 4},
    2: {"name": "Normal", "scale": 1.0, "wave": 5},
    3: {"name": "Brutal", "scale": 1.35, "wave": 7},
}

MISSIONS = {
    1: {"key": "oblivion_express", "title": "Oblivion Express",
        "main": "Destroy 2 Moebius trains; 2 escapes = fail",
        "bonus": "Destroy the fast train on the bottom line",
        "opening": "ARTANIS: Moebius trains are moving. Stop them before they reach the terminus.",
        "phase2": "ARTANIS: The route is clear. Amon's core is exposed. Push in!",
        "fail": "The trains broke through. The terminus is lost.",
        "victory": "Amon's supply line is broken. Mission accomplished."},
}
TRAIN_TARGET = 2
TRAIN_ESCAPE = 2

STRIKE_COST = 25
SUMMON_COST = 50
NUKE_COST = 80
STRIKE_CD = 10
SUMMON_CD = 20
NUKE_CD = 45

PLAYER_CORE_HP = 4000
ALLY_CORE_HP = 4000
ENEMY_CORE_HP = 20000


def _int(text: str, patterns: list[str], default: int) -> int:
    for pattern in patterns:
        matched = re.search(pattern, text, re.I)
        if matched:
            try:
                return int(matched.group(1))
            except (TypeError, ValueError):
                pass
    return default


def commander_from_brief(brief: str) -> int:
    lowered = brief.lower()
    if "stetmann" in lowered or "斯台特曼" in brief or "机械虫" in brief:
        return 2
    if "tychus" in lowered or "泰凯斯" in brief or "亡命徒" in brief:
        return 3
    return 1


def difficulty_from_brief(brief: str) -> int:
    lowered = brief.lower()
    if "brutal" in lowered or "残酷" in brief or "困难" in brief:
        return 3
    if "casual" in lowered or "休闲" in brief or "简单" in brief:
        return 1
    return 2


def mission_from_brief(brief: str) -> int:
    lowered = brief.lower()
    if "湮灭快车" in brief or "快车" in brief or "oblivion" in lowered or "train" in lowered:
        return 1
    return 1


PROGRESSION_DEFAULTS = {
    "enabled": False,
    "max_level": 15,
    "level_seconds": 4,
    "mastery_damage": 0,
    "mastery_cooldown": 0,
    "mastery_resource": 0,
    "prestige": 0,
}

# 每级/每点数值固定，属于内容设计常量；等级/点数/威望由 brief 决定。
PROGRESSION_TUNING = {
    "level_damage": 12,
    "mastery_damage_per_point": 20,
    "mastery_cooldown_per_point": 1,
    "mastery_resource_per_point": 5,
    "perk_levels": (3, 6, 9, 12, 15),
}


def progression_from_brief(brief: str) -> dict:
    """识别指挥官成长：等级/精通/威望；没提就保持关闭，不改变旧行为。"""
    lowered = brief.lower()
    enabled = any(word in brief for word in
                  ("等级", "成长", "精通", "威望", "天赋")) \
        or "progression" in lowered or "prestige" in lowered
    payload = dict(PROGRESSION_DEFAULTS)
    payload["enabled"] = bool(enabled)
    if not enabled:
        return payload
    payload["max_level"] = max(5, min(15, _int(brief, [
        r"(?:满级|等级上限|最高等级|最高)\s*(?:是|为)?\s*(\d+)",
        r"(\d+)\s*级(?:成长|上限|满级)",
    ], 15)))
    payload["level_seconds"] = max(2, min(30, _int(brief, [
        r"每\s*(\d+)\s*秒[^，。]{0,10}(?:升|等级|升级|成长)",
    ], 4)))
    all_points = _int(brief, [
        r"精通\s*(?:各|每个|每项|平均)\s*(\d+)\s*点",
        r"精通\s*(\d+)\s*点",
    ], 3)
    payload["mastery_damage"] = max(0, min(10, _int(brief, [
        r"精通伤害\s*(\d+)",
    ], all_points)))
    payload["mastery_cooldown"] = max(0, min(10, _int(brief, [
        r"精通冷却\s*(\d+)",
    ], all_points)))
    payload["mastery_resource"] = max(0, min(10, _int(brief, [
        r"精通(?:资源|能量)\s*(\d+)",
    ], all_points)))
    if any(word in brief for word in ("威望", "prestige")):
        payload["prestige"] = max(0, min(3, _int(brief, [
            r"威望\s*(?:选|用|是|为|：|:)?\s*([123])",
            r"prestige\s*([123])",
        ], 1)))
    return payload


def commanders_payload() -> dict:
    """面向上层 agent 的指挥官技能组摘要（plan.gameplay.commanders）。"""
    payload = {}
    for cid, info in COMMANDERS.items():
        abilities = []
        for ab in info["abilities"]:
            entry = {
                "slot": ab["slot"],
                "name": ab["name"],
                "hotkey": ab["hotkey"],
                "cost": ab["cost"],
                "cooldown": ab["cooldown"],
                "charges": ab["charge_max"],
                "charge_recover": ab["charge_time"],
            }
            if "damage" in ab:
                entry["effect"] = "damage"
                entry["damage"] = ab["damage"]
            else:
                entry["effect"] = "spawn"
                entry["spawn"] = ab["spawn"]
                entry["spawn_count"] = ab["spawn_count"]
            abilities.append(entry)
        payload[cid] = {
            "id": cid,
            "key": info["key"],
            "name": info["name"],
            "race": info["color"],
            "resource": info["resource"],
            "resource_start": info["resource_start"],
            "resource_max": info["resource_max"],
            "units": list(info["units"]),
            "abilities": abilities,
        }
    return payload


def plan_from_brief(brief: str, custom_commander: dict | None = None) -> dict:
    if custom_commander:
        spec = normalize_custom_commander(custom_commander)
        with _with_custom_commander(spec):
            return _plan_from_brief(brief, spec)
    return _plan_from_brief(brief, None)


def _plan_from_brief(brief: str, custom_commander: dict | None = None) -> dict:
    brief = " ".join(str(brief).split())
    commander = 4 if custom_commander else commander_from_brief(brief)
    difficulty = difficulty_from_brief(brief)
    mission = mission_from_brief(brief)
    mission_info = MISSIONS[mission]
    wave_seconds = max(8, min(30, _int(
        brief, [r"(?:每|每隔)\s*(\d+)\s*秒[^，。]{0,16}(?:波|进攻|敌人)"] , 18)))
    spawn_seconds = max(2, min(12, _int(
        brief, [r"(?:每|每隔)\s*(\d+)\s*秒[^，。]{0,16}(?:出兵|产兵|刷兵)"], 4)))
    boss_seconds = max(15, min(300, _int(
        brief, [r"(?:每|每隔)\s*(\d+)\s*秒[^，。]{0,16}(?:boss|首领|魔王)"], 25)))
    max_seconds = max(60, min(300, _int(brief, [r"(\d+)\s*秒内"], 180)))
    info = COMMANDERS[commander]
    diff = DIFFICULTIES[difficulty]
    progression = progression_from_brief(brief)
    gameplay = {
        "commander": commander,
        "commander_key": info["key"],
        "mission": mission,
        "mission_key": mission_info["key"],
        "mission_title": mission_info["title"],
        "difficulty": difficulty,
        "wave_seconds": wave_seconds,
        "spawn_seconds": spawn_seconds,
        "boss_seconds": boss_seconds,
        "train_seconds": 10,
        "max_seconds": max_seconds,
        "player_core_hp": PLAYER_CORE_HP,
        "ally_core_hp": ALLY_CORE_HP,
        "enemy_core_hp": ENEMY_CORE_HP,
        "enemy_scale": 1,
        "enemy_hp_scale": diff["scale"],
        "wave_count": diff["wave"],
        "waves": 1,
        "income_per_wave": 0,
        "topbar_slots": 4,
        "topbar_charges": True,
        "topbar_race": info["color"],
        "topbar_template": ("Zerg" if commander == 2 else "Terran"),
        "kit_slots": 4,
        "resource_start": info["resource_start"],
        "resource_max": info["resource_max"],
        "resource_regen": info["resource_regen"],
        "select_ui": {
            "fullscreen": True,
            "tiles": len(COMMANDERS),
            "details": True,
            "difficulty_inline": True,
            "deploy_button": True,
        },
        "commanders": [commanders_payload()[cid] for cid in sorted(COMMANDERS)],
        "custom_commander": custom_commander,
        "progression": progression,
    }
    acceptance = {
        "bank": BANK,
        "section": "game",
        "mode": "coop_commander",
        "min_wave": 1,
        "min_kills": 1,
        "min_ally_spawns": 1,
        "min_enemy_spawns": 1,
        "min_calldowns": 1,
        "min_mandate_spent": 1,
        "min_trains_spawned": 1,
        "min_trains_destroyed": 1,
        "min_phase": 1,
        "min_narrative": 1,
        "min_boss_spawned": 1,
        "min_select_screen": 1,
        "enemy_core_damaged": 1,
        "enemy_core_hp": ENEMY_CORE_HP,
        "two_loads": True,
        "gamedata": True,
        "expected_commander": commander,
        "expected_difficulty": difficulty,
        "expected_mission": mission,
        "expected_kit_slots": 4,
        "min_commander_level": (progression["max_level"]
                                if progression["enabled"] else 0),
        "min_perks": (len(PROGRESSION_TUNING["perk_levels"])
                      if progression["enabled"] else 0),
        "min_mastery_points": (progression["mastery_damage"]
                               + progression["mastery_cooldown"]
                               + progression["mastery_resource"]),
        "min_prestige": 1 if progression["prestige"] else 0,
        "expected_prestige": progression["prestige"],
    }
    return {
        "mode": "coop_commander",
        "template": "runtime" if custom_commander else "base5",
        "players": 3,
        "lobby": {
            "name": "Vibe Co-op: %s - %s" % (mission_info["title"], info["name"]),
            "author": "Agent",
            "description": brief[:120],
        },
        "atmosphere": {"preset": "char-detail", "minimap": "heightmap"},
        "gameplay": gameplay,
        "script": {"generator": "coop_commander", "bank": BANK},
        "acceptance": acceptance,
        "warnings": [
            "合作指挥官：启动时先出全屏选择界面（3 个指挥官 tile + 详情 + "
            "难度 + Deploy），选择结果决定 caster 单位、顶栏技能组与宏观资源。",
            "顶栏走原生 CoopUI（StarCoop 依赖），4 个 Row0 槽位 + Cost.Charge "
            "共享充能；Stetmann 走 Zerg 模板，Mengsk/Tychus 走 Terran。",
            "三个指挥官复用 base 现有单位（Marine/Marauder/Thor、"
            "Zergling/Hydralisk/Ultralisk、Reaper/Marauder/Thor），"
            "专属模型/专属技能树后续用 UnitData/AbilData 扩展。",
        ],
        "ui_features": [{
            "id": "coop_commander",
            "title": "合作任务指挥官",
            "features": ["commander-select", "fullscreen-select-ui",
                         "top-bar-calldowns", "top-bar-4-slots",
                         "top-bar-charges", "per-commander-kits",
                         "macro-resource", "coop-ally", "waves", "boss",
                         "core-objective"],
        }],
        "gamedata": gamedata_operations(progression),
    }


def _caster_type(cid: int) -> str:
    return "AgentCoopCaster" + COMMANDERS[cid]["name"]


def _ab_id(ability: dict) -> str:
    return "AgentCoop" + ability["id"]


def _xml_units() -> str:
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Catalog>']
    for cid, info in COMMANDERS.items():
        lines.append('  <CUnit id="%s" parent="CoopGlobalCaster">' % _caster_type(cid))
        lines.append('    <Sight value="1000"/>')
        for ab in info["abilities"]:
            lines.append('    <AbilArray index="%d" Link="%s"/>'
                         % (5 + ab["slot"], _ab_id(ab)))
        lines.append('    <CardLayouts>')
        for ab in info["abilities"]:
            lines.append('      <LayoutButtons Face="%sButton" Type="AbilCmd" '
                         'AbilCmd="%s,Execute" Row="0" Column="%d"/>'
                         % (_ab_id(ab), _ab_id(ab), ab["slot"]))
        lines.append('    </CardLayouts>')
        lines.append('  </CUnit>')
    lines.append('</Catalog>')
    return "\n".join(lines)


def _xml_abils() -> str:
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Catalog>']
    for cid, info in COMMANDERS.items():
        race = info["color"]
        for ab in info["abilities"]:
            aid = _ab_id(ab)
            lines.append('  <CAbilEffectTarget id="%s">' % aid)
            lines.append('    <EditorCategories value="Race:%s,'
                         'AbilityorEffectType:Units"/>' % race)
            if "damage" in ab:
                lines.append('    <Alignment value="Negative"/>')
            lines.append('    <Effect index="0" value="%sSet"/>' % aid)
            lines.append('    <CooldownArray index="0" Link="%sCD"/>' % aid)
            lines.append('    <Cost index="0">')
            lines.append('      <Charge>')
            lines.append('        <CountMax value="%d"/>' % ab["charge_max"])
            lines.append('        <CountStart value="%d"/>' % ab["charge_max"])
            lines.append('        <CountUse value="%d"/>' % ab["charge_use"])
            lines.append('        <Link value="Abil/%sCharge"/>' % aid)
            lines.append('        <Location value="Unit"/>')
            lines.append('        <TimeUse value="%d"/>' % ab["charge_time"])
            lines.append('      </Charge>')
            lines.append('      <Cooldown Link="%sCD" TimeUse="%d"/>'
                         % (aid, ab["cooldown"]))
            lines.append('    </Cost>')
            lines.append('    <Range index="0" value="500"/>')
            lines.append('    <Arc value="360"/>')
            lines.append('    <PrepTime index="0" value="0"/>')
            lines.append('    <CmdButtonArray index="0" DefaultButtonFace="%sButton"/>'
                         % aid)
            lines.append('    <TargetFilters index="0" value="Visible;'
                         'Self,Ally,Invulnerable,Dead"/>')
            lines.append('  </CAbilEffectTarget>')
    lines.append('</Catalog>')
    return "\n".join(lines)


def _xml_effects() -> str:
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Catalog>']
    for info in COMMANDERS.values():
        for ab in info["abilities"]:
            aid = _ab_id(ab)
            if "damage" in ab:
                lines.append('  <CEffectSet id="%sSet">' % aid)
                lines.append('    <EffectArray index="0" value="%sDamage"/>' % aid)
                lines.append('  </CEffectSet>')
                lines.append('  <CEffectDamage id="%sDamage">' % aid)
                lines.append('    <Amount value="%d"/>' % ab["damage"])
                lines.append('    <Kind value="Spell"/>')
                lines.append('  </CEffectDamage>')
            else:
                lines.append('  <CEffectSet id="%sSet">' % aid)
                for index in range(ab["spawn_count"]):
                    lines.append('    <EffectArray index="%d" value="%sCreate%d"/>'
                                 % (index, aid, index + 1))
                lines.append('  </CEffectSet>')
                for index in range(ab["spawn_count"]):
                    lines.append('  <CEffectCreateUnit id="%sCreate%d">'
                                 % (aid, index + 1))
                    lines.append('    <WhichLocation Value="TargetPoint"/>')
                    lines.append('    <SpawnUnit value="%s"/>' % ab["spawn"])
                    lines.append('    <SpawnRange value="%d"/>' % ab["spawn_range"])
                    lines.append('  </CEffectCreateUnit>')
    lines.append('</Catalog>')
    return "\n".join(lines)


def _xml_buttons() -> str:
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Catalog>']
    for info in COMMANDERS.values():
        for ab in info["abilities"]:
            aid = _ab_id(ab)
            lines.append('  <CButton id="%sButton">' % aid)
            lines.append('    <Icon value="%s"/>' % ab["icon"])
            lines.append('    <Tooltip value="%s"/>' % ab["name"])
            lines.append('    <Name value="%s"/>' % ab["name"])
            lines.append('    <Hotkey value="%s"/>' % ab["hotkey"])
            lines.append('  </CButton>')
    lines.append('</Catalog>')
    return "\n".join(lines)


def _xml_actors() -> str:
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Catalog>']
    for cid, info in COMMANDERS.items():
        lines.append('  <CActorUnit id="%s" parent="GenericUnitStandard" '
                     'unitName="%s">' % (_caster_type(cid), _caster_type(cid)))
        lines.append('    <Model value="Invisible"/>')
        lines.append('  </CActorUnit>')
    lines.append('</Catalog>')
    return "\n".join(lines)


def _upgrade_prefix(cid: int) -> str:
    return "AgentCoop" + COMMANDERS[cid]["name"]


def _damage_effect_ids(cid: int) -> list[str]:
    return [_ab_id(ab) + "Damage" for ab in COMMANDERS[cid]["abilities"]
            if "damage" in ab]


def _perk_upgrade_id(cid: int, level: int) -> str:
    if level not in PROGRESSION_TUNING["perk_levels"] or level == 12:
        return ""
    return "%sPerk%d" % (_upgrade_prefix(cid), level)


def _xml_upgrades(progression: dict) -> str:
    """成长数据落到 CUpgrade：等级、精通三条、威望三条、每级 Perk。

    每条都是普通 CUpgrade + EffectArray；脚本用 TechTreeUpgradeAddLevel 叠加，
    EffectArray 每级生效一次，因此“等级 15”就是同一升级升到 15 级。
    """
    if not progression.get("enabled"):
        return '<?xml version="1.0" encoding="utf-8"?>\n<Catalog/>'
    level_damage = PROGRESSION_TUNING["level_damage"]
    mastery_damage = PROGRESSION_TUNING["mastery_damage_per_point"]
    mastery_cd = PROGRESSION_TUNING["mastery_cooldown_per_point"]
    mastery_resource = PROGRESSION_TUNING["mastery_resource_per_point"]
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Catalog>']
    for cid, info in COMMANDERS.items():
        prefix = _upgrade_prefix(cid)
        caster = _caster_type(cid)
        damage_effects = _damage_effect_ids(cid)
        abils = [_ab_id(ab) for ab in info["abilities"]]

        def damage_upgrade(uid: str, amount: int, max_level: int = 1):
            lines.append('  <CUpgrade id="%s">' % uid)
            lines.append('    <MaxLevel value="%d"/>' % max_level)
            for effect in damage_effects:
                lines.append('    <EffectArray Reference="Effect,%s,Amount" '
                             'Value="%d"/>' % (effect, amount))
            lines.append('  </CUpgrade>')

        def cooldown_upgrade(uid: str, seconds: int, max_level: int = 1):
            lines.append('  <CUpgrade id="%s">' % uid)
            lines.append('    <MaxLevel value="%d"/>' % max_level)
            for aid in abils:
                lines.append('    <EffectArray Operation="Subtract" '
                             'Reference="Abil,%s,Cost[0].Cooldown.TimeUse" '
                             'Value="%d"/>' % (aid, seconds))
            lines.append('  </CUpgrade>')

        def energy_upgrade(uid: str, amount: int, max_level: int):
            lines.append('  <CUpgrade id="%s">' % uid)
            lines.append('    <MaxLevel value="%d"/>' % max_level)
            lines.append('    <EffectArray Reference="Unit,%s,EnergyMax" '
                         'Value="%d"/>' % (caster, amount))
            lines.append('  </CUpgrade>')

        damage_upgrade(prefix + "Level", level_damage,
                       int(progression["max_level"]))
        damage_upgrade(prefix + "MasteryDamage", mastery_damage, 30)
        cooldown_upgrade(prefix + "MasteryCooldown", mastery_cd, 30)
        energy_upgrade(prefix + "MasteryResource", mastery_resource, 30)
        damage_upgrade(prefix + "PrestigeDamage", 200, 1)
        cooldown_upgrade(prefix + "PrestigeCooldown", 3, 1)
        energy_upgrade(prefix + "PrestigeResource", 50, 1)
        damage_upgrade(prefix + "Perk3", 50, 1)
        cooldown_upgrade(prefix + "Perk6", 1, 1)
        damage_upgrade(prefix + "Perk9", 75, 1)
        damage_upgrade(prefix + "Perk15", 100, 1)
    lines.append('</Catalog>')
    return "\n".join(lines)


def _xml_userdata(progression: dict) -> str:
    """指挥官成长定义进 UserData；脚本只按 UserType 遍历，不写死指挥官名。"""
    if not progression.get("enabled"):
        return '<?xml version="1.0" encoding="utf-8"?>\n<Catalog/>'
    lines = ['<?xml version="1.0" encoding="utf-8"?>', '<Catalog>',
             '  <CUser id="AgentCommanders">',
             '    <Fields Id="Name" Type="String"/>',
             '    <Fields Id="ResourceName" Type="String"/>',
             '    <Fields Id="Index" Type="Int"/>',
             '    <Fields Id="LevelUpgrade" Type="Upgrade"/>',
             '    <Fields Id="MasteryDamageUpgrade" Type="Upgrade"/>',
             '    <Fields Id="MasteryCooldownUpgrade" Type="Upgrade"/>',
             '    <Fields Id="MasteryResourceUpgrade" Type="Upgrade"/>',
             '    <Instances Id="[Default]"/>']
    for cid, info in COMMANDERS.items():
        prefix = _upgrade_prefix(cid)
        lines.append('    <Instances Id="%s">' % info["name"])
        lines.append('      <String String="%s"><Field Id="Name"/></String>'
                     % info["name"])
        lines.append('      <String String="%s"><Field Id="ResourceName"/>'
                     '</String>' % info["resource"])
        lines.append('      <Int Int="%d"><Field Id="Index"/></Int>' % cid)
        lines.append('      <Upgrade Upgrade="%sLevel">'
                     '<Field Id="LevelUpgrade"/></Upgrade>' % prefix)
        lines.append('      <Upgrade Upgrade="%sMasteryDamage">'
                     '<Field Id="MasteryDamageUpgrade"/></Upgrade>' % prefix)
        lines.append('      <Upgrade Upgrade="%sMasteryCooldown">'
                     '<Field Id="MasteryCooldownUpgrade"/></Upgrade>' % prefix)
        lines.append('      <Upgrade Upgrade="%sMasteryResource">'
                     '<Field Id="MasteryResourceUpgrade"/></Upgrade>' % prefix)
        lines.append('    </Instances>')
    lines.append('  </CUser>')

    lines.extend([
        '  <CUser id="AgentCommanderPerks">',
        '    <Fields Id="Commander" Type="User" UserType="AgentCommanders"/>',
        '    <Fields Id="Level" Type="Int"/>',
        '    <Fields Id="Upgrade" Type="Upgrade"/>',
        '    <Fields Id="ResourceBonus" Type="Int"/>',
        '    <Fields Id="Label" Type="String"/>',
        '    <Instances Id="[Default]"/>'])
    perk_labels = {3: "Artillery Cadence", 6: "Rapid Resupply",
                   9: "Siege Doctrine", 12: "War Chest",
                   15: "Imperial Decree"}
    for cid, info in COMMANDERS.items():
        prefix = _upgrade_prefix(cid)
        for level in PROGRESSION_TUNING["perk_levels"]:
            lines.append('    <Instances Id="%sPerk%d">'
                         % (info["name"], level))
            lines.append('      <User Type="AgentCommanders" Instance="%s">'
                         '<Field Id="Commander"/></User>' % info["name"])
            lines.append('      <Int Int="%d"><Field Id="Level"/></Int>'
                         % level)
            upgrade = _perk_upgrade_id(cid, level)
            if upgrade:
                lines.append('      <Upgrade Upgrade="%s">'
                             '<Field Id="Upgrade"/></Upgrade>' % upgrade)
            resource = 25 if level == 12 else 0
            lines.append('      <Int Int="%d"><Field Id="ResourceBonus"/>'
                         '</Int>' % resource)
            lines.append('      <String String="%s Lv%d">'
                         '<Field Id="Label"/></String>'
                         % (perk_labels[level], level))
            lines.append('    </Instances>')
    lines.append('  </CUser>')

    lines.extend([
        '  <CUser id="AgentCommanderMasteries">',
        '    <Fields Id="Commander" Type="User" UserType="AgentCommanders"/>',
        '    <Fields Id="Track" Type="Int"/>',
        '    <Fields Id="Upgrade" Type="Upgrade"/>',
        '    <Fields Id="MaxPoints" Type="Int"/>',
        '    <Fields Id="PerPoint" Type="Int"/>',
        '    <Fields Id="Label" Type="String"/>',
        '    <Instances Id="[Default]"/>'])
    tracks = (("Damage", 1, "Mastery Damage",
               PROGRESSION_TUNING["mastery_damage_per_point"]),
              ("Cooldown", 2, "Mastery Cooldown",
               PROGRESSION_TUNING["mastery_cooldown_per_point"]),
              ("Resource", 3, "Mastery Resource",
               PROGRESSION_TUNING["mastery_resource_per_point"]))
    for cid, info in COMMANDERS.items():
        prefix = _upgrade_prefix(cid)
        for suffix, track, label, per_point in tracks:
            lines.append('    <Instances Id="%sMastery%s">'
                         % (info["name"], suffix))
            lines.append('      <User Type="AgentCommanders" Instance="%s">'
                         '<Field Id="Commander"/></User>' % info["name"])
            lines.append('      <Int Int="%d"><Field Id="Track"/></Int>'
                         % track)
            lines.append('      <Upgrade Upgrade="%sMastery%s">'
                         '<Field Id="Upgrade"/></Upgrade>' % (prefix, suffix))
            lines.append('      <Int Int="30"><Field Id="MaxPoints"/></Int>')
            lines.append('      <Int Int="%d"><Field Id="PerPoint"/></Int>'
                         % per_point)
            lines.append('      <String String="%s">'
                         '<Field Id="Label"/></String>' % label)
            lines.append('    </Instances>')
    lines.append('  </CUser>')

    lines.extend([
        '  <CUser id="AgentCommanderPrestiges">',
        '    <Fields Id="Commander" Type="User" UserType="AgentCommanders"/>',
        '    <Fields Id="Index" Type="Int"/>',
        '    <Fields Id="Upgrade" Type="Upgrade"/>',
        '    <Fields Id="ResourceBonus" Type="Int"/>',
        '    <Fields Id="Name" Type="String"/>',
        '    <Instances Id="[Default]"/>'])
    prestige_info = ((1, "PrestigeDamage", 0, "Artillery Doctrine"),
                     (2, "PrestigeCooldown", 0, "Rapid Redeploy"),
                     (3, "PrestigeResource", 50, "War Chest"))
    for cid, info in COMMANDERS.items():
        prefix = _upgrade_prefix(cid)
        for index, suffix, bonus, name in prestige_info:
            lines.append('    <Instances Id="%sPrestige%d">'
                         % (info["name"], index))
            lines.append('      <User Type="AgentCommanders" Instance="%s">'
                         '<Field Id="Commander"/></User>' % info["name"])
            lines.append('      <Int Int="%d"><Field Id="Index"/></Int>'
                         % index)
            lines.append('      <Upgrade Upgrade="%s%s">'
                         '<Field Id="Upgrade"/></Upgrade>' % (prefix, suffix))
            lines.append('      <Int Int="%d"><Field Id="ResourceBonus"/>'
                         '</Int>' % bonus)
            lines.append('      <String String="%s">'
                         '<Field Id="Name"/></String>' % name)
            lines.append('    </Instances>')
    lines.append('  </CUser>')
    lines.append('</Catalog>')
    return "\n".join(lines)


def gamedata_operations(progression: dict | None = None) -> dict:
    """按指挥官生成 3 套 caster + 4 技能（12 Abil/Effect/Button）。

    成长开启时额外生成 UpgradeData + UserData；关闭时保持原样，旧图不漂移。
    """
    progression = progression or PROGRESSION_DEFAULTS
    includes = ('<Includes>'
                '<Catalog path="GameData/UnitData.xml"/>'
                '<Catalog path="GameData/AbilData.xml"/>'
                '<Catalog path="GameData/EffectData.xml"/>'
                '<Catalog path="GameData/ButtonData.xml"/>'
                '<Catalog path="GameData/ActorData.xml"/>')
    operations = [
        {"op": "replace", "member": r"Base.SC2Data\GameData\UnitData.xml",
         "text": _xml_units()},
        {"op": "replace", "member": r"Base.SC2Data\GameData\AbilData.xml",
         "text": _xml_abils()},
        {"op": "add", "member": r"Base.SC2Data\GameData\EffectData.xml",
         "text": _xml_effects()},
        {"op": "replace", "member": r"Base.SC2Data\GameData\ButtonData.xml",
         "text": _xml_buttons()},
        {"op": "add", "member": r"Base.SC2Data\GameData\ActorData.xml",
         "text": _xml_actors()},
    ]
    if progression.get("enabled"):
        includes += ('<Catalog path="GameData/UpgradeData.xml"/>'
                     '<Catalog path="GameData/UserData.xml"/>')
        operations.append(
            {"op": "add", "member": r"Base.SC2Data\GameData\UpgradeData.xml",
             "text": _xml_upgrades(progression)})
        operations.append(
            {"op": "add", "member": r"Base.SC2Data\GameData\UserData.xml",
             "text": _xml_userdata(progression)})
    includes += '</Includes>'
    operations.append(
        {"op": "add", "member": r"Base.SC2Data\GameData.xml", "text": includes})
    return {"operations": operations}



SCRIPT = r'''include "TriggerLibs/NativeLib"

const int CC_PLAYER = 1;
const int CC_ALLY = 2;
const int CC_ENEMY = 3;
const int CC_PLAYER_X = 40;
const int CC_PLAYER_Y = 40;
const int CC_ALLY_X = 40;
const int CC_ALLY_Y = 88;
const int CC_ENEMY_X = 120;
const int CC_ENEMY_Y = 64;
const int CC_MID_X = 72;
const int CC_MID_Y = 64;
const int CC_PLAYER_CORE_HP = @@PLAYER_CORE_HP@@;
const int CC_ALLY_CORE_HP = @@ALLY_CORE_HP@@;
const int CC_ENEMY_CORE_HP = @@ENEMY_CORE_HP@@;
const int CC_TRAIN_TARGET = 2;
const int CC_TRAIN_ESCAPE = 2;
const int CC_FAST_TARGET = 1;
const int CC_TERMINUS_X = 26;
const int CC_TERMINUS_Y = 64;
const int CC_PROG_ENABLED = @@PROG_ENABLED@@;
const int CC_PROG_MAX_LEVEL = @@PROG_MAX_LEVEL@@;
const int CC_PROG_LEVEL_SECONDS = @@PROG_LEVEL_SECONDS@@;
const int CC_PROG_MASTERY_DAMAGE = @@PROG_MASTERY_DAMAGE@@;
const int CC_PROG_MASTERY_COOLDOWN = @@PROG_MASTERY_COOLDOWN@@;
const int CC_PROG_MASTERY_RESOURCE = @@PROG_MASTERY_RESOURCE@@;
const int CC_PROG_PRESTIGE = @@PROG_PRESTIGE@@;
const int CC_PROG_MASTERY_CD_PER_POINT = 1;
const int CC_PROG_MASTERY_RESOURCE_PER_POINT = 5;

unit gv_playerCore;
unit gv_allyCore;
unit gv_enemyCore;
unit gv_caster;
unit gv_boss;
unit gv_train;
unit gv_fastTrain;
unitgroup gv_bossUnits;
int gv_mission;
int gv_phase;
int gv_trainsDestroyed;
int gv_trainsEscaped;
int gv_trainsSpawned;
int gv_fastSpawned;
int gv_fastDestroyed;
int gv_fastEscaped;
int gv_bonusDone;
int gv_narrativeStep;
int gv_commander;
int gv_commanderPicked;
int gv_difficulty;
int gv_difficultyPicked;
int gv_started;
int gv_mandate;
int gv_mandateSpent;
int gv_wave;
int gv_kills;
int gv_bossKills;
int gv_bossSpawned;
int gv_playerSpawns;
int gv_allySpawns;
int gv_enemySpawns;
int gv_calldownCasts;
int gv_strikeCasts;
int gv_summonCasts;
int gv_nukeCasts;
int gv_bunkerCasts;
int gv_playerCoreHp;
int gv_allyCoreHp;
int gv_enemyCoreHp;
int gv_strikeCd;
int gv_summonCd;
int gv_nukeCd;
int gv_bunkerCd;
int gv_tick;
int gv_status;
int gv_resourceMax;
int gv_resourceRegen;
string[16] gv_kitAbil;
string[16] gv_kitName;
int[16] gv_kitCost;
int[16] gv_kitCd;
int[4] gv_kitStart;
int[4] gv_kitMax;
int[4] gv_kitRegen;
string[4] gv_cmdName;
string[4] gv_resName;
string[4] gv_casterName;
string[4] gv_cmdBlurb;
string[4] gv_cmdPortrait;
string[4] gv_cmdUnits;
string[4] gv_unitT0;
string[4] gv_unitT1;
string[4] gv_unitT2;
string gv_lastNarrative;
int gv_board;
int gv_cmdDlg;
int gv_diffDlg;
int gv_powerDlg;
int gv_briefDlg;
int gv_briefTicks;
int gv_transDlg;
int gv_transLabel;
int gv_transTicks;
int gv_selDlg;
int gv_selInfo;
int gv_selKit;
int gv_selStatus;
int gv_selPick;
int gv_selDiffPick;
int gv_selectScreen;
int gv_selectDismissed;
int gv_commanderLevel;
int gv_perksApplied;
int gv_masteryPoints;
int gv_masteryDamagePoints;
int gv_masteryCooldownPoints;
int gv_masteryResourcePoints;
int gv_prestige;
int gv_progNextTick;
int gv_btnSelReady;
int[4] gv_btnSel;
int[3] gv_btnSelDiff;
int[3] gv_btnCmd;
int[3] gv_btnDiff;
int[3] gv_btnPower;
int[3] gv_btnBrief;
trigger gt_tick;
trigger gt_spawn;
trigger gt_wave;
trigger gt_boss;
trigger gt_train;
trigger gt_death;
trigger gt_handler;

string ccCommanderName(int c)
{
    return gv_cmdName[c - 1];
}

string ccResourceName(int c)
{
    return gv_resName[c - 1];
}

string ccStrikeName(int c)
{
    return gv_kitName[(c - 1) * 4 + 0];
}

string ccSummonName(int c)
{
    return gv_kitName[(c - 1) * 4 + 1];
}

string ccNukeName(int c)
{
    return gv_kitName[(c - 1) * 4 + 2];
}

string ccBunkerName(int c)
{
    return gv_kitName[(c - 1) * 4 + 3];
}

int ccKitIdx(int slot)
{
    return (gv_commander - 1) * 4 + slot;
}

string ccKitAbil(int slot)
{
    return gv_kitAbil[ccKitIdx(slot)];
}

int ccKitCost(int slot)
{
    return gv_kitCost[ccKitIdx(slot)];
}

int ccKitCd(int slot)
{
    return gv_kitCd[ccKitIdx(slot)];
}

string ccCasterType()
{
    return gv_casterName[gv_commander - 1];
}

string ccProgCommander()
{
    int i;
    string inst;
    if (UserDataInstanceCount("AgentCommanders") <= 0) { return ""; }
    i = 1;
    while (i <= UserDataInstanceCount("AgentCommanders")) {
        inst = UserDataInstance("AgentCommanders", i);
        if (UserDataGetInt("AgentCommanders", inst, "Index", 1) == gv_commander) {
            return inst;
        }
        i += 1;
    }
    return "";
}

string ccProgField(string field)
{
    string c;
    c = ccProgCommander();
    if (c == "") { return ""; }
    return UserDataGetString("AgentCommanders", c, field, 1);
}

string ccProgUpgrade(string field)
{
    string c;
    c = ccProgCommander();
    if (c == "") { return ""; }
    return UserDataGetUpgrade("AgentCommanders", c, field, 1);
}

void ccProgApplyUpgrade(string id, int levels)
{
    if (id == "") { return; }
    if (levels <= 0) { return; }
    TechTreeUpgradeAddLevel(CC_PLAYER, id, levels);
}

void ccProgReduceCooldowns(int amount)
{
    int i;
    if (amount <= 0) { return; }
    for (i = 0; i < 4; i += 1) {
        gv_kitCd[(gv_commander - 1) * 4 + i] -= amount;
        if (gv_kitCd[(gv_commander - 1) * 4 + i] < 0) {
            gv_kitCd[(gv_commander - 1) * 4 + i] = 0;
        }
    }
}

void ccProgApplyMasteries()
{
    int i;
    int track;
    string inst;
    string upgrade;
    if (CC_PROG_ENABLED == 0) { return; }
    gv_masteryDamagePoints = CC_PROG_MASTERY_DAMAGE;
    gv_masteryCooldownPoints = CC_PROG_MASTERY_COOLDOWN;
    gv_masteryResourcePoints = CC_PROG_MASTERY_RESOURCE;
    i = 1;
    while (i <= UserDataInstanceCount("AgentCommanderMasteries")) {
        inst = UserDataInstance("AgentCommanderMasteries", i);
        if (UserDataGetUserInstance("AgentCommanderMasteries", inst,
                                    "Commander", 1) == ccProgCommander()) {
            track = UserDataGetInt("AgentCommanderMasteries", inst,
                                   "Track", 1);
            upgrade = UserDataGetUpgrade("AgentCommanderMasteries", inst,
                                         "Upgrade", 1);
            if (track == 1) {
                ccProgApplyUpgrade(upgrade, gv_masteryDamagePoints);
            }
            else if (track == 2) {
                ccProgApplyUpgrade(upgrade, gv_masteryCooldownPoints);
            }
            else if (track == 3) {
                ccProgApplyUpgrade(upgrade, gv_masteryResourcePoints);
            }
        }
        i += 1;
    }
    ccProgReduceCooldowns(gv_masteryCooldownPoints
                          * CC_PROG_MASTERY_CD_PER_POINT);
    gv_resourceMax += gv_masteryResourcePoints
                      * CC_PROG_MASTERY_RESOURCE_PER_POINT;
    gv_masteryPoints = gv_masteryDamagePoints
                       + gv_masteryCooldownPoints
                       + gv_masteryResourcePoints;
}

void ccProgApplyPrestige()
{
    int i;
    int index;
    string inst;
    string upgrade;
    if (CC_PROG_ENABLED == 0 || CC_PROG_PRESTIGE <= 0) { return; }
    i = 1;
    while (i <= UserDataInstanceCount("AgentCommanderPrestiges")) {
        inst = UserDataInstance("AgentCommanderPrestiges", i);
        if (UserDataGetUserInstance("AgentCommanderPrestiges", inst,
                                    "Commander", 1) == ccProgCommander()) {
            index = UserDataGetInt("AgentCommanderPrestiges", inst,
                                   "Index", 1);
            if (index == CC_PROG_PRESTIGE) {
                upgrade = UserDataGetUpgrade("AgentCommanderPrestiges", inst,
                                             "Upgrade", 1);
                ccProgApplyUpgrade(upgrade, 1);
                gv_resourceMax += UserDataGetInt(
                    "AgentCommanderPrestiges", inst, "ResourceBonus", 1);
                if (index == 2) { ccProgReduceCooldowns(3); }
                gv_prestige = index;
                TextTagCreate(StringToText("PRESTIGE ")
                              + StringToText(UserDataGetString(
                                  "AgentCommanderPrestiges", inst,
                                  "Name", 1)),
                              20, Point(IntToFixed(CC_PLAYER_X + 3),
                                        IntToFixed(CC_PLAYER_Y + 3)),
                              3.0, true, false,
                              PlayerGroupSingle(CC_PLAYER));
            }
        }
        i += 1;
    }
}

void ccProgApplyPerks()
{
    int i;
    int level;
    string inst;
    string upgrade;
    if (CC_PROG_ENABLED == 0) { return; }
    i = 1;
    while (i <= UserDataInstanceCount("AgentCommanderPerks")) {
        inst = UserDataInstance("AgentCommanderPerks", i);
        if (UserDataGetUserInstance("AgentCommanderPerks", inst,
                                    "Commander", 1) == ccProgCommander()) {
            level = UserDataGetInt("AgentCommanderPerks", inst, "Level", 1);
            if (level == gv_commanderLevel) {
                upgrade = UserDataGetUpgrade("AgentCommanderPerks", inst,
                                             "Upgrade", 1);
                ccProgApplyUpgrade(upgrade, 1);
                gv_resourceMax += UserDataGetInt(
                    "AgentCommanderPerks", inst, "ResourceBonus", 1);
                gv_perksApplied += 1;
                TextTagCreate(StringToText("LEVEL ")
                              + IntToText(gv_commanderLevel)
                              + StringToText(": ")
                              + StringToText(UserDataGetString(
                                  "AgentCommanderPerks", inst, "Label", 1)),
                              20, Point(IntToFixed(CC_PLAYER_X + 3),
                                        IntToFixed(CC_PLAYER_Y + 3)),
                              3.0, true, false,
                              PlayerGroupSingle(CC_PLAYER));
            }
        }
        i += 1;
    }
}

void ccProgApply()
{
    if (CC_PROG_ENABLED == 0) { return; }
    if (ccProgCommander() == "") { return; }
    gv_commanderLevel = 1;
    ccProgApplyUpgrade(ccProgUpgrade("LevelUpgrade"), 1);
    ccProgApplyMasteries();
    ccProgApplyPrestige();
    gv_progNextTick = gv_tick + CC_PROG_LEVEL_SECONDS;
}

void ccProgTick()
{
    if (CC_PROG_ENABLED == 0 || gv_started == 0) { return; }
    if (gv_commanderLevel >= CC_PROG_MAX_LEVEL) { return; }
    if (gv_tick < gv_progNextTick) { return; }
    gv_progNextTick = gv_tick + CC_PROG_LEVEL_SECONDS;
    gv_commanderLevel += 1;
    ccProgApplyUpgrade(ccProgUpgrade("LevelUpgrade"), 1);
    ccProgApplyPerks();
}

string ccCommanderBlurb(int c)
{
    if (c == 2) {
        return "Mecha Swarm sustained by Egonergy and Stetellite uplinks. "
             + "Gary leads from the front.";
    }
    if (c == 3) {
        return "Outlaw crew with Gear-funded ordnance and orbital support. "
             + "Few but deadly.";
    }
    return "Royal Guard armor backed by Imperial Mandate artillery. "
         + "Elite infantry and calldowns.";
}

string ccCommanderPortrait(int c)
{
    if (c == 2) { return "Assets\\Textures\\btn-unit-zerg-hydralisk.dds"; }
    if (c == 3) { return "Assets\\Textures\\btn-unit-terran-reaper.dds"; }
    return "Assets\\Textures\\btn-unit-terran-marine.dds";
}

string ccCommanderUnits(int c)
{
    if (c == 2) { return "Units: Zergling / Hydralisk / Ultralisk"; }
    if (c == 3) { return "Units: Reaper / Marauder / Thor"; }
    return "Units: Marine / Marauder / Thor";
}

string ccKitSummary(int c)
{
    string s;
    string tag;
    int i;
    s = "";
    tag = gv_resName[c - 1];
    for (i = 0; i < 4; i += 1) {
        if (i > 0) { s = s + "   |   "; }
        s = s + gv_kitName[(c - 1) * 4 + i]
          + " [" + IntToString(gv_kitCost[(c - 1) * 4 + i]) + " " + tag + "]";
    }
    return s;
}

string ccDifficultyName(int d)
{
    if (d == 1) { return "Casual"; }
    if (d == 3) { return "Brutal"; }
    return "Normal";
}

string ccUnitType(int commander, int tier)
{
    if (tier >= 2) { return gv_unitT2[commander - 1]; }
    if (tier == 1) { return gv_unitT1[commander - 1]; }
    return gv_unitT0[commander - 1];
}

int ccAllyCommander()
{
    if (gv_commander == 2) { return 1; }
    return 2;
}

int ccTier()
{
    if (gv_tick >= 70) { return 2; }
    if (gv_tick >= 30) { return 1; }
    return 0;
}

fixed ccScale()
{
    if (gv_difficulty == 1) { return 0.75; }
    if (gv_difficulty == 3) { return 1.35; }
    return 1.0;
}

int ccWaveCount()
{
    if (gv_difficulty == 1) { return 4; }
    if (gv_difficulty == 3) { return 7; }
    return 5;
}

string ccMissionTitle()
{
    return "Oblivion Express";
}

void ccNarrate(string line, int step)
{
    gv_narrativeStep = step;
    gv_lastNarrative = line;
    if (gv_transDlg != 0) {
        libNtve_gf_SetDialogItemText(gv_transLabel, StringToText("TRANSMISSION: ") + StringToText(line),
            PlayerGroupSingle(CC_PLAYER));
        DialogSetVisible(gv_transDlg, PlayerGroupSingle(CC_PLAYER), true);
        gv_transTicks = 8;
    }
    SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), CC_PLAYER,
                       PlayerGroupSingle(CC_PLAYER), 80.0, 0.0);
}

void ccUpdateHud()
{
    BoardItemSetText(gv_board, 1, 1, StringToText("Mission"));
    BoardItemSetText(gv_board, 2, 1, StringToText(ccMissionTitle()));
    BoardItemSetText(gv_board, 1, 2, StringToText("Commander"));
    BoardItemSetText(gv_board, 2, 2, StringToText(ccCommanderName(gv_commander)));
    BoardItemSetText(gv_board, 1, 3, StringToText("Difficulty"));
    if (gv_difficulty == 1) {
        BoardItemSetText(gv_board, 2, 3, StringToText("Casual"));
    }
    else if (gv_difficulty == 3) {
        BoardItemSetText(gv_board, 2, 3, StringToText("Brutal"));
    }
    else {
        BoardItemSetText(gv_board, 2, 3, StringToText("Normal"));
    }
    BoardItemSetText(gv_board, 1, 4, StringToText("Main: Trains"));
    BoardItemSetText(gv_board, 2, 4, IntToText(gv_trainsDestroyed)
                     + StringToText("/") + IntToText(CC_TRAIN_TARGET)
                     + StringToText(" escaped ") + IntToText(gv_trainsEscaped)
                     + StringToText("/") + IntToText(CC_TRAIN_ESCAPE));
    BoardItemSetText(gv_board, 1, 5, StringToText("Phase"));
    if (gv_phase == 2) {
        BoardItemSetText(gv_board, 2, 5, StringToText("2: Assault Amon"));
    }
    else {
        BoardItemSetText(gv_board, 2, 5, StringToText("1: Intercept trains"));
    }
    BoardItemSetText(gv_board, 1, 6, StringToText("Bonus: Fast Train"));
    if (gv_bonusDone == 1) {
        BoardItemSetText(gv_board, 2, 6, StringToText("COMPLETE"));
    }
    else if (gv_fastEscaped == 1) {
        BoardItemSetText(gv_board, 2, 6, StringToText("FAILED"));
    }
    else {
        BoardItemSetText(gv_board, 2, 6, StringToText("PENDING"));
    }
    BoardItemSetText(gv_board, 1, 7, StringToText(ccResourceName(gv_commander)));
    BoardItemSetText(gv_board, 2, 7, IntToText(gv_mandate)
                     + StringToText("/") + IntToText(gv_resourceMax));
    BoardItemSetText(gv_board, 1, 8, StringToText("Wave"));
    BoardItemSetText(gv_board, 2, 8, IntToText(gv_wave));
    BoardItemSetText(gv_board, 1, 9, StringToText("Kills"));
    BoardItemSetText(gv_board, 2, 9, IntToText(gv_kills));
    BoardItemSetText(gv_board, 1, 10, StringToText("Boss Kills"));
    BoardItemSetText(gv_board, 2, 10, IntToText(gv_bossKills));
    BoardItemSetText(gv_board, 1, 11, StringToText("Player Core"));
    BoardItemSetText(gv_board, 2, 11, IntToText(gv_playerCoreHp));
    BoardItemSetText(gv_board, 1, 12, StringToText("Ally Core"));
    BoardItemSetText(gv_board, 2, 12, IntToText(gv_allyCoreHp));
    BoardItemSetText(gv_board, 1, 13, StringToText("Amon Core"));
    BoardItemSetText(gv_board, 2, 13, IntToText(gv_enemyCoreHp));
    BoardItemSetText(gv_board, 1, 14, StringToText("Calldowns"));
    BoardItemSetText(gv_board, 2, 14, IntToText(gv_calldownCasts)
                     + StringToText(" (S") + IntToText(gv_strikeCasts)
                     + StringToText(" D") + IntToText(gv_summonCasts)
                     + StringToText(" N") + IntToText(gv_nukeCasts)
                     + StringToText(" B") + IntToText(gv_bunkerCasts)
                     + StringToText(")"));
    BoardItemSetText(gv_board, 1, 15, StringToText("Cooldowns"));
    BoardItemSetText(gv_board, 2, 15, IntToText(gv_strikeCd)
                     + StringToText("/") + IntToText(gv_summonCd)
                     + StringToText("/") + IntToText(gv_nukeCd)
                     + StringToText("/") + IntToText(gv_bunkerCd));
    BoardItemSetText(gv_board, 1, 16, StringToText("Last"));
    BoardItemSetText(gv_board, 2, 16, StringToText(gv_lastNarrative));
    BoardItemSetText(gv_board, 1, 17, StringToText("Status"));
    if (gv_status == 1) {
        BoardItemSetText(gv_board, 2, 17, StringToText("VICTORY"));
    }
    else if (gv_status == 2) {
        BoardItemSetText(gv_board, 2, 17, StringToText("DEFEAT"));
    }
    else {
        BoardItemSetText(gv_board, 2, 17, StringToText("LIVE ")
                         + IntToText(gv_tick) + StringToText("s"));
    }
    BoardItemSetText(gv_board, 1, 18, StringToText("Level"));
    BoardItemSetText(gv_board, 2, 18, IntToText(gv_commanderLevel)
                     + StringToText("/") + IntToText(CC_PROG_MAX_LEVEL));
    BoardItemSetText(gv_board, 1, 19, StringToText("Perks"));
    BoardItemSetText(gv_board, 2, 19, IntToText(gv_perksApplied));
    BoardItemSetText(gv_board, 1, 20, StringToText("Mastery/Prestige"));
    BoardItemSetText(gv_board, 2, 20, IntToText(gv_masteryPoints)
                     + StringToText(" pts / P")
                     + IntToText(gv_prestige));
}

void ccUpdatePowerButtons()
{
    if (gv_powerDlg == 0) { return; }
    DialogSetTitle(gv_powerDlg, StringToText(ccCommanderName(gv_commander))
                   + StringToText(" | ") + StringToText(ccResourceName(gv_commander))
                   + StringToText(" ") + IntToText(gv_mandate));
    libNtve_gf_SetDialogItemText(gv_btnPower[0],
        StringToText(ccStrikeName(gv_commander)) + StringToText(" ")
        + IntToText(gv_kitCost[ccKitIdx(0)]),
        PlayerGroupSingle(CC_PLAYER));
    libNtve_gf_SetDialogItemText(gv_btnPower[1],
        StringToText(ccSummonName(gv_commander)) + StringToText(" ")
        + IntToText(gv_kitCost[ccKitIdx(1)]),
        PlayerGroupSingle(CC_PLAYER));
    libNtve_gf_SetDialogItemText(gv_btnPower[2],
        StringToText(ccNukeName(gv_commander)) + StringToText(" ")
        + IntToText(gv_kitCost[ccKitIdx(2)]),
        PlayerGroupSingle(CC_PLAYER));
}

void ccSave()
{
    bank b;
    b = BankLoad("@@BANK@@", 1);
    BankValueSetFromInt(b, "game", "mission", gv_mission);
    BankValueSetFromInt(b, "game", "phase", gv_phase);
    BankValueSetFromInt(b, "game", "trainsSpawned", gv_trainsSpawned);
    BankValueSetFromInt(b, "game", "trainsDestroyed", gv_trainsDestroyed);
    BankValueSetFromInt(b, "game", "trainsEscaped", gv_trainsEscaped);
    BankValueSetFromInt(b, "game", "fastSpawned", gv_fastSpawned);
    BankValueSetFromInt(b, "game", "fastDestroyed", gv_fastDestroyed);
    BankValueSetFromInt(b, "game", "fastEscaped", gv_fastEscaped);
    BankValueSetFromInt(b, "game", "bonusDone", gv_bonusDone);
    BankValueSetFromInt(b, "game", "narrativeStep", gv_narrativeStep);
    BankValueSetFromInt(b, "game", "commander", gv_commander);
    BankValueSetFromInt(b, "game", "commanderPicked", gv_commanderPicked);
    BankValueSetFromInt(b, "game", "difficulty", gv_difficulty);
    BankValueSetFromInt(b, "game", "difficultyPicked", gv_difficultyPicked);
    BankValueSetFromInt(b, "game", "mandate", gv_mandate);
    BankValueSetFromInt(b, "game", "mandateSpent", gv_mandateSpent);
    BankValueSetFromInt(b, "game", "resourceMax", gv_resourceMax);
    BankValueSetFromInt(b, "game", "resourceRegen", gv_resourceRegen);
    BankValueSetFromInt(b, "game", "kitSlots", 4);
    BankValueSetFromInt(b, "game", "kitProbe", gv_kitCost[0]);
    BankValueSetFromInt(b, "game", "selectScreen", gv_selectScreen);
    BankValueSetFromInt(b, "game", "selectDismissed", gv_selectDismissed);
    BankValueSetFromInt(b, "game", "progression", CC_PROG_ENABLED);
    BankValueSetFromInt(b, "game", "commanderLevel", gv_commanderLevel);
    BankValueSetFromInt(b, "game", "maxCommanderLevel", CC_PROG_MAX_LEVEL);
    BankValueSetFromInt(b, "game", "perksApplied", gv_perksApplied);
    BankValueSetFromInt(b, "game", "masteryPoints", gv_masteryPoints);
    BankValueSetFromInt(b, "game", "masteryDamagePoints",
                        gv_masteryDamagePoints);
    BankValueSetFromInt(b, "game", "masteryCooldownPoints",
                        gv_masteryCooldownPoints);
    BankValueSetFromInt(b, "game", "masteryResourcePoints",
                        gv_masteryResourcePoints);
    BankValueSetFromInt(b, "game", "prestigeActive", gv_prestige);
    BankValueSetFromInt(b, "game", "prestigeChoice", CC_PROG_PRESTIGE);
    if (CC_PROG_ENABLED == 1 && ccProgCommander() != "") {
        BankValueSetFromInt(b, "game", "levelUpgradeActual",
            TechTreeUpgradeCount(CC_PLAYER,
                                 ccProgUpgrade("LevelUpgrade"),
                                 c_techCountCompleteOnly));
        BankValueSetFromInt(b, "game", "masteryDamageActual",
            TechTreeUpgradeCount(CC_PLAYER,
                                 ccProgUpgrade("MasteryDamageUpgrade"),
                                 c_techCountCompleteOnly));
        BankValueSetFromInt(b, "game", "masteryCooldownActual",
            TechTreeUpgradeCount(CC_PLAYER,
                                 ccProgUpgrade("MasteryCooldownUpgrade"),
                                 c_techCountCompleteOnly));
        BankValueSetFromInt(b, "game", "masteryResourceActual",
            TechTreeUpgradeCount(CC_PLAYER,
                                 ccProgUpgrade("MasteryResourceUpgrade"),
                                 c_techCountCompleteOnly));
    }
    BankValueSetFromInt(b, "game", "caster", 0);
    if (gv_caster != null) { BankValueSetFromInt(b, "game", "caster", 1); }
    BankValueSetFromInt(b, "game", "wave", gv_wave);
    BankValueSetFromInt(b, "game", "kills", gv_kills);
    BankValueSetFromInt(b, "game", "bossKills", gv_bossKills);
    BankValueSetFromInt(b, "game", "bossSpawned", gv_bossSpawned);
    BankValueSetFromInt(b, "game", "playerSpawns", gv_playerSpawns);
    BankValueSetFromInt(b, "game", "allySpawns", gv_allySpawns);
    BankValueSetFromInt(b, "game", "enemySpawns", gv_enemySpawns);
    BankValueSetFromInt(b, "game", "calldownCasts", gv_calldownCasts);
    BankValueSetFromInt(b, "game", "strikeCasts", gv_strikeCasts);
    BankValueSetFromInt(b, "game", "summonCasts", gv_summonCasts);
    BankValueSetFromInt(b, "game", "nukeCasts", gv_nukeCasts);
    BankValueSetFromInt(b, "game", "bunkerCasts", gv_bunkerCasts);
    BankValueSetFromInt(b, "game", "playerCoreHp", gv_playerCoreHp);
    BankValueSetFromInt(b, "game", "allyCoreHp", gv_allyCoreHp);
    BankValueSetFromInt(b, "game", "enemyCoreHp", gv_enemyCoreHp);
    BankValueSetFromInt(b, "game", "status", gv_status);
    BankValueSetFromInt(b, "game", "tick", gv_tick);
    BankSave(b);
    ccUpdateHud();
    ccUpdatePowerButtons();
}

void ccSetCoreHp(unit u, int hp)
{
    if (u == null) { return; }
    UnitSetPropertyFixed(u, c_unitPropLifeMax, IntToFixed(hp));
    UnitSetPropertyFixed(u, c_unitPropLife, IntToFixed(hp));
}

void ccOrderAttack(unit u, unit target)
{
    if (u == null || target == null) { return; }
    if (UnitIsAlive(u) && UnitIsAlive(target)) {
        UnitIssueOrder(u, OrderTargetingUnit(AbilityCommand("attack", 0), target),
                       c_orderQueueReplace);
    }
}

void ccSpawnSquad(int player, int commander, int tier, int count, unit target)
{
    unitgroup ug;
    unit u;
    int i;
    int n;
    int x;
    int y;
    unit actual;
    actual = target;
    if (gv_train != null && UnitIsAlive(gv_train)) { actual = gv_train; }
    else if (gv_fastTrain != null && UnitIsAlive(gv_fastTrain)) { actual = gv_fastTrain; }
    else if (gv_boss != null && UnitIsAlive(gv_boss)) { actual = gv_boss; }
    if (player == CC_PLAYER) { x = CC_PLAYER_X + 6; y = CC_PLAYER_Y; }
    else { x = CC_ALLY_X + 6; y = CC_ALLY_Y; }
    ug = UnitCreate(count, ccUnitType(commander, tier), c_unitCreateIgnorePlacement,
                    player, Point(IntToFixed(x), IntToFixed(y)), 0.0);
    n = UnitGroupCount(ug, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(ug, i);
        ccOrderAttack(u, actual);
    }
}

bool ccSpawnTimer(bool testConds, bool runActions)
{
    int tier;
    if (!runActions) { return true; }
    if (gv_started == 0) { return true; }
    tier = ccTier();
    ccSpawnSquad(CC_PLAYER, gv_commander, tier, 4, gv_enemyCore);
    ccSpawnSquad(CC_ALLY, ccAllyCommander(), tier, 3, gv_enemyCore);
    gv_playerSpawns += 4;
    gv_allySpawns += 3;
    return true;
}

bool ccWaveTimer(bool testConds, bool runActions)
{
    unitgroup ug;
    unit u;
    unit target;
    int i;
    int n;
    int count;
    if (!runActions) { return true; }
    if (gv_started == 0) { return true; }
    gv_wave += 1;
    count = ccWaveCount();
    target = gv_playerCore;
    if (gv_wave % 2 == 0) { target = gv_allyCore; }
    ug = UnitCreate(count, "Zergling", c_unitCreateIgnorePlacement, CC_ENEMY,
                    Point(IntToFixed(CC_ENEMY_X - 6), IntToFixed(CC_ENEMY_Y)), 0.0);
    n = UnitGroupCount(ug, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(ug, i);
        ccOrderAttack(u, target);
    }
    gv_enemySpawns += count;
    return true;
}

void ccSpawnBoss()
{
    unitgroup ug;
    int hp;
    if (gv_started == 0 || gv_phase < 2) { return; }
    if (gv_boss != null && UnitIsAlive(gv_boss)) { return; }
    hp = 1200 + gv_wave * 100;
    hp = FixedToInt(IntToFixed(hp) * ccScale());
    ug = UnitCreate(1, "Ultralisk", c_unitCreateIgnorePlacement, CC_ENEMY,
                    Point(IntToFixed(CC_ENEMY_X - 8), IntToFixed(CC_ENEMY_Y)), 0.0);
    gv_boss = UnitGroupUnit(ug, 1);
    if (gv_boss != null) {
        ccSetCoreHp(gv_boss, hp);
        UnitBehaviorAdd(gv_boss, "Invulnerable", gv_boss, 0);
        ccOrderAttack(gv_boss, gv_playerCore);
        UnitGroupAdd(gv_bossUnits, gv_boss);
        gv_bossSpawned += 1;
        TextTagCreate(StringToText("HYBRID BOSS"), 24, UnitGetPosition(gv_boss),
                      3.0, true, false, PlayerGroupSingle(CC_PLAYER));
        SoundPlayForPlayer(SoundLink("Alert_TerranCalldownLaunch", 0), CC_PLAYER,
                           PlayerGroupSingle(CC_PLAYER), 90.0, 0.0);
    }
}

bool ccBossTimer(bool testConds, bool runActions)
{
    if (!runActions) { return true; }
    ccSpawnBoss();
    return true;
}

bool ccTrainTimer(bool testConds, bool runActions)
{
    unitgroup ug;
    unit u;
    int hp;
    if (!runActions) { return true; }
    if (gv_started == 0 || gv_phase >= 2) { return true; }
    if (gv_train == null || !UnitIsAlive(gv_train)) {
        hp = 700 + gv_wave * 60;
        ug = UnitCreate(1, "Thor", c_unitCreateIgnorePlacement, CC_ENEMY,
                        Point(IntToFixed(CC_ENEMY_X - 8), IntToFixed(CC_ENEMY_Y)), 0.0);
        gv_train = UnitGroupUnit(ug, 1);
        if (gv_train != null) {
            ccSetCoreHp(gv_train, hp);
            UnitIssueOrder(gv_train,
                OrderTargetingPoint(AbilityCommand("move", 0),
                    Point(IntToFixed(CC_TERMINUS_X), IntToFixed(CC_TERMINUS_Y))),
                c_orderQueueReplace);
            gv_trainsSpawned += 1;
            ccNarrate("MOEBIUS TRAIN INBOUND", 2);
            SoundPlayForPlayer(SoundLink("Alert_TerranCalldownLaunch", 0), CC_PLAYER,
                               PlayerGroupSingle(CC_PLAYER), 90.0, 0.0);
        }
    }
    if (gv_fastSpawned == 0 && gv_tick >= 20) {
        ug = UnitCreate(1, "Thor", c_unitCreateIgnorePlacement, CC_ENEMY,
                        Point(IntToFixed(CC_ENEMY_X - 10), IntToFixed(CC_ENEMY_Y + 18)), 0.0);
        gv_fastTrain = UnitGroupUnit(ug, 1);
        if (gv_fastTrain != null) {
            ccSetCoreHp(gv_fastTrain, 700);
            UnitIssueOrder(gv_fastTrain,
                OrderTargetingPoint(AbilityCommand("move", 0),
                    Point(IntToFixed(CC_TERMINUS_X), IntToFixed(CC_TERMINUS_Y + 18))),
                c_orderQueueReplace);
            gv_fastSpawned = 1;
            ccNarrate("FAST TRAIN ON THE BOTTOM LINE", 3);
        }
    }
    return true;
}

void ccCheckTrains()
{
    fixed dx;
    fixed dy;
    fixed d2;
    if (gv_train != null && UnitIsAlive(gv_train)) {
        dx = PointGetX(UnitGetPosition(gv_train)) - IntToFixed(CC_TERMINUS_X);
        dy = PointGetY(UnitGetPosition(gv_train)) - IntToFixed(CC_TERMINUS_Y);
        d2 = dx * dx + dy * dy;
        if (d2 <= 9.0) {
            gv_train = null;
            gv_trainsEscaped += 1;
            ccNarrate("A TRAIN ESCAPED", 6);
            if (gv_trainsEscaped >= CC_TRAIN_ESCAPE && gv_status == 0) {
                gv_status = 2;
                ccNarrate("The trains broke through. The terminus is lost.", 6);
                GameOver(CC_PLAYER, c_gameOverDefeat, true, true);
            }
        }
    }
    if (gv_fastTrain != null && UnitIsAlive(gv_fastTrain)) {
        dx = PointGetX(UnitGetPosition(gv_fastTrain)) - IntToFixed(CC_TERMINUS_X);
        dy = PointGetY(UnitGetPosition(gv_fastTrain)) - IntToFixed(CC_TERMINUS_Y + 18);
        d2 = dx * dx + dy * dy;
        if (d2 <= 9.0) {
            gv_fastTrain = null;
            gv_fastEscaped = 1;
            ccNarrate("The fast train escaped. Bonus failed.", 6);
        }
    }
}

void ccCastStrike()
{
    unit target;
    if (gv_strikeCd > 0 || gv_mandate < ccKitCost(0)) { return; }
    target = gv_enemyCore;
    if (gv_boss != null && UnitIsAlive(gv_boss)) { target = gv_boss; }
    if (gv_fastTrain != null && UnitIsAlive(gv_fastTrain)) { target = gv_fastTrain; }
    if (gv_train != null && UnitIsAlive(gv_train)) { target = gv_train; }
    if (gv_caster == null || !UnitIsAlive(gv_caster) || target == null) { return; }
    if (UnitAbilityChargeInfo(gv_caster,
        AbilityCommand(ccKitAbil(0), 0),
        c_unitAbilChargeCountLeft) <= 0.0) { return; }
    UnitIssueOrder(gv_caster,
        OrderTargetingUnit(AbilityCommand(ccKitAbil(0), 0), target),
        c_orderQueueReplace);
    gv_mandate -= ccKitCost(0);
    gv_mandateSpent += ccKitCost(0);
    gv_strikeCd = ccKitCd(0);
    gv_calldownCasts += 1;
    gv_strikeCasts += 1;
    TextTagCreate(StringToText(ccStrikeName(gv_commander)), 22,
                  UnitGetPosition(gv_caster), 2.0, true, false,
                  PlayerGroupSingle(CC_PLAYER));
    SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), CC_PLAYER,
                       PlayerGroupSingle(CC_PLAYER), 80.0, 0.0);
    ccSave();
}

void ccCastSummon()
{
    unitgroup ug;
    unit u;
    int i;
    int n;
    if (gv_summonCd > 0 || gv_mandate < ccKitCost(1)) { return; }
    ug = UnitCreate(5, ccUnitType(gv_commander, 0), c_unitCreateIgnorePlacement,
                    CC_PLAYER, Point(IntToFixed(CC_MID_X), IntToFixed(CC_MID_Y)), 0.0);
    n = UnitGroupCount(ug, c_unitCountAll);
    for (i = 1; i <= n; i += 1) {
        u = UnitGroupUnit(ug, i);
        if (gv_train != null && UnitIsAlive(gv_train)) { ccOrderAttack(u, gv_train); }
        else if (gv_fastTrain != null && UnitIsAlive(gv_fastTrain)) { ccOrderAttack(u, gv_fastTrain); }
        else { ccOrderAttack(u, gv_enemyCore); }
    }
    gv_mandate -= ccKitCost(1);
    gv_mandateSpent += ccKitCost(1);
    gv_summonCd = ccKitCd(1);
    gv_calldownCasts += 1;
    gv_summonCasts += 1;
    TextTagCreate(StringToText(ccSummonName(gv_commander)), 22,
                  Point(IntToFixed(CC_MID_X), IntToFixed(CC_MID_Y)), 2.0,
                  true, false, PlayerGroupSingle(CC_PLAYER));
    SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), CC_PLAYER,
                       PlayerGroupSingle(CC_PLAYER), 80.0, 0.0);
    ccSave();
}

void ccCastNuke()
{
    unit target;
    if (gv_nukeCd > 0 || gv_mandate < ccKitCost(2)) { return; }
    target = gv_enemyCore;
    if (gv_boss != null && UnitIsAlive(gv_boss)) { target = gv_boss; }
    if (gv_fastTrain != null && UnitIsAlive(gv_fastTrain)) { target = gv_fastTrain; }
    if (gv_train != null && UnitIsAlive(gv_train)) { target = gv_train; }
    if (gv_caster == null || !UnitIsAlive(gv_caster) || target == null) { return; }
    if (UnitAbilityChargeInfo(gv_caster,
        AbilityCommand(ccKitAbil(2), 0),
        c_unitAbilChargeCountLeft) <= 0.0) { return; }
    UnitIssueOrder(gv_caster,
        OrderTargetingUnit(AbilityCommand(ccKitAbil(2), 0), target),
        c_orderQueueReplace);
    gv_mandate -= ccKitCost(2);
    gv_mandateSpent += ccKitCost(2);
    gv_nukeCd = ccKitCd(2);
    gv_calldownCasts += 1;
    gv_nukeCasts += 1;
    TextTagCreate(StringToText(ccNukeName(gv_commander)), 24,
                  UnitGetPosition(gv_caster), 2.5, true, false,
                  PlayerGroupSingle(CC_PLAYER));
    SoundPlayForPlayer(SoundLink("Alert_TerranCalldownLaunch", 0), CC_PLAYER,
                       PlayerGroupSingle(CC_PLAYER), 90.0, 0.0);
    ccSave();
}

void ccCastBunker()
{
    point p;
    if (gv_bunkerCd > 0 || gv_mandate < ccKitCost(3)) { return; }
    if (gv_caster == null || !UnitIsAlive(gv_caster)) { return; }
    if (UnitAbilityChargeInfo(gv_caster,
        AbilityCommand(ccKitAbil(3), 0),
        c_unitAbilChargeCountLeft) <= 0.0) { return; }
    p = Point(IntToFixed(CC_PLAYER_X + 6), IntToFixed(CC_PLAYER_Y + 6));
    UnitIssueOrder(gv_caster,
        OrderTargetingPoint(AbilityCommand(ccKitAbil(3), 0), p),
        c_orderQueueReplace);
    gv_mandate -= ccKitCost(3);
    gv_mandateSpent += ccKitCost(3);
    gv_bunkerCd = ccKitCd(3);
    gv_calldownCasts += 1;
    gv_bunkerCasts += 1;
    TextTagCreate(StringToText(ccBunkerName(gv_commander)), 22, p, 2.0,
                  true, false, PlayerGroupSingle(CC_PLAYER));
    SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), CC_PLAYER,
                       PlayerGroupSingle(CC_PLAYER), 80.0, 0.0);
    ccSave();
}

void ccAutoCast()
{
    if (gv_started == 0) { return; }
    if ((gv_train != null && UnitIsAlive(gv_train))
        || (gv_fastTrain != null && UnitIsAlive(gv_fastTrain))) {
        if (gv_strikeCd == 0 && gv_mandate >= ccKitCost(0)) {
            ccCastStrike();
            return;
        }
    }
    if (gv_phase >= 2 && gv_nukeCd == 0 && gv_mandate >= ccKitCost(2)) {
        ccCastNuke();
        return;
    }
    if (gv_phase >= 2 && gv_bunkerCasts < 1 && gv_bunkerCd == 0
        && gv_mandate >= ccKitCost(3)) {
        ccCastBunker();
        return;
    }
    if (gv_strikeCd == 0 && gv_mandate >= ccKitCost(0)) {
        ccCastStrike();
        return;
    }
    if (gv_summonCd == 0 && gv_mandate >= ccKitCost(1)) {
        ccCastSummon();
    }
}

void ccOpenNativeTopBar()
{
    int holder;
    int panel;
    int buttonHolder;
    int cmd;
    int cut;
    int i;
    int btn;
    int arrow;
    unitgroup ug;
    string panelTemplate;
    string cmdTemplate;
    string cutscenePath;
    string cutFilter;
    holder = c_invalidDialogControlId;
    panel = c_invalidDialogControlId;
    buttonHolder = c_invalidDialogControlId;
    cmd = c_invalidDialogControlId;
    cut = c_invalidDialogControlId;
    panelTemplate = "Coop_GlobalCastingTemplates/TerranCasterPanelTemplate";
    cmdTemplate = "Coop_GlobalCastingTemplates/TerranGlobalCommandPanelTemplate";
    cutscenePath = "Cutscenes\\UI_TerranCastingPanel.SC2Cutscene";
    cutFilter = "FourButtons";
    if (gv_commander == 2) {
        panelTemplate = "Coop_GlobalCastingTemplates/ZergCasterPanelTemplate";
        cmdTemplate = "Coop_GlobalCastingTemplates/ZergGlobalCommandPanelTemplate";
        cutscenePath = "Cutscenes\\UI_ZergCastingPanel.SC2Cutscene";
    }
    DialogControlHookupStandard(c_triggerControlTypePanel,
        "UIContainer/FullscreenUpperContainer");
    holder = DialogControlLastCreated();
    DialogControlCreateInPanelFromTemplate(holder, c_triggerControlTypePanel,
        panelTemplate);
    panel = DialogControlLastCreated();
    DialogControlHookup(panel, c_triggerControlTypeCutscene, "TerranCommandCutscene");
    cut = DialogControlLastCreated();
    DialogControlHookup(panel, c_triggerControlTypePanel, "ButtonHolder");
    buttonHolder = DialogControlLastCreated();
    DialogControlCreateInPanelFromTemplate(buttonHolder, c_triggerControlTypeCommandPanel,
        cmdTemplate);
    cmd = DialogControlLastCreated();
    for (i = 0; i < 4; i += 1) {
        DialogControlHookup(cmd, c_triggerControlTypeButton,
            "CommandButton0" + IntToString(i));
        btn = DialogControlLastCreated();
        DialogControlHookup(panel, c_triggerControlTypePanel,
            "AbilityArrow0" + IntToString(i + 1));
        arrow = DialogControlLastCreated();
        DialogControlSetPositionRelative(arrow, PlayerGroupSingle(CC_PLAYER),
            c_anchorTop, btn, c_anchorBottom, 0, 15);
    }
    DialogControlSetVisible(holder, PlayerGroupAll(), true);
    DialogControlSetVisible(panel, PlayerGroupAll(), true);
    DialogControlSetVisible(cmd, PlayerGroupAll(), true);
    if (cut != c_invalidDialogControlId) {
        libNtve_gf_SetDialogItemCutscene(cut, cutscenePath, PlayerGroupAll());
        CutsceneAddFilter(CutsceneGetTriggerControl(cut), cutFilter);
        CutsceneSetTime(CutsceneGetTriggerControl(cut), 0);
        CutscenePlay(CutsceneGetTriggerControl(cut));
        CutsceneGoToBookmark(CutsceneGetTriggerControl(cut), "LoopStart");
    }
    if (gv_caster != null) {
        ug = UnitGroupEmpty();
        UnitGroupAdd(ug, gv_caster);
        libNtve_gf_SetDialogItemUnitGroup(cmd, ug, PlayerGroupSingle(CC_PLAYER));
    }
}

void ccOpenPowerDialog()
{
    gv_powerDlg = DialogCreate(640, 120, c_anchorTopRight, -8, 0, true);
    DialogSetTitle(gv_powerDlg, StringToText(ccCommanderName(gv_commander)));
    gv_btnPower[0] = libNtve_gf_CreateDialogItemButton(
        gv_powerDlg, 200, 34, c_anchorTop, -205, 56,
        StringToText("Strike 25"),
        StringToText(ccStrikeName(gv_commander)), "");
    gv_btnPower[1] = libNtve_gf_CreateDialogItemButton(
        gv_powerDlg, 200, 34, c_anchorTop, 0, 56,
        StringToText("Summon 50"),
        StringToText(ccSummonName(gv_commander)), "");
    gv_btnPower[2] = libNtve_gf_CreateDialogItemButton(
        gv_powerDlg, 200, 34, c_anchorTop, 205, 56,
        StringToText("Nuke 80"),
        StringToText(ccNukeName(gv_commander)), "");
    DialogSetVisible(gv_powerDlg, PlayerGroupSingle(CC_PLAYER), true);
    ccUpdatePowerButtons();
}

void ccOpenBriefing()
{
    if (gv_briefDlg == 0) {
        gv_briefDlg = DialogCreate(540, 320, c_anchorCenter, 0, 0, true);
        DialogSetTitle(gv_briefDlg, StringToText("Mission: Oblivion Express"));
        gv_btnBrief[0] = libNtve_gf_CreateDialogItemButton(
            gv_briefDlg, 480, 52, c_anchorTop, 0, 60,
            StringToText("Destroy 2 Moebius trains; 2 escapes = fail"),
            StringToText("Primary objective"), "");
        gv_btnBrief[1] = libNtve_gf_CreateDialogItemButton(
            gv_briefDlg, 480, 52, c_anchorTop, 0, 125,
            StringToText("Destroy the fast train on the bottom line"),
            StringToText("Bonus objective"), "");
        gv_btnBrief[2] = libNtve_gf_CreateDialogItemButton(
            gv_briefDlg, 480, 44, c_anchorTop, 0, 205,
            StringToText("Deploy now (auto 8s)"),
            StringToText("Deploy"), "");
    }
    DialogSetVisible(gv_briefDlg, PlayerGroupSingle(CC_PLAYER), true);
    gv_briefTicks = 8;
    if (gv_selDlg != 0) {
        DialogSetVisible(gv_selDlg, PlayerGroupSingle(CC_PLAYER), false);
        gv_selectDismissed = 1;
    }
}

void ccRefreshSelect()
{
    string status;
    if (gv_selDlg == 0) { return; }
    if (gv_selInfo != 0) {
        libNtve_gf_SetDialogItemText(gv_selInfo,
            StringToText(ccCommanderBlurb(gv_selPick)) + StringToText("   ")
            + StringToText(ccCommanderUnits(gv_selPick)),
            PlayerGroupSingle(CC_PLAYER));
    }
    if (gv_selKit != 0) {
        libNtve_gf_SetDialogItemText(gv_selKit,
            StringToText(ccKitSummary(gv_selPick)),
            PlayerGroupSingle(CC_PLAYER));
    }
    status = "SELECTED: " + ccCommanderName(gv_selPick)
           + "   DIFFICULTY: " + ccDifficultyName(gv_selDiffPick)
           + "   - press DEPLOY";
    if (gv_selStatus != 0) {
        libNtve_gf_SetDialogItemText(gv_selStatus, StringToText(status),
            PlayerGroupSingle(CC_PLAYER));
    }
    if (gv_btnSel[0] != 0) {
        if (gv_selPick == 1) {
            libNtve_gf_SetDialogItemText(gv_btnSel[0],
                StringToText("> " + ccCommanderName(1) + " <"),
                PlayerGroupSingle(CC_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnSel[0],
                StringToText(ccCommanderName(1)), PlayerGroupSingle(CC_PLAYER));
        }
    }
    if (gv_btnSel[1] != 0) {
        if (gv_selPick == 2) {
            libNtve_gf_SetDialogItemText(gv_btnSel[1],
                StringToText("> " + ccCommanderName(2) + " <"),
                PlayerGroupSingle(CC_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnSel[1],
                StringToText(ccCommanderName(2)), PlayerGroupSingle(CC_PLAYER));
        }
    }
    if (gv_btnSel[2] != 0) {
        if (gv_selPick == 3) {
            libNtve_gf_SetDialogItemText(gv_btnSel[2],
                StringToText("> " + ccCommanderName(3) + " <"),
                PlayerGroupSingle(CC_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnSel[2],
                StringToText(ccCommanderName(3)), PlayerGroupSingle(CC_PLAYER));
        }
    }
    if (gv_btnSel[3] != 0) {
        if (gv_selPick == 4) {
            libNtve_gf_SetDialogItemText(gv_btnSel[3],
                StringToText("> " + ccCommanderName(4) + " <"),
                PlayerGroupSingle(CC_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnSel[3],
                StringToText(ccCommanderName(4)), PlayerGroupSingle(CC_PLAYER));
        }
    }
    if (gv_btnSelDiff[0] != 0) {
        if (gv_selDiffPick == 1) {
            libNtve_gf_SetDialogItemText(gv_btnSelDiff[0],
                StringToText("> Casual <"), PlayerGroupSingle(CC_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnSelDiff[0],
                StringToText("Casual"), PlayerGroupSingle(CC_PLAYER));
        }
    }
    if (gv_btnSelDiff[1] != 0) {
        if (gv_selDiffPick == 2) {
            libNtve_gf_SetDialogItemText(gv_btnSelDiff[1],
                StringToText("> Normal <"), PlayerGroupSingle(CC_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnSelDiff[1],
                StringToText("Normal"), PlayerGroupSingle(CC_PLAYER));
        }
    }
    if (gv_btnSelDiff[2] != 0) {
        if (gv_selDiffPick == 3) {
            libNtve_gf_SetDialogItemText(gv_btnSelDiff[2],
                StringToText("> Brutal <"), PlayerGroupSingle(CC_PLAYER));
        }
        else {
            libNtve_gf_SetDialogItemText(gv_btnSelDiff[2],
                StringToText("Brutal"), PlayerGroupSingle(CC_PLAYER));
        }
    }
}

void ccOpenSelectScreen()
{
    int i;
    int px;
    gv_selDlg = DialogCreate(1024, 768, c_anchorCenter, 0, 0, true);
    DialogSetFullscreen(gv_selDlg, true);
    DialogSetRenderPriority(gv_selDlg, 550);
    DialogSetImageVisible(gv_selDlg, false);
    DialogControlCreate(gv_selDlg, c_triggerControlTypeImage);
    libNtve_gf_SetDialogItemAcceptMouse(DialogControlLastCreated(), true,
                                        PlayerGroupAll());
    DialogControlSetFullDialog(DialogControlLastCreated(), PlayerGroupAll(), true);
    libNtve_gf_SetDialogItemImage(DialogControlLastCreated(),
                                  "Assets\\Textures\\white32.dds", PlayerGroupAll());
    libNtve_gf_SetDialogItemColor(DialogControlLastCreated(),
                                  Color(2.0, 4.0, 7.0), PlayerGroupAll());
    libNtve_gf_CreateDialogItemLabel(gv_selDlg, 960, 40, c_anchorTop, 0, 20,
        StringToText("CHOOSE YOUR COMMANDER"), Color(100.0, 100.0, 100.0),
        true, 2.0);
    libNtve_gf_CreateDialogItemLabel(gv_selDlg, 960, 24, c_anchorTop, 0, 64,
        StringToText("Oblivion Express - co-op mission"), Color(70.0, 70.0, 70.0),
        false, 2.0);
    for (i = 0; i < @@SEL_COUNT@@; i += 1) {
        px = @@SEL_X_START@@ + i * @@SEL_X_STEP@@;
        libNtve_gf_CreateDialogItemLabel(gv_selDlg, 300, 24, c_anchorTop, px, 104,
            StringToText(ccCommanderName(i + 1)), Color(100.0, 100.0, 100.0),
            true, 2.0);
        libNtve_gf_CreateDialogItemImage(gv_selDlg, 110, 110, c_anchorTop, px, 136,
            StringToText(""), ccCommanderPortrait(i + 1),
            c_triggerImageTypeNormal, false, Color(100.0, 100.0, 100.0),
            c_triggerBlendModeNormal);
        gv_btnSel[i] = libNtve_gf_CreateDialogItemButton(gv_selDlg, 220, 36,
            c_anchorTop, px, 258, StringToText("Select this commander"),
            StringToText(ccCommanderName(i + 1)), "");
    }
    gv_selInfo = libNtve_gf_CreateDialogItemLabel(gv_selDlg, 940, 48,
        c_anchorTop, 0, 314, StringToText(""),
        Color(90.0, 90.0, 90.0), false, 2.0);
    gv_selKit = libNtve_gf_CreateDialogItemLabel(gv_selDlg, 940, 48,
        c_anchorTop, 0, 366, StringToText(""),
        Color(100.0, 92.0, 60.0), false, 2.0);
    gv_btnSelDiff[0] = libNtve_gf_CreateDialogItemButton(gv_selDlg, 190, 36,
        c_anchorTop, -300, 434, StringToText("75% enemy HP"),
        StringToText("Casual"), "");
    gv_btnSelDiff[1] = libNtve_gf_CreateDialogItemButton(gv_selDlg, 190, 36,
        c_anchorTop, 0, 434, StringToText("Standard co-op"),
        StringToText("Normal"), "");
    gv_btnSelDiff[2] = libNtve_gf_CreateDialogItemButton(gv_selDlg, 190, 36,
        c_anchorTop, 300, 434, StringToText("135% enemy HP"),
        StringToText("Brutal"), "");
    gv_selStatus = libNtve_gf_CreateDialogItemLabel(gv_selDlg, 940, 28,
        c_anchorTop, 0, 490, StringToText(""),
        Color(80.0, 100.0, 80.0), false, 2.0);
    gv_btnSelReady = libNtve_gf_CreateDialogItemButton(gv_selDlg, 260, 44,
        c_anchorTop, 0, 532, StringToText(""), StringToText("DEPLOY"), "");
    libNtve_gf_CreateDialogItemLabel(gv_selDlg, 960, 24, c_anchorTop, 0, 606,
        StringToText("Auto-select in 3s / auto-deploy 10s if no input"),
        Color(60.0, 60.0, 60.0), false, 2.0);
    gv_selectScreen = 1;
    ccRefreshSelect();
    DialogSetVisible(gv_selDlg, PlayerGroupSingle(CC_PLAYER), true);
}

void ccPickCommander(int idx)
{
    if (gv_commanderPicked != 0) { return; }
    gv_commander = idx;
    gv_commanderPicked = 1;
    gv_selPick = idx;
    ccRefreshSelect();
    ccSave();
}

void ccPickDifficulty(int idx)
{
    if (gv_difficultyPicked != 0) { return; }
    gv_difficulty = idx;
    gv_difficultyPicked = 1;
    gv_selDiffPick = idx;
    ccRefreshSelect();
}

void ccConfirmSelect()
{
    ccPickCommander(gv_selPick);
    ccPickDifficulty(gv_selDiffPick);
    ccOpenBriefing();
}

void ccSelectTile(int idx)
{
    gv_selPick = idx;
    ccRefreshSelect();
}

void ccSelectDiff(int idx)
{
    gv_selDiffPick = idx;
    ccRefreshSelect();
}

void ccSpawnCaster()
{
    if (gv_caster != null && UnitIsAlive(gv_caster)) { return; }
    gv_caster = UnitGroupUnit(UnitCreate(
        1, ccCasterType(), c_unitCreateIgnorePlacement, CC_PLAYER,
        Point(IntToFixed(CC_PLAYER_X + 3), IntToFixed(CC_PLAYER_Y + 3)), 0.0), 1);
    if (gv_caster != null) {
        UnitBehaviorAdd(gv_caster, "Invulnerable", gv_caster, 1);
    }
}

void ccStart()
{
    if (gv_started != 0) { return; }
    if (gv_commanderPicked == 0) { return; }
    gv_started = 1;
    gv_status = 0;
    gv_phase = 1;
    gv_mission = 1;
    gv_mandate = gv_kitStart[gv_commander - 1];
    gv_resourceMax = gv_kitMax[gv_commander - 1];
    gv_resourceRegen = gv_kitRegen[gv_commander - 1];
    if (gv_briefDlg != 0) {
        DialogSetVisible(gv_briefDlg, PlayerGroupSingle(CC_PLAYER), false);
    }
    if (gv_selDlg != 0) {
        DialogSetVisible(gv_selDlg, PlayerGroupSingle(CC_PLAYER), false);
        gv_selectDismissed = 1;
    }
    ccSpawnCaster();
    ccProgApply();
    ccOpenNativeTopBar();
    ccNarrate("ARTANIS: Moebius trains are moving. Stop them before they reach the terminus.", 1);
    ccSpawnSquad(CC_PLAYER, gv_commander, 0, 5, gv_enemyCore);
    ccSpawnSquad(CC_ALLY, ccAllyCommander(), 0, 4, gv_enemyCore);
    gv_playerSpawns += 5;
    gv_allySpawns += 4;
    TextTagCreate(StringToText("CO-OP START"), 24,
                  Point(IntToFixed(CC_PLAYER_X), IntToFixed(CC_PLAYER_Y)),
                  3.0, true, false, PlayerGroupSingle(CC_PLAYER));
    ccSave();
}

bool ccHandler(bool testConds, bool runActions)
{
    int c;
    if (!runActions) { return true; }
    c = EventDialogControl();
    if (c == gv_btnSel[0]) { ccSelectTile(1); }
    else if (c == gv_btnSel[1]) { ccSelectTile(2); }
    else if (c == gv_btnSel[2]) { ccSelectTile(3); }
    else if (c == gv_btnSel[3]) { ccSelectTile(4); }
    else if (c == gv_btnSelDiff[0]) { ccSelectDiff(1); }
    else if (c == gv_btnSelDiff[1]) { ccSelectDiff(2); }
    else if (c == gv_btnSelDiff[2]) { ccSelectDiff(3); }
    else if (c == gv_btnSelReady) { ccConfirmSelect(); }
    else if (c == gv_btnBrief[2]) { ccStart(); }
    else if (c == gv_btnPower[0]) { ccCastStrike(); }
    else if (c == gv_btnPower[1]) { ccCastSummon(); }
    else if (c == gv_btnPower[2]) { ccCastNuke(); }
    return true;
}

bool ccDeath(bool testConds, bool runActions)
{
    unit u;
    int owner;
    if (!runActions) { return true; }
    u = EventUnit();
    if (u == null) { return true; }
    owner = UnitGetOwner(u);
    if (u == gv_train) {
        gv_trainsDestroyed += 1;
        gv_train = null;
        ccNarrate("TRAIN DESTROYED", 4);
        if (gv_trainsDestroyed >= CC_TRAIN_TARGET && gv_phase == 1) {
            gv_phase = 2;
            ccSetCoreHp(gv_enemyCore, 5000);
            gv_enemyCoreHp = 5000;
            ccSpawnSquad(CC_PLAYER, gv_commander, 2, 6, gv_enemyCore);
            ccSpawnSquad(CC_ALLY, ccAllyCommander(), 2, 4, gv_enemyCore);
            gv_playerSpawns += 6;
            gv_allySpawns += 4;
            ccSpawnBoss();
            ccNarrate("ARTANIS: The route is clear. Amon's core is exposed. Push in!", 4);
        }
    }
    if (u == gv_fastTrain) {
        gv_fastDestroyed = 1;
        gv_bonusDone = 1;
        gv_fastTrain = null;
        ccNarrate("BONUS COMPLETE: fast train destroyed", 5);
    }
    if (u == gv_boss) {
        gv_bossKills += 1;
        gv_mandate += 20;
        if (gv_mandate > gv_resourceMax) { gv_mandate = gv_resourceMax; }
        TextTagCreate(StringToText("BOSS DOWN +20"), 22, UnitGetPosition(u),
                      2.0, true, false, PlayerGroupSingle(CC_PLAYER));
        gv_boss = null;
    }
    if (owner == CC_ENEMY) {
        gv_kills += 1;
        gv_mandate += 3;
        if (gv_mandate > gv_resourceMax) { gv_mandate = gv_resourceMax; }
    }
    return true;
}

bool ccTick(bool testConds, bool runActions)
{
    if (!runActions) { return true; }
    gv_tick += 1;
    if (gv_commanderPicked == 0 && gv_tick >= 3) { ccPickCommander(@@DEFAULT_COMMANDER@@); }
    if (gv_difficultyPicked == 0 && gv_tick >= 5) {
        ccPickDifficulty(@@DEFAULT_DIFFICULTY@@);
    }
    if (gv_started == 0 && gv_commanderPicked == 1 && gv_difficultyPicked == 1) {
        if (gv_briefDlg == 0) {
            if (gv_tick >= 10) { ccOpenBriefing(); }
        }
        else if (gv_briefTicks > 0) {
            gv_briefTicks -= 1;
            if (gv_briefTicks == 0) { ccStart(); }
        }
    }
    if (gv_strikeCd > 0) { gv_strikeCd -= 1; }
    if (gv_summonCd > 0) { gv_summonCd -= 1; }
    if (gv_nukeCd > 0) { gv_nukeCd -= 1; }
    if (gv_bunkerCd > 0) { gv_bunkerCd -= 1; }
    if (gv_started != 0) { ccProgTick(); }
    if (gv_transTicks > 0) {
        gv_transTicks -= 1;
        if (gv_transTicks == 0 && gv_transDlg != 0) {
            DialogSetVisible(gv_transDlg, PlayerGroupSingle(CC_PLAYER), false);
        }
    }
    if (gv_resourceRegen > 0 && gv_tick % gv_resourceRegen == 0) {
        gv_mandate += 1;
        if (gv_mandate > gv_resourceMax) { gv_mandate = gv_resourceMax; }
    }
    if (gv_playerCore != null && UnitIsAlive(gv_playerCore)) {
        gv_playerCoreHp = FixedToInt(UnitGetPropertyFixed(
            gv_playerCore, c_unitPropLife, c_unitPropCurrent));
    }
    else { gv_playerCoreHp = 0; }
    if (gv_allyCore != null && UnitIsAlive(gv_allyCore)) {
        gv_allyCoreHp = FixedToInt(UnitGetPropertyFixed(
            gv_allyCore, c_unitPropLife, c_unitPropCurrent));
    }
    else { gv_allyCoreHp = 0; }
    if (gv_enemyCore != null && UnitIsAlive(gv_enemyCore)) {
        gv_enemyCoreHp = FixedToInt(UnitGetPropertyFixed(
            gv_enemyCore, c_unitPropLife, c_unitPropCurrent));
    }
    else { gv_enemyCoreHp = 0; }
    if (gv_started != 0) { ccCheckTrains(); }
    if (gv_started != 0 && gv_status == 0) {
        if (gv_enemyCoreHp <= 0 && gv_phase >= 2) {
            gv_status = 1;
            ccNarrate("Amon's supply line is broken. Mission accomplished.", 7);
            GameOver(CC_PLAYER, c_gameOverVictory, true, true);
        }
        else if (gv_playerCoreHp <= 0 && gv_allyCoreHp <= 0) {
            gv_status = 2;
            GameOver(CC_PLAYER, c_gameOverDefeat, true, true);
        }
    }
    if (gv_started != 0 && gv_tick % 6 == 0) { ccAutoCast(); }
    ccSave();
    return true;
}

void InitGlobals() {}
void InitLibs() { libNtve_InitLib(); }
void InitTriggers() {}

void InitMap()
{
    int i;
@@KIT_INIT@@
    libNtve_gf_SetAlliance(CC_PLAYER, CC_ALLY, libNtve_ge_AllianceSetting_Ally);
    libNtve_gf_SetAlliance(CC_ALLY, CC_PLAYER, libNtve_ge_AllianceSetting_Ally);
    libNtve_gf_SetAlliance(CC_PLAYER, CC_ENEMY, libNtve_ge_AllianceSetting_Enemy);
    libNtve_gf_SetAlliance(CC_ALLY, CC_ENEMY, libNtve_ge_AllianceSetting_Enemy);
    libNtve_gf_SetAlliance(CC_ENEMY, CC_PLAYER, libNtve_ge_AllianceSetting_Enemy);
    libNtve_gf_SetAlliance(CC_ENEMY, CC_ALLY, libNtve_ge_AllianceSetting_Enemy);

    gv_playerCore = UnitGroupUnit(UnitCreate(
        1, "CommandCenter", c_unitCreateIgnorePlacement, CC_PLAYER,
        Point(IntToFixed(CC_PLAYER_X), IntToFixed(CC_PLAYER_Y)), 0.0), 1);
    gv_allyCore = UnitGroupUnit(UnitCreate(
        1, "CommandCenter", c_unitCreateIgnorePlacement, CC_ALLY,
        Point(IntToFixed(CC_ALLY_X), IntToFixed(CC_ALLY_Y)), 0.0), 1);
    gv_enemyCore = UnitGroupUnit(UnitCreate(
        1, "Hatchery", c_unitCreateIgnorePlacement, CC_ENEMY,
        Point(IntToFixed(CC_ENEMY_X), IntToFixed(CC_ENEMY_Y)), 0.0), 1);
    ccSetCoreHp(gv_playerCore, CC_PLAYER_CORE_HP);
    ccSetCoreHp(gv_allyCore, CC_ALLY_CORE_HP);
    ccSetCoreHp(gv_enemyCore, CC_ENEMY_CORE_HP);
    gv_resourceMax = 100;
    gv_resourceRegen = 2;
    gv_selPick = @@DEFAULT_COMMANDER@@;
    gv_selDiffPick = @@DEFAULT_DIFFICULTY@@;
    gv_playerCoreHp = CC_PLAYER_CORE_HP;
    gv_allyCoreHp = CC_ALLY_CORE_HP;
    gv_enemyCoreHp = CC_ENEMY_CORE_HP;

    gv_lastNarrative = "Awaiting orders";
    gv_board = BoardCreate(2, 20, StringToText("Oblivion Express"),
                           Color(100.0, 100.0, 100.0));
    BoardSetAnchor(gv_board, c_anchorTopLeft, 0, 0);
    BoardPlayerAdd(gv_board, CC_PLAYER);

    gv_transDlg = DialogCreate(620, 112, c_anchorBottom, 0, 150, true);
    DialogSetTitle(gv_transDlg, StringToText(""));
    gv_transLabel = libNtve_gf_CreateDialogItemLabel(
        gv_transDlg, 590, 58, c_anchorTop, 0, 38,
        StringToText(""), Color(100.0, 100.0, 100.0), true, 2.0);
    DialogSetVisible(gv_transDlg, PlayerGroupSingle(CC_PLAYER), false);

    ccOpenSelectScreen();

    CameraPan(CC_PLAYER, Point(IntToFixed(60), IntToFixed(64)),
              0, -1, 10.0, false);

    gt_tick = TriggerCreate("ccTick");
    TriggerAddEventTimePeriodic(gt_tick, 1.0, c_timeGame);
    gt_spawn = TriggerCreate("ccSpawnTimer");
    TriggerAddEventTimePeriodic(gt_spawn, @@SPAWN_SECONDS@@, c_timeGame);
    gt_wave = TriggerCreate("ccWaveTimer");
    TriggerAddEventTimePeriodic(gt_wave, @@WAVE_SECONDS@@, c_timeGame);
    gt_boss = TriggerCreate("ccBossTimer");
    TriggerAddEventTimePeriodic(gt_boss, @@BOSS_SECONDS@@, c_timeGame);
    gt_train = TriggerCreate("ccTrainTimer");
    TriggerAddEventTimePeriodic(gt_train, @@TRAIN_SECONDS@@, c_timeGame);
    gt_death = TriggerCreate("ccDeath");
    TriggerAddEventUnitDied(gt_death, null);
    gt_handler = TriggerCreate("ccHandler");
    TriggerAddEventDialogControl(gt_handler, CC_PLAYER,
                                 c_invalidDialogControlId,
                                 c_triggerControlEventTypeClick);
    ccSave();
}
'''


def _kit_init_block() -> str:
    lines = []
    for cid, info in COMMANDERS.items():
        for ab in info["abilities"]:
            idx = (cid - 1) * 4 + ab["slot"]
            lines.append('    gv_kitAbil[%d] = "AgentCoop%s";' % (idx, ab["id"]))
            lines.append('    gv_kitName[%d] = "%s";' % (idx, ab["name"]))
            lines.append('    gv_kitCost[%d] = %d;' % (idx, ab["cost"]))
            lines.append('    gv_kitCd[%d] = %d;' % (idx, ab["cooldown"]))
        lines.append('    gv_kitStart[%d] = %d;' % (cid - 1, info["resource_start"]))
        lines.append('    gv_kitMax[%d] = %d;' % (cid - 1, info["resource_max"]))
        lines.append('    gv_kitRegen[%d] = %d;' % (cid - 1, info["resource_regen"]))
        lines.append('    gv_cmdName[%d] = %s;' % (cid - 1, _gq(info["name"])))
        lines.append('    gv_resName[%d] = %s;' % (cid - 1, _gq(info["resource"])))
        lines.append('    gv_casterName[%d] = %s;' % (cid - 1, _gq("AgentCoopCaster" + info["name"])))
        lines.append('    gv_cmdBlurb[%d] = %s;' % (cid - 1, _gq(info.get("blurb", ""))))
        lines.append('    gv_cmdPortrait[%d] = %s;' % (cid - 1, _gq(info.get("portrait", ""))))
        lines.append('    gv_cmdUnits[%d] = %s;' % (cid - 1, _gq("Units: " + " / ".join(info["units"]))))
        unit_list = list(info["units"])
        for tier in range(3):
            unit = unit_list[min(tier, len(unit_list) - 1)]
            lines.append('    gv_unitT%d[%d] = %s;' % (tier, cid - 1, _gq(unit)))
    return "\n".join(lines)


def generate_script(plan: dict) -> str:
    custom = (plan.get("gameplay") or {}).get("custom_commander")
    if custom:
        spec = normalize_custom_commander(custom)
        with _with_custom_commander(spec):
            return _generate_script(plan)
    return _generate_script(plan)


def _generate_script(plan: dict) -> str:
    gameplay = plan["gameplay"]
    values = {
        "@@BANK@@": str(plan.get("script", {}).get("bank") or BANK),
        "@@PLAYER_CORE_HP@@": str(gameplay.get("player_core_hp", PLAYER_CORE_HP)),
        "@@ALLY_CORE_HP@@": str(gameplay.get("ally_core_hp", ALLY_CORE_HP)),
        "@@ENEMY_CORE_HP@@": str(gameplay.get("enemy_core_hp", ENEMY_CORE_HP)),
        "@@KIT_INIT@@": _kit_init_block(),
        "@@SPAWN_SECONDS@@": "%.3f" % float(gameplay.get("spawn_seconds", 4)),
        "@@WAVE_SECONDS@@": "%.3f" % float(gameplay.get("wave_seconds", 18)),
        "@@BOSS_SECONDS@@": "%.3f" % float(gameplay.get("boss_seconds", 45)),
        "@@TRAIN_SECONDS@@": "%.3f" % float(gameplay.get("train_seconds", 15)),
        "@@DEFAULT_COMMANDER@@": str(gameplay.get("commander", 1)),
        "@@SEL_COUNT@@": str(len(COMMANDERS)),
        "@@SEL_X_START@@": str(-360 if len(COMMANDERS) > 3 else -340),
        "@@SEL_X_STEP@@": str(240 if len(COMMANDERS) > 3 else 340),
        "@@DEFAULT_DIFFICULTY@@": str(gameplay.get("difficulty", 2)),
        "@@PROG_ENABLED@@": str(
            1 if gameplay.get("progression", {}).get("enabled") else 0),
        "@@PROG_MAX_LEVEL@@": str(
            gameplay.get("progression", {}).get("max_level", 15)),
        "@@PROG_LEVEL_SECONDS@@": str(
            gameplay.get("progression", {}).get("level_seconds", 4)),
        "@@PROG_MASTERY_DAMAGE@@": str(
            gameplay.get("progression", {}).get("mastery_damage", 0)),
        "@@PROG_MASTERY_COOLDOWN@@": str(
            gameplay.get("progression", {}).get("mastery_cooldown", 0)),
        "@@PROG_MASTERY_RESOURCE@@": str(
            gameplay.get("progression", {}).get("mastery_resource", 0)),
        "@@PROG_PRESTIGE@@": str(
            gameplay.get("progression", {}).get("prestige", 0)),
    }
    script = SCRIPT
    for token, value in values.items():
        script = script.replace(token, value)
    if "@@" in script:
        raise ValueError("coop_commander 脚本还有未替换占位符")
    return script
