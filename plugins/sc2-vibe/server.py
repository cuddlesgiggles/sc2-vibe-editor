#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""SC2 Vibe MCP server（stdio，零第三方依赖）。

把自然语言 brief 编译成可执行计划，再分阶段写成一张能进游戏的地图：
  sc2_vibe_plan -> sc2_vibe_apply -> sc2_vibe_verify -> sc2_vibe_iterate

协议：newline-delimited JSON-RPC 2.0（MCP stdio）。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent
PROJ = Path(os.environ.get("SC2_PROJECT", PLUGIN_DIR.parents[1])).resolve()
for path in (PROJ / "analysis", PROJ / "analysis" / "gui"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

import vibe_editor  # noqa: E402

SERVER_INFO = {"name": "sc2-vibe", "version": "1.69.0"}
PROTOCOL_VERSION = "2024-11-05"
EDITOR_URL = os.environ.get("SC2_VIBE_EDITOR_URL", "http://127.0.0.1:8765").rstrip("/")


def _notify_visual_editor(path: str | os.PathLike[str], *, tool: str,
                          summary: str = "", mode: str | None = None) -> dict:
    """把 MCP 写图结果推送给正在运行的本地可视化编辑器（未运行则静默跳过）。"""
    resolved = Path(path)
    if not resolved.is_absolute():
        resolved = (PROJ / resolved).resolve()
    payload = {"path": str(resolved), "tool": tool, "summary": summary}
    if mode:
        payload["mode"] = str(mode)
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        EDITOR_URL + "/api/mcp/notify", data=data, method="POST",
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=0.8) as response:
            body = json.loads(response.read().decode("utf-8") or "{}")
        event = body.get("event") or {}
        return {"notified": True, "url": EDITOR_URL,
                "status": event.get("status"), "message": event.get("message")}
    except Exception as exc:
        return {"notified": False, "url": EDITOR_URL,
                "reason": f"{type(exc).__name__}: {exc}"}


def _attach_editor_sync(result, out: str, tool: str, *, dry_run: bool) -> object:
    if not isinstance(result, dict):
        return result
    if dry_run:
        result["editorSync"] = {"notified": False, "reason": "dry-run 不写图，未通知编辑器"}
        return result
    plan = result.get("plan") if isinstance(result.get("plan"), dict) else {}
    summary = str(plan.get("mode") or result.get("mode") or "")
    result["editorSync"] = _notify_visual_editor(out, tool=tool, summary=summary,
                                                 mode=plan.get("mode") or result.get("mode"))
    return result

TOOLS = [
    {
        "name": "sc2_vibe_plan",
        "description": "自然语言 brief -> 可执行计划（玩法/模板/玩家数/氛围/大厅文案/验收 Bank 键）。"
                       "塔防关键词生成 tower_defense；酒馆/自走棋/战棋生成 tavern"
                       "（7 AI/100 生命/七选一英雄/244 张 1–6 星多单位卡/挂件/任务/"
                       "卡牌合并升级/三连/三族羁绊/晶体矿+瓦斯）；"
                       "单一兵种/兵种作战生成 single_unit（5v5 团队/9 AI/占塔/"
                       "UnitData 生命覆盖（apply 双写地图 + Mods/AgentVibe_<map>.SC2Components，"
                       "verify 自动 -testmod 本地运行时验收）/"
                       "每队 4 防御塔+核心/瓦斯池/5 模式/Ban 3 兵种/神器能量三技能/投降确认/击杀排行榜/事件音效）；"
                       "自定义单位/新单位/单位设计生成 custom_unit（主模型替换 + 真 ActorData 复合挂载 + 1–4 个技能 + 命令卡/冷却 + 自定义音效 + Board/TextTag 演示；brief 可自动识别 1–4 个技能意图并排 Q/W/E/R；技能支持 damage/aoe/summon/heal/slow/stun/shield/haste/lifesteal/dot 十类，全部有本地真机验收；每个技能可带独立音效与 missile 弹道；可选技能升级（CUpgrade EffectArray 支持伤害/冷却/生命/护甲 + TechTreeUpgradeAddLevel + SYSTEM UPGRADE 弹窗））；合作任务/合作指挥官/CMRE 生成 coop_commander（任务简报/主目标/奖励/传讯面板/阶段推进/2 辆火车逃脱失败/Amon 核心攻坚/全屏指挥官选择/原生 CoopUI 顶栏按种族选 Terran/Zerg 模板/每指挥官独立技能组；brief 提“等级/成长/精通/威望”时生成 UserData 数据驱动的 15 级 Perk + 3 条精通 + 3 种威望，脚本按 UserType 遍历应用并用 TechTreeUpgradeCount 回读验收；Mengsk/Stetmann/Tychus 三线均两轮真机）；否则 wave_defense（计数骨架）。"
                       "界面提示词（HUD/对话框/选英雄/三选一升级/占塔/Boss 血条等）"
                       "会按 prompt_map 写进 plan.ui_features。"
                       "只生成计划，不写文件。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "brief": {"type": "string"},
                "name": {"type": "string"},
                "template": {"type": "string"},
                "players": {"type": "integer", "minimum": 1, "maximum": 4},
                "waves": {"type": "integer", "minimum": 1, "maximum": 50},
                "rounds": {"type": "integer", "minimum": 1, "maximum": 20},
                "income": {"type": "integer", "minimum": 0, "maximum": 10000},
                "atmosphere": {"type": "string"},
                "gamedata": {"type": "object",
                             "description": "可选 plan.gamedata，含 operations（UnitData/AbilData/EffectData/ActorData/ButtonData/GameData.xml）"},
                "custom_commander": {"type": "object",
                             "description": "可选原创合作指挥官 spec：name/resource/units(3)/abilities(4, damage|spawn)/portrait/color/blurb；与 coop_commander 配合生成第 4 名指挥官"},
                "custom_unit": {"type": "object",
                             "description": "可选自定义单位 spec：id/parent/model/life/speed/attach_model/mount_mode/sound + 可选资产 model_path/portrait/icon/scale（Assets\\Models\\*.m3 / Assets\\Portraits\\*.m3 / Assets\\Textures\\*.dds，生成 CModel/PortraitModel/UnitIcon/ScaleMin-Max）+ skills（1–4 个，每项 type=damage|aoe|summon|heal|slow|stun|shield|haste|lifesteal|dot，含 name/damage/radius/summon_unit/spawn_count/heal/shield/multiplier/duration/range/cooldown/sound/visual=none|missile）+ 可选 upgrade（id/name/damage_bonus/cooldown_delta/life_bonus/armor_bonus/at_seconds：伤害加成、冷却秒数扣减、生命上限、护甲等级）；不传 spec 时从 brief 自动设计（多技能意图按出现顺序最多 4 个，挂载/背着 X 自动选模型）"},
            },
            "required": ["brief"],
        },
    },
    {
        "name": "sc2_vibe_apply",
        "description": "执行计划：模板建图 + 元数据/玩家槽位 + 生成 MapScript + 视觉氛围，"
                       "输出一张新的 .SC2Map。可选 dry_run（完整生成/校验但不写最终图）、"
                       "backup（覆盖已有图前留 .bak）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "plan": {"type": "object"},
                "out": {"type": "string"},
                "force": {"type": "boolean", "default": False},
                "dry_run": {"type": "boolean", "default": False},
                "backup": {"type": "boolean", "default": True},
            },
            "required": ["plan", "out"],
        },
    },
    {
        "name": "sc2_vibe_verify",
        "description": "启动 SC2 连跑 N 次，每次都必须是「已进图」（带 Galaxy 编译错误红字浮层"
                       "不算），并检查 Bank 推进：wave_defense 看 wave/kills/minerals/tick；"
                       "tower_defense 看 wave/kills/spawned/resolved/lives/leaks/status，"
                       "以及 upgrades/sold/levels/typeMask/difficulty/hpGrowth/enemyScale/startMinerals；"
                       "tavern 看 round/gold/gas/tier/health/board/boardUnits/bought/"
                       "triples/goldenPct/attachments/cardUpgrades/tasksDone/hero/"
                       "heroPicked/opponent/opponentChanges/aiDefeated/aiAliveCount/"
                       "aiHealth0..6/tribeSummons/heroSummonBonus/bonds/bondBonus/"
                       "combats/wins/losses/status；"
                       "single_unit 看 choice/chosen/spawns/allySpawns/enemySpawns/"
                       "captures/incomeLevel/gas/gasEarned/winPoints/defTowersA/B/"
                       "towersLostB/towersPlayer/towersEnemy/playerCoreHp/enemyCoreHp/"
                       "status；"
                       "custom_unit 看 spawned/casts/targetHp/summoned/healGain/"
                       "slowed/stunned/shielded/hasted/leeched/dotted/"
                       "dotTicks/upgraded/postUpgradeDamage/lifeMaxUpgrade/"
                       "cooldownDrop/skillCount/skill0..3Sound/"
                       "cooldownMax/unitLife；"
                       "trigger_graph 看 actionCount/token/markCount（acceptance 可要求 "
                       "min_action/max_action/expect_token），用于触发器节点增删验收；"
                       "terrain 看 ground/cliff/texture（acceptance 可要求 "
                       "min_ground/max_ground/expect_cliff/expect_texture）。"
                       "耗时约 1-2 分钟/次。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "map": {"type": "string"},
                "bank": {"type": "string"},
                "tries": {"type": "integer", "minimum": 2, "default": 2},
                "wait": {"type": "number", "default": 45},
                "plan": {"type": "object"},
            },
            "required": ["map"],
        },
    },
    {
        "name": "sc2_vibe_iterate",
        "description": "根据自然语言反馈更新计划（波数/经济/敌人强度/节奏/塔数/生命/氛围/标题），"
                       "返回新计划与 changes，不写地图。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "plan": {"type": "object"},
                "feedback": {"type": "string"},
            },
            "required": ["plan", "feedback"],
        },
    },
    {
        "name": "sc2_vibe_run",
        "description": "一步完成 plan + apply（不做运行时验收）；需要验收再调 sc2_vibe_verify。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "brief": {"type": "string"},
                "out": {"type": "string"},
                "name": {"type": "string"},
                "players": {"type": "integer"},
                "waves": {"type": "integer"},
                "rounds": {"type": "integer"},
                "income": {"type": "integer"},
                "atmosphere": {"type": "string"},
                "gamedata": {"type": "object"},
                "custom_unit": {"type": "object"},
                "custom_commander": {"type": "object"},
                "force": {"type": "boolean", "default": False},
                "dry_run": {"type": "boolean", "default": False},
                "backup": {"type": "boolean", "default": True},
            },
            "required": ["brief", "out"],
        },
    },
    {
        "name": "sc2_vibe_capabilities",
        "description": "返回氛围编程插件的模式、工具、验收口径与边界。",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def call_tool(name: str, arguments: dict) -> dict:
    if name == "sc2_vibe_plan":
        return vibe_editor.plan_from_brief(
            arguments["brief"], name=arguments.get("name"),
            template=arguments.get("template"), players=arguments.get("players"),
            waves=arguments.get("waves"), rounds=arguments.get("rounds"),
            income=arguments.get("income"),
            atmosphere_preset=arguments.get("atmosphere"),
            gamedata=arguments.get("gamedata"),
            custom_unit=arguments.get("custom_unit"),
            custom_commander=arguments.get("custom_commander"))
    if name == "sc2_vibe_apply":
        dry_run = bool(arguments.get("dry_run", False))
        result = vibe_editor.apply_plan(
            arguments["plan"], arguments["out"],
            force=bool(arguments.get("force", False)),
            dry_run=dry_run,
            backup=bool(arguments.get("backup", True)))
        return _attach_editor_sync(result, arguments["out"], "sc2_vibe_apply",
                                   dry_run=dry_run)
    if name == "sc2_vibe_verify":
        plan = arguments.get("plan") or None
        return vibe_editor.verify_plan(
            arguments["map"], bank=arguments.get("bank"),
            tries=int(arguments.get("tries", 2)), wait=float(arguments.get("wait", 45)),
            acceptance=(plan or {}).get("acceptance"))
    if name == "sc2_vibe_iterate":
        return vibe_editor.iterate_plan(arguments["plan"], arguments["feedback"])
    if name == "sc2_vibe_run":
        plan = vibe_editor.plan_from_brief(
            arguments["brief"], name=arguments.get("name"),
            players=arguments.get("players"), waves=arguments.get("waves"),
            rounds=arguments.get("rounds"),
            income=arguments.get("income"), atmosphere_preset=arguments.get("atmosphere"),
            gamedata=arguments.get("gamedata"),
            custom_unit=arguments.get("custom_unit"),
            custom_commander=arguments.get("custom_commander"))
        dry_run = bool(arguments.get("dry_run", False))
        result = vibe_editor.apply_plan(
            plan, arguments["out"],
            force=bool(arguments.get("force", False)),
            dry_run=dry_run,
            backup=bool(arguments.get("backup", True)))
        result = _attach_editor_sync(result, arguments["out"], "sc2_vibe_run",
                                     dry_run=dry_run)
        if isinstance(result, dict):
            result["next"] = "sc2_vibe_verify"
        return result
    if name == "sc2_vibe_capabilities":
        return {
            "server": SERVER_INFO,
            "modes": ["wave_defense", "tower_defense", "tavern", "single_unit", "custom_unit", "coop_commander"],
            "coop_topbar": {
                "slots": 4,
                "charges": True,
                "selection_screen": "fullscreen",
                "per_commander_kits": True,
                "race_templates": {"terran": "TerranCasterPanelTemplate",
                                   "zerg": "ZergCasterPanelTemplate"},
                "commanders": {
                    "mengsk": ["Artillery Strike", "Zerg Calldown",
                               "Nuclear Annihilation", "Bunker Drop"],
                    "stetmann": ["Gary Orb", "Mecha Drop",
                                 "Gary Overcharge", "Mecha Bunker"],
                    "tychus": ["Shredder Grenade", "Outlaw Rally",
                               "Orbital Barrage", "Turret Drop"],
                },
                "select_ui": {"fullscreen": True, "tiles": 3,
                              "details": True, "difficulty_inline": True,
                              "deploy_button": True},
            },
            "coop_progression": {
                "trigger": "brief 含 等级/成长/精通/威望/天赋/progression",
                "data": "UserData.xml CUser AgentCommanders / "
                        "AgentCommanderPerks / AgentCommanderMasteries / "
                        "AgentCommanderPrestiges",
                "levels": {"max": 15, "perk_levels": [3, 6, 9, 12, 15],
                           "level_upgrade": "TechTreeUpgradeAddLevel 每级一次"},
                "masteries": {"tracks": ["damage", "cooldown", "resource"],
                              "max_points_per_track": 30,
                              "apply": "按已投点数 TechTreeUpgradeAddLevel"},
                "prestige": {"choices": 3,
                             "1": "damage +200",
                             "2": "cooldown -3",
                             "3": "resource max +50"},
                "verified_bank": ["commanderLevel", "levelUpgradeActual",
                                  "perksApplied", "masteryPoints",
                                  "masteryDamageActual", "prestigeActive",
                                  "prestigeChoice"],
                "evidence": "build/ab/coop_progression_verify.json",
            },
            "map_io": {
                "het_bet_rebuild": "add/delete 时按 SC2Diff 的 64 位名字哈希重建 "
                                   "HET/BET/经典哈希/块表；HET 高 8 位是候选，BET "
                                   "低 56 位复核；干净图重建结果与原表逐字节相同",
                "invariant": "所有既有块 offset 不动；新块追加到块区末尾；表区整体后移",
                "verified": {"add": "build/ab/het_rebuild_verify.json",
                             "delete": "build/ab/het_rebuild_verify.json",
                             "two_loads": True},
            },
            "galaxy_preflight": {
                "tool": "analysis/galaxy_preflight.py",
                "modes": ["off", "warn", "strict"],
                "compiler_env": "SC2_GALAXY_COMPILER",
                "invocation": "GalaxyScriptCompiler <map> --offline --verify-compile --json",
                "verified": "build/ab/gsc_preflight_cli.json",
            },
            "apply_transaction": {
                "dry_run": "完整生成/校验但不写最终地图",
                "backup": "覆盖已有地图前写 .bak-<token>",
                "rollback": "vibe_editor restore_backup / CLI rollback",
            },
            "map_preview": {
                "tool": "sc2_editor map-preview <map> <out.png>",
                "content": "地形 hillshade + 单位/装饰物/点叠加",
                "evidence": "build/ab/map_preview_test.png",
            },
            "data_assets_panel": {
                "tool": "analysis/data_editor.py + visual_editor 数据/资产对话框",
                "catalog": "浏览/字段编辑(含 AssetArray File 等自定义属性)/加删字段/"
                           "克隆删除新建记录/替换整份 Catalog XML/新建标准 Catalog"
                           "(自动维护 GameData.xml Includes)",
                "assets": "导入(文件/base64)/图片预览(DDS 真实解码/PNG)/音频播放/引用分析/"
                          "重命名(可同步更新 Catalog/Preload 引用)/删除(被引用需 force)/"
                          "生成提示音 WAV/Preload.xml 自动登记与加入移出",
                "two_load_verified": "build/visual_editor/p0_two_load_verify_result.json",
                "regression": "build/visual_editor/p1_ui_result.json (DDS/M3/Catalog/Preload)",
                "api": ["/api/data", "/api/data/record", "/api/data/raw",
                        "/api/data/edit", "/api/assets", "/api/asset/raw",
                        "/api/asset/preview", "/api/asset/action"],
                "evidence": "build/visual_editor/data_ui_result.json / "
                            "data_panel_catalog.png / data_panel_assets.png",
            },
            "trigger_graph_gui": {
                "tool": "analysis/visual_editor.py 触发器面板/检查器/节点图/变量函数弹窗",
                "actions": ["add_trigger", "rename_trigger", "remove_trigger",
                            "add_variable", "remove_variable", "add_function",
                            "remove_function", "add", "remove"],
                "authoring": "字面量/变量/触发器引用/嵌套函数表达式参数"
                             "（call_expression 递归，如 IntToString(变量)）；"
                             "自定义 Action/Function 节点；Function 自动 Return",
                "mapscript_modes": ["regenerate", "xml-only", "overwrite"],
                "custom_mapscript": "info.mapScriptCustom 检测；默认仅触发器 XML，"
                                    "覆盖自定义 MapScript 需显式 mapScriptMode=overwrite",
                "evidence": "build/visual_editor/trigger_ui_result.json / "
                            "p0_trigger_ui_result.json / trigger_graph_enhanced.png / "
                            "trigger_lib_dialog.png / p0_two_load_verify_result.json",
            },
            "native_writeback_sync": {
                "writeback": "POST /api/native/writeback {strategy: auto|prefer_native|prefer_web}；"
                             "成员级三方合并（base=打开快照/原生副本/网页），冲突可显式择一",
                "auto_sync": "网页 revision 变化且原生副本干净时自动重载原生编辑器；"
                             "原生副本保存后网页无改动时自动回写（watcher + /api/sync）",
                "evidence": "build/visual_editor/v169_backend_tests.out / v169_ui_result.json",
            },
            "unit_brief_parse": {
                "api": "POST /api/unit/parse {brief} -> 归一化 custom_unit spec",
                "ui": "单位定制对话框自然语言输入 + 解析并填充",
                "evidence": "build/visual_editor/unit_brief_parse.png / v169_ui_result.json",
            },
            "editor_sync": {
                "trigger": "sc2_vibe_apply / sc2_vibe_run 写图成功后 POST /api/mcp/notify",
                "editor_env": "SC2_VIBE_EDITOR_URL（默认 http://127.0.0.1:8765）",
                "watch": "visual_editor 源地图文件监听（1s）+ 前端 /api/sync 轮询（1.5s）",
                "behavior": "干净自动重载；有本地编辑弹「重载外部版本/忽略」；"
                            "MCP 生成新图弹「打开新地图」",
                "evidence": "build/visual_editor/sync_e2e_result.json / sync_ui_result.json",
            },
            "custom_unit_assets": {
                "fields": ["model_path", "portrait", "icon", "scale",
                           "scale_x", "scale_y", "scale_z"],
                "model_data": "Assets\\Models\\*.m3 -> CModel + CActorUnit "
                              "Model/PortraitModel/UnitIcon",
                "scale": "CModel ScaleMin/ScaleMax（支持三轴）",
                "assets": "custom_unit.assets=[{member,data_base64|source_path}] "
                          "内嵌 .m3/.dds 字节，随地图与运行时 mod 打包；单项≤32MB 总≤64MB",
                "deep_stats": ["armor", "shields", "shield_regen",
                               "shield_regen_delay", "life_regen", "energy",
                               "energy_regen", "radius", "sight", "food",
                               "cost_minerals", "cost_vespene"],
                "ui": "visual_editor 单位定制对话框 + /api/unit/preview|build",
                "evidence": "build/visual_editor/unit_ui_result.json / "
                            "unit_designer_preview.png / unit_ui_deep.SC2Map / "
                            "unit_deep_verify_result.json (passed=True/two_loads=True)",
            },
            "custom_unit_skills": {
                "max_skills": 4,
                "types": ["damage", "aoe", "summon", "heal", "slow", "stun",
                          "shield", "haste", "lifesteal", "dot"],
                "command_card": "AbilArray 4..7 + CardLayouts Row1 Col1/2/3 + Row2 Col0",
                "behavior_data": "slow/stun/shield/haste/lifesteal/dot 生成 "
                                 "BehaviorData.xml（MoveSpeedMultiplier / StateFlags Stun / "
                                 "VitalMaxArray Shields / AttackSpeedMultiplier / "
                                 "VitalDamageLeechArray Life / Period+PeriodicEffect），"
                                 "自身增益用 CEffectApplyBehavior WhichUnit=Caster",
                "upgrade": {"catalog": "UpgradeData.xml CUpgrade",
                            "effect": "damage: EffectArray Effect,<skill>Damage,Amount; "
                                      "cooldown: Operation=Subtract Abil,<skill>,"
                                      "Cost[0].Cooldown.TimeUse; "
                                      "life: Unit,<unit>,LifeMax; "
                                      "armor: Unit,<unit>,LifeArmorLevel",
                            "apply": "TechTreeUpgradeAddLevel(player, upgrade, 1) "
                                     "at at_seconds; SYSTEM UPGRADE dialog + Board rows",
                            "fields": ["id", "name", "damage_bonus",
                                       "cooldown_delta", "life_bonus",
                                       "armor_bonus", "at_seconds"]},
                "brief_design": {"auto_skills": 4,
                                 "intent_order": "按 brief 出现顺序去重，最多 4 个",
                                 "mount_aliases": ["挂载", "背着", "驮着",
                                                   "驼着", "头顶", "上面", "身上",
                                                   "趴着"],
                                 "named_unit": "无“单位”二字时也认‘来一个雷兽/"
                                               "给我设计一个不朽者’这类"
                                               "动词+具名单位；不会抢塔防/"
                                               "兵种 brief",
                                 "natural_upgrade": "‘20 秒后伤害增加 200’/"
                                                    "‘冷却减少 2 秒’无需写"
                                                    "“升级”也识别为 CUpgrade",
                                 "clause_scan": "技能意图按逗号/分号切从句，"
                                                "升级从句不参与技能识别",
                                 "stagger": "初始 gv_skillCd[i]=i 秒，避免同 tick 多技能"
                                            "被 c_orderQueueReplace 互相取消"},
                "skill_visual": {"missile": "CEffectLaunchMissile + "
                                            "AmmoUnit=CycloneMissile + "
                                            "Movers=CycloneMissileLeft；"
                                            "ImpactEffect 接 damage/aoe/dot",
                                 "brief": "‘导弹/飞弹/弹道/投射物’ 自动给 "
                                          "damage/aoe/dot 加 missile 视觉",
                                 "verified_bank": "missiles"},
                "skill_audio": {"per_skill": True,
                                "data": "SoundData.xml 多个 CSound；每个技能 WAV "
                                        "写入运行时 mod 的 Assets/Sounds/",
                                "script": "gv_skillSound[4] 按技能播放 + "
                                          "gv_skillSoundCalls[4] 计数",
                                "brief": "‘每个技能有自己的音效’ 自动给每个技能生成音效"},
                "verified_bank": ["spawned", "casts", "targetHp", "summoned",
                                  "healGain", "slowed", "stunned", "shielded",
                                  "hasted", "leeched", "dotted", "dotTicks",
                                  "shields", "shieldsMax", "skill0Sound",
                                  "skill1Sound", "skill2Sound", "skill3Sound",
                                  "missiles", "upgraded", "hpAtUpgrade",
                                  "postUpgradeDamage", "lifeMaxBefore",
                                  "lifeMaxAfter", "cooldownBefore",
                                  "cooldownAfter", "skillCount",
                                  "cooldownMax"],
            },
            "tools": ["sc2_vibe_plan", "sc2_vibe_apply", "sc2_vibe_verify",
                      "sc2_vibe_iterate", "sc2_vibe_run"],
            "loop": "brief -> plan -> apply -> verify(2 loads + Bank) -> iterate(feedback)",
            "ui_prompt_map": vibe_editor.ui_prompt_map(),
            "acceptance": {
                "runtime": "连续 N 次已进图（black>0.85 且 colors<80 才算失败；"
                           "左上角红字编译错误一律判失败）",
                "bank_wave": "VibeWaveDefense: wave/kills/enemies/minerals/tick 必须推进",
                "bank_td": "VibeTowerDefense: wave/kills/spawned/resolved/lives/leaks/"
                           "status/ehp/minerals/towers/upgrades/sold/levels/typeMask/"
                           "difficulty/hpGrowth/enemyScale/startMinerals/diffPicked/textTags",
                "bank_tavern": "VibeTavern: round/gold/gas/gasSpent/tier/health/board/"
                               "boardUnits/bought/triples/goldenPct/attachments/"
                               "cardUpgrades/upgradeOffers/upgradePicks/upgradeLast/"
                               "bonusHp/bonusGold/textTags/leaderboardRows/"
                               "leaderboardTop/tasksDone/buyTask/sellTask/hero/heroPicked/"
                               "opponent/opponentChanges/aiDefeated/aiAliveCount/"
                               "aiHealth0..6/tribeSummons/heroSummonBonus/bonds/"
                               "bondBonus/combats/wins/losses/surrendered/status/phase/tick",
                "bank_coop": "VibeCoopCommander: mission/phase/trainsSpawned/"
                             "trainsDestroyed/trainsEscaped/fastSpawned/fastDestroyed/"
                             "fastEscaped/bonusDone/narrativeStep/commander/difficulty/"
                             "caster/mandate/mandateSpent/resourceMax/resourceRegen/"
                             "selectScreen/selectDismissed/kitSlots/kitProbe/"
                             "wave/kills/bossKills/"
                             "bossSpawned/calldownCasts/strikeCasts/summonCasts/"
                             "nukeCasts/bunkerCasts/playerCoreHp/allyCoreHp/"
                             "enemyCoreHp/status/tick",
                "bank_single": "VibeSingleUnit: mode/modePicked/bans/banned0..5/"
                               "choice/chosen/spawns/allySpawns/"
                               "enemySpawns/kills/minerals/gas/gasIncome/gasEarned/"
                               "winPoints/upgrades/captures/incomeLevel/towerIncome/"
                               "towersPlayer/towersEnemy/defTowersA/defTowersB/"
                               "towersLostA/towersLostB/playerCoreHp/enemyCoreHp/"
                               "unitBaseLife/bossesSpawned/bossKills/bossHp/bossWave/"
                               "bossSpawnX/bossSpawnY/"
                               "artifactEnergy/artifactCasts/artifactHeals/"
                               "artifactBoosts/artifactBolts/artifactLast/"
                               "leaderboardRows/leaderboardTop/"
                               "textTags/surrendered/status/tick",
                "bank_custom": "VibeCustomUnit: spawned/casts/totalCasts/skillCount/"
                               "skill0..3Casts/skill0..3CdMax/summoned/healGain/"
                               "slowed/stunned/shielded/hasted/leeched/dotted/"
                               "dotTicks/shields/shieldsMax/skill0..3Sound/"
                               "missiles/upgraded/upgradeTick/hpAtUpgrade/"
                               "postUpgradeDamage/lifeMaxBefore/lifeMaxAfter/"
                               "cooldownBefore/cooldownAfter/"
                               "soundCalls/targetHp0/targetHp/"
                               "unitLife/mount/status/tick",
                "structure": "块偏移不动、块后 MD5/CRC 槽由底层写入器保证",
                "gamedata": "plan.gamedata.operations 可改 UnitData/AbilData/GameData.xml；"
                            "apply 输出 gamedata:N 与 gamedata_mod（地图内 GameData + "
                            "Mods/AgentVibe_<map>.SC2Components 双写）；"
                            "verify 会自动用 -testmod 加载该目录，能运行时断言 unitBaseLife；"
                            "Arcade 发布仍使用地图内 GameData",
            },
            "limits": [
                "wave_defense 是计数骨架：敌人只用于画面，kills 由脚本累加，无真实战斗",
                "tower_defense 是单玩家真实塔防骨架：PhotonCannon/SpineCrawler/"
                "PlanetaryFortress 三种现有单位塔型，固定路径与 pad；有升级（最后一座塔"
                "替换为 PlanetaryFortress，150 矿）、卖塔（返还投入一半）、血量成长、"
                "击杀奖励、建造对话框、游戏内三档难度（简单/普通/困难）、"
                "可选自动补塔/自动升级/自动卖塔；击杀/漏怪有 TextTag 飘字 + UI_Pickup_Equipment/UI_BnetError 音效；暂无双人合作",
                "tavern 是单人对 7 个 AI 的酒馆战棋骨架：5 格商店、买/卖/刷新/升酒馆、"
                "7 格棋盘、244 个 1–6 星卡池条目（21/31/42/46/41/43+20 特殊）、一张卡最多 3 种单位 × 数量、"
                "自动战斗、同卡三连合金色卡（+10% 生命/每张金卡叠加、卖出双倍）、"
                "挂件（Reactor/TechLab/TechReactor）、买 3/卖 3 任务奖励、"
                "三连同时给该卡永久 +10 HP（卡牌合并升级）、"
                "每回合三选一升级池（+10 HP/+1 金每商店/+2 气/+5 生命/+3 金，"
                "自动模式自动选）、战报 WIN/LOSS 飘字、"
                "开局七选一英雄（Raynor/Kerrigan/Artanis/Swann/Zagara/Vorazun/Alarak，"
                "5 秒超时按计划默认）、英雄被动+主动技、Terran/Swarm/Protoss 三族 2/4 "
                "人口羁绊、晶体矿+瓦斯（升酒馆消耗 1 瓦斯）；7 个 AI 各有独立 100 血量/"
                "淘汰，玩家每轮换存活对手；主对话框 Attach 旁有 Give Up 投降按钮"
                "（先弹 Yes/No 确认框；确认后 Bank surrendered=1、status=2）；"
                "胜利/失败有 TextTag + UI_Pickup_Equipment/UI_BnetError 音效；没有真正多人 PvP、"
                "动画/音效与自定义 UnitData，这些需 Arcade 阶段",
                "single_unit 是 5v5 团队骨架：1 真人 + 4 AI 队友 vs 5 AI 敌人（10 个 "
                "MapInfo 槽位），开局先选 5 模式（标准/闪击/经济/攻城/Boss 狂潮）并 Ban 3 个兵种，"
                "再选兵种自动产兵/升级生命；三路 6 座团队占塔、"
                "每队 4 座 PhotonCannon 防御塔保护核心（拆完防御塔才解除核心护盾）；"
                "晶体矿 + 瓦斯团队经济、击杀/占塔记胜利点、45 分钟后按 10000 胜利点判胜；"
                "中立 Boss 每 150 秒刷新（可配 boss_seconds/boss_hp）：奇数轮中路 1 个"
                "（第一轮低级，之后 1.5x HP 高级 +20），偶数轮上下路 2 个低级（各 +10）；"
                "击杀有 TextTag 飘字（普通 +2 gas / Boss +10+20）；"
                "闪击=出兵减半、经济=+300 矿且瓦斯+2、攻城=防御塔 500 HP、"
                "Boss 狂潮=30 秒一轮且 Boss 1.5x HP；Boss 每轮 +10% HP、刷新 x 偏向占塔劣势方；"
                "Boss 击杀 +10/+20 神器能量，"
                "HUD 第 17 行显示 E/C，3 个神器技能各耗 30：Heal/Boost/Bolt；"
                "Upgrade 旁有 Give Up 投降按钮（先弹 Yes/No 确认框；确认后 "
                "Bank surrendered=1、status=2）；"
                "右上角第二个 Board 2x11 按每玩家击杀（A1..B5，含 Boss 击杀）降序，"
                "Bank leaderboardRows/leaderboardTop；模式/Boss/神器/投降有事件音效；"
                "还没有真正 Battle.net 10 人匹配、观战",
                "coop_commander 是合作任务骨架：湮灭快车简化为 2 辆火车 + 阶段 2 "
                "核心攻坚；顶栏是原生 CoopUI（StarCoop 依赖 + "
                "TerranCasterPanelTemplate/FullscreenUpperContainer + 隐藏 "
                "CoopGlobalCaster 施法者），两轮真机已通关；StarCoop 合并会带"
                "橙色 catalog 告警、按钮左上角是热键对（不是充能）、"
                "手动点击未自动验收；"
                "三指挥官复用 base 单位，不是完整 CMRE",
                "对战会退回 wave_defense 并给出 warning",
                "没有光照/雾资产写入；夜晚只体现为更细的地表纹理",
                "不做 DDS/M3 转换；资源入库不等于游戏读取",
                "运行时验收会抢一次游戏前台，耗时约 1-2 分钟/次",
            ],
        }
    raise ValueError("未知工具: %s" % name)


def _response(request_id, result=None, error=None) -> dict:
    payload = {"jsonrpc": "2.0", "id": request_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    return payload


def handle(request: dict):
    method = request.get("method")
    request_id = request.get("id")
    if method == "initialize":
        params = request.get("params") or {}
        return _response(request_id, {
            "protocolVersion": params.get("protocolVersion") or PROTOCOL_VERSION,
            "capabilities": {"tools": {}},
            "serverInfo": SERVER_INFO,
        })
    if method in ("notifications/initialized", "initialized"):
        return None
    if method == "ping":
        return _response(request_id, {})
    if method == "tools/list":
        return _response(request_id, {"tools": TOOLS})
    if method == "tools/call":
        params = request.get("params") or {}
        try:
            result = call_tool(params.get("name"), params.get("arguments") or {})
            return _response(request_id, {
                "content": [{"type": "text",
                             "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                "isError": False,
            })
        except (Exception, SystemExit) as exc:
            return _response(request_id, {
                "content": [{"type": "text",
                             "text": "%s: %s" % (type(exc).__name__, exc)}],
                "isError": True,
            })
    if method in ("shutdown", "exit"):
        return _response(request_id, {})
    return _response(request_id, error={"code": -32601, "message": "未知方法: %s" % method})


def main() -> int:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            continue
        response = handle(request)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
