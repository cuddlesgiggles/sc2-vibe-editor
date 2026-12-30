# -*- coding: utf-8 -*-
"""自定义单位/技能设计器。

自然语言里的“雷兽身上挂载虚空舰”“技能造成 80 伤害”先归一化成
`custom_unit` spec，再生成 UnitData/AbilData/EffectData/ButtonData/ActorData
五份 catalog。地图内 GameData 给 Arcade 发布用；同一组操作由 vibe_editor
物化成 `Mods/AgentVibe_<map>.SC2Components`，本地 `-testmod` 加载。

当前模型能力：主模型替换（parent 的模型可换成另一个现有模型）。
复合挂载（雷兽 + 虚空舰）默认用真 ActorData：`CActorModel parent=ModelAddition`
+ `Host Subject="_Unit"` + `HostSiteOps Ops="SOpAttachOverhead"` +
`On Terms="UnitBirth.<unit>" Send="Create"`，截图已验证第二层模型叠在宿主上。
`mount_mode="rider"` 保留为回退：同位置生成 attach_model 单位并每 tick 跟随。
"""
from __future__ import annotations

import base64
import io
import math
from pathlib import Path
import re
import struct
import wave
from xml.sax.saxutils import escape as _xml

BANK = "VibeCustomUnit"
TARGET_UNIT = "Ultralisk"
TARGET_HP = 20000
MAX_EMBED_ASSET_BYTES = 32 * 1024 * 1024
MAX_EMBED_ASSET_TOTAL = 64 * 1024 * 1024
EMBED_ASSET_RE = re.compile(
    r"^Assets\\(?:Models|Portraits|Textures)\\[A-Za-z0-9_.-]{2,80}\.(?:m3|dds)$")

PARENTS = {
    "雷兽": "Ultralisk", "ultralisk": "Ultralisk", "牛": "Ultralisk",
    "机枪": "Marine", "枪兵": "Marine", "marine": "Marine",
    "小狗": "Zergling", "zergling": "Zergling",
    "蟑螂": "Roach", "roach": "Roach",
    "刺蛇": "Hydralisk", "hydralisk": "Hydralisk",
    "追猎": "Stalker", "stalker": "Stalker",
    "不朽者": "Immortal", "不朽": "Immortal", "immortal": "Immortal",
    "虚空舰": "VoidRay", "虚空辉光舰": "VoidRay", "voidray": "VoidRay",
    "大和": "Battlecruiser", "战列巡航舰": "Battlecruiser",
    "狂热者": "Zealot", "zealot": "Zealot",
    "收割者": "Reaper", "死神": "Reaper", "reaper": "Reaper",
    "飞蛇": "Viper", "viper": "Viper",
}

MODELS = {
    "雷兽": "Ultralisk", "机枪": "Marine", "小狗": "Zergling",
    "蟑螂": "Roach", "刺蛇": "Hydralisk", "追猎": "Stalker",
    "不朽者": "Immortal", "不朽": "Immortal", "虚空舰": "VoidRay",
    "虚空辉光舰": "VoidRay", "大和": "Battlecruiser",
    "狂热者": "Zealot", "收割者": "Reaper", "死神": "Reaper",
    "飞蛇": "Viper",
}

_ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]{1,63}$")


def _first_alias(text: str, table: dict[str, str], default: str) -> str:
    return _earliest_alias(text, table) or default


def _earliest_alias(text: str, table: dict[str, str]) -> str | None:
    """按出现位置取别名；同一位置取更长的键，避免“不朽”盖住“不朽者”。"""
    lowered = text.lower()
    best = None
    for key, value in table.items():
        index = lowered.find(key.lower())
        if index < 0:
            continue
        rank = (index, -len(key), value)
        if best is None or rank < best:
            best = rank
    return None if best is None else best[2]


def _number(text: str, patterns: list[str], default: float) -> float:
    for pattern in patterns:
        matched = re.search(pattern, text, re.IGNORECASE)
        if matched:
            try:
                return float(matched.group(1))
            except (TypeError, ValueError):
                pass
    return float(default)


CREATE_VERBS = ("设计", "做一个", "做个", "搞个", "搞一个", "来一个",
                "来个", "给我", "帮我", "造一个", "造个")


def is_unit_brief(brief: str) -> bool:
    """判断 brief 是否在要一个自定义单位；spec_from_brief 与 _mode 共用。"""
    if any(word in brief for word in ("自定义单位", "新单位", "单位设计",
                                      "custom unit")):
        return True
    if "雷兽身上挂载" in brief:
        return True
    if "单位" in brief:
        return any(word in brief for word in CREATE_VERBS)
    # 没写“单位”时，只认“动词 + 具体单位名”（“来一个雷兽”），
    # 不能见到“机枪”“小狗”就判定，否则塔防/兵种 brief 会被抢走。
    aliases = "|".join(sorted((re.escape(alias) for alias in PARENTS),
                              key=len, reverse=True))
    return bool(re.search(
        r"(?:设计|做|搞|来|造|创建|生成)\s*(?:一个|个|一只|一名|只)?\s*"
        r"(?:%s)" % aliases, brief, re.IGNORECASE))


def spec_from_brief(brief: str) -> dict | None:
    """从中文 brief 提取最小 custom_unit spec；不命中返回 None。"""
    lowered = brief.lower()
    if not is_unit_brief(brief):
        return None
    named_parent = _earliest_alias(brief, PARENTS)
    mount_match = re.search(
        r"(?:挂载|背着|驮着|驼着|头顶|上面|身上)\s*"
        r"(?:着|了|一个|一架|一艘|上|趴着|趴)?\s*"
        r"([A-Za-z\u4e00-\u9fa5]+)", brief)
    if mount_match:
        before_mount = _earliest_alias(brief[:mount_match.start()], PARENTS)
        parent = before_mount or named_parent or "Ultralisk"
    else:
        parent = named_parent or "Ultralisk"
    attach = None
    if mount_match:
        attach = _first_alias(mount_match.group(1), MODELS, "") or None
    if attach is None and ("挂载" in brief or "身上" in brief) and "虚空舰" in brief:
        attach = "VoidRay"
    model = _first_alias(brief, MODELS, parent)
    # “外观是/换成 X”优先于 parent 的默认模型。
    matched = re.search(r"(?:外观|模型)\s*(?:是|为|用|换成|改成)\s*([A-Za-z\u4e00-\u9fa5]+)", brief)
    if matched:
        model = _first_alias(matched.group(1), MODELS, model)

    unit_matched = re.search(
        r"(?:自定义单位|新单位|单位|unit)\s*[：:]?\s*([A-Za-z][A-Za-z0-9_]{1,63})", brief)
    if unit_matched:
        unit_id = unit_matched.group(1)
    elif attach == "VoidRay" and parent == "Ultralisk":
        unit_id = "AgentVoidBeast"
    elif attach:
        unit_id = "AgentMountBeast"
    elif named_parent:
        unit_id = "Agent" + named_parent
    else:
        unit_id = "AgentCustomUnit"

    life = int(_number(brief, [
        r"(?:生命|血量|生命值|hp)\s*(?:是|为|改成|设为)?\s*(\d+)",
        r"(\d+)\s*(?:点)?\s*(?:生命|血量)",
    ], 1200 if parent == "Ultralisk" else 500))
    speed = _number(brief, [r"速度\s*(?:是|为|改成|设为)?\s*([0-9.]+)"],
                    3.0 if parent == "Ultralisk" else 2.25)

    # 技能意图：按出现顺序识别，最多 4 个；升级句不参与。
    # 逗号也切开，这样“发射导弹，命中爆炸，20 秒后伤害增加 200”只丢升级从句。
    upgrade_clause_words = ("升级", "精通", "觉醒", "upgrade",
                            "伤害增加", "伤害提升", "冷却减少", "冷却降低",
                            "冷却缩短", "生命增加", "生命提升", "护甲增加",
                            "护甲提升")
    scan_text = "。".join(
        part for part in re.split(r"[。；;\n，,]", brief)
        if not any(word in part.lower() for word in upgrade_clause_words))
    scan_lower = scan_text.lower()
    intents = [
        ("stun", ("眩晕", "击晕", "昏迷", "stun")),
        ("slow", ("减速", "迟缓", "slow")),
        ("shield", ("护盾", "屏障", "壁垒", "shield")),
        ("haste", ("攻速", "急速", "加速", "haste")),
        ("lifesteal", ("吸血", "汲取", "lifesteal", "leech")),
        ("summon", ("召唤", "summon")),
        ("heal", ("治疗", "回复", "恢复", "自疗", "自愈", "heal")),
        ("dot", ("持续伤害", "每秒伤害", "持续掉血", "掉血", "灼烧", "中毒",
                 "毒伤", "放毒", "下毒", "剧毒", "腐蚀", "dot")),
        ("aoe", ("范围伤害", "范围攻击", "爆炸", "溅射", "aoe", "nova")),
        ("damage", ("伤害", "攻击", "光束", "棱镜", "炮", "导弹", "飞弹",
                    "damage", "beam", "missile")),
    ]
    found = []
    for intent, words in intents:
        text_for_intent = scan_lower
        if intent == "damage":
            for phrase in ("范围伤害", "溅射伤害", "爆炸伤害", "持续伤害"):
                text_for_intent = text_for_intent.replace(phrase, "")
        positions = [text_for_intent.find(word) for word in words
                     if text_for_intent.find(word) >= 0]
        if positions:
            found.append((min(positions), intent))
    if not found:
        found = [(0, "damage")]
    found.sort()
    kinds = []
    for _, intent in found:
        if intent not in kinds:
            kinds.append(intent)
    kinds = kinds[:4]

    skill_names = {
        "damage": "Prism Beam", "aoe": "Void Nova", "summon": "Summon",
        "heal": "Nano Mend", "slow": "Gravity Snare", "stun": "Void Stun",
        "shield": "Void Barrier", "haste": "Chrono Surge",
        "lifesteal": "Vampiric Edge", "dot": "Acid Burn",
    }
    skill_suffixes = {
        "damage": "PrismBeam", "aoe": "Nova", "summon": "Summon",
        "heal": "Mend", "slow": "Slow", "stun": "Stun",
        "shield": "Shield", "haste": "Haste", "lifesteal": "Leech",
        "dot": "Dot",
    }
    named = re.search(r"技能\s*(?:叫|是|为|名)\s*([A-Za-z][A-Za-z0-9_ ]{1,30})",
                      brief)

    summon_unit = _first_alias(brief.split("召唤", 1)[-1], MODELS, "VoidRay")         if "summon" in kinds else ""
    damage = int(_number(brief, [
        r"(?:造成|伤害|攻击力)\s*(?:是|为)?\s*(\d+)",
        r"(\d+)\s*(?:点)?\s*伤害",
    ], 80))
    ability_range = _number(brief, [r"射程\s*(?:是|为)?\s*([0-9.]+)"], 9)
    cooldown = _number(brief, [r"冷却\s*(?:是|为)?\s*([0-9.]+)\s*秒?"], 5)
    radius = _number(brief, [r"半径\s*(?:是|为)?\s*([0-9.]+)",
                             r"范围\s*(?:是|为)?\s*([0-9.]+)"], 3)
    heal = int(_number(brief, [
        r"(?:治疗|回复|恢复)\s*(?:是|为)?\s*(\d+)",
        r"(\d+)\s*(?:点)?\s*(?:治疗|回复)",
    ], 200))
    spawn_count = int(_number(brief, [
        r"召唤\s*(\d+)\s*(?:个|只|架|名)",
        r"(\d+)\s*(?:个|只|架|名)\s*(?:单位|召唤物)",
    ], 2))
    shield = int(_number(brief, [
        r"(?:护盾|屏障|壁垒)\s*(?:值|量)?\s*(?:是|为)?\s*(\d+)",
        r"(\d+)\s*(?:点)?\s*(?:护盾|屏障)",
    ], 200))

    skills = []
    for intent in kinds:
        name = skill_names[intent]
        if named and len(kinds) == 1:
            name = named.group(1).strip()
        skills.append({
            "id": unit_id + skill_suffixes[intent],
            "name": name,
            "type": intent,
            "damage": max(1, min(100000, damage)),
            "range": max(1.0, min(100.0, ability_range)),
            "cooldown": max(0.5, min(120.0, cooldown)),
            "summon_unit": summon_unit,
            "spawn_count": max(1, min(10, spawn_count)),
            "radius": max(0.5, min(12.0, radius)),
            "heal": max(1, min(100000, heal)),
            "shield": max(1, min(100000, shield)),
            "duration": 6.0,
        })
    ability = skills[0]
    if any(word in lowered for word in ("导弹", "飞弹", "弹道", "投射物",
                                        "missile")):
        for skill in skills:
            if skill["type"] in ("damage", "aoe", "dot"):
                skill["visual"] = "missile"
    sound = None
    if any(word in lowered for word in ("音效", "声音", "音频", "sound", "audio")):
        per_skill = len(skills) > 1 and any(
            word in brief for word in ("每个技能", "各自", "分别", "不同"))
        if per_skill:
            for skill in skills:
                skill["sound"] = {
                    "id": skill["id"] + "Cast",
                    "file": "Assets\\Sounds\\%sCast.wav" % skill["id"]}
        else:
            sound = {"id": unit_id + "Cast",
                     "file": "Assets\\Sounds\\%sCast.wav" % unit_id}
    mount_mode = "rider" if "rider" in lowered else "actor"
    asset_paths = re.findall(
        r"Assets[\\/](?:Models|Portraits|Textures)[\\/][A-Za-z0-9_.\\/-]+\.(?:m3|dds)",
        brief, re.IGNORECASE)
    model_path = next((p for p in asset_paths if p.lower().endswith(".m3")), "")
    portrait = ""
    if "肖像" in brief or "portrait" in lowered:
        portrait = next((p for p in asset_paths
                         if p.lower().endswith(".m3") and p != model_path), "")
    icon = next((p for p in asset_paths if p.lower().endswith(".dds")), "")
    scale = _number(brief, [
        r"(?:缩放|大小|尺寸|放大)\s*(?:是|为|到|成)?\s*([0-9.]+)\s*倍?",
        r"([0-9.]+)\s*倍\s*(?:大小|缩放|尺寸)",
    ], 1.0)
    payload = {
        "id": unit_id, "parent": parent, "model": model, "life": life,
        "model_path": model_path, "portrait": portrait, "icon": icon,
        "scale": scale,
        "speed": speed, "attach_model": attach, "mount_mode": mount_mode,
        "skills": skills, "ability": ability, "sound": sound,
    }
    optional_patterns = {
        "armor": r"护甲\s*(?:是|为|设为|改成)?\s*(\d+)",
        "shields": r"(?:护盾值|最大护盾|单位护盾)\s*(?:是|为|设为|改成)?\s*(\d+)",
        "life_regen": r"(?:生命回复|回血)\s*(?:是|为|设为|改成)?\s*([0-9.]+)",
        "shield_regen": r"(?:护盾回复|护盾恢复)\s*(?:是|为|设为|改成)?\s*([0-9.]+)",
        "energy": r"(?:能量上限|最大能量|能量值|能量)\s*(?:是|为|设为|改成)?\s*(\d+)",
        "sight": r"视野\s*(?:是|为|设为|改成)?\s*(\d+)",
        "food": r"(?:人口|补给)\s*(?:是|为|设为|改成)?\s*(\d+)",
        "cost_minerals": r"(?:晶体矿|矿)\s*(?:花费|成本)?\s*(?:是|为|设为|改成)?\s*(\d+)",
        "radius": r"单位半径\s*(?:是|为|设为|改成)?\s*([0-9.]+)",
    }
    for key, pattern in optional_patterns.items():
        matched = re.search(pattern, brief, re.IGNORECASE)
        if matched:
            payload[key] = matched.group(1)
    # 升级/精通：伤害、冷却、生命、护甲都可升；没有可升项就静默跳过。
    # 触发词既认显式“升级/精通/觉醒”，也认“20 秒后伤害增加 200”这类自然描述。
    upgrade_hint = any(word in lowered for word in
                       ("升级", "精通", "觉醒", "upgrade"))
    if not upgrade_hint:
        upgrade_hint = any(word in lowered for word in (
            "伤害增加", "伤害提升", "冷却减少", "冷却降低", "冷却缩短",
            "生命增加", "生命提升", "护甲增加", "护甲提升"))
    if upgrade_hint:
        cooldown_delta = int(_number(brief, [
            r"冷却\s*(?:减少|降低|缩短)\s*(\d+)\s*秒?",
            r"(\d+)\s*秒\s*(?:冷却|cd)\s*(?:减少|降低)",
        ], 0))
        life_bonus = int(_number(brief, [
            r"(?:生命|生命值|血量)\s*(?:增加|提升|\+)\s*(\d+)",
            r"(\d+)\s*(?:点)?\s*(?:生命|生命值)\s*(?:升级|加成)",
        ], 0))
        armor_bonus = int(_number(brief, [
            r"护甲\s*(?:增加|提升|\+)\s*(\d+)",
            r"(\d+)\s*(?:点)?\s*护甲",
        ], 0))
        has_damage = any(item in ("damage", "aoe") for item in kinds)
        if has_damage or cooldown_delta or life_bonus \
                or armor_bonus:
            bonus = int(_number(brief, [
                r"(?:升级|精通|觉醒)\s*(?:后)?\s*(?:伤害)?\s*(?:增加|提升|\+)?\s*(\d+)",
                r"伤害\s*(?:增加|提升|\+)\s*(\d+)",
                r"(\d+)\s*(?:点)?\s*(?:额外)?\s*(?:伤害|加成)",
            ], max(150, damage * 2)))
            at_seconds = int(_number(brief, [
                r"(\d+)\s*秒\s*(?:后)?\s*(?:升级|精通|觉醒)",
                r"(\d+)\s*秒\s*后\s*(?:伤害|生命|冷却|护甲)",
                r"(?:升级|精通)\s*(?:在|于)?\s*(\d+)\s*秒",
            ], 20))
            payload["upgrade"] = {
                "id": unit_id + "Upgrade",
                "name": unit_id + " Overcharge",
                "damage_bonus": bonus if has_damage else 0,
                "cooldown_delta": cooldown_delta,
                "life_bonus": life_bonus,
                "armor_bonus": armor_bonus,
                "at_seconds": at_seconds,
            }
    return normalize_spec(payload)


def _normalize_skill(unit_id: str, raw: dict, index: int, total: int) -> dict:
    if not isinstance(raw, dict):
        raise ValueError("custom_unit.skills[%d] 必须是对象" % index)
    kind = str(raw.get("type") or "damage")
    if kind not in ("damage", "aoe", "summon", "heal", "slow", "stun",
                    "shield", "haste", "lifesteal", "dot"):
        raise ValueError("custom_unit.skills[%d].type 只支持 damage/aoe/"
                         "summon/heal/slow/stun/shield/haste/lifesteal/dot"
                         % index)
    default_id = unit_id + ("Ability" if total == 1 else "Skill%d" % (index + 1))
    ability_id = str(raw.get("id") or default_id)
    if not _ID_RE.match(ability_id):
        raise ValueError("custom_unit.skills[%d].id 必须是合法技能 ID" % index)
    skill_sound = None
    raw_sound = raw.get("sound")
    if raw_sound:
        if isinstance(raw_sound, dict):
            sound_id = str(raw_sound.get("id") or (ability_id + "Cast"))
            sound_file = str(raw_sound.get("file")
                             or ("Assets\\Sounds\\%s.wav" % sound_id))
        else:
            sound_id = ability_id + "Cast"
            sound_file = "Assets\\Sounds\\%s.wav" % sound_id
        if not _ID_RE.match(sound_id):
            raise ValueError("custom_unit.skills[%d].sound.id 必须是合法声音 ID"
                             % index)
        sound_file = sound_file.replace("/", "\\")
        if not re.match(r"^Assets\\Sounds\\[A-Za-z0-9_]{2,64}\.wav$", sound_file):
            raise ValueError("custom_unit.skills[%d].sound.file 必须是 "
                             "Assets\\Sounds\\<name>.wav" % index)
        skill_sound = {"id": sound_id, "file": sound_file}
    return {
        "id": ability_id,
        "name": str(raw.get("name") or "Custom Ability")[:40],
        "type": kind,
        "damage": max(1, min(100000, int(raw.get("damage") or 50))),
        "range": max(1.0, min(100.0, float(raw.get("range") or 7))),
        "cooldown": max(0.5, min(120.0, float(raw.get("cooldown") or 5))),
        "summon_unit": str(raw.get("summon_unit") or "VoidRay"),
        "spawn_count": max(1, min(10, int(raw.get("spawn_count") or 2))),
        "radius": max(0.5, min(12.0, float(raw.get("radius") or 3))),
        "heal": max(1, min(100000, int(raw.get("heal") or 200))),
        "shield": max(1, min(100000, int(raw.get("shield") or 200))),
        "multiplier": max(0.1, min(5.0, float(
            raw.get("multiplier") or (1.5 if kind == "haste" else 1.0)))),
        "duration": max(0.5, min(30.0, float(raw.get("duration") or 6))),
        "sound": skill_sound,
        "visual": str(raw.get("visual") or "none").lower(),
    }


def normalize_spec(spec: dict) -> dict:
    if not isinstance(spec, dict):
        raise ValueError("custom_unit 必须是对象")
    unit_id = str(spec.get("id") or "AgentCustomUnit")
    if not _ID_RE.match(unit_id):
        raise ValueError("custom_unit.id 必须是字母开头的 2..64 位标识符")
    parent = str(spec.get("parent") or "Ultralisk")
    if not _ID_RE.match(parent):
        raise ValueError("custom_unit.parent 必须是合法单位 ID")
    model = str(spec.get("model") or parent)
    if not _ID_RE.match(model):
        raise ValueError("custom_unit.model 必须是合法模型/单位 ID")
    model_path = str(spec.get("model_path") or "").replace("/", "\\").strip()
    if model_path and not re.match(
            r"^Assets\\Models\\[A-Za-z0-9_.-]{2,80}\.m3$", model_path):
        raise ValueError("custom_unit.model_path 必须是 Assets\\Models\\<name>.m3")
    portrait = str(spec.get("portrait") or "").replace("/", "\\").strip()
    if portrait and not re.match(
            r"^Assets\\(?:Models|Portraits)\\[A-Za-z0-9_.-]{2,80}\.m3$", portrait):
        raise ValueError("custom_unit.portrait 必须是 Assets\\Models|Portraits\\<name>.m3")
    icon = str(spec.get("icon") or "").replace("/", "\\").strip()
    if icon and not re.match(
            r"^Assets\\Textures\\[A-Za-z0-9_.-]{2,80}\.dds$", icon):
        raise ValueError("custom_unit.icon 必须是 Assets\\Textures\\<name>.dds")
    scale = max(0.1, min(20.0, float(spec.get("scale") or 1.0)))

    def optional_number(key: str, lower: float, upper: float,
                        integer: bool = False):
        raw = spec.get(key)
        if raw is None or str(raw).strip() == "":
            return None
        try:
            value = float(raw)
        except (TypeError, ValueError):
            raise ValueError("custom_unit.%s 必须是数字" % key)
        value = max(float(lower), min(float(upper), value))
        return int(value) if integer else value

    armor = optional_number("armor", 0, 50, True)
    shields = optional_number("shields", 0, 100000, True)
    shield_regen = optional_number("shield_regen", 0, 1000)
    shield_regen_delay = optional_number("shield_regen_delay", 0, 60)
    life_regen = optional_number("life_regen", 0, 1000)
    energy = optional_number("energy", 0, 1000, True)
    energy_regen = optional_number("energy_regen", 0, 1000)
    radius = optional_number("radius", 0.1, 10)
    sight = optional_number("sight", 1, 30, True)
    food = optional_number("food", 0, 100, True)
    cost_minerals = optional_number("cost_minerals", 0, 100000, True)
    cost_vespene = optional_number("cost_vespene", 0, 100000, True)
    scale_x = optional_number("scale_x", 0.1, 20.0) or scale
    scale_y = optional_number("scale_y", 0.1, 20.0) or scale
    scale_z = optional_number("scale_z", 0.1, 20.0) or scale
    raw_assets = spec.get("assets")
    assets = []
    seen_assets = set()
    if raw_assets is not None:
        if not isinstance(raw_assets, list):
            raise ValueError("custom_unit.assets 必须是数组")
        total_size = 0
        for index, item in enumerate(raw_assets):
            if not isinstance(item, dict):
                raise ValueError("custom_unit.assets[%d] 必须是对象" % index)
            member = str(item.get("member") or item.get("name") or "")
            member = member.replace("/", "\\").strip()
            if not EMBED_ASSET_RE.fullmatch(member):
                raise ValueError(
                    "custom_unit.assets[%d].member 必须是 Assets\\Models|Portraits\\*.m3 "
                    "或 Assets\\Textures\\*.dds" % index)
            key = member.lower()
            if key in seen_assets:
                raise ValueError("custom_unit.assets 成员重复: %s" % member)
            seen_assets.add(key)
            if item.get("data_base64") is not None:
                try:
                    data = base64.b64decode(str(item["data_base64"]), validate=True)
                except Exception as exc:
                    raise ValueError(
                        "custom_unit.assets[%d] data_base64 无效: %s" % (index, exc))
            elif item.get("source_path"):
                source = Path(str(item["source_path"]))
                if not source.is_file():
                    raise ValueError(
                        "custom_unit.assets[%d] 文件不存在: %s" % (index, source))
                if source.stat().st_size > MAX_EMBED_ASSET_BYTES:
                    raise ValueError("custom_unit.assets[%d] 超过 32MB 上限" % index)
                data = source.read_bytes()
            else:
                raise ValueError(
                    "custom_unit.assets[%d] 需要 data_base64 或 source_path" % index)
            if not data:
                raise ValueError("custom_unit.assets[%d] 内容为空" % index)
            if len(data) > MAX_EMBED_ASSET_BYTES:
                raise ValueError("custom_unit.assets[%d] 超过 32MB 上限" % index)
            total_size += len(data)
            if total_size > MAX_EMBED_ASSET_TOTAL:
                raise ValueError("custom_unit.assets 总大小超过 64MB 上限")
            assets.append({
                "member": member,
                "data_base64": base64.b64encode(data).decode("ascii"),
                "size": len(data),
            })
    raw_skills = spec.get("skills")
    if raw_skills is None:
        raw_skills = [spec.get("ability") or {}]
    if not isinstance(raw_skills, list) or not 1 <= len(raw_skills) <= 4:
        raise ValueError("custom_unit.skills 必须是 1..4 个技能对象")
    skills = [_normalize_skill(unit_id, item, index, len(raw_skills))
              for index, item in enumerate(raw_skills)]
    sound = spec.get("sound")
    if sound:
        if not isinstance(sound, dict):
            raise ValueError("custom_unit.sound 必须是对象")
        sound_id = str(sound.get("id") or (unit_id + "Cast"))
        if not _ID_RE.match(sound_id):
            raise ValueError("custom_unit.sound.id 必须是合法声音 ID")
        sound_file = str(sound.get("file") or ("Assets\\Sounds\\%s.wav" % sound_id))
        sound_file = sound_file.replace("/", "\\")
        if not re.match(r"^Assets\\Sounds\\[A-Za-z0-9_]{2,64}\.wav$", sound_file):
            raise ValueError("custom_unit.sound.file 必须是 Assets\\Sounds\\<name>.wav")
        sound = {"id": sound_id, "file": sound_file}
    mount_mode = str(spec.get("mount_mode") or "actor")
    if mount_mode not in ("rider", "actor"):
        raise ValueError("custom_unit.mount_mode 只支持 rider/actor")
    raw_upgrade = spec.get("upgrade")
    upgrade = None
    if raw_upgrade:
        if not isinstance(raw_upgrade, dict):
            raise ValueError("custom_unit.upgrade 必须是对象")
        damage_skills = [item for item in skills
                         if item["type"] in ("damage", "aoe")]
        cooldown_delta = max(0, min(60, int(
            raw_upgrade.get("cooldown_delta") or 0)))
        life_bonus = max(0, min(100000, int(
            raw_upgrade.get("life_bonus") or 0)))
        armor_bonus = max(0, min(50, int(
            raw_upgrade.get("armor_bonus") or 0)))
        if not damage_skills and not (cooldown_delta or life_bonus
                                      or armor_bonus):
            raise ValueError("custom_unit.upgrade 需要 damage/aoe 技能或 "
                             "cooldown_delta/life_bonus/armor_bonus")
        upgrade_id = str(raw_upgrade.get("id") or (unit_id + "Upgrade"))
        if not _ID_RE.match(upgrade_id):
            raise ValueError("custom_unit.upgrade.id 必须是合法升级 ID")
        default_bonus = max(item["damage"] for item in damage_skills) \
            if damage_skills else 0
        raw_bonus = raw_upgrade.get("damage_bonus")
        upgrade = {
            "id": upgrade_id,
            "name": str(raw_upgrade.get("name") or "Overcharge Matrix")[:40],
            "damage_bonus": max(0, min(100000, int(
                default_bonus if raw_bonus is None else raw_bonus))),
            "cooldown_delta": cooldown_delta,
            "life_bonus": life_bonus,
            "armor_bonus": armor_bonus,
            "at_seconds": max(5, min(120, int(
                raw_upgrade.get("at_seconds") or 20))),
        }
    return {
        "id": unit_id,
        "parent": parent,
        "model": model,
        "model_path": model_path,
        "portrait": portrait,
        "icon": icon,
        "scale": scale,
        "scale_x": scale_x,
        "scale_y": scale_y,
        "scale_z": scale_z,
        "attach_model": spec.get("attach_model") or "",
        "mount_mode": mount_mode,
        "life": max(1, min(100000, int(spec.get("life") or 1000))),
        "speed": max(0.1, min(20.0, float(spec.get("speed") or 2.5))),
        "armor": armor,
        "shields": shields,
        "shield_regen": shield_regen,
        "shield_regen_delay": shield_regen_delay,
        "life_regen": life_regen,
        "energy": energy,
        "energy_regen": energy_regen,
        "radius": radius,
        "sight": sight,
        "food": food,
        "cost_minerals": cost_minerals,
        "cost_vespene": cost_vespene,
        "assets": assets,
        "sound": sound,
        "skills": skills,
        "ability": skills[0],
        "upgrade": upgrade,
    }


def _beep_wav() -> bytes:
    """生成 0.35 秒双音 WAV，作为可随 mod 打包的自定义音频资产。"""
    rate = 22050
    seconds = 0.35
    frames = int(rate * seconds)
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(rate)
        payload = bytearray()
        for i in range(frames):
            t = i / rate
            envelope = min(1.0, i / (rate * 0.02), (frames - i) / (rate * 0.05))
            value = (math.sin(2 * math.pi * 880 * t) * 0.55
                     + math.sin(2 * math.pi * 1320 * t) * 0.25) * envelope
            payload.extend(struct.pack("<h", int(max(-1.0, min(1.0, value)) * 32767)))
        handle.writeframes(bytes(payload))
    return buffer.getvalue()


SKILL_ICONS = {
    "damage": r"Assets\Textures\btn-ability-protoss-prismaticbeam-color.dds",
    "aoe": r"Assets\Textures\btn-ability-protoss-psistorm-color.dds",
    "summon": r"Assets\Textures\btn-unit-protoss-carrier.dds",
    "heal": r"Assets\Textures\btn-ability-protoss-shieldbattery-color.dds",
    "slow": r"Assets\Textures\btn-ability-protoss-gravitonbeam-color.dds",
    "stun": r"Assets\Textures\btn-ability-protoss-blackhole-color.dds",
    "shield": r"Assets\Textures\btn-ability-protoss-arcshield.dds",
    "haste": r"Assets\Textures\btn-ability-protoss-chronoboost.dds",
    "lifesteal": r"Assets\Textures\btn-ability-zerg-leech.dds",
    "dot": r"Assets\Textures\btn-ability-zerg-acidspores.dds",
}
SKILL_HOTKEYS = ("Q", "W", "E", "R")


def _skill_abil_xml(skill: dict) -> str:
    aid = skill["id"]
    button = aid + "Button"
    if skill["type"] in ("heal", "shield", "haste", "lifesteal"):
        return f'''  <CAbilEffectInstant id="{aid}">
    <EditorCategories value="Race:Zerg,AbilityorEffectType:Units"/>
    <Effect index="0" value="{aid}Set"/>
    <Cost index="0"><Cooldown Link="{aid}CD" TimeUse="{skill["cooldown"]:.3f}"/></Cost>
    <CmdButtonArray index="0" DefaultButtonFace="{button}"/>
  </CAbilEffectInstant>'''
    alignment = ('    <Alignment value="Negative"/>\n'
                 if skill["type"] in ("damage", "aoe", "slow", "stun", "dot")
                 else "")
    return f'''  <CAbilEffectTarget id="{aid}">
    <EditorCategories value="Race:Zerg,AbilityorEffectType:Units"/>
{alignment}    <Effect index="0" value="{aid}Set"/>
    <CooldownArray index="0" Link="{aid}CD"/>
    <Cost index="0"><Cooldown Link="{aid}CD" TimeUse="{skill["cooldown"]:.3f}"/></Cost>
    <Range index="0" value="{skill["range"]:.3f}"/>
    <Arc value="360"/>
    <PrepTime index="0" value="0.5"/>
    <CmdButtonArray index="0" DefaultButtonFace="{button}"/>
    <TargetFilters index="0" value="Visible;Self,Ally,Invulnerable,Dead"/>
  </CAbilEffectTarget>'''


def _skill_effect_xml(skill: dict) -> str:
    aid = skill["id"]
    kind = skill["type"]
    if skill.get("visual") == "missile" and kind in ("damage", "aoe", "dot"):
        if kind == "damage":
            impact = aid + "Damage"
            extra = f'''  <CEffectDamage id="{aid}Damage">
    <Amount value="{skill["damage"]}"/>
    <Kind value="Spell"/>
  </CEffectDamage>'''
        elif kind == "aoe":
            impact = aid + "Search"
            extra = f'''  <CEffectEnumArea id="{aid}Search">
    <ImpactLocation Value="TargetUnit"/>
    <SearchFilters value="-;Ally,Neutral,Self,Invulnerable,Dead,Hidden"/>
    <AreaArray Radius="{skill["radius"]:.3f}" Effect="{aid}Damage"/>
  </CEffectEnumArea>
  <CEffectDamage id="{aid}Damage">
    <Amount value="{skill["damage"]}"/>
    <Kind value="Spell"/>
  </CEffectDamage>'''
        else:
            impact = aid + "Apply"
            extra = f'''  <CEffectApplyBehavior id="{aid}Apply">
    <Behavior value="{aid}Buff"/>
  </CEffectApplyBehavior>
  <CEffectDamage id="{aid}Tick">
    <Amount value="{skill["damage"]}"/>
    <Kind value="Spell"/>
  </CEffectDamage>'''
        return f'''  <CEffectSet id="{aid}Set">
    <EffectArray index="0" value="{aid}LM"/>
  </CEffectSet>
  <CEffectLaunchMissile id="{aid}LM">
    <LaunchLocation Value="CasterUnit"/>
    <ImpactEffect value="{impact}"/>
    <AmmoUnit value="CycloneMissile"/>
    <Movers Link="CycloneMissileLeft"/>
  </CEffectLaunchMissile>
''' + extra
    if kind == "damage":
        return f'''  <CEffectSet id="{aid}Set">
    <EffectArray index="0" value="{aid}Damage"/>
  </CEffectSet>
  <CEffectDamage id="{aid}Damage">
    <Amount value="{skill["damage"]}"/>
    <Kind value="Spell"/>
  </CEffectDamage>'''
    if kind == "aoe":
        return f'''  <CEffectSet id="{aid}Set">
    <EffectArray index="0" value="{aid}Search"/>
  </CEffectSet>
  <CEffectEnumArea id="{aid}Search">
    <ImpactLocation Value="TargetUnit"/>
    <SearchFilters value="-;Ally,Neutral,Self,Invulnerable,Dead,Hidden"/>
    <AreaArray Radius="{skill["radius"]:.3f}" Effect="{aid}Damage"/>
  </CEffectEnumArea>
  <CEffectDamage id="{aid}Damage">
    <Amount value="{skill["damage"]}"/>
    <Kind value="Spell"/>
  </CEffectDamage>'''
    if kind == "dot":
        return f'''  <CEffectSet id="{aid}Set">
    <EffectArray index="0" value="{aid}Apply"/>
  </CEffectSet>
  <CEffectApplyBehavior id="{aid}Apply">
    <Behavior value="{aid}Buff"/>
  </CEffectApplyBehavior>
  <CEffectDamage id="{aid}Tick">
    <Amount value="{skill["damage"]}"/>
    <Kind value="Spell"/>
  </CEffectDamage>'''
    if kind in ("shield", "haste", "lifesteal"):
        return f'''  <CEffectSet id="{aid}Set">
    <EffectArray index="0" value="{aid}Apply"/>
  </CEffectSet>
  <CEffectApplyBehavior id="{aid}Apply">
    <WhichUnit Value="Caster"/>
    <Behavior value="{aid}Buff"/>
  </CEffectApplyBehavior>'''
    if kind in ("slow", "stun"):
        return f'''  <CEffectSet id="{aid}Set">
    <EffectArray index="0" value="{aid}Apply"/>
  </CEffectSet>
  <CEffectApplyBehavior id="{aid}Apply">
    <Behavior value="{aid}Buff"/>
  </CEffectApplyBehavior>'''
    if kind == "summon":
        lines = [f'  <CEffectSet id="{aid}Set">']
        for index in range(skill["spawn_count"]):
            lines.append('    <EffectArray index="%d" value="%sCreate%d"/>'
                         % (index, aid, index + 1))
        lines.append('  </CEffectSet>')
        for index in range(skill["spawn_count"]):
            lines.append(f'''  <CEffectCreateUnit id="{aid}Create{index + 1}">
    <WhichLocation Value="TargetUnit"/>
    <SpawnUnit value="{_xml(skill["summon_unit"])}"/>
    <SpawnRange value="4"/>
  </CEffectCreateUnit>''')
        return "\n".join(lines)
    # heal: 自疗，目标固定为施法者。
    return f'''  <CEffectSet id="{aid}Set">
    <EffectArray index="0" value="{aid}Heal"/>
  </CEffectSet>
  <CEffectModifyUnit id="{aid}Heal">
    <VitalArray index="Life">
      <Change value="{skill["heal"]}"/>
    </VitalArray>
    <ImpactUnit Value="Source"/>
  </CEffectModifyUnit>'''


def _skill_behavior_xml(skill: dict) -> str:
    aid = skill["id"]
    kind = skill["type"]
    if kind == "slow":
        modification = '    <Modification MoveSpeedMultiplier="0.5"/>'
        alignment = "Negative"
    elif kind == "stun":
        modification = ('    <Modification>\n'
                        '      <StateFlags index="Stun" value="1"/>\n'
                        '    </Modification>')
        alignment = "Negative"
    elif kind == "shield":
        modification = ('    <Modification>\n'
                        '      <VitalMaxIncreaseAffectsCurrentArray '
                        'index="Shields" value="1"/>\n'
                        '      <VitalMaxArray index="Shields" value="%d"/>\n'
                        '    </Modification>' % skill["shield"])
        alignment = "Positive"
    elif kind == "haste":
        modification = ('    <Modification AttackSpeedMultiplier="%.3f"/>'
                        % skill["multiplier"])
        alignment = "Positive"
    elif kind == "dot":
        modification = ('    <Period value="1.000"/>\n'
                        '    <PeriodicEffect value="%sTick"/>' % aid)
        alignment = "Negative"
    else:
        modification = ('    <Modification>\n'
                        '      <VitalDamageLeechArray index="Life">\n'
                        '        <KindArray index="Spell" value="0.3"/>\n'
                        '      </VitalDamageLeechArray>\n'
                        '    </Modification>')
        alignment = "Positive"
    return f'''  <CBehaviorBuff id="{aid}Buff">
    <Alignment value="{alignment}"/>
    <EditorCategories value="AbilityorEffectType:Units"/>
    <Duration value="{skill["duration"]:.3f}"/>
{modification}
  </CBehaviorBuff>'''


def _skill_button_xml(skill: dict, index: int) -> str:
    aid = skill["id"]
    icon = SKILL_ICONS.get(skill["type"], SKILL_ICONS["damage"])
    hotkey = SKILL_HOTKEYS[index % len(SKILL_HOTKEYS)]
    return f'''  <CButton id="{aid}Button">
    <Icon value="{icon}"/>
    <Tooltip value="{_xml(skill["name"])}"/>
    <Name value="{_xml(skill["name"])}"/>
    <Hotkey value="{hotkey}"/>
  </CButton>'''


def gamedata_operations(spec: dict) -> dict:
    spec = normalize_spec(spec)
    unit_id = spec["id"]
    parent = spec["parent"]
    model = spec["model"]
    skills = spec["skills"]
    layout_lines = [
        '      <LayoutButtons Face="Move" Type="AbilCmd" AbilCmd="move,Move" Row="0" Column="0"/>',
        '      <LayoutButtons Face="Stop" Type="AbilCmd" AbilCmd="stop,Stop" Row="0" Column="1"/>',
        '      <LayoutButtons Face="Attack" Type="AbilCmd" AbilCmd="attack,Execute" Row="0" Column="2"/>',
        '      <LayoutButtons Face="MoveHoldPosition" Type="AbilCmd" AbilCmd="move,HoldPos" Row="0" Column="3"/>',
        '      <LayoutButtons Face="MovePatrol" Type="AbilCmd" AbilCmd="move,Patrol" Row="1" Column="0"/>',
    ]
    abil_lines = []
    slots = ((1, 1), (1, 2), (1, 3), (2, 0))
    for index, skill in enumerate(skills):
        row, column = slots[index]
        layout_lines.append(
            '      <LayoutButtons Face="%sButton" Type="AbilCmd" '
            'AbilCmd="%s,Execute" Row="%d" Column="%d"/>'
            % (skill["id"], skill["id"], row, column))
        abil_lines.append('    <AbilArray index="%d" Link="%s"/>'
                          % (4 + index, skill["id"]))
    stat_lines = []
    if spec.get("armor") is not None:
        stat_lines.append(f'    <LifeArmor value="{int(spec["armor"])}"/>')
        stat_lines.append(f'    <LifeArmorLevel value="{int(spec["armor"])}"/>')
    if spec.get("shields") is not None:
        stat_lines.append(f'    <ShieldsStart value="{int(spec["shields"])}"/>')
        stat_lines.append(f'    <ShieldsMax value="{int(spec["shields"])}"/>')
    if spec.get("shield_regen_delay") is not None:
        stat_lines.append(
            f'    <ShieldRegenDelay value="{float(spec["shield_regen_delay"]):.3f}"/>')
    if spec.get("shield_regen") is not None:
        stat_lines.append(
            f'    <ShieldRegenRate value="{float(spec["shield_regen"]):.3f}"/>')
    if spec.get("life_regen") is not None:
        stat_lines.append(
            f'    <LifeRegenRate value="{float(spec["life_regen"]):.4f}"/>')
    if spec.get("energy") is not None:
        stat_lines.append(f'    <EnergyStart value="{int(spec["energy"])}"/>')
        stat_lines.append(f'    <EnergyMax value="{int(spec["energy"])}"/>')
    if spec.get("energy_regen") is not None:
        stat_lines.append(
            f'    <EnergyRegenRate value="{float(spec["energy_regen"]):.4f}"/>')
    if spec.get("radius") is not None:
        stat_lines.append(f'    <Radius value="{float(spec["radius"]):.4f}"/>')
    if spec.get("sight") is not None:
        stat_lines.append(f'    <Sight value="{int(spec["sight"])}"/>')
    if spec.get("food") is not None:
        stat_lines.append(f'    <Food value="{int(spec["food"])}"/>')
    if spec.get("cost_minerals") is not None:
        stat_lines.append(
            f'    <CostResource index="Minerals" value="{int(spec["cost_minerals"])}"/>')
    if spec.get("cost_vespene") is not None:
        stat_lines.append(
            f'    <CostResource index="Vespene" value="{int(spec["cost_vespene"])}"/>')
    unit_xml = f'''<?xml version="1.0" encoding="utf-8"?>
<Catalog>
  <CUnit id="{unit_id}" parent="{parent}">
    <LifeMax value="{spec["life"]}"/>
    <LifeStart value="{spec["life"]}"/>
    <Speed value="{spec["speed"]:.3f}"/>
{chr(10).join(stat_lines)}
{chr(10).join(abil_lines)}
    <CardLayouts index="0">
{chr(10).join(layout_lines)}
    </CardLayouts>
  </CUnit>
</Catalog>'''
    abil_xml = ('<?xml version="1.0" encoding="utf-8"?>\n<Catalog>\n'
                + "\n".join(_skill_abil_xml(skill) for skill in skills)
                + "\n</Catalog>")
    effect_xml = ('<?xml version="1.0" encoding="utf-8"?>\n<Catalog>\n'
                  + "\n".join(_skill_effect_xml(skill) for skill in skills)
                  + "\n</Catalog>")
    button_xml = ('<?xml version="1.0" encoding="utf-8"?>\n<Catalog>\n'
                  + "\n".join(_skill_button_xml(skill, index)
                              for index, skill in enumerate(skills))
                  + "\n</Catalog>")
    behavior_xml = ('<?xml version="1.0" encoding="utf-8"?>\n<Catalog>\n'
                    + "\n".join(_skill_behavior_xml(skill) for skill in skills
                                if skill["type"] in ("slow", "stun", "shield",
                                                     "haste", "lifesteal",
                                                     "dot"))
                    + "\n</Catalog>")
    has_behavior = any(skill["type"] in ("slow", "stun", "shield", "haste",
                                         "lifesteal", "dot")
                       for skill in skills)
    upgrade = spec.get("upgrade")
    upgrade_xml = ""
    if upgrade:
        refs = []
        if upgrade["damage_bonus"] > 0:
            refs.extend(
                '    <EffectArray Reference="Effect,%sDamage,Amount" Value="%d"/>'
                % (skill["id"], upgrade["damage_bonus"])
                for skill in skills if skill["type"] in ("damage", "aoe"))
        if upgrade["cooldown_delta"] > 0:
            refs.extend(
                '    <EffectArray Operation="Subtract" '
                'Reference="Abil,%s,Cost[0].Cooldown.TimeUse" Value="%d"/>'
                % (skill["id"], upgrade["cooldown_delta"])
                for skill in skills)
        if upgrade["life_bonus"] > 0:
            refs.append('    <EffectArray Reference="Unit,%s,LifeMax" '
                        'Value="%d"/>' % (unit_id, upgrade["life_bonus"]))
        if upgrade["armor_bonus"] > 0:
            refs.append('    <EffectArray Reference="Unit,%s,LifeArmorLevel" '
                        'Value="%d"/>' % (unit_id, upgrade["armor_bonus"]))
        upgrade_xml = f'''<?xml version="1.0" encoding="utf-8"?>
<Catalog>
  <CUpgrade id="{upgrade["id"]}">
    <EditorCategories value="UpgradeType:AttackBonus"/>
{chr(10).join(refs)}
  </CUpgrade>
</Catalog>'''
    model_entries = []
    if spec.get("model_path"):
        scale_x = float(spec.get("scale_x") or spec.get("scale") or 1.0)
        scale_y = float(spec.get("scale_y") or spec.get("scale") or 1.0)
        scale_z = float(spec.get("scale_z") or spec.get("scale") or 1.0)
        scale_xml = ""
        if max(abs(scale_x - 1.0), abs(scale_y - 1.0), abs(scale_z - 1.0)) > 1e-4:
            scale_value = "%.6f,%.6f,%.6f" % (scale_x, scale_y, scale_z)
            scale_xml = (f'\n    <ScaleMin value="{scale_value}"/>'
                         f'\n    <ScaleMax value="{scale_value}"/>')
        model_entries.append(
            f'  <CModel id="{unit_id}">\n'
            f'    <Model value="{_xml(spec["model_path"])}"/>{scale_xml}\n'
            f'  </CModel>')
    if spec.get("portrait"):
        model_entries.append(
            f'  <CModel id="{unit_id}Portrait">\n'
            f'    <Model value="{_xml(spec["portrait"])}"/>\n'
            f'  </CModel>')
    model_xml = ""
    if model_entries:
        model_xml = ('<?xml version="1.0" encoding="utf-8"?>\n<Catalog>\n'
                     + "\n".join(model_entries) + "\n</Catalog>")
    actor_fields = []
    if spec.get("model_path"):
        actor_fields.append(f'    <Model value="{unit_id}"/>')
    else:
        actor_fields.append(f'    <Model value="{model}"/>')
    if spec.get("portrait"):
        actor_fields.append(f'    <PortraitModel value="{unit_id}Portrait"/>')
    if spec.get("icon"):
        actor_fields.append(f'    <UnitIcon value="{_xml(spec["icon"])}"/>')
    actor_xml = f'''<?xml version="1.0" encoding="utf-8"?>
<Catalog>
  <CActorUnit id="{unit_id}" parent="GenericUnitStandard" unitName="{unit_id}">
{chr(10).join(actor_fields)}
  </CActorUnit>'''
    if spec.get("attach_model") and spec.get("mount_mode") == "actor":
        actor_xml += f'''
  <CActorModel id="{unit_id}Mount" parent="ModelAddition">
    <Model value="{spec["attach_model"]}"/>
    <Host Subject="_Unit"/>
    <HostSiteOps Ops="SOpAttachOverhead"/>
    <On Terms="UnitBirth.{unit_id}" Send="Create"/>
  </CActorModel>'''
    actor_xml += "\n</Catalog>"
    includes = ('<Includes>'
                '<Catalog path="GameData/UnitData.xml"/>'
                '<Catalog path="GameData/AbilData.xml"/>'
                '<Catalog path="GameData/EffectData.xml"/>'
                '<Catalog path="GameData/ButtonData.xml"/>'
                '<Catalog path="GameData/ActorData.xml"/>')
    sounds = []
    if spec.get("sound"):
        sounds.append(spec["sound"])
    sounds.extend(skill["sound"] for skill in skills if skill.get("sound"))
    sounds = list({item["id"]: item for item in sounds}.values())
    if has_behavior:
        includes += '<Catalog path="GameData/BehaviorData.xml"/>'
    if upgrade:
        includes += '<Catalog path="GameData/UpgradeData.xml"/>'
    if sounds:
        includes += '<Catalog path="GameData/SoundData.xml"/>'
    if model_xml:
        includes += '<Catalog path="GameData/ModelData.xml"/>'
    includes += '</Includes>'
    operations = [
        {"op": "replace", "member": r"Base.SC2Data\GameData\UnitData.xml", "text": unit_xml},
        {"op": "replace", "member": r"Base.SC2Data\GameData\AbilData.xml", "text": abil_xml},
        {"op": "replace", "member": r"Base.SC2Data\GameData\ButtonData.xml", "text": button_xml},
        {"op": "add", "member": r"Base.SC2Data\GameData\EffectData.xml", "text": effect_xml},
        {"op": "add", "member": r"Base.SC2Data\GameData\ActorData.xml", "text": actor_xml},
    ]
    if model_xml:
        operations.append({"op": "add",
                           "member": r"Base.SC2Data\GameData\ModelData.xml",
                           "text": model_xml})
    if has_behavior:
        operations.append({"op": "add",
                           "member": r"Base.SC2Data\GameData\BehaviorData.xml",
                           "text": behavior_xml})
    if upgrade:
        operations.append({"op": "add",
                           "member": r"Base.SC2Data\GameData\UpgradeData.xml",
                           "text": upgrade_xml})
    if sounds:
        nl = chr(10)
        entries = nl.join(
            nl.join(['  <CSound id="%s">' % item["id"],
                     '    <AssetArray File="%s" FacialGroup=""/>'
                     % _xml(item["file"]),
                     '    <Volume value="-6.000000,-6.000000"/>',
                     '  </CSound>'])
            for item in sounds)
        sound_xml = ('<?xml version="1.0" encoding="utf-8"?>' + nl
                     + '<Catalog>' + nl + entries + nl + '</Catalog>')
        operations.append({"op": "add",
                           "member": r"Base.SC2Data\GameData\SoundData.xml",
                           "text": sound_xml})
        for sound_file in {item["file"] for item in sounds}:
            operations.append({
                "op": "add", "member": sound_file,
                "data_base64": base64.b64encode(_beep_wav()).decode("ascii")})
    for asset in spec.get("assets") or []:
        operations.append({
            "op": "add", "member": asset["member"],
            "data_base64": asset["data_base64"],
        })
    operations.append({"op": "add", "member": r"Base.SC2Data\GameData.xml",
                       "text": includes})
    return {"operations": operations}


SCRIPT = r'''include "TriggerLibs/NativeLib"

const int CU_PLAYER = 1;
const int CU_ENEMY = 3;
const int CU_HERO_X = 100;
const int CU_HERO_Y = 100;
const int CU_TARGET_X = 108;
const int CU_TARGET_Y = 100;
const int CU_TARGET_HP = @@TARGET_HP@@;

unit gv_hero;
unit gv_target;
unit gv_mount;
trigger gt_tick;
trigger gt_cd;
trigger gt_end;
trigger gt_created;
int gv_tick;
int gv_casts;
int gv_soundCalls;
int gv_targetHp0;
int gv_board;
int gv_skillCount;
int gv_totalCasts;
int gv_summoned;
int gv_missiles;
int gv_heroLifeStart;
int gv_healGain;
int gv_slowed;
int gv_stunned;
int gv_shielded;
int gv_hasted;
int gv_leeched;
int gv_dotted;
int gv_dotTicks;
int gv_upgraded;
int gv_upgradeTick;
int gv_hpAtUpgrade;
int gv_postUpgradeDamage;
int gv_lifeMaxBefore;
int gv_lifeMaxAfter;
int gv_cooldownBefore;
int gv_cooldownAfter;
int gv_skill0CastTick;
int gv_targetDamage;
int gv_lastTargetHp;
int gv_damageAtUpgrade;
int gv_upgradeDlgTicks;
int gv_upgradeDlg;
int[4] gv_skillType;
int[4] gv_skillCasts;
string[4] gv_skillAbil;
string[4] gv_skillName;
string[4] gv_skillBuff;
string[4] gv_skillSound;
int[4] gv_skillSoundCalls;
fixed[4] gv_skillCd;
fixed[4] gv_skillCdSet;
fixed[4] gv_skillCdMax;
fixed gv_cooldown;
fixed gv_cooldownAfterCast;
fixed gv_abilityCooldown;
fixed gv_abilityCooldownAfterCast;
fixed gv_cooldownMax;
fixed gv_abilityCooldownMax;

void cuUpdateHud()
{
    BoardItemSetText(gv_board, 1, 1, StringToText("Unit"));
    BoardItemSetText(gv_board, 2, 1, StringToText("@@UNIT_NAME@@"));
    BoardItemSetText(gv_board, 1, 2, StringToText("Kits"));
    BoardItemSetText(gv_board, 2, 2, StringToText("@@SKILL_LINE@@"));
    BoardItemSetText(gv_board, 1, 3, StringToText("Casts"));
    BoardItemSetText(gv_board, 2, 3, IntToText(gv_totalCasts));
    BoardItemSetText(gv_board, 1, 4, StringToText("Target HP"));
    BoardItemSetText(gv_board, 2, 4, IntToText(0));
    if (gv_target != null) {
        BoardItemSetText(gv_board, 2, 4,
            IntToText(FixedToInt(UnitGetPropertyFixed(gv_target, c_unitPropLife, c_unitPropCurrent))));
    }
    BoardItemSetText(gv_board, 1, 5, StringToText("Unit HP"));
    BoardItemSetText(gv_board, 2, 5, IntToText(0));
    if (gv_hero != null) {
        BoardItemSetText(gv_board, 2, 5,
            IntToText(FixedToInt(UnitGetPropertyFixed(gv_hero, c_unitPropLife, c_unitPropCurrent))));
    }
    BoardItemSetText(gv_board, 1, 6, StringToText("Healed"));
    BoardItemSetText(gv_board, 2, 6, IntToText(gv_healGain));
    BoardItemSetText(gv_board, 1, 7, StringToText("Summoned"));
    BoardItemSetText(gv_board, 2, 7, IntToText(gv_summoned)
                     + StringToText("/") + IntToText(gv_missiles));
    BoardItemSetText(gv_board, 1, 8, StringToText("Tick"));
    BoardItemSetText(gv_board, 2, 8, IntToText(gv_tick));
    BoardItemSetText(gv_board, 1, 9, StringToText("Status"));
    BoardItemSetText(gv_board, 2, 9, StringToText("LIVE"));
    BoardItemSetText(gv_board, 1, 10, StringToText("Mount"));
    BoardItemSetText(gv_board, 2, 10, StringToText("@@ATTACH_NAME@@"));
    BoardItemSetText(gv_board, 1, 11, StringToText("Sound"));
    BoardItemSetText(gv_board, 2, 11, StringToText("@@SOUND_NAME@@"));
    BoardItemSetText(gv_board, 1, 12, StringToText("Cooldowns"));
    BoardItemSetText(gv_board, 2, 12, IntToText(FixedToInt(gv_skillCd[0]))
                     + StringToText("/") + IntToText(FixedToInt(gv_skillCd[1]))
                     + StringToText("/") + IntToText(FixedToInt(gv_skillCd[2]))
                     + StringToText("/") + IntToText(FixedToInt(gv_skillCd[3])));
    BoardItemSetText(gv_board, 1, 13, StringToText("Control"));
    BoardItemSetText(gv_board, 2, 13, IntToText(gv_slowed)
                     + StringToText("/") + IntToText(gv_stunned)
                     + StringToText("/") + IntToText(gv_dotted));
    BoardItemSetText(gv_board, 1, 14, StringToText("Upgrade"));
    BoardItemSetText(gv_board, 2, 14, IntToText(gv_upgraded)
                     + StringToText(" +") + IntToText(gv_postUpgradeDamage));
    BoardItemSetText(gv_board, 1, 15, StringToText("Buffs"));
    BoardItemSetText(gv_board, 2, 15, IntToText(gv_shielded)
                     + StringToText("/") + IntToText(gv_hasted)
                     + StringToText("/") + IntToText(gv_leeched));
    BoardItemSetText(gv_board, 1, 16, StringToText("UpgStats"));
    BoardItemSetText(gv_board, 2, 16, IntToText(gv_lifeMaxAfter)
                     + StringToText("/") + IntToText(gv_cooldownAfter));
}

void cuSave()
{
    bank b;
    b = BankLoad("@@BANK@@", 1);
    BankValueSetFromInt(b, "game", "tick", gv_tick);
    BankValueSetFromInt(b, "game", "spawned", 0);
    if (gv_hero != null) { BankValueSetFromInt(b, "game", "spawned", 1); }
    BankValueSetFromInt(b, "game", "casts", gv_casts);
    BankValueSetFromInt(b, "game", "totalCasts", gv_totalCasts);
    BankValueSetFromInt(b, "game", "skillCount", gv_skillCount);
    BankValueSetFromInt(b, "game", "summoned", gv_summoned);
    BankValueSetFromInt(b, "game", "missiles", gv_missiles);
    BankValueSetFromInt(b, "game", "healGain", gv_healGain);
    BankValueSetFromInt(b, "game", "slowed", gv_slowed);
    BankValueSetFromInt(b, "game", "stunned", gv_stunned);
    BankValueSetFromInt(b, "game", "dotted", gv_dotted);
    BankValueSetFromInt(b, "game", "dotTicks", gv_dotTicks);
    BankValueSetFromInt(b, "game", "shielded", gv_shielded);
    BankValueSetFromInt(b, "game", "hasted", gv_hasted);
    BankValueSetFromInt(b, "game", "leeched", gv_leeched);
    BankValueSetFromInt(b, "game", "shields", 0);
    BankValueSetFromInt(b, "game", "shieldsMax", 0);
    if (gv_hero != null) {
        BankValueSetFromInt(b, "game", "shields", FixedToInt(
            UnitGetPropertyFixed(gv_hero, c_unitPropShields, c_unitPropCurrent)));
        BankValueSetFromInt(b, "game", "shieldsMax", FixedToInt(
            UnitGetPropertyFixed(gv_hero, c_unitPropShieldsMax, c_unitPropCurrent)));
    }
    BankValueSetFromInt(b, "game", "upgraded", gv_upgraded);
    BankValueSetFromInt(b, "game", "upgradeTick", gv_upgradeTick);
    BankValueSetFromInt(b, "game", "hpAtUpgrade", gv_hpAtUpgrade);
    BankValueSetFromInt(b, "game", "postUpgradeDamage", gv_postUpgradeDamage);
    BankValueSetFromInt(b, "game", "lifeMaxBefore", gv_lifeMaxBefore);
    BankValueSetFromInt(b, "game", "lifeMaxAfter", gv_lifeMaxAfter);
    BankValueSetFromInt(b, "game", "cooldownBefore", gv_cooldownBefore);
    BankValueSetFromInt(b, "game", "cooldownAfter", gv_cooldownAfter);
    BankValueSetFromInt(b, "game", "heroLifeStart", gv_heroLifeStart);
    BankValueSetFromInt(b, "game", "skill0Casts", gv_skillCasts[0]);
    BankValueSetFromInt(b, "game", "skill1Casts", gv_skillCasts[1]);
    BankValueSetFromInt(b, "game", "skill2Casts", gv_skillCasts[2]);
    BankValueSetFromInt(b, "game", "skill3Casts", gv_skillCasts[3]);
    BankValueSetFromInt(b, "game", "skill0CdMax", FixedToInt(gv_skillCdMax[0]));
    BankValueSetFromInt(b, "game", "skill1CdMax", FixedToInt(gv_skillCdMax[1]));
    BankValueSetFromInt(b, "game", "skill2CdMax", FixedToInt(gv_skillCdMax[2]));
    BankValueSetFromInt(b, "game", "skill3CdMax", FixedToInt(gv_skillCdMax[3]));
    BankValueSetFromInt(b, "game", "soundCalls", gv_soundCalls);
    BankValueSetFromInt(b, "game", "skill0Sound", gv_skillSoundCalls[0]);
    BankValueSetFromInt(b, "game", "skill1Sound", gv_skillSoundCalls[1]);
    BankValueSetFromInt(b, "game", "skill2Sound", gv_skillSoundCalls[2]);
    BankValueSetFromInt(b, "game", "skill3Sound", gv_skillSoundCalls[3]);
    BankValueSetFromInt(b, "game", "cooldown", FixedToInt(gv_cooldown));
    BankValueSetFromInt(b, "game", "cooldownAfterCast",
                        FixedToInt(gv_cooldownAfterCast));
    BankValueSetFromInt(b, "game", "abilityCooldown", FixedToInt(gv_abilityCooldown));
    BankValueSetFromInt(b, "game", "abilityCooldownAfterCast",
                        FixedToInt(gv_abilityCooldownAfterCast));
    BankValueSetFromInt(b, "game", "cooldownMax", FixedToInt(gv_cooldownMax));
    BankValueSetFromInt(b, "game", "abilityCooldownMax",
                        FixedToInt(gv_abilityCooldownMax));
    BankValueSetFromInt(b, "game", "targetHp0", gv_targetHp0);
    BankValueSetFromInt(b, "game", "targetHp", 0);
    if (gv_target != null) {
        BankValueSetFromInt(b, "game", "targetHp",
            FixedToInt(UnitGetPropertyFixed(gv_target, c_unitPropLife, c_unitPropCurrent)));
    }
    BankValueSetFromInt(b, "game", "unitLife", 0);
    if (gv_hero != null) {
        BankValueSetFromInt(b, "game", "unitLife",
            FixedToInt(UnitGetPropertyFixed(gv_hero, c_unitPropLife, c_unitPropCurrent)));
    }
    BankValueSetFromInt(b, "game", "mount", 0);
    if (gv_mount != null && UnitIsAlive(gv_mount)) {
        BankValueSetFromInt(b, "game", "mount", 1);
    }
    BankValueSetFromInt(b, "game", "status", 1);
    if (gv_hero == null || !UnitIsAlive(gv_hero)) {
        BankValueSetFromInt(b, "game", "status", 2);
    }
    BankSave(b);
    cuUpdateHud();
}

void cuSpawnTarget()
{
    unitgroup ug;
    ug = UnitCreate(1, "@@TARGET_UNIT@@", c_unitCreateIgnorePlacement,
                    CU_ENEMY, Point(IntToFixed(CU_TARGET_X), IntToFixed(CU_TARGET_Y)), 0.0);
    gv_target = UnitGroupUnit(ug, 1);
    if (gv_target != null) {
        UnitSetPropertyFixed(gv_target, c_unitPropLifeMax, IntToFixed(CU_TARGET_HP));
        UnitSetPropertyFixed(gv_target, c_unitPropLife, IntToFixed(CU_TARGET_HP));
    }
    gv_lastTargetHp = CU_TARGET_HP;
}

bool cuCreatedFunc(bool testConds, bool runActions)
{
    unit u;
    string t;
    if (!runActions) { return true; }
    u = EventUnitCreatedUnit();
    if (u == null) { return true; }
    if (UnitGetOwner(u) == CU_PLAYER) {
        t = UnitGetType(u);
        if (t == "CycloneMissile") { gv_missiles += 1; }
        else if (t != "@@UNIT@@") { gv_summoned += 1; }
    }
    return true;
}

void cuTryCast(int i)
{
    string abil;
    if (gv_hero == null || !UnitIsAlive(gv_hero)) { return; }
    abil = gv_skillAbil[i];
    if (gv_skillType[i] == 3 || (gv_skillType[i] >= 6
                                 && gv_skillType[i] <= 8)) {
        UnitIssueOrder(gv_hero, Order(AbilityCommand(abil, 0)),
                       c_orderQueueReplace);
    }
    else {
        if (gv_target == null || !UnitIsAlive(gv_target)) { return; }
        if (gv_skillType[i] == 2 && gv_summoned >= 8) { return; }
        UnitIssueOrder(gv_hero,
            OrderTargetingUnit(AbilityCommand(abil, 0), gv_target),
            c_orderQueueReplace);
    }
    gv_skillCasts[i] += 1;
    gv_totalCasts += 1;
    gv_casts += 1;
    gv_soundCalls += 1;
    gv_skillSoundCalls[i] += 1;
    gv_skillCd[i] = gv_skillCdSet[i];
    if (i == 0) {
        gv_cooldownAfterCast = gv_skillCdSet[0];
        gv_abilityCooldownAfterCast = gv_skillCdSet[0];
        gv_skill0CastTick = gv_tick;
    }
    TextTagCreate(StringToText(gv_skillName[i]), 20, UnitGetPosition(gv_hero),
                  2.0, true, false, PlayerGroupSingle(CU_PLAYER));
    SoundPlayForPlayer(SoundLink(gv_skillSound[i], 0), CU_PLAYER,
                       PlayerGroupSingle(CU_PLAYER), 80.0, 0.0);
    cuSave();
}

void cuApplyUpgrade()
{
    if ("@@UPGRADE@@" == "") { return; }
    gv_lifeMaxBefore = 0;
    if (gv_hero != null) {
        gv_lifeMaxBefore = FixedToInt(UnitGetPropertyFixed(
            gv_hero, c_unitPropLifeMax, c_unitPropCurrent));
    }
    TechTreeUpgradeAddLevel(CU_PLAYER, "@@UPGRADE@@", 1);
    gv_lifeMaxAfter = gv_lifeMaxBefore;
    if (gv_hero != null) {
        gv_lifeMaxAfter = FixedToInt(UnitGetPropertyFixed(
            gv_hero, c_unitPropLifeMax, c_unitPropCurrent));
    }
    gv_upgraded = 1;
    gv_upgradeTick = gv_tick;
    gv_hpAtUpgrade = 0;
    if (gv_target != null) {
        gv_hpAtUpgrade = FixedToInt(UnitGetPropertyFixed(
            gv_target, c_unitPropLife, c_unitPropCurrent));
    }
    gv_damageAtUpgrade = gv_targetDamage;
    gv_postUpgradeDamage = 0;
    gv_upgradeDlg = DialogCreate(520, 64, c_anchorCenter, 0, 120, true);
    DialogSetTitle(gv_upgradeDlg, StringToText(""));
    libNtve_gf_CreateDialogItemLabel(gv_upgradeDlg, 490, 30, c_anchorTop, 0, 18,
        StringToText("SYSTEM UPGRADE - @@UPGRADE_NAME@@ @@UPGRADE_SUMMARY@@"),
        Color(100.0, 100.0, 100.0), true, 2.0);
    DialogSetVisible(gv_upgradeDlg, PlayerGroupSingle(CU_PLAYER), true);
    gv_upgradeDlgTicks = 6;
    TextTagCreate(StringToText("UPGRADE ONLINE"), 24, UnitGetPosition(gv_hero),
                  2.5, true, false, PlayerGroupSingle(CU_PLAYER));
    SoundPlayForPlayer(SoundLink("@@SOUND@@", 0), CU_PLAYER,
                       PlayerGroupSingle(CU_PLAYER), 80.0, 0.0);
    cuSave();
}

bool cuTickFunc(bool testConds, bool runActions)
{
    int i;
    int life;
    int maxLife;
    if (!runActions) { return true; }
    gv_tick += 1;
    if (gv_target == null || !UnitIsAlive(gv_target)) { cuSpawnTarget(); }
    if (gv_upgraded == 0 && "@@UPGRADE@@" != "" && gv_tick >= @@UPGRADE_TICK@@) {
        cuApplyUpgrade();
    }
    if (gv_hero != null && gv_mount != null && UnitIsAlive(gv_hero) && UnitIsAlive(gv_mount)) {
        UnitSetPosition(gv_mount, UnitGetPosition(gv_hero), true);
    }
    if (gv_hero != null && UnitIsAlive(gv_hero)) {
        for (i = 0; i < gv_skillCount; i += 1) {
            if (gv_skillCd[i] > 0.0) {
                gv_skillCd[i] -= 1.0;
            }
            else {
                cuTryCast(i);
            }
        }
        gv_cooldown = UnitGetCooldown(gv_hero, gv_skillAbil[0] + "CD");
        gv_abilityCooldown = UnitAbilityGetCooldown(
            gv_hero, gv_skillAbil[0], gv_skillAbil[0] + "CD");
        life = FixedToInt(UnitGetPropertyFixed(
            gv_hero, c_unitPropLife, c_unitPropCurrent));
        if (life > gv_heroLifeStart) { gv_healGain = life - gv_heroLifeStart; }
        for (i = 0; i < gv_skillCount; i += 1) {
            if (gv_skillType[i] == 6) {
                if (UnitGetPropertyFixed(gv_hero, c_unitPropShields,
                                         c_unitPropCurrent) > 0.0
                    || UnitGetPropertyFixed(gv_hero, c_unitPropShieldsMax,
                                            c_unitPropCurrent) > 0.0) {
                    gv_shielded = 1;
                }
            }
            else if (gv_skillType[i] == 7 && gv_skillBuff[i] != "") {
                if (UnitBehaviorCount(gv_hero, gv_skillBuff[i]) > 0) {
                    gv_hasted = 1;
                }
            }
            else if (gv_skillType[i] == 8 && gv_skillBuff[i] != "") {
                if (UnitBehaviorCount(gv_hero, gv_skillBuff[i]) > 0) {
                    gv_leeched = 1;
                }
            }
        }
        if (gv_upgraded == 1) {
            maxLife = FixedToInt(UnitGetPropertyFixed(
                gv_hero, c_unitPropLifeMax, c_unitPropCurrent));
            if (maxLife > gv_lifeMaxAfter) { gv_lifeMaxAfter = maxLife; }
        }
    }
    if (gv_target != null && UnitIsAlive(gv_target)) {
        for (i = 0; i < gv_skillCount; i += 1) {
            if (gv_skillBuff[i] != "" && (gv_skillType[i] == 4
                                          || gv_skillType[i] == 5
                                          || gv_skillType[i] == 9)) {
                if (UnitBehaviorCount(gv_target, gv_skillBuff[i]) > 0) {
                    if (gv_skillType[i] == 4) { gv_slowed = 1; }
                    else if (gv_skillType[i] == 5) { gv_stunned = 1; }
                    else {
                        gv_dotted = 1;
                        gv_dotTicks += 1;
                    }
                }
            }
        }
        life = FixedToInt(UnitGetPropertyFixed(
            gv_target, c_unitPropLife, c_unitPropCurrent));
        if (life < gv_lastTargetHp) {
            gv_targetDamage += gv_lastTargetHp - life;
        }
        gv_lastTargetHp = life;
        if (gv_upgraded == 1) {
            gv_postUpgradeDamage = gv_targetDamage - gv_damageAtUpgrade;
        }
    }
    if (gv_upgradeDlg != 0 && gv_upgradeDlgTicks > 0) {
        gv_upgradeDlgTicks -= 1;
        if (gv_upgradeDlgTicks == 0) {
            DialogSetVisible(gv_upgradeDlg, PlayerGroupSingle(CU_PLAYER), false);
        }
    }
    cuSave();
    return true;
}

bool cuCooldownFunc(bool testConds, bool runActions)
{
    int i;
    int cdInt;
    fixed cd;
    if (!runActions) { return true; }
    if (gv_hero == null) { return true; }
    for (i = 0; i < gv_skillCount; i += 1) {
        cd = UnitAbilityGetCooldown(gv_hero, gv_skillAbil[i],
                                    gv_skillAbil[i] + "CD");
        if (cd > gv_skillCdMax[i]) { gv_skillCdMax[i] = cd; }
        if (i == 0) {
            gv_cooldown = UnitGetCooldown(gv_hero, gv_skillAbil[0] + "CD");
            gv_abilityCooldown = cd;
            if (cd > gv_abilityCooldownMax) { gv_abilityCooldownMax = cd; }
            if (gv_cooldown > gv_cooldownMax) { gv_cooldownMax = gv_cooldown; }
            cdInt = FixedToInt(cd);
            if (cdInt > 0) {
                if (gv_upgraded == 0) {
                    if (cdInt > gv_cooldownBefore) { gv_cooldownBefore = cdInt; }
                }
                else if (gv_tick - gv_skill0CastTick <= 1) {
                    gv_cooldownAfter = cdInt;
                }
            }
        }
    }
    return true;
}

bool cuEndFunc(bool testConds, bool runActions)
{
    cuSave();
    GameOver(CU_PLAYER, c_gameOverVictory, true, true);
    return true;
}

void InitGlobals() {}
void InitLibs() { libNtve_InitLib(); }
void InitTriggers() {}

void InitMap()
{
    int i;
    unitgroup ug;
    libNtve_gf_SetAlliance(CU_PLAYER, CU_ENEMY, libNtve_ge_AllianceSetting_Enemy);
    libNtve_gf_SetAlliance(CU_ENEMY, CU_PLAYER, libNtve_ge_AllianceSetting_Enemy);
    gv_skillCount = 0;
    for (i = 0; i < 4; i += 1) {
        gv_skillCasts[i] = 0;
        gv_skillSoundCalls[i] = 0;
        gv_skillCd[i] = 0.0;
        gv_skillCdSet[i] = 1.0;
        gv_skillCdMax[i] = 0.0;
        gv_skillBuff[i] = "";
    }
@@SKILL_INIT@@
    ug = UnitCreate(1, "@@UNIT@@", c_unitCreateIgnorePlacement, CU_PLAYER,
                    Point(IntToFixed(CU_HERO_X), IntToFixed(CU_HERO_Y)), 0.0);
    gv_hero = UnitGroupUnit(ug, 1);
    if ("@@ATTACH@@" != "") {
        ug = UnitCreate(1, "@@ATTACH@@", c_unitCreateIgnorePlacement, CU_PLAYER,
                        Point(IntToFixed(CU_HERO_X), IntToFixed(CU_HERO_Y)), 0.0);
        gv_mount = UnitGroupUnit(ug, 1);
    }
    cuSpawnTarget();
    gv_targetHp0 = CU_TARGET_HP;
    gv_heroLifeStart = @@HERO_LIFE@@;
    if (gv_hero != null) {
        UnitAbilityAdd(gv_hero, gv_skillAbil[0]);
        UnitAbilityEnable(gv_hero, gv_skillAbil[0], true);
        for (i = 1; i < gv_skillCount; i += 1) {
            UnitAbilityAdd(gv_hero, gv_skillAbil[i]);
            UnitAbilityEnable(gv_hero, gv_skillAbil[i], true);
        }
        UnitSetPropertyFixed(gv_hero, c_unitPropLife, IntToFixed(gv_heroLifeStart));
        UnitBehaviorAdd(gv_hero, "Invulnerable", gv_hero, 1);
        UnitSelect(gv_hero, CU_PLAYER, true);
    }
    gv_board = BoardCreate(2, 16, StringToText("@@TITLE@@"), Color(100.0, 100.0, 100.0));
    BoardSetAnchor(gv_board, c_anchorTopLeft, 0, 0);
    BoardPlayerAdd(gv_board, CU_PLAYER);
    CameraPan(CU_PLAYER, Point(IntToFixed(CU_HERO_X), IntToFixed(CU_HERO_Y)),
              0, -1, 9.0, false);
    gt_created = TriggerCreate("cuCreatedFunc");
    TriggerAddEventUnitCreated(gt_created, null, null, null);
    gt_tick = TriggerCreate("cuTickFunc");
    TriggerAddEventTimePeriodic(gt_tick, 1.0, c_timeGame);
    gt_cd = TriggerCreate("cuCooldownFunc");
    TriggerAddEventTimePeriodic(gt_cd, 1.0, c_timeGame);
    gt_end = TriggerCreate("cuEndFunc");
    TriggerAddEventTimeElapsed(gt_end, 180.0, c_timeGame);
    cuSave();
}
'''


def generate_script(plan: dict) -> str:
    spec = normalize_spec(plan.get("custom_unit") or {})
    skills = spec["skills"]
    first = skills[0]
    title = "%s - %s" % (spec["id"], first["name"])
    skill_line = " / ".join(
        "%s %s" % (SKILL_HOTKEYS[index % len(SKILL_HOTKEYS)], skill["name"])
        for index, skill in enumerate(skills))
    has_heal = any(skill["type"] in ("heal", "lifesteal") for skill in skills)
    hero_life = int(spec["life"] * (0.6 if has_heal else 1.0))
    init_lines = ["    gv_skillCount = %d;" % len(skills)]
    type_map = {"damage": 0, "aoe": 1, "summon": 2, "heal": 3,
                "slow": 4, "stun": 5, "shield": 6, "haste": 7,
                "lifesteal": 8, "dot": 9}
    for index, skill in enumerate(skills):
        init_lines.append('    gv_skillAbil[%d] = "%s";' % (index, skill["id"]))
        init_lines.append('    gv_skillName[%d] = "%s";' % (index, skill["name"]))
        init_lines.append('    gv_skillType[%d] = %d;'
                          % (index, type_map[skill["type"]]))
        init_lines.append('    gv_skillCdSet[%d] = %.3f;'
                          % (index, skill["cooldown"]))
        init_lines.append('    gv_skillCd[%d] = %.3f;' % (index, float(index)))
        buff = ('%sBuff' % skill["id"]
                if skill["type"] in ("slow", "stun", "shield", "haste",
                                     "lifesteal", "dot") else "")
        init_lines.append('    gv_skillBuff[%d] = "%s";' % (index, buff))
        sound_id = ((skill.get("sound") or spec.get("sound") or {}).get("id")
                    or "UI_Pickup_Equipment")
        init_lines.append('    gv_skillSound[%d] = "%s";'
                          % (index, sound_id))
    upgrade = spec.get("upgrade") or {}
    summary_parts = []
    if upgrade.get("damage_bonus"):
        summary_parts.append("+%d DMG" % upgrade["damage_bonus"])
    if upgrade.get("cooldown_delta"):
        summary_parts.append("-%ds CD" % upgrade["cooldown_delta"])
    if upgrade.get("life_bonus"):
        summary_parts.append("+%d HP" % upgrade["life_bonus"])
    if upgrade.get("armor_bonus"):
        summary_parts.append("+%d ARM" % upgrade["armor_bonus"])
    skill_sounds = [skill["sound"]["id"] for skill in skills
                    if skill.get("sound")]
    values = {
        "@@BANK@@": str(plan.get("script", {}).get("bank") or BANK),
        "@@TARGET_HP@@": str(TARGET_HP),
        "@@TARGET_UNIT@@": TARGET_UNIT,
        "@@UNIT@@": spec["id"],
        "@@UNIT_NAME@@": spec["id"],
        "@@ATTACH@@": (spec.get("attach_model") or "")
        if spec.get("mount_mode", "rider") == "rider" else "",
        "@@ATTACH_NAME@@": spec.get("attach_model") or "none",
        "@@SOUND@@": ((spec.get("sound") or {}).get("id")
                      or (skill_sounds[0] if skill_sounds
                          else "UI_Pickup_Equipment")),
        "@@SOUND_NAME@@": ("per-skill" if skill_sounds
                           else (spec.get("sound") or {}).get("id", "builtin")),
        "@@TITLE@@": title,
        "@@HERO_LIFE@@": str(hero_life),
        "@@SKILL_LINE@@": skill_line,
        "@@SKILL_INIT@@": "\n".join(init_lines),
        "@@UPGRADE@@": upgrade.get("id", ""),
        "@@UPGRADE_TICK@@": str(upgrade.get("at_seconds", 0)),
        "@@UPGRADE_NAME@@": upgrade.get("name", ""),
        "@@UPGRADE_SUMMARY@@": " ".join(summary_parts),
        "@@UPGRADE_BONUS@@": str(upgrade.get("damage_bonus", 0)),
    }
    script = SCRIPT
    for token, value in values.items():
        script = script.replace(token, value)
    if "@@" in script:
        raise ValueError("custom_unit 脚本还有未替换占位符")
    return script
