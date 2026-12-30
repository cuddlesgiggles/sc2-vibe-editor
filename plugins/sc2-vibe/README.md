# SC2 Vibe · 氛围编程 agent 插件

用户用自然语言描述想要的结果，agent 把它编译成可执行计划，分阶段写成一张能进游戏的
`.SC2Map`，再用游戏运行时验收，并根据自然语言反馈继续迭代。

```text
brief
  -> sc2_vibe_plan      结构化计划（玩法/模板/玩家数/氛围/大厅文案/验收 Bank 键）
  -> sc2_vibe_apply     模板建图 + 元数据 + 槽位 + MapScript + 视觉氛围
  -> sc2_vibe_verify    连续两次「已进图」+ Bank 推进（编译错误红字浮层不算进图）
  -> sc2_vibe_iterate   “敌人更多/再加两座塔/生命改成 30/改成 12 波” -> 新计划
```

## 安装

在项目根执行（推荐）：

```bash
python install.py --apply
```

安装器会冒烟本 server、写入用户级 `~/.zcode/cli/config.json` 的 `mcp.servers`、
把 `skills/sc2-vibe-editor/` junction 到 `~/.zcode/skills/`。重启 ZCode 后生效。
预览用 `python install.py`，只冒烟用 `python install.py --check`；
完整说明见项目根 `QUICKSTART.md`。

手工安装（不跑安装器时）：

1. 本目录放在项目 `plugins/sc2-vibe/`，项目根需有 `analysis/vibe_editor.py`、
   `analysis/atmosphere.py`、`analysis/sc2_editor.py`。
2. 把 `.mcp.json` 的 `mcpServers.sc2-vibe` 合并进 **用户级**
   `~/.zcode/cli/config.json` 的 `mcp.servers`；`SC2_PROJECT` 指向项目根。
   **本机 ZCode 0.18.4 实测**：项目级 `.zcode/config.json` 的同名条目不会自动并入。
3. 技能：`skills/sc2-vibe-editor/` 复制或 junction 到 `~/.zcode/skills/`。

## MCP 工具

| 工具 | 作用 |
|---|---|
| `sc2_vibe_plan` | brief → 计划，不写文件 |
| `sc2_vibe_apply` | 执行计划，输出新地图 + 生成的 `.galaxy` |
| `sc2_vibe_verify` | 两次进图 + Bank 推进检查 |
| `sc2_vibe_iterate` | 根据自然语言反馈改计划，不写地图 |
| `sc2_vibe_run` | plan + apply 一步完成 |
| `sc2_vibe_capabilities` | 模式、验收口径、边界 |

## 快速开始

塔防（真实战斗）：

```bash
python -m analysis.vibe_editor plan \
  "做一个单人星际塔防，Char 地图，4 波，3 座防御塔，20 点生命，每 6 秒一波，每波血量成长 5，击杀奖励 25，第 3 波自动补塔，敌人是虫族小狗，标题叫 Builder TD" \
  --out build/ab/vibe_td_build_plan.json

python -m analysis.vibe_editor apply build/ab/vibe_td_build_plan.json build/ab/vibe_td_build.SC2Map --force

python -m analysis.vibe_editor verify build/ab/vibe_td_build.SC2Map \
  --plan build/ab/vibe_td_build_plan.json --tries 2 --wait 85

python -m analysis.vibe_editor iterate build/ab/vibe_td_build_plan.json \
  "再加两座塔，生命改成 30，血量成长 15，击杀奖励 40" --out build/ab/vibe_td_build_plan_v2.json
```

守波次（计数骨架）：

```bash
python -m analysis.vibe_editor plan \
  "做一个 2 人合作防守，Char 地图，守住 8 波，每波给 120 矿，标题叫 Vibe Wave Defense" \
  --out build/ab/vibe_plan.json
```

## 已验收的端到端 demo

### tower_defense（真实塔防，2026-12-21）

`build/ab/vibe_td.SC2Map`：

```text
plan: 1 人 / 4 波 / 3 塔 / 20 生命 / 每 6 秒一波 / 敌人 Zergling / char-detail
apply: operations = new:base5, mapscript:tower_defense, atmosphere:char-detail
verify: 两次已进图，passed=true
bank:   VibeTowerDefense.SC2Bank
        try1: wave=4, kills=10, spawned=10, resolved=10, lives=20, leaks=0, status=1
        try2: wave=4, kills=10, spawned=10, resolved=10, lives=20, leaks=0, status=1
status=1 是胜利结算（GameOver c_gameOverVictory）
```

`build/ab/vibe_td_build.SC2Map`（血量成长 + 击杀奖励 + 建造对话框 + 自动补塔）：

```text
plan: 4 波 / 3 塔 / 20 生命 / hp成长 5 / 击杀奖励 25 / 第 3 波自动补塔
verify: 两次已进图，passed=true
bank:   try1/try2 均 wave=4, kills=10, towers=4, nextPad=4,
        ehp=50, minerals=650, lives=20, leaks=0, status=1
        650 = 500 起始 + 10*25 击杀奖励 - 100 建塔
```

### 三塔型 + HUD + 升级/卖塔（2026-12-21）

`build/ab/vibe_td_types.SC2Map`：

```text
plan: 4 波 / 3 塔 / 三种塔（PhotonCannon + SpineCrawler + PlanetaryFortress）
verify: 两次已进图，passed=true
bank:   typeMask=7, kills=10, spawned=10, resolved=10, towers=3, levels=3,
        lives=20, leaks=0, status=1
截图:   analysis/gui/probe_vibe_td_types_12s.png
```

`build/ab/vibe_td_upgrade.SC2Map`（自动升级 + 自动卖塔，用于无输入注入验收）：

```text
plan: 4 波 / 3 塔 / 第 2 波自动升级 / 第 3 波自动卖塔
verify: 两次已进图，passed=true
bank:   upgrades=1, sold=1, towers=2, levels=2, minerals=675,
        lives=18, leaks=2, status=1
```

### 游戏内三档难度（2026-12-21）

`build/ab/vibe_td_diff_easy.SC2Map`：

```text
plan: 4 波 / 3 塔 / 三种塔 / 简单难度 / hp成长 10
dialog: Easy - 700 / Normal - 500 / Hard - 350；第 min(4, wave_seconds-1) 游戏秒自动按计划选择
verify: 两次已进图，passed=true
bank:   difficulty=1, hpGrowth=5, enemyScale=1, startMinerals=700,
        diffPicked=1, kills=10, typeMask=7, minerals=950, status=1
截图:   analysis/gui/probe_vibe_td_diff_easy_9s.png
```

### tavern（酒馆战棋，单人对 7 个 AI + 244 卡池，2026-12-22，v1.20.0）

`build/ab/vibe_tavern_244.SC2Map`：

```text
plan: 星际酒馆 / 10 回合 / 100 生命 / 自动玩
apply: new:base5 + mapscript:tavern + atmosphere:char-detail
verify: 两次已进图，passed=true
bank: VibeTavern: round=9, board=7, boardUnits=28, bought=11, triples=1,
      goldenPct=10, attachments=3, cardUpgrades=1,
      upgradeOffers=3, upgradePicks=9, upgradeLast=1, bonusHp=30, bonusGold=0,
      textTags=9, leaderboardRows=7, leaderboardTop=1, tasksDone=3,
      hero=1, heroPicked=1, opponentChanges=8, aiDefeated=7,
      aiAliveCount=0, aiHealth=[0,0,0,0,0,0,0],
      tribeSummons=17, placement=1, bonds=2, combats=9, health=100, gold=16,
      gas=16, gasSpent=1, tier=2, wins=9, losses=0, status=1
截图: analysis/gui/probe_vibe_tavern_244.png（HUD 第 31 行 Upgrade +
      244 卡池下的三连/战报）
```

有 5 格商店、买/卖/刷新/升酒馆、7 格棋盘、244 个 1–6 星卡池条目
（21/31/42/46/41/43 + 20 特殊；现有单位组合）、
单人对 7 个 AI（各自独立 100 血量/淘汰，每轮换对手）、100 生命、
同卡三连（同名同星；金色 +10% 生命/每张金卡叠加）、
挂件（Reactor/TechLab/TechReactor）、
买 3/卖 3 任务、三连合并升级、每回合三选一升级池、战报飘字、
开局七选一英雄（Raynor/Kerrigan/Artanis/Swann/Zagara/Vorazun/Alarak）、
Terran/Swarm/Protoss 三族羁绊、晶体矿+瓦斯；没有真正多人 PvP、
动画/自定义音频资产、自定义 UnitData；已有基础事件音效。

### single_unit（单一兵种作战，5v5 团队 + Boss 轮换，2026-12-22，v1.19.0）

`build/ab/vibe_single_unit_rotation.SC2Map`：

```text
plan: 单一兵种作战 5v5 / 机枪 / 150 秒内 / 每 4 秒出兵 / 每 15 秒刷 Boss
apply: new:base5 + mapscript:single_unit + atmosphere:char-detail
verify: 两次已进图，passed=true
bank: VibeSingleUnit: choice=1, spawns=17, allySpawns=28, enemySpawns=25,
      kills=6, gas=49, gasEarned=74, winPoints=46, upgrades=4, captures=1,
      towersLostB=4, bossesSpawned=4, bossKills=3, bossHp=221, bossWave=3,
      textTags=9, playerCoreHp=95, enemyCoreHp=0, status=1
截图: analysis/gui/probe_vibe_single_unit_rotation.png
```

MapInfo 10 个玩家槽：1 真人 + 4 AI 队友 vs 5 AI 敌人；开局先选 5 模式并 Ban 3 个
兵种，再选兵种；自动产兵、每 15 秒升级生命、三路 6 座团队占塔、每队 4 座 PhotonCannon
防御塔保护核心（拆完才解除核心护盾）、中立 Boss 每 `boss_seconds`（默认 150，测试用 15）刷一轮
（奇数轮中路高级、偶数轮上下路两个低级）、击杀飘字、晶体矿+瓦斯团队经济、
击杀/占塔记胜利点、45 分钟后按 10000 点判胜。
还没有真正 Battle.net 10 人匹配、观战。

5 模式 + BanPick（2026-12-22，v1.22.0）：

```text
plan: 单一兵种作战 5v5 / 机枪 / 经济模式 / 150 秒内 / 每 15 秒刷 Boss / Boss 血量 150
verify: 两次已进图，passed=true
bank: mode=3, modePicked=1, bans=3, banned2/4/5=1, choice=1, chosen=1,
      spawns=16, allySpawns=28, enemySpawns=25, kills=6, bossesSpawned=4,
      bossKills=3, bossWave=3, textTags=10, playerCoreHp=101/115, enemyCoreHp=0, status=1
截图: analysis/gui/probe_vibe_single_unit_modes.png
```

标准/闪击/经济/攻城/Boss 狂潮 5 模式；模式确定后固定 Ban 3 个兵种，
按钮显示 `BANNED`；第 2/4 个游戏秒未操作会自动选模式和第一个未 Ban 兵种。

神器能量（2026-12-22，v1.23.0）：

```text
plan: 单一兵种作战 5v5 / 经济模式 / 150 秒内 / Boss 血量 150
verify: 两次已进图，passed=true
bank: mode=3, bans=3, bossKills=3, artifactCasts=1,
      artifactBoosts=1/1, artifactBolts=0/0, artifactEnergy=0,
      artifactLast=2, textTags=11/13, playerCoreHp=76/288, enemyCoreHp=0, status=1
截图: analysis/gui/probe_vibe_single_unit_artifact.png（HUD 第 17 行 Artifact E0 C1）
```

Boss 击杀 +10/+20 能量（上限 100）；3 个按钮各耗 30：Heal / Boost /
Bolt；自动模式会按战况施放。

投降按钮（2026-12-22，v1.24.0）：

```text
plan: 单一兵种 / 酒馆，8 秒后自动投降
verify: 两次已进图，passed=true（surrender_only 分支）
bank: VibeSingleUnit / VibeTavern：tick=8, surrendered=1, status=2
截图: analysis/gui/probe_vibe_single_unit_surrender.png
      analysis/gui/probe_vibe_tavern_surrender.png
```

单一兵种 `Upgrade - 100` 右侧、酒馆 `Attach` 右侧各有 104 宽 `Give Up`；
点击先弹 `Surrender?` 的 `Yes/No` 确认框，确认后才写 `surrendered=1/status=2`；
`plan.gameplay.surrender_after=N` 直接自动投降（跳过确认），普通计划默认 0。

击杀排行榜（2026-12-22，v1.25.0）：

```text
plan: 单一兵种 5v5 / 经济模式 / 150 秒内 / Boss 血量 150
verify: 两次已进图，passed=true
bank: leaderboardRows=10, leaderboardTop=1, kills=6/7,
      bossSpawnX=64, bossSpawnY=64/52, bossKills=3, textTags=11/12,
      playerCoreHp=115/454, enemyCoreHp=0, status=1
截图: analysis/gui/probe_vibe_single_unit_leaderboard.png
```

右上角 2x11 Board 表头 `Player/Kills`，按每玩家击杀降序；击杀归属用
`EventUnitDamageSourcePlayer()`，Boss 击杀也计入，标签 A1..A5/B1..B5。
Boss HP 每轮 +10%，刷新 x 按占塔差在 52/64/76 偏移，写 Bank `bossSpawnX/Y`。

事件音效（2026-12-22，v1.27.0）：`SoundPlayForPlayer` + 现有 `SoundLink`
（`UI_Pickup_Equipment` 购买/击杀/胜利、`UI_BnetError` 失败/投降/漏怪、
`Alert_TerranCalldownLaunch` 神器）。`UI_ResourcePickup` 在 base 依赖集下不存在，
v1.32 已全部替换；单兵/酒馆/塔防回归后不再产生新的 ScriptError。

自定义 UnitData（2026-12-22，v1.32.0）：
`plan.gamedata.operations` 可 `xml_set/add` 修改 UnitData/AbilData/GameData.xml；
apply 追加 `gamedata:N`，并把同一组操作物化成
`Mods/AgentVibe_<map>.SC2Components`（`gamedata_mod:N`）。
verify 自动用 `-testmod` 加载该目录；demo 两轮
`build/ab/vibe_unitdata_runtime_verify4.json` 已断言 `unitBaseLife=120`。
地图内 GameData 仍给 Arcade 发布用，`-run` 本身不合并它。
MCP `sc2_vibe_plan`/`sc2_vibe_run` 也接受可选 `gamedata` 对象。

自定义单位/技能（2026-12-24，v1.50.0 十类技能 + 弹道视觉 + 每技能音效 + 全属性升级 + 自然语言 brief 全覆盖）：
v1.47.0 起不传 spec 也能从 brief 自动设计：按出现顺序识别最多 4 个
技能意图排 Q/W/E/R，`挂载/背着/驮着/驼着/头顶/身上 X` 自动选挂载模型；
纯 brief 四技能单位两轮 `build/ab/custom_design_verify.out` passed
（casts 59、targetHp 17623、slowed 1、stunned 1），截图
`analysis/gui/probe_custom_design.png`。多个技能冷却相同时脚本把初始冷却
按序号错开（`gv_skillCd[i] = i` 秒），否则同 tick 的多道命令会被
`c_orderQueueReplace` 互相顶掉。
`custom_unit` 模式把“雷兽身上挂载虚空舰，生命 1500，技能 Prism Beam
造成 80 伤害……”归一化成 spec，生成 UnitData/AbilData/EffectData/
ButtonData/ActorData 五份 catalog；演示脚本自动施放、Board 显示
Casts/Target HP/Unit HP/Mount。两轮验收
`build/ab/vibe_custom_unit_verify2.json` passed：`spawned=1, casts=9,
targetHp 20000→18472, unitLife=1500, mount=1`。
主模型替换已验证；复合挂载默认用真 ActorData：
`CActorModel parent=ModelAddition` + `Host Subject=_Unit` +
`SOpAttachOverhead` + `UnitBirth` 事件，截图
`analysis/gui/probe_vibe_actor_mount.png` 可见虚空舰真正叠在雷兽身上；
`mount_mode="rider"` 保留为同位置跟随回退。
brief 含“音效/声音/音频”时额外生成 `SoundData` + 合成 WAV，写进运行时
mod 的 `Assets\Sounds\`，`SoundLink("AgentVoidBeastCast")` 在施放时播放；
两轮 `build/ab/vibe_custom_audio_verify.json` passed（`soundCalls=9`，无
ScriptError），截图 Sound 行可见自定义 ID。WAV 不进地图容器（小模板 BET
偏移位宽限制），Arcade 发布需配套 mod 依赖。
命令卡：CUnit `CardLayouts index=0` 首页放 Prism Beam 按钮（Q）+ 通用
Move/Stop/Attack/Hold/Patrol，开局 `UnitSelect` 选中英雄；技能命名冷却
`...CD`，1 秒采样 `UnitAbilityGetCooldown`，Bank `abilityCooldownMax=4`。
两轮 `build/ab/vibe_custom_ui_verify8.json` passed；最终合并验收
`build/ab/vibe_custom_final_verify3.json` 两轮 passed（mount/audio/ui 同图）。
v1.43.0 起支持一次 1–4 个技能，type 可为
damage/aoe/summon/heal/slow/stun/shield/haste/lifesteal：damage 用
CEffectDamage、aoe 用
CEffectEnumArea(TargetUnit)+CEffectDamage、summon 用
CEffectCreateUnit(TargetUnit)、heal 用 CEffectModifyUnit
(VitalArray Life + ImpactUnit Source)、slow/stun 用 BehaviorData 的
CBehaviorBuff（MoveSpeedMultiplier / StateFlags Stun）+
CEffectApplyBehavior；命令卡 Row1 Col1/2/3 + Row2 Col0，
Board 2x15 显示技能组/总施放/自疗/召唤/Control/Upgrade/Buffs。四技能示例两轮
`build/ab/custom_kit_verify2.out` passed（casts 54、summoned 8、
healGain 720、targetHp 14557），控制单位两轮
`build/ab/custom_ctrl_verify.out` passed（slowed 1、stunned 1、
healGain 720、targetHp 19251），截图 `analysis/gui/probe_custom_kit.png` /
`probe_custom_ctrl.png`。v1.46.0 起 spec 可加 `upgrade`
（id/name/damage_bonus/cooldown_delta/life_bonus/armor_bonus/at_seconds）：
生成 UpgradeData 的 CUpgrade，伤害改 `Effect,<aid>Damage,Amount`、冷却用
`Operation="Subtract"` 改 `Abil Cost[0].Cooldown.TimeUse`、生命改
`Unit LifeMax`、护甲改 `Unit LifeArmorLevel`；到点用
`TechTreeUpgradeAddLevel` 施加，中央 `SYSTEM UPGRADE` 弹窗 + Board
Upgrade/UpgStats 行，Bank `upgraded/upgradeTick/hpAtUpgrade/
postUpgradeDamage/lifeMaxBefore/lifeMaxAfter/cooldownBefore/cooldownAfter`；
两轮 `build/ab/custom_stats_verify.out` passed（lifeMax 1800→2300、
cooldown 4→1、postUpgradeDamage 2396），截图
`analysis/gui/probe_custom_stats.png`；护甲只做结构断言（Bank 无护甲属性）。
v1.49.0 加首个可见弹道：skill 设 `visual="missile"` 后 damage/aoe/dot
改为 CEffectLaunchMissile（AmmoUnit=CycloneMissile、
Movers=CycloneMissileLeft），ImpactEffect 接原效果；脚本把 CycloneMissile
单独计入 Bank missiles（不污染 summoned），两轮
`build/ab/custom_missile_verify.out` passed（missiles 15、targetHp 18522），
截图 `analysis/gui/probe_custom_missile.png`。brief 含“导弹/飞弹/弹道/
投射物”会自动加。v1.50.0 补自然语言覆盖：没写“单位”二字时，
`来一个雷兽`/`给我设计一个不朽者`/`来个飞蛇` 也能生成（要求创建动词 +
具体单位名相邻，不抢塔防/兵种 brief）；`20 秒后伤害增加 200`、
`冷却减少 2 秒` 不写“升级”也生成 CUpgrade，技能意图按逗号/分号切从句。
富 brief 两轮 `build/ab/custom_rich_verify.json` passed（AgentVoidBeast +
VoidRay 挂载、damage/aoe missile + slow、20 秒 +200 伤害、三技能音效；
Bank skillCount 3、missiles 30、slowed 1、skill0..2Sound 15、upgraded 1、
postUpgradeDamage 6513），截图 `analysis/gui/probe_custom_rich.png`。
v1.48.0 再加 dot（持续伤害）：CBehaviorBuff 的 Period=1 +
PeriodicEffect 每秒结算 CEffectDamage，Bank dotted/dotTicks 增长；
每个技能可带独立 sound（多个 CSound + 多个 WAV，脚本
gv_skillSound[4] 按技能播放，Bank skill0..3Sound 分别计数）。两轮
`build/ab/custom_dot_verify.out` passed（dotted 1、dotTicks 69、
targetHp 17303、skill0Sound 8、skill1Sound 10），截图
`analysis/gui/probe_custom_dot.png`。坑：自身增益判断原用
`gv_skillType >= 6`，dot 的 type=9 被误判成自身技能，技能永不进冷却；
改成 6..8 显式范围。
v1.45.0 再加三类自身增益：shield（VitalMaxArray Shields，字段
`shield`）、haste（AttackSpeedMultiplier，字段 `multiplier`）、
lifesteal（VitalDamageLeechArray Life，Spell 30% 转生命）；三者用
CAbilEffectInstant + CEffectApplyBehavior(WhichUnit=Caster)，Board 2x16
第 15 行 Buffs 显示 shielded/hasted/leeched、第 16 行 UpgStats，Bank 增加
shielded/hasted/leeched/shields/shieldsMax。两轮
`build/ab/custom_buff_verify.out` passed（shielded 1、hasted 1、leeched 1、
healGain 536、shields 300），截图 `analysis/gui/probe_custom_buff.png`。
实测坑：点目标技能会被静默拒绝，AoE/召唤必须用单位目标
（ImpactLocation/WhichLocation=TargetUnit + OrderTargetingUnit）；
dialog 句柄要声明成 `int`，写 `dialog` 会语法错误。

合作任务/指挥官（2026-12-24，v1.51.0 数据驱动成长）：
`coop_commander` 模式把“做一个合作任务，湮灭快车，Mengsk，普通难度”
归一化成任务计划；apply 生成 `mapscript:coop_commander` +
`dependency:coop_ui` + `gamedata:6`（三套 caster
`AgentCoopCasterMengsk/Stetmann/Tychus` parent=CoopGlobalCaster，
每套 4 技能，共 12 个 Abil/Effect/Button；CardLayouts Row0 Q/W/E/R，
每个 2 格 Cost.Charge）+ `gamedata_mod:15`；brief 提成长时
`gamedata:8` + `gamedata_mod:17`（多 UpgradeData/UserData）。
开局先出**全屏指挥官选择**（3 tiles + 详情/技能组 + 内嵌难度 + DEPLOY，
10 秒自动）→ 任务简报（主目标、奖励、Deploy，8 秒自动）→ 第 1 阶段
拦截 2 辆 Moebius 火车（2 辆逃脱即失败）→ 第 2 阶段核心暴露（HP 5000）
+ 推进队 + Hybrid Boss → 核心归零胜利。选择结果决定 caster 变体、
顶栏技能组和宏观资源：

| 指挥官 | 资源 | Q / W / E / R |
|---|---|---|
| Mengsk | Imperial Mandate | 炮击 / 虫群空投 / 核弹 / Bunker |
| Stetmann | Egonergy | Gary Orb / 机械空投 / Gary Overcharge / Mecha Bunker |
| Tychus | Gear | 破片手雷 / 亡命徒集结 / 轨道轰炸 / 炮塔 |

顶栏是原生 CoopUI：`FullscreenUpperContainer` + Terran/Zerg 模板；
`TerranCommandCutscene` 用 `libNtve_gf_SetDialogItemCutscene` 挂官方
过场，再 `FourButtons` 过滤 + `GoToBookmark("LoopStart")`，箭头用
`DialogControlSetPositionRelative` 定位；隐藏施法者
`libNtve_gf_SetDialogItemUnitGroup` 绑定；依赖先移除 Liberty 再加
`bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod`。
界面另有 Board 2x20 目标 HUD、底部 TRANSMISSION 传讯面板（8 秒自动隐藏）；
Bank `VibeCoopCommander` 记录 mission/phase/narrativeStep/trainsSpawned/
Destroyed/Escaped/bonusDone/commander/difficulty/caster/mandate/
mandateSpent/resourceMax/resourceRegen/selectScreen/selectDismissed/
kitSlots/kitProbe/bossSpawned/strikeCasts/summonCasts/nukeCasts/
bunkerCasts/enemyCoreHp/status。
三个指挥官分支各两轮真机 passed：
`build/ab/coop_kits_verify3.out`（Mengsk，tick 80、2/2 火车、phase 2、
bossSpawned 1、strikeCasts 5、mandateSpent 125、全检查通过）、
`build/ab/coop_kits_zerg_verify.out`（Stetmann，commander 2）、
`build/ab/coop_kits_tychus_verify.out`（Tychus，commander 3）。
截图 `analysis/gui/probe_coop_kits.png`（Mengsk 选择界面）、
`probe_coop_kits_zerg_select.png`（Stetmann 选择界面）、
`probe_coop_kits_tychus.png`（Tychus 实机顶栏）。

v1.51.0 加**数据驱动成长**：brief 含“等级/成长/精通/威望/天赋”时，生成
`UserData.xml` 四个 CUser（AgentCommanders/Perks/Masteries/Prestiges）+
`UpgradeData.xml` 33 个 CUpgrade。脚本按 UserType 遍历，按
Commander/Level/Index/Track 匹配后 `TechTreeUpgradeAddLevel`：15 级、
Perk 在 3/6/9/12/15、精通三条各 3 点、威望三选一（+200 伤害 / -3 秒冷却 /
+50 资源上限）。验收用 `TechTreeUpgradeCount` 回读真实升级等级，两轮
`build/ab/coop_progression_verify.json` passed（commanderLevel 15、
levelUpgradeActual 15、perksApplied 5、masteryPoints 9、
masteryDamageActual 3、prestigeActive 2），截图
`analysis/gui/probe_coop_progression.png` 可见 Level 15/15、Perks 5、
9 pts / P2、Imperial Mandate 12/140。旧 brief 保持 `progression=0`，
gamedata 仍 6 条，不漂移。

已知遗留：StarCoop 数据合并有橙色 catalog 告警（不影响进图）、按钮左上角是
热键对 `Q/Z`/`W/X`/`E/C`/`R/V`（充能数在右下角）、手动点击未纳入自动验收；
三指挥官复用 base 单位。两个实现坑：按钮创建参数是
`(tooltip, buttonText)`；全局数组初始化要放 `InitMap` 而不是 `InitGlobals`
（本图实测 `kitProbe` 0→25）。大脚本把 MapScript 推过 32KB 时，v1.37 的
`_build_bet` 会在写表前加宽 offset 位域，修复 `BET 字段超宽`。

界面提示词映射：`analysis/prompt_map.py` + `sc2_vibe_capabilities.ui_prompt_map`；
`sc2_vibe_plan` 会把命中项写进 `plan.ui_features`。配方见
`skills/sc2-vibe-editor/references/ui-patterns.md`。

### wave_defense（计数骨架）

`build/ab/vibe_wave.SC2Map`：

```text
plan: 2 人 / 10 波 / 每波 100 矿 / Char / char-detail / 标题 Vibe Wave Defense
apply: operations = new:base5, mapscript:wave_defense, atmosphere:char-detail
verify: 两次已进图
bank:   VibeWaveDefense.SC2Bank
        wave=7, kills=28, enemies=28, minerals=700, tick=37, status=0
```

`iterate "敌人更多，节奏更快，改成 12 波"` → `waves=12, enemy_scale=2, wave_seconds=4`。

## 计划长什么样

塔防计划（节选）：

```json
{
  "mode": "tower_defense",
  "template": "base5",
  "players": 1,
  "gameplay": {
    "waves": 4, "wave_seconds": 6, "lives": 20, "towers": 3,
    "enemy_hp_growth": 5, "kill_bounty": 25, "auto_build_wave": 3,
    "enemy_unit": "Zergling", "enemy_scale": 1, "tower_unit": "PhotonCannon",
    "tower_y": 60.0, "spawn": [20.0, 64.0], "defend": [60.0, 60.0],
    "path": [[40.0, 64.0], [64.0, 40.0], [64.0, 64.0], [100.0, 64.0]]
  },
  "script": {"generator": "tower_defense", "bank": "VibeTowerDefense"},
  "acceptance": {"bank": "VibeTowerDefense", "section": "wave", "mode": "tower_defense",
                 "min_wave": 3, "min_kills": 1, "min_resolved": 1, "min_towers": 4,
                 "two_loads": true}
}
```

守波次计划（节选）：

```json
{
  "mode": "wave_defense",
  "gameplay": {
    "waves": 10, "wave_seconds": 5, "income_per_wave": 100,
    "enemy_unit": "Zergling", "defender_unit": "Marine", "enemy_scale": 1
  },
  "script": {"generator": "wave_defense", "bank": "VibeWaveDefense"}
}
```

## 边界（当前是骨架，不是完整游戏）

- 四个模式：`tower_defense` 真实战斗（单玩家、固定 pad/路径、PhotonCannon+Pylon）、
  `tavern` 酒馆战棋（单人对 7 个 AI；商店/买/卖/刷新/升酒馆/7 格棋盘/
  244 个 1–6 星卡池条目/自动战斗/同卡三连/七选一英雄/三族羁绊/双资源）、
  `single_unit` 单一兵种（5v5 团队；选兵种/自动产兵/6 座团队哨站/收入科技/Boss/核心对抗）、
  `wave_defense` 计数骨架（敌人只用于画面，kills 由脚本累加）。
- 塔防有三种现有单位塔型、建造/升级/卖塔、三档难度、Board HUD、血量成长、击杀奖励和
  自动补塔/升级/卖塔钩子；升级是“最后一座塔替换成 PlanetaryFortress”，没有逐塔
  数值表/独立升级路线；仍只支持单玩家，多人合作未做。
- tavern 有商店/买/卖/刷新/升酒馆/7 格棋盘/244 个 1–6 星卡池条目/自动战斗/
  同卡三连（金色 +10% 生命/张叠加）/挂件/买 3 卖 3 任务/合并升级/三选一升级池/
  七选一英雄/三族羁绊/7 个 AI 对手（独立 100 血量/淘汰、每轮换对手）/晶体矿+瓦斯；
  没有真正多人 PvP、动画/自定义音频资产（已有基础事件音效）；卡池是现有单位，
  不是自定义 UnitData。
- single_unit 是 5v5 团队骨架：1 真人+4 AI 队友 vs 5 AI 敌人、5 模式、
  Ban 3 个兵种、6 兵种选择、自动产兵、三路 6 座团队占塔、每队 4 防御塔+核心、
  中立 Boss（奇偶轮/高低级）、晶体矿+瓦斯、胜利点；
  没有真正 Battle.net 10 人匹配、观战。
  对战/1v1 会退回 `wave_defense` 并 warning。
- 没有光照/雾/天空资产写入；`夜晚` 只体现为更细的地表纹理。
- 不做 DDS/M3 转换；`Minimap.tga` 是大厅缩略图，不参与游戏内小地图。
- 运行时验收会抢一次游戏前台，约 1-2 分钟/次。

## v1.52.0（2026-12-25）

- **MPQ HET/BET 精确重建**：新增/删除成员时按 SC2Diff 语义重建
  HET/BET/经典哈希/块表；HET 高 8 位候选 + BET 低 56 位复核；干净图重建
  逐字节相同；add/delete 两轮进图通过（`build/ab/het_rebuild_verify.json`）。
  既有块 offset 仍不动。
- **apply 事务化**：`dry_run` 完整生成/校验不写最终图；覆盖前 `.bak-<token>`；
  `vibe_editor rollback <backup> <out>` 复制回来。
- **Galaxy 预检**：`sc2_editor galaxy-preflight` / `plan.galaxy_preflight`
  可接外部 GalaxyScriptCompiler（`--offline --verify-compile --json`）；
  `build/ab/gsc_preflight_cli.json` 真机 map passed。
- **custom_unit 资产 recipe**：`model_path/portrait/icon/scale` ->
  `CModel` + `CActorUnit` 的 `Model/PortraitModel/UnitIcon` + `ScaleMin/Max`。
- **map-preview**：`sc2_editor map-preview <map> <out.png>` 俯视 PNG
  （地形 + 单位/装饰物/点）。
- 全量回归 **171/171**。

## 文件

```
plugin.json / .mcp.json
server.py                stdio MCP（零第三方依赖）
skills/sc2-vibe-editor/SKILL.md
```

核心：`analysis/vibe_editor.py`（brief 解析/计划/脚本生成/应用/验收/迭代）、
`analysis/atmosphere.py`（视觉氛围）、`analysis/sc2_editor.py`（安全写入/运行时判定）。

## v1.53.0（2026-12-25）

- **custom_unit 默认模板改为 `runtime`**：`base5` 没有 `Base.SC2Data/GameData.xml`，补上后会触发旧 catalog
  的 `e_fileCorrupt: AbilData`；`runtime` = `mod/coop_melee_exp.SC2Map`，自带可用内部 GameData。
- **replace 不再紧凑重排**：放不下只在块区末尾扩容，且不复用刚释放的旧块区域。
- **`diff --semantic`**：字段级 XML/文本 diff，二进制回落哈希；对标 SC2Diff 的语义 diff。
- **verify 重试**：窗口不在前台时重试，不让采集失败污染地图结论。
- 读端支持 StormLib 加密 `(listfile)`（FILE_KEY/KEY_V2）；新增 `validate --allow-header-md5-mismatch`。
- 新增 `trigger-search`（字面量/正则，Triggers/TriggerStrings/MapScript）。
- `verify` 增加 `bank_fresh_each_load`，每次进图 Bank 必须刷新。
- 单技能 / 双技能 custom_unit 均连续两次进图 + Bank 通过；全量 **176/176**。

## v1.54.0（2026-12-25）

- **触发器图节点增删**：`trigger-plan` 可在同一次原子写入里给触发器加/删 Condition 与 Action
  节点并重生成 `MapScript.galaxy`；`add_call` 支持引用本图本地 `FunctionDef`（不写 `Library`），
  自定义触发器库用 `--function-map` / `--library-map` 指定 include 与 init。
- **真机验收**：`vibe verify` 新增 `trigger_graph` 模式。加节点地图两次“已进图”、
  `passed=true`、`bank_fresh_each_load=[true,true]`，Bank `triggerAction=1 /
  triggerToken=20261225 / triggerMarker=1`；删节点地图两次“已进图”、`passed=true`、
  `triggerMarker=1` 且 `triggerAction` 为空。证据在 `build/ab/trigger_nodes_2026-12-25/`。
- 外部 GalaxyScriptCompiler 0.7.0 的 saved 模式预检两图均 `compile_verified=true`、
  `error_count=0`；全量 **179/179**。

## v1.55.0（2026-12-25）

- **地形二进制编辑**：新增 `terrain_editor.py` 与 `terrain-info` / `terrain-vertex` /
  `terrain-cell` / `terrain-plan`；支持顶点高度（HMAP+SMAP）、cell flags（LFCT）、
  8 层纹理权重+同步纹理索引（MASK+RTXT）、悬崖格（CLIF+t3Terrain.xml），以及
  VertCol/Water/HardTile/FluffDoodad 的同长度 `patch-raw`。
- **真机验收**：`vibe verify` 新增 `terrain` 模式。编辑图两次进图，`ground=2240`
  （8.75×256）、`texture=CharDirt`、`CliffLevel=2`，`passed=true`；去掉悬崖编辑的
  同图 `CliffLevel=1`，证明悬崖格确实生效。
- `t3CellFlags` 原始字节可写可回读，但运行时 `PathingType/PointPathingPassable`
  未随 0/1/3/4/8/128/255 变化，不把“改 flags”宣传成“改寻路”。
- 修复 BET 加宽覆盖经典哈希表的缺陷（多成员替换时曾漏 AbilData）；全量 **185/185**。

## v1.56.0（2026-12-25）

- **本地 Web 交互式可视化编辑器**：`python analysis/sc2_editor.py visual-editor`
  （或 `python analysis/visual_editor.py`）。Strata 风格布局：左侧 Map/Layers/
  Triggers/History，中间可缩放俯视地图，右侧 Inspector/Problems，顶部工具栏 +
  Ctrl+K 命令面板，深浅主题。
- 编辑：地形高度/纹理/flags 笔刷、单位/装饰物/出生点/区域放置、对象选择/删除/帧定位、
  统一 undo/redo、另存为；工作副本 + 全量快照，原图不被覆盖。
- **相对 Strata 的优化**：`Verify 2×` 直接做两轮进图 + Bank；保存沿用 HET/BET
  保偏移写入；预览与地形/对象数据由本插件现有后端生成。
- 浏览器验收截图 `build/visual_editor/initial2.png` / `height_edit2.png`；
  全量 **188/188**。

## v1.57.0（2026-12-27）

- **全中文界面**：按钮、面板、工具、检查器、对话框、命令面板、历史、提示与错误全部中文化。
- **功能补齐**：新建地图、地图属性编辑、对象列表/搜索/属性编辑、触发器搜索与无参动作增删、
  悬崖等级笔刷、路径标记/悬崖叠加层、小地图、缩放/适应、区域选中/删除、单位下拉。
- 历史记录中文标签；`/api/new`、`/api/metadata`、`/api/trigger/action`、`/api/native/actions`。
- 全量回归 **190/190**。

## v1.58.0（2026-12-27）

- 可视化编辑器新增 **AI 生成 Mod**：自然语言 brief → `vibe_editor` plan/apply →
  新地图 + 运行时 mod；生成后自动打开并记录生成计划（mode/template/Bank/输出）。
- `验证 2×` 支持“使用生成计划验收”：自动采用计划 acceptance（Bank/section/mode/
  gamedata/testmod），完成「描述 → 生成 → 两次进图 + Bank」闭环。
- 实测雷兽+虚空舰双技能：6.5 秒生成，`use_plan` 验证 `passed=true`。

## v1.59.0（2026-12-27）

- AI 生成对话框新增游戏类型与示例预设；`plan_from_brief(..., mode=...)` 支持显式覆盖。
- 完整塔防实测：`星海塔防` 7.1 秒生成，`use_plan` 两轮进图 + Bank `passed=true`。
- 全量回归 191/191。

## v1.60.0（2026-12-28）

- **游戏内 UI 设计器**：Dialog/Label/Button/Image/Board/TextTag JSON spec →
  SVG 静态预览 → Galaxy 代码 + 探针地图 → `ui` 模式两轮进图+Bank 验收。
- **触发器图增强**：原生函数搜索、带参数 Action/Condition 增删、节点图 SVG 视图、
  Galaxy 编译预检按钮。
- 实测 UI 探针 `passed=true`（controls=5/buttons=2/labels=2/boardRows=3/textTags=2）。
- 全量回归 **194/194**。

## v1.61.0（2026-12-28）

- **原创合作指挥官**：`custom_commander` spec（name/resource/units/4 abilities/
  portrait/color/blurb）生成第 4 名指挥官；MCP `sc2_vibe_plan`/`sc2_vibe_run` 可传。
- 实测 Vesper — 星海余烬：两轮进图+Bank `passed=true`，commander=4、4 槽位、
  2/2 火车、level 15、perks 10、mastery 9、prestige 1。
- 全量回归 195/195。

## v1.62.0（2026-12-28）

- 可视化编辑器新增 **逻辑图**：解析地图 GameData Catalog，按 单位 → 技能 → 效果 →
  Behavior → Actor → Button/Upgrade/UserData 生成 SVG 引用图，支持搜索高亮与节点字段查看
  （`GET /api/logic`；Vesper 地图 135 节点 / 167 条引用）。
- 新增 **原生编辑器** 实时画面：启动真实 `SC2Editor_x64.exe` 打开当前工作副本快照
  （`Maps/Test/VibeNative_*`），`PrintWindow` 抓界面 + `GfxViewClass` 窗口 DC `BitBlt`
  合成真实 3D 视口；支持定时刷新、重载当前地图、关闭（`/api/native/*`）。不抢占焦点；
  若编辑器弹出 `Downloading Data` 自动取消避免大体积下载。
- 边界：原生编辑器操作的是快照副本，改动不会自动回写；逻辑图每次打开时重新提取。
- 证据：`build/visual_editor/cn_v9_logic_graph.png`、`cn_v9_native_editor.png`、
  `native_composite.png`；新增逻辑图/原生会话单测；全量回归见 `build/visual_editor/full_tests_197.out`。

## v1.63.0（2026-12-29）

- **MCP→网页编辑器实时同步**：`sc2_vibe_apply` / `sc2_vibe_run` 写图成功后 POST
  `/api/mcp/notify` 推送本地可视化编辑器（`SC2_VIBE_EDITOR_URL`，默认
  `http://127.0.0.1:8765`）；dry-run 不推送，编辑器未运行静默跳过。
- 网页编辑器新增源地图文件监听（1s）+ `/api/sync` 轮询（1.5s）+ `/api/reload`：
  干净时自动重载并提示；有本地未保存编辑时横幅「重载外部版本 / 忽略」；
  MCP 生成另一张新图时提示「打开新地图」；顶栏「实时同步」状态。
- 证据：`build/visual_editor/sync_e2e_result.json`、`sync_ui_result.json`、
  `sync_ui_pending.png`；新增 4 项单测。

## v1.64.0（2026-12-29）

- **触发器图增强**：可视化新建/改名/删除触发器；变量与自定义 FunctionDef 管理弹窗
  （全局/局部变量、Action/Function 自动 Return）；节点参数支持字面量/变量/触发器
  引用，节点可调用自定义函数；增强节点图显示参数解析、函数/变量区，支持搜索与点击定位。
- 修复 Session 编辑并发锁问题（Windows `os.replace` `WinError 5`）与前端轮询打断输入。
- 证据：`build/visual_editor/trigger_ui_result.json`、`trigger_graph_enhanced.png`、
  `trigger_lib_dialog.png`；新增 2 项触发器单测。

## v1.65.0（2026-12-29）

- **数据/资产编辑面板**：浏览/搜索 GameData Catalog 记录；字段编辑、加/删字段、
  克隆/删除/新建记录、整份 Catalog XML 替换；Assets 列表与引用分析、文件/base64 导入、
  图片预览（DDS/PNG 等）、音频播放、重命名/删除、生成提示音 WAV。
- 新增 `analysis/data_editor.py` 与 `/api/data*`、`/api/asset*` 接口。
- 证据：`build/visual_editor/data_ui_result.json`、`data_panel_catalog.png`、
  `data_panel_assets.png`；新增 2 项数据/资产单测。

## v1.66.0（2026-12-29）

- **自定义 MapScript 模式**：检测 `mapScriptCustom`；`regenerate`/`xml-only`/`overwrite`
  三模式与明确拒绝提示；`overwrite` 显式允许覆盖自定义 MapScript。
- **资产引用保护**：被引用资产删除需 `force=true`；重命名默认同步更新 Catalog/Preload 引用。
- **真机两轮验收**：Data+Asset+触发器 XML 修改的 Vesper 副本
  `verify --bank VibeCoopCommander` → `passed=True/two_loads=True`。
- 证据：`build/visual_editor/p0_trigger_ui_result.json`、`p0_assets_ui_result.json`、
  `p0_two_load_verify_result.json`、`p0_two_load_verify_screen.png`。

## v1.67.0（2026-12-29）

- **新建 Catalog 文件**：11 种标准 Catalog 模板，自动维护 `GameData.xml` Includes。
- **Preload 自动登记**：导入/生成资产可选自动加入 `Preload.xml`（Asset path/Type），
  详情页可加入/移出；引用分析与重命名同步覆盖 Preload。
- **自定义属性字段编辑**：支持 `AssetArray File` 等非 value 属性读写。
- **DDS/M3 回归**：合成 DDS 真实解码预览；合成 M3 降级提示与原始字节读取。
- 证据：`build/visual_editor/p1_ui_result.json`、`p1_data_assets_ui.png`。

## v1.68.0（2026-12-29）

- **单位深度定制**：custom_unit 新增护甲/护盾/护盾回复/生命回复/能量/能量回复/
  半径/视野/人口/矿气花费/三轴缩放；UnitData/ModelData 对应字段落地。
- **模型导入**：`custom_unit.assets` 内嵌 `.m3/.dds` 字节，随地图与运行时 mod 打包；
  可视化「单位定制」对话框支持文件选择、预览 Catalog、一键生成地图。
- 证据：`build/visual_editor/unit_ui_result.json`、`unit_designer_preview.png`、
  `unit_ui_deep.SC2Map`；真机两轮验收 `unit_deep_verify_result.json` /
  `unit_deep_verify_screen.png`（passed=True/two_loads=True）。

## v1.69.0（2026-12-29）

- **原生编辑器回写/合并**：成员级三方合并 + `auto/prefer_native/prefer_web` 冲突策略 +
  原生面板回写按钮与未回写提示。
- **自动同步重载**：网页改动自动重载原生编辑器；原生保存且网页无改动自动回写；冲突提示。
- **单位定制 brief 回填**：`/api/unit/parse` + 对话框解析并填充。
- **触发器嵌套表达式 GUI**：`call_expression` 递归创建嵌套 FunctionCall，参数支持函数表达式。
- 证据：`build/visual_editor/v169_ui_result.json`、`unit_brief_parse.png`、
  `trigger_nested_expr.png`。
