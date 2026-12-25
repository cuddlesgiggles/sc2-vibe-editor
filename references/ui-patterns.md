# 界面交互模式库（prompt -> 插件能力）

日期：2026-12-22 · 适用：sc2-vibe 的 tavern / single_unit / tower_defense / wave_defense

这份文件把“用户怎么说界面”与“模板里已经怎么实现、怎么验收”对齐。
机器可读版本在 `analysis/prompt_map.py`；`sc2_vibe_capabilities` 会整表返回，
`sc2_vibe_plan` 会把命中的条目写进 `plan.ui_features`。
新增界面能力时，三处一起改：模板 Galaxy、`prompt_map.py`、本文档。

## 1. 提示词 -> 能力对照

| 用户提示词（例） | feature id | 模式 | 现状 | 验收 Bank 键 |
|---|---|---|---|---|
| HUD / 面板 / 状态栏 / 左上显示血量 | `hud_board` | all | ✅ Board | `tick` + 对应业务键 |
| 按钮 / 对话框 / 建造菜单 / 选兵种 | `dialog_buttons` | td/tavern/single | ✅ Dialog | `autoActions/chosen/heroPicked` |
| 倒计时 / 准备 6 秒 / 战斗 6 秒 | `phase_timer` | tavern/single/td | ✅ 阶段计时 | `phase/tick` |
| 选英雄 / 七选一 / 角色选择 | `hero_select` | tavern | ✅ 7 按钮 | `hero/heroPicked` |
| 三选一 / 升级池 / 每回合升级 | `upgrade_pool` | tavern | ✅ 每商店 3 个 | `upgradeOffers/upgradePicks/bonus*` |
| 挂件 / Reactor / TechLab | `attachments` | tavern | ✅ 3 种 | `attachments` |
| 任务 / 买 3 / 卖 3 | `tasks` | tavern | ✅ | `buyTask/sellTask/tasksDone` |
| 三连 / 金色 / 合并升级 | `triple_merge` | tavern | ✅ | `triples/goldenPct/cardUpgrades` |
| 羁绊 / 三族 / Terran/Swarm/Protoss | `trait_bonds` | tavern | ✅ 2/4 档 | `bonds/bondBonus/tribeSummons` |
| 商店 / 买卡 / 卖卡 / 刷新 / 升酒馆 | `shop_flow` | tavern | ✅ | `bought/tier/gold/gas` |
| 六选一 / 本局不能换 | `unit_select` | single | ✅ 6 按钮 | `choice/chosen` |
| 占塔 / 哨站 / 三路瞭望塔 | `watchtower_capture` | single | ✅ 6 座 | `captures/towersPlayer/towersEnemy` |
| Boss / 血条 / 刷新倒计时 | `boss_hud` | single | ✅ 奇偶轮/高低级 | `bossesSpawned/bossKills/bossHp/bossWave` |
| 塔防 / 波次 / 漏怪 / 生命 | `tower_defense_waves` | td | ✅ | `wave/lives/leaks/towers` |
| 建造 / 造塔 / 升级塔 / 卖塔 | `build_dialog` | td | ✅ 8 按钮 | `upgrades/sold/levels/typeMask` |
| 难度 / 简单 / 普通 / 困难 | `difficulty_select` | td | ✅ 3 档 | `diffPicked/difficulty` |
| 镜头 / 视角 / 聚焦 | `camera_focus` | all | ✅ 开局 CameraPan | 无 |
| 飘字 / 击杀提示 / 伤害数字 | `text_tags` | single | ✅ TextTag（+2/BOSS） | `textTags` |
| 飘字（酒馆战报 WIN/LOSS） | `tavern_result_text` | tavern | ✅ TextTag | `textTags` |
| 飘字（塔防击杀/漏怪） | `tower_text_tags` | td | ✅ TextTag + 音效 | `textTags` |
| 飘字（计数骨架） | `text_tags_wave` | wave | ❌ 未做 | — |
| 酒馆排行榜 / 名次 | `tavern_leaderboard` | tavern | ✅ 第二 Board | `leaderboardRows/leaderboardTop` |
| 独立排行榜（单一兵种） | `leaderboard` | single | ❌ 未做 | — |
| 投降 / 退出 | `surrender` | all | ❌ 未做 | — |
| BanPick / 征召 / 禁用 | `banpick` | single/tavern | ❌ 未做 | — |
| 观战 / OB 位 | `observer` | all | ❌ 未做 | — |
| 合作任务 / 指挥官 / 任务目标 | `coop_commander` | coop | ✅ 简报/目标/阶段/传讯 | `mission/phase/narrativeStep/status` |

未实现的能力不要假装实现：在计划里保留 `implemented: false`，先给 HUD/Dialog 近似，
或明确列入下一阶段。

## 2. 已固化的交互配方

### 2.1 Board HUD

```galaxy
gv_board = BoardCreate(2, 31, StringToText("Vibe Tavern"), Color(100,100,100));
BoardSetAnchor(gv_board, c_anchorTopLeft, 0, 0);
BoardPlayerAdd(gv_board, TV_PLAYER);
BoardItemSetText(gv_board, 1, 31, StringToText("Upgrade"));
```

- 行号是 **1 基**；`BoardCreate(2, N)` 后可用 1..N 行。
- 新增一行先确认 `BoardCreate` 的高度同步 +1；不要写到 N 之外。
- 文字太长会截断/触发 TextError；HUD 两列用短标签（`Gas/s`、`W2 HP 296`）。

### 2.2 Dialog 按钮

```galaxy
gv_dlg = DialogCreate(360, 500, c_anchorCenter, 312, -200, true);
gv_btn = libNtve_gf_CreateDialogItemButton(
    gv_dlg, 104, 30, c_anchorTop, 0, 460,
    StringToText("HP +10"), StringToText("Pick one upgrade"), "");
```

- **按钮高度至少 30**。实测 28 会报
  `TextError ... is too tall for a single line. Exceeds by [3]`。
- 104 宽按钮放大字号/长标签会截断；用 `HP +10`、`Gold +1` 这类短词。
- 同一行放 3 个按钮：宽 104、x = -108/0/108，正好落在 360 宽对话框内。
- `libNtve_gf_CreateDialogItemButton` 的第 6 个参数是 **tooltip/说明**，第 7 个才是
  按钮上显示的文本。实测把 `"Heal 120"` 放第 6、`"Artifact 30"` 放第 7，按钮只显示
  `Artifa...`；应写成 tooltip 长句 + 第 7 参数短标签（`Heal 120`/`Boost +1`/`Bolt 150`）。
- 自动验收模式必须自己“点”按钮对应的函数（如 `tvPickUpgrade(0)`），
  不能依赖真人点击；否则 Bank 不会推进。

### 2.3 开局选择 / 超时默认

- 酒馆：`Choose Hero` 对话框 7 个按钮；`phaseTick >= 5` 未选自动选 `TV_DEFAULT_HERO`。
- 单一兵种：先弹 5 模式按钮（标准/闪击/经济/攻城/Boss 狂潮），第 2 个游戏秒未选自动
  按 `plan.gameplay.mode_id`；模式确定后按模式禁 3 个兵种，按钮改文本 `BANNED`，
  第 4 个游戏秒自动选第一个未 Ban 兵种。
- 模式效果在 `suPickMode` 里一次应用：闪击改出兵间隔函数、经济 +300 矿/额外瓦斯、
  攻城把团队塔 HP 置 500、Boss 狂潮把 Boss 间隔改 30 秒且 HP ×1.5。
- 选择结果写 Bank（`mode/modePicked/bans/banned0..5/choice/chosen`），
  验收只看 Bank，不看截图。

### 2.4 三选一升级池

- 每商店 `tvRollUpgrades()` 生成 3 个互不重复的 id（5 选 3）。
- 底部 3 个按钮；点击 `tvPickUpgrade(slot)`；auto 在 `tvAutoShop()` 末尾自动选。
- 效果分两类：永久（`bonusHp/bonusGold`）与立即（气/生命/金）。
- HUD 第 31 行与 Bank 同步，验收看 `upgradeOffers/upgradePicks/upgradeLast/bonus*`。

### 2.5 占塔与 Boss 条

- 单一兵种 6 座 `XelNagaTower`；团队单位靠近且无敌方单位时 `UnitSetOwner`。
- Boss 奇数轮中路 1 个（第一轮低级、之后 1.5x HP 高级 +20），偶数轮上下路 2 个低级；
  HP 每轮额外 +10%；刷新 x 用 `suTowerCount` 比较两队在 52/64/76 间偏移，
  写 Bank `bossSpawnX/bossSpawnY`；击杀奖励写 `gv_bossReward`，HUD 显示
  `W<wave> HP` 或下次倒计时。
- 多 Boss 用 `gv_boss/gv_boss2` 两个槽 + `gv_bossUnits` 组；死亡时先清当前槽，
  再把第二个提上来。
- 神器能量：Boss 死亡时把 `gv_bossReward` 加到 `gv_artifactEnergy`（上限 100）；
  HUD 第 17 行 `E<能量> C<施放次数>`；3 个 104 宽按钮各消耗 30。
- 神器三技能：`Heal` 修已解除护盾的核心、`Boost` 直接 +1 `gv_upgrades`、
  `Bolt` 优先打已开盾敌核心，否则扣团队塔抽象 HP（扣到 0 要同步移除 4 座塔单位）。
- 自动模式在 `suArtifactAuto()` 里按战况施放，不能只依赖真人点按钮；Bank
  `artifactCasts/artifactHeals/artifactBoosts/artifactBolts/artifactLast` 是验收通道。
- 单兵击杀排行榜：第二个 Board（2x11）右上角；死亡事件里
  `EventUnitDamageSourcePlayer()` 取击杀归属，写 `gv_killsByOwner[1..10]`；
  Boss 击杀也加 1。选择排序后写成 `Player/Kills` 两列，标签 A1..A5/B1..B5。
  不要用 `PlayerName()` 当行名（实测 AI 名可能为空），固定短标签更可靠。
- 事件音效用 `SoundPlayForPlayer(SoundLink("UI_Pickup_Equipment", 0), player,
  PlayerGroupSingle(player), 80.0, 0.0)`；已实测可用 ID：UI_Pickup_Equipment、
  UI_BnetError、UI_BNet_Achievement、UI_BnetCountdown、Alert_TerranCalldownLaunch。
  `UI_ResourcePickup` 在 base 依赖集下是未知 ID（v1.32 实测每次击杀报错），不要用。
  不要用 `SoundPlay`，那是参考图里的包装函数，不是本工程可调用的 native。

### 2.6 投降按钮

- 104 宽按钮标签用 `Give Up`（`Surrender` 会被截成 `Surre...`）。
- 单兵放在 `Upgrade - 100` 右侧（宽 208 + 104），酒馆放在 `Attach` 右侧。
- 点击先 `DialogSetVisible` 一个 320x180 的 `Surrender?` 确认框，两个 120 宽
  `Yes/No` 按钮；确认才调用 `suSurrender/tvSurrender`，取消只隐藏确认框。
- 点击函数写 `surrendered=1`、`status=2`、酒馆 `placement`，发 TextTag，再
  `GameOver(player, c_gameOverDefeat, true, true)`；先 `Save` 再结束。
- 计划 `surrender_after=N` 在第 N 秒直接调用 `suSurrender/tvSurrender`（跳过确认框）；
  验收加 `surrender_only` 分支，只核 `tick>0/surrendered=1/status=2`，
  否则正常局的中期指标必然不满足。

### 2.7 镜头与可见性

- 开局 `CameraPan(player, Point(center), 0, -1, 10.0, false)`；本地验收截图能看到 HUD。
- 没有动态镜头/跟随；需要时再加 `CameraPan` 定时器。

### 2.8 自定义 UnitData 的本地运行验收

- 地图内 `Base.SC2Data\GameData\UnitData.xml` 在 `-run` 下**不会**合并；
  写进地图只是给 Arcade 发布用。
- 本地验收要让 `apply_plan` 生成 `Mods/AgentVibe_<map>.SC2Components`，
  并在启动参数加 `-testmod Mods\AgentVibe_<map>.SC2Components;ComponentList.SC2Components`。
  归档 `.SC2Mod`、`file:` 依赖注入都不生效，必须是未打包目录。
- 脚本在第一次创建单位时把
  `FixedToInt(UnitGetPropertyFixed(u, c_unitPropLifeMax, false))` 写进 Bank
  `unitBaseLife`；verify 用 `acceptance.unit_base_life=N` 断言。
- 单兵神器初始能量设为 `SU_ARTIFACT_COST`（30），否则短局可能一次都放不出，
  `artifactCasts` 验收会抖。

### 2.9 自定义命令卡（CardLayouts + CButton + 冷却）

- UnitData 的 `CUnit` 里写 `<CardLayouts index="0">`，每个槽位：
  `<LayoutButtons Face="<CButton id>" Type="AbilCmd" AbilCmd="<abil id>,Execute"
  Row="r" Column="c"/>`。首页要同时补通用 Move/Stop/Attack/Hold/Patrol，
  否则父单位指令会消失。
- `CButton` 放 ButtonData：`Icon/Tooltip/Name/Hotkey`；图标必须是 base 依赖里
  真实存在的路径（`btn-ability-protoss-prismaticbeam-color.dds` 已验证；
  `btn-ability-protoss-voidrayprismaticbeam.dds` 不存在会显示黑块）。
- 开局 `UnitSelect(gv_hero, player, true)` 选中单位，命令卡和头像才会出现。
- 命名冷却：AbilData `<CooldownArray index="0" Link="...CD"/>` +
  `<Cost index="0"><Cooldown Link="...CD" TimeUse="5"/></Cost>`。
  `UnitGetCooldown` 对 Cost 冷却返回 0；用
  `UnitAbilityGetCooldown(unit, abil, cooldownLink)`，并用 1 秒周期触发器
  记录最大值（在施放当 tick 采样常常刚好是 0）。Bank `abilityCooldownMax`
  实测 4（5 秒冷却、1 秒采样）。
- 验收：截图看按钮/选中/头像，Bank 看 `casts` 与 `abilityCooldownMax`；
  真正鼠标点击会抢前台，不作为自动验收手段。

### 2.10 自定义音效（SoundData + WAV）

- brief 命中“音效/声音/音频”时，生成 `CSound`：
  `<AssetArray File="Assets\Sounds\<id>.wav" FacialGroup=""/>` +
  `<Volume value="-6.000000,-6.000000"/>`；WAV 用 Python `wave` 合成即可
  （22.05kHz/16-bit/mono 已验证）。
- 资源只写运行时 mod 的 `Assets\Sounds\`；不要塞进 base5 小地图 MPQ：
  BET 文件偏移只有 15 位，过 32KB 会 `BET 字段超宽`。
- 脚本 `SoundPlayForPlayer(SoundLink("<id>", 0), ...)`；未知 ID 会在游戏里
  红字报错并被 ab_probe 判失败，所以“两轮进图 + soundCalls>=1”可证明
  `-testmod` 真的加载了 SoundData，但截图不能证明“听见”。
- Arcade 发布需要配套 mod 依赖；当前默认只保证本地 `-testmod`。

### 2.11 合作任务叙事（简报 / 目标 / 传讯 / 阶段）

合作任务不是无尽波次：每局要有任务目标、阶段推进和叙事反馈。本工程
`coop_commander` 的默认结构（2026-12-23 两轮真机验收）：

- **任务简报**：开局 `DialogCreate(540,320)`，三个 480 宽按钮——主目标、
  奖励目标、`Deploy`；第 10 秒未点自动 `ccStart()`，保证自动验收也走
  同一条流程。
- **目标 HUD**：`BoardCreate(2,17)`，左上角任务名；行 4 主目标
  （`destroyed/target escaped/limit`），行 5 阶段，行 6 奖励状态
  （`PENDING/COMPLETE/FAILED`），行 16 `LIVE/VICTORY/DEFEAT`。
- **传讯面板**：`DialogCreate(620,112,c_anchorBottom,0,150,true)` + 一个
  590x58 的 `libNtve_gf_CreateDialogItemLabel`（y=38）；`ccNarrate()` 写
  `TRANSMISSION: ...` 文本、显示并把 `gv_transTicks=8`，每秒递减到 0 隐藏。
  不要用世界坐标 `TextTag` 做剧情文本——会和单位重叠、5 秒就消失。
- **顶栏**：v1.38.0 起用原生 CoopUI 顶栏（见 2.12）；Dialog 顶栏
  （640x120、200x34 按钮、短标签 `Strike 25`）保留为无 Coop 依赖时的回退方案。
- **阶段推进**：湮灭快车第 1 阶段只刷火车；摧毁目标数后进入第 2 阶段，
  把 Amon 核心 HP 降到 5000 并刷一波玩家/盟友推进队；核心归零才胜利。
  2 辆火车逃脱 = 失败。奖励快车逃脱只把奖励标 FAILED，不影响主胜负。
- **验收 Bank**：`mission/phase/trainsSpawned/trainsDestroyed/trainsEscaped/
  fastSpawned/fastDestroyed/fastEscaped/bonusDone/narrativeStep/bossSpawned/
  calldownCasts/enemyCoreHp/status`。两轮真机证据：
  `build/ab/verify_mission_final3.out`（tick 159，2/2 火车、核心 0、status 1）。

### 2.12 原生 CoopUI 顶栏（自制指挥官必备）

大厅里合作任务/自制指挥官的“顶栏”不是 Dialog，而是 **隐藏施法者单位的
命令卡 Row 0** 被挂进原生 CoopUI 命令面板。2026-12-23 从 CASC 拆出
`Mods/StarCoop/StarCoop.SC2Mod`（libcoui/libcooc/布局/过场）后在本地
`-testmod` 两轮验收通过；配方：

1. **依赖**：地图 DocumentInfo 先移除 Liberty，再加
   `bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod`。
   保留 Liberty 会与 StarCoop 的 catalog 合并冲突（进图崩/红字）。
2. **施法者单位**：`CUnit id="AgentCoopCaster" parent="CoopGlobalCaster"`，
   必须给 `<Sight value="1000"/>`（父类视野 0.5 会导致目标技能打不到）。
   `AbilArray` 从 index 5 起挂自定义技能；`CardLayouts index="0"` 只放
   Row 0 的 Col 0/1/2/3（Q/W/E/R）。父类若是 Marine 之类普通单位，Row 1
   会混进标准按钮；`CoopGlobalCaster` 才只有自定义 Row 0。
3. **面板创建**（Galaxy）：
   `DialogControlHookupStandard(c_triggerControlTypePanel,
   "UIContainer/FullscreenUpperContainer")` → holder；
   holder 里建 `Coop_GlobalCastingTemplates/TerranCasterPanelTemplate`；
   panel 里 `DialogControlHookup(..., "TerranCommandCutscene")`；
   panel 里 hook `"ButtonHolder"`，再在其中建
   `Coop_GlobalCastingTemplates/TerranGlobalCommandPanelTemplate` → cmd；
   cmd 里逐个 hook `"CommandButton00..03"`。
4. **挂过场文件并固定四按钮帧**：`DialogControlHookup` 拿到的
   `TerranCommandCutscene` 只是空槽，必须
   `libNtve_gf_SetDialogItemCutscene(cut,
   "Cutscenes\\UI_TerranCastingPanel.SC2Cutscene", PlayerGroupAll())`
   才会加载真实顶栏过场（能量条/金属框）。随后
   `CutsceneAddFilter(..., "FourButtons")`、`CutsceneSetTime(..., 0)`、
   `CutscenePlay`、`CutsceneGoToBookmark(..., "LoopStart")`。缺任一步
   顶栏不显示或停在错误帧（`TwoButtons` 只显示两个）。
   `AbilityArrow01..04` 要用
   `DialogControlSetPositionRelative(arrow, player, c_anchorTop, btn,
   c_anchorBottom, 0, 15)` 贴到按钮下方；只 hook 不定位会错位。
5. **绑定施法者**：`libNtve_gf_SetDialogItemUnitGroup(cmd, ug,
   PlayerGroupSingle(player))`，ug 里放隐藏 caster；面板随后显示它的
   命令卡、冷却与充能。
6. **可见性**：holder、panel、cmd 三层都要 `DialogControlSetVisible(..., true)`；
   只设最外层不够。base5 里没有 `GlobalCastingPanel`，用
   `FullscreenUpperContainer` 已验证。面板模板按种族选：
   `TerranCasterPanelTemplate` + `TerranGlobalCommandPanelTemplate`、
   `ZergCasterPanelTemplate` + `ZergGlobalCommandPanelTemplate`；
   星灵合作直接用 `ProtossCasterPanelTemplate`（模板继承
   `LotV_SoAMissionUIPanel/SoAPanelTemplate`，即战役“太阳核心”面板），
   hook 的是 `"SoAButtonHolder"` 而不是 `"ButtonHolder"`。
7. **技能**：`CAbilEffectTarget` + 命名 `CooldownArray`/`Cost.Cooldown`；
   按钮 `CButton` 放 ButtonData，`CardLayouts` 里 `Type="AbilCmd"
   AbilCmd="<abil>,Execute"`。召唤类可用 `CEffectCreateUnit`
   （`WhichLocation TargetPoint`/`SpawnUnit`/`SpawnRange`）。
   真实 Mengsk 的 4 个槽是 Col0 Bunker 投放、Col1 4 级 Artillery、
   Col2 Zerg Calldown（1–4 级用 Requirements 门禁的 Passive 锁定按钮）、
   Col3 10 级 Nuclear；布局位置 ±265/±188，`FourButtons` 正好四格。
   其 Calldown 用 `Cost.Charge Link="Abil/MengskZergCalldown"` 共享充能 +
   `Cooldown Location="Unit" TimeUse="180"`，不是普通冷却。
   **已验证的自定义充能写法**：`<Cost><Charge><CountMax value="2"/>
   <CountStart value="2"/><CountUse value="1"/>
   <Link value="Abil/AgentCoopStrikeCharge"/><Location value="Unit"/>
   <TimeUse value="30"/></Charge><Cooldown Link="AgentCoopStrikeCD"
   TimeUse="10"/></Cost>`；4 个技能各 2 格，按钮右下角显示 1/2/2/2，
   左下/左上仍是热键对。脚本用
   `UnitAbilityChargeInfo(caster, AbilityCommand("...",0),
   c_unitAbilChargeCountLeft)` 判空，避免 0 充能时白扣资源。
   4 槽版本两轮真机 `build/ab/coop_charges_verify.out`，
   截图 `analysis/gui/probe_coop_charges.png`。
8. **按指挥官种族选模板**：Mengsk/Tychus 用 Terran 三件套；
   Stetmann 用 `ZergCasterPanelTemplate` +
   `ZergGlobalCommandPanelTemplate` + `Cutscenes\UI_ZergCastingPanel.SC2Cutscene`
   （hook 仍是 `"ButtonHolder"`）。`ccOpenNativeTopBar` 里按
   `gv_commander == 2` 选 `panelTemplate/cmdTemplate/cutscenePath`，
   避免“虫族指挥官顶着人族顶栏”；自动选人必须从 plan 注入
   `@@DEFAULT_COMMANDER@@`，不能写死 1。Zerg 分支已两轮真机
   （`build/ab/coop_zerg_verify2.out`，commander 2、caster 1、status 1）。
   星灵则用 `ProtossCasterPanelTemplate` + `"SoAButtonHolder"`。
9. **已知遗留**：StarCoop 合并会带橙色 catalog 告警（如
   `USER: 对于 'Pylon', CAbilAttack技能过多`），不影响进图/按钮/结算；
   按钮左上角是热键对（`Q/Z`、`W/X`、`E/C`、`R/V`，小字号样式），
   **充能数在右下角**（`Cost.Charge` 2 格）；自动验收只覆盖脚本施放
   （`UnitIssueOrder(AbilityCommand(...))`），手动点击未纳入。

证据：`build/ab/coop_native_verify_final2.out`（caster 1、strikeCasts 9、
summonCasts 2、status 1，官方过场文件已挂）、
`analysis/gui/probe_coop_native.png`；4 槽+充能：
`build/ab/coop_charges_verify.out`（bunkerCasts 1、strikeCasts 7、
nukeCasts 1、status 1）、`analysis/gui/probe_coop_charges.png`。

### 2.13 CMRE 真实实现对照（2026-12-23 拆图）

从战网缓存 `C:\ProgramData\Blizzard Entertainment\Battle.net\Cache\`
提取到真实 CMRE 地图 `[CMRE] Dead of Night - Terran`（1.57 MB）及其整条
依赖链，作为自制指挥官的权威参考：

- **地图层**：49 个成员，`MapScript.galaxy` 352 KB，开头只 include
  `LibCOOC/LibCOMI/LibCOUI/LibCOMU`；任务脚本本身不创建顶栏或选择界面，
  库在初始化触发器里自动接管。
- **核心层**：`CM_Core_Triggers.SC2Mod`（11.2 MB）含
  `LibCOUI`（2 MB）、`LibCOOC`、`LibCOMI`、`LibCOMU`，以及
  `Coop_CommanderSelection`、`Coop_GlobalCastingTemplates`、
  `Coop_TopBar_Mengsk`、`Coop_TopBar_Stetmann`、`Coop_TopBar_Tychus`、
  `CM_StormCommanderAbilityPanel` 等布局；指挥官数据在
  `CM_Core_Commander_Mengsk/Stetmann`，美术/作者/威望拆成独立包。
- **顶栏创建**：`libCOUI_gf_CU_GPInit` 只 hook
  `UIContainer/FullscreenUpperContainer/GlobalCastingPanel` 并隐藏；
  真正的面板由每指挥官一套 `*_GlobalPower_UI` 创建
  （如 Artanis 用 `ProtossCasterPanelTemplate` + `ProtossCommandPanelTemplate`
  + `SoAButtonHolder`/`ProtossButtonHolder`）。`GPSetUnit` 再把隐藏 caster
  用 `libNtve_gf_SetDialogItemUnitGroup` 绑到命令卡。
  `GPVisibilitySet` 先用 `libCOOC_gf_CC_PlayerGlobalPowerIS2D` 判断 2D/3D；
  2D 只切 panel 可见性，3D 才走过场 `FourButtons`/`LoopStart`。
- **选择界面**：不是简单 Dialog，而是全屏
  `CM_ScreenNavigationSC2` + `ScreenCoopPanel/ScreenCoopCampaign` +
  `CommanderSelectionPanel`；hook 指挥官磁贴、详情、单位、升级、
  精通/威望、难度、地图、突变因子。选择结果存
  `libCOTF_gv_SELECTED_Commander`，并用
  `UserDataInstance("PlayerCommanders", index)`、玩家 profile Bank
  的 `ActiveCommander` 做持久化；`CMUIX_EnsureInitialCommanderSelections`
  默认 P1 Raynor、P2 Mengsk。
- **轻量自定义顶栏**：`CM_StormCommanderAbilityPanel` 是独立 4 槽面板
  （Icon/CooldownMask/ChargeLabel/CooldownFinishedImage，50x51、间距 2），
  由 `CMSC_gf_PanelUIHookup` hook 到
  `UIContainer/ConsoleUIContainer/StormCommanderAbilityPanel`，
  0.25 秒周期刷新图标、冷却进度、充能文本（`CH n/max`）和 tooltip；
  不依赖 CoopUI 命令卡，适合自制指挥官的“额外技能栏”。
- **数据层**：Mengsk 的 `CoopCasterMengsk` 仍是 4 个 Row0 槽
  （Bunker/Artillery/Calldown/Nuclear），用 `Type="Passive"` +
  `Requirements="MengskLevel04/10"` 做未解锁态；Calldown 使用
  `Cost.Charge Link="Abil/MengskZergCalldown"` 共享充能 +
  `Cooldown Location="Unit" TimeUse="180"`。
- **对我们的结论**：原生 CoopUI 顶栏路线是对的；CMRE 的差异主要在
  “每指挥官一套 UI 构建函数 + 全屏选择界面 + UserData/Bank 持久化”，
  以及可选的 `StormCommanderAbilityPanel` 轻量 4 槽栏。我们当前
  `coop_commander` 是单指挥官直接建面板，下一阶段应把“选择结果”
  作为数据源，再按种族/指挥官选择模板与按钮组。

### 2.14 全屏指挥官选择 + 按指挥官区分技能组（v1.41.0）

自制合作任务的“选择结果驱动 UI”完整配方（三个指挥官各自一套 caster）：

- **数据表**：`coop_commander_editor.COMMANDERS` 每个指挥官含
  `resource_start/resource_max/resource_regen`、`portrait`、`units`
  和 4 个 ability dict（`id/name/hotkey/icon/cost/cooldown/
  charge_max/charge_use/charge_time`，以及 `damage` 或
  `spawn/spawn_count`）。XML 生成器按表产出
  `AgentCoopCaster<Name>` + `AgentCoop<Name><Skill>` 共 12 个
  Abil/Effect/Button；脚本侧生成 `gv_kitAbil/Name/Cost/Cd[12]` 表。
- **全屏选择界面**（1024x768 目标）：

  ```galaxy
  gv_selDlg = DialogCreate(1024, 768, c_anchorCenter, 0, 0, true);
  DialogSetFullscreen(gv_selDlg, true);
  DialogSetRenderPriority(gv_selDlg, 550);
  DialogSetImageVisible(gv_selDlg, false);
  DialogControlCreate(gv_selDlg, c_triggerControlTypeImage);
  libNtve_gf_SetDialogItemAcceptMouse(DialogControlLastCreated(), true, PlayerGroupAll());
  DialogControlSetFullDialog(DialogControlLastCreated(), PlayerGroupAll(), true);
  libNtve_gf_SetDialogItemImage(DialogControlLastCreated(),
      "Assets\\Textures\\white32.dds", PlayerGroupAll());
  libNtve_gf_SetDialogItemColor(DialogControlLastCreated(),
      Color(2.0, 4.0, 7.0), PlayerGroupAll());
  ```

  背景用 `DialogControlSetFullDialog` 盖满屏幕，不依赖分辨率；
  tile 头像用 `libNtve_gf_CreateDialogItemImage`，名字用
  `libNtve_gf_CreateDialogItemButton`，详情/技能组/状态用 label，
  难度三按钮 + DEPLOY 同屏。选中态通过 `libNtve_gf_SetDialogItemText`
  把按钮文字改成 `> X <`。
- **按钮参数顺序（必须记住）**：
  `libNtve_gf_CreateDialogItemButton(dialog,w,h,anchor,x,y,
  tooltip,buttonText,hoverImage)` —— **tooltip 在前、按钮名在后**。
  写反时按钮显示的是 tooltip（实测 “Lock in commande...”）。
  来源：mapster reference 与 `libcoui.galaxy` 的
  `("", "OK", "")` 用法。
- **选择结果驱动**：`ccPickCommander/ccPickDifficulty` 只写全局 +
  刷新界面；`ccSpawnCaster()` 按 `gv_commander` 选
  `AgentCoopCasterMengsk/Stetmann/Tychus`；`ccOpenNativeTopBar()` 再按
  种族选 Terran/Zerg 模板并把 caster 绑到命令卡。资源上限/回复从
  `gv_kitMax/Regen` 取，不再写死 100。
- **自动流程**：tick 3 自动选指挥官、tick 5 自动选难度（界面保持到
  tick 10）、tick 10 简报、8 秒后 Deploy；用户随时可点 tile/DEPLOY
  提前锁定。
- **InitGlobals 坑**：本图实测全局数组赋值写在 `InitGlobals` 里运行时
  不生效（Bank `kitProbe` 读到 0）；把 kit 表初始化放到 `InitMap` 开头
  后 `kitProbe=25`。Bank 里保留 `kitProbe` 作为回归探针。
- **验收**：Bank `selectScreen/selectDismissed/kitSlots/kitProbe/
  resourceMax` + 原有任务键；verify 增加 selectScreen/
  selectDismissed/kitSlots 三项。证据：Mengsk
  `build/ab/coop_kits_verify3.out`、Stetmann
  `build/ab/coop_kits_zerg_verify.out`、Tychus
  `build/ab/coop_kits_tychus_verify.out`；截图
  `analysis/gui/probe_coop_kits.png`、
  `probe_coop_kits_zerg_select.png`、`probe_coop_kits_tychus.png`。

### 2.15 自定义单位多技能（damage / aoe / summon / heal / slow / stun / shield / haste / lifesteal / dot，v1.42/1.43/1.45/1.48）

`custom_unit.skills` 支持 1–4 个技能，命令卡 Row1 Col1/2/3 + Row2 Col0，
热键 Q/W/E/R。十类效果的可用 schema（全部本地真机验收）：

- **damage（单体）**：`CAbilEffectTarget + CEffectSet + CEffectDamage`，
  用 `OrderTargetingUnit`。
- **aoe（范围）**：`CAbilEffectTarget`，Effect 为

  ```xml
  <CEffectSet id="XSet"><EffectArray index="0" value="XSearch"/></CEffectSet>
  <CEffectEnumArea id="XSearch">
    <ImpactLocation Value="TargetUnit"/>
    <SearchFilters value="-;Ally,Neutral,Self,Invulnerable,Dead,Hidden"/>
    <AreaArray Radius="3" Effect="XDamage"/>
  </CEffectEnumArea>
  <CEffectDamage id="XDamage"><Amount value="60"/><Kind value="Spell"/></CEffectDamage>
  ```

- **summon（召唤）**：

  ```xml
  <CEffectSet id="XSet">
    <EffectArray index="0" value="XCreate1"/>
    <EffectArray index="1" value="XCreate2"/>
  </CEffectSet>
  <CEffectCreateUnit id="XCreate1">
    <WhichLocation Value="TargetUnit"/>
    <SpawnUnit value="VoidRay"/>
    <SpawnRange value="4"/>
  </CEffectCreateUnit>
  ```

  召唤数量用 `TriggerAddEventUnitCreated(t, null, null, null)` +
  `EventUnitCreatedUnit()` 统计（`UnitGetOwner` 过滤玩家，`UnitGetType`
  排除英雄本体）。
- **heal（自疗）**：`CAbilEffectInstant` + `CEffectModifyUnit`：

  ```xml
  <CEffectModifyUnit id="XHeal">
    <VitalArray index="Life"><Change value="300"/></VitalArray>
    <ImpactUnit Value="Source"/>
  </CEffectModifyUnit>
  ```

  英雄以 60% 生命开局（脚本 `c_unitPropLife`），Bank `healGain` 记录
  `当前生命 - 初始生命`。
- **slow（减速）**：`BehaviorData.xml` 新增

  ```xml
  <CBehaviorBuff id="XBuff">
    <Alignment value="Negative"/>
    <EditorCategories value="AbilityorEffectType:Units"/>
    <Duration value="10.000"/>
    <Modification MoveSpeedMultiplier="0.5"/>
  </CBehaviorBuff>
  ```

  Effect 用 `CEffectSet + CEffectApplyBehavior(Behavior=XBuff)`；
- **stun（眩晕）**：同上的 CBehaviorBuff，但 Modification 换成

  ```xml
  <Modification><StateFlags index="Stun" value="1"/></Modification>
  ```

  两者都由 CAbilEffectTarget 以单位目标施加；脚本 1 秒
  `UnitBehaviorCount(target, "XBuff")` 采样，sticky（采样到一次即置 1）
  写 Bank `slowed/stunned`。有 Behavior 时 gamedata 操作数是 7
  （多一份 BehaviorData.xml），`validate_plan` 白名单要同步。

**关键坑**：点目标技能在本工程会被静默拒绝——`OrderTargetingPoint`
下令后技能不进入冷却、Bank `cdMax=0`，也没有 ScriptError。把 AoE/召唤
的 `ImpactLocation`/`WhichLocation` 改成 `TargetUnit`，并用
`OrderTargetingUnit` 后立即生效。写自定义技能时 XML 与 Order 必须成对改。

脚本模型：`gv_skillAbil/Name/Type/Casts/Cd/CdSet/CdMax[4]`（InitMap 里
初始化，别放 InitGlobals），`cuTryCast(i)` 按类型下单，`gv_skillCd[i]`
自减；Bank 每技能 `skill0Casts..3` + `skill0CdMax..3`，外加
`summoned/healGain/slowed/stunned/totalCasts/skillCount`。证据：
`build/ab/custom_kit_verify2.out`（casts 54、summoned 8、healGain 720）、
`build/ab/custom_ctrl_verify.out`（slowed 1、stunned 1、healGain 720）、
截图 `analysis/gui/probe_custom_kit.png` / `probe_custom_ctrl.png`。

**brief 自动设计（v1.47.0）**：不传 spec 时按描述出现顺序识别最多 4 个
技能意图（九类去重）排 Q/W/E/R；“范围伤害/溅射伤害”不会再额外触发
damage，含“升级/精通/觉醒”的句子不参与技能扫描；挂载动词
（挂载/背着/驮着/驼着/头顶/身上）后面跟的模型别名会作为 attach_model。
纯 brief 四技能单位两轮 `build/ab/custom_design_verify.out` passed
（damage/aoe/slow/stun、casts 59、slowed 1、stunned 1），截图
`analysis/gui/probe_custom_design.png`。

**坑（同冷却多技能）**：所有技能初始 `gv_skillCd=0` 时，同一 tick 会连续
`UnitIssueOrder(..., c_orderQueueReplace)`，后一个命令顶掉前一个，实测只有
最后一个技能执行（targetHp 保持 20000、slowed 0）。必须把初始冷却按序号
错开：`gv_skillCd[i] = i` 秒，四技能才会各自生效。

### 2.16 技能升级弹窗 + CUpgrade（v1.44 / v1.46 扩四属性）

spec 加 `upgrade`（`id/name/damage_bonus/cooldown_delta/life_bonus/
armor_bonus/at_seconds`）后，`UpgradeData.xml` 里按需生成四条：

```xml
<CUpgrade id="XUpgrade">
  <EditorCategories value="UpgradeType:AttackBonus"/>
  <EffectArray Reference="Effect,XDamage,Amount" Value="100"/>
  <EffectArray Operation="Subtract"
               Reference="Abil,X,Cost[0].Cooldown.TimeUse" Value="3"/>
  <EffectArray Reference="Unit,X,LifeMax" Value="500"/>
  <EffectArray Reference="Unit,X,LifeArmorLevel" Value="2"/>
</CUpgrade>
```

放在 `UpgradeData.xml`（include 进 `Base.SC2Data\GameData.xml`）。脚本到
`at_seconds` 调 `TechTreeUpgradeAddLevel(CU_PLAYER, "XUpgrade", 1)`。
已验：伤害 100→200、冷却 5→2 秒、生命上限 1800→2300；护甲没有
`c_unitPropArmor` 之类的运行时属性，Bank 读不到，只做结构断言。

**冷却的验收口径**：升级前每 tick 用 `UnitAbilityGetCooldown` 取最大
`cooldownBefore`（5 秒 cd 采样到 4）；升级后记录 0 技能施放 tick，之后
1 tick 内采样 `cooldownAfter`（2 秒 cd 采样到 1）。判据是
`cooldownAfter > 0 && cooldownBefore > cooldownAfter`，不要直接比绝对值。
**生命的验收口径**：升级时快照 `c_unitPropLifeMax` 到 `lifeMaxBefore`，
之后每 tick 取最大值到 `lifeMaxAfter`，判 `after - before >= life_bonus`。

弹窗写法（无标题，避免标题栏压住 label）：

```text
gv_upgradeDlg = DialogCreate(520, 64, c_anchorCenter, 0, 120, true);
DialogSetTitle(gv_upgradeDlg, StringToText(""));
libNtve_gf_CreateDialogItemLabel(gv_upgradeDlg, 490, 30, c_anchorTop, 0, 18,
    StringToText("SYSTEM UPGRADE - <name> <summary>"),
    Color(100.0, 100.0, 100.0), true, 2.0);
DialogSetVisible(gv_upgradeDlg, PlayerGroupSingle(CU_PLAYER), true);
```

`gv_upgradeDlgTicks = 6`，每 tick 自减到 0 时 `DialogSetVisible(..., false)`。
Board 2x16 第 14 行 `Upgrade` 显示 `1 +<升级后累计伤害>`（目标 HP 差分
累计），第 16 行 `UpgStats <lifeMaxAfter>/<cooldownAfter>`。Bank
`upgraded/upgradeTick/hpAtUpgrade/postUpgradeDamage/lifeMaxBefore/
lifeMaxAfter/cooldownBefore/cooldownAfter`。证据
`build/ab/custom_stats_verify.out`（lifeMax 1800→2300、cooldown 4→1、
postUpgradeDamage 2396），截图 `analysis/gui/probe_custom_stats.png`。

**坑**：Galaxy 里 dialog 句柄必须声明为 `int`；`dialog gv_x;` 会报
MainScript.galaxy 语法错误（进图红字、脚本不执行）。有标题的 Dialog
配 top anchor label 时 label 的 y 要 ≥ 56，否则压住标题栏。
`EffectArray Operation="Subtract"` 对 Abil 冷却可用；不写 Operation 默认
是加，别用负值硬凑。

### 2.17 自身增益：护盾 / 攻速 / 吸血（v1.45.0）

三类都是 `CAbilEffectInstant + CEffectApplyBehavior`，Effect 必须写
`<WhichUnit Value="Caster"/>`（不是 TargetUnit，也不是 ImpactUnit）：

```xml
<CEffectApplyBehavior id="XApply">
  <WhichUnit Value="Caster"/>
  <Behavior value="XBuff"/>
</CEffectApplyBehavior>
```

BehaviorData 分别：

```xml
<!-- shield -->
<Modification>
  <VitalMaxIncreaseAffectsCurrentArray index="Shields" value="1"/>
  <VitalMaxArray index="Shields" value="300"/>
</Modification>
<!-- haste --> <Modification AttackSpeedMultiplier="1.500"/>
<!-- lifesteal -->
<Modification>
  <VitalDamageLeechArray index="Life">
    <KindArray index="Spell" value="0.3"/>
  </VitalDamageLeechArray>
</Modification>
```

验收：`UnitGetPropertyFixed(hero, c_unitPropShields, c_unitPropCurrent)`
或 `c_unitPropShieldsMax` > 0 → Bank `shielded`；`UnitBehaviorCount(hero,
buff)` → `hasted/leeched`；Bank 同时写 `shields/shieldsMax`。吸血把英雄压到
60% 生命开局，`healGain` 增长才是真的吸到血（实测 1080→1616）。Board
2x15 第 15 行 `Buffs` 显示 `1/1/1`。证据
`build/ab/custom_buff_verify.out`、`analysis/gui/probe_custom_buff.png`。

### 2.18 持续伤害 + 每技能独立音效（v1.48.0）

`dot` 用目标行为：

```xml
<CEffectSet id="XSet"><EffectArray index="0" value="XApply"/></CEffectSet>
<CEffectApplyBehavior id="XApply"><Behavior value="XBuff"/></CEffectApplyBehavior>
<CEffectDamage id="XTick"><Amount value="40"/><Kind value="Spell"/></CEffectDamage>
```

```xml
<CBehaviorBuff id="XBuff">
  <Alignment value="Negative"/>
  <Duration value="10.000"/>
  <Period value="1.000"/>
  <PeriodicEffect value="XTick"/>
</CBehaviorBuff>
```

脚本 1 秒 `UnitBehaviorCount(target, "XBuff")` 采样，Bank `dotted/dotTicks`
增长，目标 HP 每秒下降（实测 dotTicks 69、targetHp 20000→17303）。

每技能音效：skill 级 `sound`（`true` 或 `{"id","file"}`）会在
`SoundData.xml` 生成多个 `CSound`，每个 WAV 写运行时 mod；脚本
`string[4] gv_skillSound` 按技能 `SoundLink`，`int[4] gv_skillSoundCalls`
计数，Bank `skill0..3Sound`。实测两技能分别 8/10 次。

**坑（type 索引）**：`cuTryCast` 原用 `gv_skillType[i] >= 6` 判断自身增益，
dot 的 type=9 被误判，下了无目标命令，技能永不进冷却
（`skill0CdMax=0`、targetHp 不动）。自身增益必须是显式 `6..8`。
**坑（EnumArea 内 ApplyBehavior）**：如果走 `CEffectEnumArea` →
ApplyBehavior，必须写 `<WhichUnit Value="TargetOuter"/>`，否则拿不到被
搜索到的单位。

**坑**：`VitalMaxArray` 加最大护盾；本次同写
`VitalMaxIncreaseAffectsCurrentArray index="Shields" value="1"` 后截图是
300/300（若只写前者、当前值不涨，就靠这个字段补）。吸血 Kind 必须与
CEffectDamage 的 `<Kind value="Spell"/>` 对上，对不上时吸血不会触发。

### 2.19 可见弹道（visual=missile，v1.49.0）

skill 设 `visual="missile"` 后，伤害/范围/DoT 的外层 EffectSet 换成：

```xml
<CEffectSet id="XSet"><EffectArray index="0" value="XLM"/></CEffectSet>
<CEffectLaunchMissile id="XLM">
  <LaunchLocation Value="CasterUnit"/>
  <ImpactEffect value="XDamage"/>   <!-- aoe: XSearch；dot: XApply -->
  <AmmoUnit value="CycloneMissile"/>
  <Movers Link="CycloneMissileLeft"/>
</CEffectLaunchMissile>
```

`CycloneMissile`/`CycloneMissileLeft` 在 base 依赖里存在，弹体可见；
`ImpactEffect` 命中后才结算，所以目标掉血会晚半秒左右。脚本
`cuCreatedFunc` 用 `UnitGetType(u) == "CycloneMissile"` 单独计数
`gv_missiles`，否则弹体会被当成召唤物（实测一次技能 `summoned=1`）。
Board `Summoned` 行显示 `summoned/missiles`，Bank `missiles`。
证据 `build/ab/custom_missile_verify.out`（missiles 15、targetHp 18522），
截图 `analysis/gui/probe_custom_missile.png` 的 `Summoned 0/3`。

**注意**：截图是定时抓的，弹体飞行时间很短，常常抓不到飞行帧；验收
以 Bank `missiles` 为准，视觉截图只能碰运气。

## 3. 已知坑

1. **Dialog 文字高度**：按钮高度 < 30 会触发 TextError 红字；probe 仍可能判“已进图”，
   但画面有红字，应视为交互缺陷。
2. **Board 行数**：`BoardCreate` 高度是硬上限；酒馆从 30 加到 31 时必须同步。
3. **自动模式**：所有“点击才生效”的交互都要有 auto 分支，否则 Bank 永远不动。
4. **UI 验收**：Bank 是唯一可重复验收通道；截图只作视觉证据。
5. **MapScript 变大**：会推高 t3Terrain 偏移，BET 15 位字段可能溢出；
   v1.18.0 起写入器会自动加宽 BET 位域（见 `references/arcade-patterns.md`）。
   v1.37.0 修了 `_build_bet`：加宽时同步 `entry_bits`/字段起点，并用新的
   `off_bits/size_bits/cmp_bits` 写表；否则仍按旧的 15 位 `cnt_pos` 写，
   会在同一处再报 `BET 字段超宽`。
6. **plan 固化 gamedata**：`plan` 阶段就把 XML 文本写进 `plan.gamedata`；
   改生成器后必须重新 `plan`，只重跑 apply 会继续用旧 XML（本次 CardLayouts
   就因此晚了一轮才生效）。
7. **复合模型挂载**：不要用 `Create ... ::Host/::Creator`；用
   `CActorModel parent=ModelAddition` + `<Host Subject="_Unit"/>` +
   `<HostSiteOps Ops="SOpAttachOverhead"/>` +
   `<On Terms="UnitBirth.<unit>" Send="Create"/>`，第二层模型才会真实跟随宿主。
8. **靶子反杀**：自定义单位演示里的 20000 HP 敌方靶子会打死 1500 HP 英雄，
   导致 `unitLife=0` 假失败；给英雄加 `UnitBehaviorAdd(hero, "Invulnerable", hero, 1)`。

## 4. 新增界面能力的流程

1. 在模板里加 Galaxy（Board/Dialog/TextTag/Camera）。
2. 加 Bank 键 + `tvSave/suSave` 写入。
3. 加 planner 默认值/acceptance + verify 检查。
4. 在 `analysis/prompt_map.py` 加一条 `UI_FEATURES`（id/标题/模式/提示词/实现状态/
   how/acceptance）。
5. 在本文档第 1 节加一行；需要时补第 2 节配方。
6. 跑两轮运行时验收；把证据 JSON/截图路径写进 `PROJECT_STATE.md` 与 memory。
