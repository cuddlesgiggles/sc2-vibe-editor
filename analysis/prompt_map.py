"""自然语言界面提示词 -> 插件能力映射。

这张表把两类知识固化成可查询数据：
  1. 原图拆解/运行时验收里学到的界面交互（HUD、对话框、三选一、占塔、Boss 条）；
  2. 当前模板已经实现到什么程度，以及对应的 Bank 验收键。

`match_ui_features(brief, mode)` 只做关键词/正则匹配，不写文件、不改计划；
`vibe_editor.plan_from_brief` 会把命中的条目写进 `plan["ui_features"]`，
MCP 的 `sc2_vibe_capabilities` 会整表返回，agent 不必每次重新猜。
"""
from __future__ import annotations

import copy
import re

# modes: all / tower_defense / tavern / single_unit / wave_defense
UI_FEATURES = [
    {
        "id": "hud_board",
        "title": "左上角 HUD 面板",
        "modes": ["all"],
        "cues": [r"\bHUD\b", r"面板", r"状态栏", r"看板", r"左上",
                 r"显示.*(?:血量|生命|矿|气|回合|波次|击杀|时间|Boss)"],
        "implemented": True,
        "how": "BoardCreate + BoardItemSetText；塔防 2x6、酒馆 2x31、单一兵种 2x16",
        "acceptance": ["Bank tick"],
    },
    {
        "id": "dialog_buttons",
        "title": "可点击对话框/按钮",
        "modes": ["tower_defense", "tavern", "single_unit"],
        "cues": [r"按钮", r"对话框", r"点击", r"操作面板", r"建造菜单", r"选择框"],
        "implemented": True,
        "how": "DialogCreate + libNtve_gf_CreateDialogItemButton + DialogSetVisible",
        "acceptance": ["Bank autoActions / chosen / heroPicked"],
    },
    {
        "id": "phase_timer",
        "title": "阶段倒计时/回合节奏",
        "modes": ["tavern", "single_unit", "tower_defense"],
        "cues": [r"倒计时", r"准备\s*\d+\s*秒", r"战斗\s*\d+\s*秒",
                 r"回合节奏", r"每回合", r"波次间隔"],
        "implemented": True,
        "how": "触发周期 tvTick/suTick 累加 phaseTick；HUD 显示 Phase/Time；"
               "酒馆准备 shop_seconds、战斗 combat_seconds",
        "acceptance": ["Bank phase", "Bank tick"],
    },
    {
        "id": "hero_select",
        "title": "开局英雄/角色选择",
        "modes": ["tavern"],
        "cues": [r"选英雄", r"英雄选择", r"七选一", r"7\s*选\s*1", r"角色选择"],
        "implemented": True,
        "how": "第二个 Dialog + 7 个按钮；5 秒未选按 HERO 默认；Bank hero/heroPicked",
        "acceptance": ["hero", "heroPicked"],
    },
    {
        "id": "upgrade_pool",
        "title": "三选一升级池",
        "modes": ["tavern"],
        "cues": [r"三选一", r"3\s*选\s*1", r"升级池", r"选升级", r"每回合升级"],
        "implemented": True,
        "how": "每商店从 5 种升级随机出 3 个；主对话框底部 3 个按钮；auto 自动选；"
               "HUD 第 31 行 Upgrade",
        "acceptance": ["upgradeOffers", "upgradePicks", "upgradeLast",
                       "bonusHp", "bonusGold"],
    },
    {
        "id": "attachments",
        "title": "卡牌挂件",
        "modes": ["tavern"],
        "cues": [r"挂件", r"配件", r"Reactor", r"TechLab", r"TechReactor"],
        "implemented": True,
        "how": "Attach 按钮花 3 金给最后一张卡装 Reactor/TechLab/TechReactor；HUD 标 [R]/[L]/[X]",
        "acceptance": ["attachments"],
    },
    {
        "id": "tasks",
        "title": "买/卖任务",
        "modes": ["tavern"],
        "cues": [r"任务", r"买\s*3", r"卖\s*3", r"购买任务", r"出售任务"],
        "implemented": True,
        "how": "买 3 张 +3 金、卖 3 张 +3 瓦斯；HUD Bx/3 Sx/3 Dx",
        "acceptance": ["buyTask", "sellTask", "tasksDone"],
    },
    {
        "id": "triple_merge",
        "title": "三连/金色/合并升级",
        "modes": ["tavern"],
        "cues": [r"三连", r"合成", r"金色", r"合并升级", r"金卡"],
        "implemented": True,
        "how": "3 张同名卡自动合金色；生命 +10%/张金卡；三连给该卡永久 +10 HP",
        "acceptance": ["triples", "goldenPct", "cardUpgrades"],
    },
    {
        "id": "trait_bonds",
        "title": "种族羁绊",
        "modes": ["tavern"],
        "cues": [r"羁绊", r"种族", r"三族", r"Terran", r"Swarm", r"Protoss"],
        "implemented": True,
        "how": "2/4 张同族加全体生命；Terran 4 张每商店 +3 金；Swarm/Protoss 召唤",
        "acceptance": ["bonds", "bondBonus", "tribeSummons"],
    },
    {
        "id": "shop_flow",
        "title": "商店买/卖/刷新/升酒馆",
        "modes": ["tavern"],
        "cues": [r"商店", r"买卡", r"卖卡", r"刷新", r"升酒馆", r"酒馆等级"],
        "implemented": True,
        "how": "5 格商店 + Reroll/Tier Up/Sell Last 按钮；晶体矿买卡、瓦斯升酒馆",
        "acceptance": ["bought", "tier", "gold", "gas"],
    },
    {
        "id": "mode_select",
        "title": "5 模式选择（标准/闪击/经济/攻城/Boss 狂潮）",
        "modes": ["single_unit"],
        "cues": [r"五模式", r"5\s*模式", r"模式选择", r"标准模式", r"闪击", r"极速",
                 r"快攻", r"经济模式", r"攻城", r"Boss\s*狂潮", r"Boss\s*Rush"],
        "implemented": True,
        "how": "开局 Dialog 5 个模式按钮；第 2 个游戏秒未选自动选 plan.mode_id；"
               "Bank mode/modePicked；闪击=出兵间隔减半、经济=+300 矿+额外瓦斯、"
               "攻城=防御塔 500 HP、Boss 狂潮=30 秒一轮且 Boss HP 1.5x",
        "acceptance": ["mode", "modePicked"],
    },
    {
        "id": "unit_select",
        "title": "兵种六选一",
        "modes": ["single_unit"],
        "cues": [r"选兵种", r"兵种选择", r"六选一", r"6\s*选\s*1", r"本局不能换"],
        "implemented": True,
        "how": "先选模式并 Ban 3 个兵种，再从剩余按钮选一个；"
               "第 4 个游戏秒未选自动选第一个未 Ban 兵种；Bank choice/chosen",
        "acceptance": ["choice", "chosen"],
    },
    {
        "id": "watchtower_capture",
        "title": "三路瞭望塔占领",
        "modes": ["single_unit"],
        "cues": [r"占塔", r"哨站", r"瞭望塔", r"占领", r"三路"],
        "implemented": True,
        "how": "6 座 XelNagaTower；团队单位靠近且无敌方时按 10/秒占领；"
               "被占塔提供矿/气收入与胜利点",
        "acceptance": ["captures", "towersPlayer", "towersEnemy"],
    },
    {
        "id": "boss_hud",
        "title": "中立 Boss 与血条/倒计时",
        "modes": ["single_unit"],
        "cues": [r"Boss", r"首领", r"魔王", r"血条", r"刷新倒计时"],
        "implemented": True,
        "how": "奇数轮中路 1 个（第一轮低级，之后高级 1.5x HP）、偶数轮上下路 2 个低级；"
               "Boss HP 每轮 +10%，刷新 x 偏向占塔劣势方（52/64/76）；"
               "击杀 +10/+20 气与胜利点；HUD 第 16 行显示 W/HP 或下次倒计时；"
               "Bank bossSpawnX/bossSpawnY",
        "acceptance": ["bossesSpawned", "bossKills", "bossHp", "bossWave",
                       "bossSpawnX", "bossSpawnY"],
    },
    {
        "id": "artifact_energy",
        "title": "神器能量与三技能（Heal/Boost/Bolt）",
        "modes": ["single_unit"],
        "cues": [r"神器", r"[Aa]rtifact", r"神器能量", r"ArtifactCast",
                 r"Heal", r"Boost", r"Bolt"],
        "implemented": True,
        "how": "Boss 击杀 +10/+20 神器能量（上限 100）；HUD 第 17 行显示 E/C；"
               "3 个按钮各消耗 30：Heal 120 核心生命（护盾解除后）、"
               "Boost +1 产兵升级、Bolt 150 对敌核心或防御塔；auto 会按战况自动施放；"
               "Bank artifactEnergy/artifactCasts/artifactHeals/Boosts/Bolts/Last",
        "acceptance": ["artifactCasts", "artifactEnergy"],
    },
    {
        "id": "tower_defense_waves",
        "title": "塔防波次/漏怪/生命",
        "modes": ["tower_defense"],
        "cues": [r"塔防", r"防御塔", r"波次", r"漏怪", r"生命\s*\d+"],
        "implemented": True,
        "how": "固定 pad/路径 + PhotonCannon/SpineCrawler/PlanetaryFortress；"
               "HUD wave/lives/leaks/towers；自动补塔/升级/卖塔钩子",
        "acceptance": ["wave", "lives", "leaks", "towers"],
    },
    {
        "id": "build_dialog",
        "title": "建造/升级/卖塔对话框",
        "modes": ["tower_defense"],
        "cues": [r"建造", r"造塔", r"升级塔", r"卖塔", r"塔型"],
        "implemented": True,
        "how": "8 个按钮：6 种塔/升级/收入科技；最后一座塔升级替换 PlanetaryFortress",
        "acceptance": ["upgrades", "sold", "levels", "typeMask"],
    },
    {
        "id": "difficulty_select",
        "title": "游戏内难度选择",
        "modes": ["tower_defense"],
        "cues": [r"难度", r"简单", r"普通", r"困难", r"新手"],
        "implemented": True,
        "how": "开局 Dialog 三档难度；Bank diffPicked/difficulty/hpGrowth/enemyScale",
        "acceptance": ["diffPicked", "difficulty"],
    },
    {
        "id": "sfx",
        "title": "事件音效",
        "modes": ["tavern", "single_unit", "tower_defense"],
        "cues": [r"音效", r"声音", r"SFX", r"[Ss]ound"],
        "implemented": True,
        "how": "SoundPlayForPlayer + 现有 SoundLink：模式/英雄选择 UI_Pickup_Equipment、"
               "Boss/胜利/塔防击杀 UI_Pickup_Equipment、失败/投降/漏怪 UI_BnetError、神器施放 "
               "Alert_TerranCalldownLaunch；只做事件音效，不引入自定义音频资产",
        "acceptance": [],
    },
    {
        "id": "camera_focus",
        "title": "镜头/视角",
        "modes": ["all"],
        "cues": [r"镜头", r"视角", r"自动镜头", r"聚焦"],
        "implemented": True,
        "how": "开局 CameraPan 到战场中心；暂无战斗中的动态镜头",
        "acceptance": [],
    },
    {
        "id": "text_tags",
        "title": "击杀飘字/资源提示",
        "modes": ["single_unit"],
        "cues": [r"飘字", r"击杀提示", r"伤害数字", r"文字提示", r"TextTag"],
        "implemented": True,
        "how": "suDeath 里 TextTagCreate：普通击杀 +2 gas、Boss 击杀 BOSS +10/+20；"
               "Bank 记 textTags",
        "acceptance": ["textTags"],
    },
    {
        "id": "tavern_result_text",
        "title": "酒馆战报飘字（WIN/LOSS）",
        "modes": ["tavern"],
        "cues": [r"飘字", r"战报", r"胜负提示", r"击杀提示", r"TextTag"],
        "implemented": True,
        "how": "tvResolveCombat 里 TextTagCreate：WIN +伤害 / LOSS -伤害；"
               "Bank 记 textTags",
        "acceptance": ["textTags"],
    },
    {
        "id": "tower_text_tags",
        "title": "塔防击杀/漏怪飘字",
        "modes": ["tower_defense"],
        "cues": [r"飘字", r"击杀提示", r"漏怪提示", r"伤害数字", r"TextTag"],
        "implemented": True,
        "how": "tdKill 显示 +bounty、tdEnd 显示 LEAK -1；Bank 记 textTags",
        "acceptance": ["textTags"],
    },
    {
        "id": "text_tags_wave",
        "title": "飘字（计数骨架）",
        "modes": ["wave_defense"],
        "cues": [r"飘字", r"击杀提示", r"伤害数字", r"文字提示", r"TextTag"],
        "implemented": False,
        "how": "tower_defense/single_unit/tavern 已用 TextTagCreate；"
               "wave_defense 计数骨架还没有飘字，需下一阶段",
        "acceptance": [],
    },
    {
        "id": "tavern_leaderboard",
        "title": "酒馆独立排行榜",
        "modes": ["tavern"],
        "cues": [r"排行榜", r"名次", r"排名", r"积分榜"],
        "implemented": True,
        "how": "第二个 Board（2x8）在右上角按 存活>血量 排序 7 个 AI + 玩家；"
               "Bank 记 leaderboardRows/leaderboardTop",
        "acceptance": ["leaderboardRows", "leaderboardTop"],
    },
    {
        "id": "leaderboard",
        "title": "独立排行榜（单一兵种）",
        "modes": ["single_unit"],
        "cues": [r"排行榜", r"名次", r"排名", r"积分榜"],
        "implemented": True,
        "how": "第二个 Board（2x11）右上角按每玩家击杀降序（EventUnitDamageSourcePlayer "
               "记 gv_killsByOwner[1..10]）；Bank leaderboardRows/leaderboardTop",
        "acceptance": ["leaderboardRows", "leaderboardTop"],
    },
    {
        "id": "surrender",
        "title": "投降/退出对话框",
        "modes": ["tavern", "single_unit"],
        "cues": [r"投降", r"退出", r"认输", r"Surrender", r"\d+\s*秒后投降"],
        "implemented": True,
        "how": "酒馆 Attach 行右侧、单一兵种 Upgrade 行右侧各一个 104 宽 Surrender 按钮；"
               "点击写 Bank surrendered=1、status=2、placement，并 GameOver defeat；"
               "plan.gameplay.surrender_after=N 可在第 N 秒自动投降，用于两轮运行时验收",
        "acceptance": ["surrendered"],
    },
    {
        "id": "banpick",
        "title": "BanPick/征召",
        "modes": ["single_unit"],
        "cues": [r"BanPick", r"\bBan\b", r"\bPick\b", r"征召", r"禁用"],
        "implemented": True,
        "how": "模式确定后按模式固定禁 3 个兵种，被禁按钮显示 BANNED；"
               "Bank bans/banned0..5；酒馆的 BanPick 仍未做",
        "acceptance": ["bans", "choice"],
    },
    {
        "id": "custom_unit_design",
        "title": "自定义单位/技能设计",
        "modes": ["custom_unit"],
        "cues": [r"自定义单位", r"新单位", r"单位设计", r"挂载", r"技能"],
        "implemented": True,
        "how": "custom_unit 模式生成 UnitData/AbilData/EffectData/ButtonData/ActorData；"
               "brief 不传 spec 时自动设计：按出现顺序识别最多 4 个技能意图并排 Q/W/E/R，"
               "挂载/背着/驮着/驼着/头顶/上面/身上/趴着 X 自动选挂载模型；"
               "没写“单位”也能认“来一个雷兽/给我设计一个不朽者”这类具名单位"
               "（创建动词 + 单位名相邻，不抢塔防/兵种 brief）；"
               "“20 秒后伤害增加 200/冷却减少 2 秒/生命增加 500”不写“升级”"
               "也生成 CUpgrade，技能意图按逗号/分号切从句；"
               "支持 1–4 个技能，十类 damage/aoe/summon/heal/slow/stun/shield/"
               "haste/lifesteal/dot（范围伤害用 CEffectEnumArea，召唤用 CEffectCreateUnit，"
               "自疗用 CEffectModifyUnit，减速/眩晕用 BehaviorData 的 CBehaviorBuff + "
               "CEffectApplyBehavior；护盾用 VitalMaxArray Shields、攻速用 "
               "AttackSpeedMultiplier、吸血用 VitalDamageLeechArray Life，三者自身增益用 "
               "CEffectApplyBehavior WhichUnit=Caster；持续伤害用 CBehaviorBuff 的 "
               "Period + PeriodicEffect 每秒结算），"
               "CardLayouts Row1 Col1/2/3 + Row2 Col0；每个技能可带独立 sound"
               "（SoundData 多个 CSound + 脚本 gv_skillSound[4]）和 "
               "visual=missile（CEffectLaunchMissile + CycloneMissile，"
               "Bank missiles 计数）；可选 upgrade（UpgradeData 的 "
               "CUpgrade EffectArray：伤害 CEffectDamage.Amount、冷却 "
               "Operation=Subtract Abil Cost[0].Cooldown.TimeUse、生命 "
               "Unit LifeMax、护甲 Unit LifeArmorLevel；at_seconds 用 "
               "TechTreeUpgradeAddLevel 施加，带 SYSTEM UPGRADE 弹窗）；"
               "Board 2x15 + TextTag + 自动施放；Bank spawned/casts/totalCasts/"
               "skillCount/skill0Casts..3/skill0CdMax..3/summoned/healGain/"
               "slowed/stunned/shielded/hasted/leeched/dotted/dotTicks/"
               "shields/shieldsMax/skill0..3Sound/upgraded/hpAtUpgrade/"
               "postUpgradeDamage/lifeMaxBefore/"
               "lifeMaxAfter/cooldownBefore/cooldownAfter/"
               "targetHp0/targetHp/unitLife/mount/soundCalls/cooldownMax。"
               "主模型替换已验；attach_model 用真 ActorData（ModelAddition+SOpAttachOverhead）挂第二层模型，截图已验；"
               "自定义音效生成 SoundData+WAV 进运行时 mod，两轮无 ScriptError 已验；"
               "四技能混合单位（damage/aoe/summon/heal）两轮真机已验："
               "build/ab/custom_kit_verify2.out（casts 54、summoned 8、healGain 720）；"
               "控制单位（damage/slow/stun/heal）两轮真机已验："
               "build/ab/custom_ctrl_verify.out（slowed 1、stunned 1、healGain 720）；"
               "升级单位（damage + CUpgrade）两轮真机已验："
               "build/ab/custom_upgrade_verify.out（upgraded 1、postUpgradeDamage 31092）；"
               "全属性升级（伤害/冷却/生命/护甲）两轮真机已验："
               "build/ab/custom_stats_verify.out（lifeMax 1800→2300、"
               "cooldown 4→1、postUpgradeDamage 2396）；"
               "增益单位（shield/haste/lifesteal）两轮真机已验："
               "build/ab/custom_buff_verify.out（shielded 1、hasted 1、leeched 1、"
               "healGain 536、shields 300）；持续伤害 + 每技能独立音效两轮真机已验："
               "build/ab/custom_dot_verify.out（dotted 1、dotTicks 69、"
               "targetHp 17303、skill0Sound 8、skill1Sound 10）；"
               "missile 弹道单位两轮真机已验："
               "build/ab/custom_missile_verify.out（missiles 15、"
               "targetHp 18522、casts 15）；"
               "纯 brief 自动设计四技能单位两轮真机已验："
               "build/ab/custom_design_verify.out（damage/aoe/slow/stun、casts 59、"
               "targetHp 17623、slowed 1、stunned 1），初始技能冷却按序号错开，"
               "避免同 tick 多技能互相取消；富 brief 两轮真机已验："
               "build/ab/custom_rich_verify.json（雷兽挂虚空舰、damage/aoe missile "
               "+ slow、20 秒 +200 伤害、三技能音效；skillCount 3、missiles 30、"
               "slowed 1、skill0..2Sound 15、upgraded 1、postUpgradeDamage 6513）",
        "acceptance": ["spawned", "casts", "skillCount", "summoned", "healGain",
                       "slowed", "stunned", "shielded", "hasted", "leeched",
                       "dotted", "dotTicks", "skill0Sound", "skill1Sound",
                       "missiles", "upgraded", "postUpgradeDamage", "lifeMaxUpgrade",
                       "cooldownDrop", "targetHp0", "targetHp", "unitLife",
                       "mount", "soundCalls", "cooldownAfterCast"],
    },
    {
        "id": "coop_commander",
        "title": "合作任务/指挥官",
        "modes": ["coop_commander"],
        "cues": [r"合作任务", r"合作指挥官", r"\bcoop\b", r"CMRE", r"指挥官",
                 r"湮灭快车", r"任务目标", r"剧情"],
        "implemented": True,
        "how": "coop_commander 模式生成任务简报/主目标/奖励目标/传讯面板/阶段推进；"
               "开局先出全屏指挥官选择（3 tiles + 详情 + 内嵌难度 + DEPLOY，"
               "10s 无人操作自动推进）；选择结果决定 caster 变体、顶栏技能组与"
               "宏观资源；Board 2x20 + 底部 TRANSMISSION Dialog；顶栏是原生 CoopUI"
               "（FullscreenUpperContainer + Terran/Zerg 模板 + 隐藏"
               "CoopGlobalCaster 施法者 Row0 四按钮，StarCoop 依赖）；"
               "brief 含等级/成长/精通/威望/天赋时生成 UserData CUser + "
               "UpgradeData 33 条 CUpgrade（15 级 Perk 3/6/9/12/15、精通三条各 3 点、"
               "威望三选一），脚本按 UserType 遍历并用 TechTreeUpgradeCount 回读；"
               "Bank mission/phase/trainsSpawned/trainsDestroyed/trainsEscaped/"
               "fastDestroyed/bonusDone/narrativeStep/strikeCasts/summonCasts/"
               "nukeCasts/bunkerCasts/selectScreen/selectDismissed/kitSlots/"
               "progression/commanderLevel/levelUpgradeActual/perksApplied/"
               "masteryPoints/masteryDamageActual/prestigeActive/prestigeChoice/"
               "enemyCoreHp/status。StarCoop 合并有橙色 catalog 告警",
        "acceptance": ["mission", "phase", "trainsSpawned", "trainsDestroyed",
                       "narrativeStep", "selectScreen", "selectDismissed",
                       "kitSlots", "commanderLevel", "levelUpgradeActual",
                       "perksApplied", "masteryPoints", "prestigeActive",
                       "enemyCoreHp", "status"],
    },
    {
        "id": "coop_topbar",
        "title": "合作/指挥官顶栏（原生 CoopUI）",
        "modes": ["coop_commander"],
        "cues": [r"顶栏", r"calldown", r"顶部技能", r"大招栏", r"指挥卡"],
        "implemented": True,
        "how": "原生 CoopUI 命令面板：UIContainer/FullscreenUpperContainer + "
               "Terran/ZergCasterPanelTemplate + 对应 GlobalCommandPanel；"
               "TerranCommandCutscene 先用 libNtve_gf_SetDialogItemCutscene 挂对应 "
               "CastingPanel.SC2Cutscene，再 FourButtons/GoToBookmark；"
               "隐藏施法者 Row0 CardLayouts 4 槽，每个指挥官一套独立 caster + "
               "技能组（Mengsk 炮击/虫群/核弹/地堡，Stetmann Gary/机械空投/"
               "过载/机械地堡，Tychus 手雷/亡命徒/轨道轰炸/炮塔），"
               "用 libNtve_gf_SetDialogItemUnitGroup 绑定；Cost.Charge 共享充能 + "
               "命名冷却，按钮右下角显示充能数；Stetmann 走 Zerg 模板；"
               "依赖 StarCoop（先移除 Liberty）",
        "acceptance": ["caster", "strikeCasts", "summonCasts", "nukeCasts",
                       "bunkerCasts", "selectScreen", "selectDismissed",
                       "kitSlots"],
    },
    {
        "id": "observer",
        "title": "观战/OB 位",
        "modes": ["all"],
        "cues": [r"观战", r"\bOB\b", r"OB\s*位", r"裁判"],
        "implemented": False,
        "how": "当前 MapInfo 未写 OB 位；原图酒馆有 4 个 OB 位",
        "acceptance": [],
    },
]


def ui_prompt_map() -> list[dict]:
    """返回整张映射表（深拷贝，调用方可安全修改）。"""
    return copy.deepcopy(UI_FEATURES)


def match_ui_features(brief: str, mode: str) -> list[dict]:
    """按 brief 与 mode 匹配界面能力。

    返回命中条目（含 matched 原文），每个能力最多一条。未实现的能力也会返回，
    由调用方决定是提示“下一阶段”还是用现有 HUD/Dialog 近似。
    """
    text = " ".join(str(brief).split())
    if not text:
        return []
    matched: list[dict] = []
    seen: set[str] = set()
    for feature in UI_FEATURES:
        if feature["id"] in seen:
            continue
        if mode not in feature["modes"] and "all" not in feature["modes"]:
            continue
        for cue in feature["cues"]:
            found = re.search(cue, text, re.IGNORECASE)
            if found is None:
                continue
            item = {
                "id": feature["id"],
                "title": feature["title"],
                "implemented": feature["implemented"],
                "how": feature["how"],
                "acceptance": list(feature["acceptance"]),
                "matched": found.group(0),
            }
            matched.append(item)
            seen.add(feature["id"])
            break
    return matched


if __name__ == "__main__":
    import json
    import sys
    mode = sys.argv[1] if len(sys.argv) > 1 else "tavern"
    brief = " ".join(sys.argv[2:])
    print(json.dumps(match_ui_features(brief, mode), ensure_ascii=False, indent=2))
