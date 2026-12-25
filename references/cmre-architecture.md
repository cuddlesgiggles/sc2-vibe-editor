# CMRE OpenSource 静态研究（2026-12-24）

来源：`F:\CMRE_OpenSource-main.zip`（167,551,177 B，SHA-256
`5f63529195c20d1c8f9a15fbb135448989aa7ac24f2d5f884466aa6ce59fb7a2`）。
已解包到：`.ref\CMRE_OpenSource-main-2026-12-24\CMRE_OpenSource-main`（下称 `$CMRE`）。
本文只做静态阅读：没有编译、没有起局、没有跑编辑器。仓库 README 自己也声明
“未完成本轮编辑器引擎编译、实际起局和录像验证”，所以下面所有结论都是源码/数据层事实，
不是“它现在能跑”的保证。

---

## 1. 规模与目录

| 项 | 数值 |
|---|---|
| 压缩包条目 | 4,717 |
| 解包后 | 932.4 MiB |
| Mods 合计 | 165.2 MiB（5 个 CMRE 包 + 1 个 ArtPack） |
| Maps 合计 | 759 MiB，48 张可玩图（16 任务 × 3 敌方种族）+ 启动器图 + 测试图 |
| 触发器库 | 7 个，`Triggers` XML 9.7 MB，Galaxy 源码约 9.8 M 字符 |
| 生成产物 | 14 个 `Lib*.galaxy`（含 `_h`）共 7.56 MiB + 6 个接口头 391 KiB |
| 自定义 UserData 类型 | 79 个（`CMRE_Core_Triggers` 内） |
| Base 数据量 | 1,762 units / 1,115 abils / 5,208 effects / 1,372 behaviors / 1,696 buttons / 4,392 actors / 8,418 sounds |
| 蒙斯克补充 | 64 units / 87 abils / 355 effects / 169 buttons / 333 actors / 128 sounds |
| 斯台特曼补充 | 85 units / 106 abils / 351 effects / 206 buttons / 299 actors |

它不是“小地图包”，而是一套完整的合作任务运行时：全量合作数据 + 指挥官系统 +
自定义 UI + 遥测 + AI + 48 张图。

---

## 2. 包与依赖（PACKAGES.md 实测）

| 包 | 直接依赖 | 体积 | 作用 |
|---|---|---|---|
| `CM_ArtPack_Base` | 无（`ModType=Interface`） | 71.7 MiB | 模型/贴图/音频，接口层 |
| `CMRE_Core_Base` | ArtPack + `Void (Campaign)` | 42.2 MiB | 合作基础数据（全量） |
| `CMRE_Core_Mengsk` | Core_Base | 2.7 MiB | 蒙斯克单位/技能/UI 数据 |
| `CMRE_Core_Stetmann` | Core_Base | 2.8 MiB | 斯台特曼补充数据 |
| `CMRE_Core_Triggers` | Base + Mengsk + Stetmann | 45.7 MiB | 全部脚本/UI/触发器 |
| `CMRE_IntegrationPack_Standard` | Core_Triggers | 14 KiB | **空壳整合层** |

整合层只有一个 `Base.SC2Data/GameData/UserData.xml`，内容是 `<Catalog/>`。
所有地图的 `DocumentInfo` 只依赖它：

```xml
<Value>bnet:CMRE_IntegrationPack_Standard/0.0/252398,file:Mods\CMRE\CMRE_IntegrationPack_Standard.SC2Mod</Value>
```

**可抄的包装法**：地图只依赖一个稳定“整合层”；换内容包/作者扩展只换整合层，地图零改动。
我们现在的 `Mods/AgentVibe_<map>.SC2Components` 本质也是这个模式，区别是 CMRE 把它单独
拆成一个可替换 mod。

---

## 3. 加载链

1. `Launch-Map.ps1` 找 `Support64\SC2Switcher_x64.exe`，把**整个 `.SC2Map` 组件文件夹**
   作为参数传给它，不复制、不重打包。
2. 地图是“解包组件文件夹”，不是 MPQ：`DocumentHeader` / `ComponentList.SC2Components` /
   `Base.SC2Data` / `MapScript.galaxy` 平铺。
3. `MapScript.galaxy` 包含 `LibCOOC`、`LibCOMI`；初始化链：
   `gt_Init01LoadData` → `libCOMI_gf_LoadCoopMission("AC_SlaynPayload", gt_Init03LoadingComplete)`。
4. `libCOMI_gf_LoadCoopMission`（`LibCOMI.galaxy:22725`）先设预设队伍，再
   `libCOOC_gf_LoadAlliedCommandersData(lp_map, callback)`。
5. 加载器（`LibCOOC.galaxy:4469`）会：设当前地图、隐藏非用户玩家、禁重新开始/中止、
   给指挥官玩家加 `PlayerCommander` 升级、初始化威望、初始化突变池、执行
   `libCOMI_gt_CM_CommanderFuncInitial`（注册所有指挥官事件）。
6. 每个任务再按自己的 `gt_Init02Players` 设联盟矩阵、资源、颜色、目标分数，然后起 AI。

**种族变体**：同一任务的 `Terr/Zerg/Prot` 三份 `.SC2Map` 里，`MapScript.galaxy`、`Triggers`、
`Base.SC2Data/GameData/*` 完全相同；实测 `Miner Evacuation` 三份 `MapInfo` 只差 **2 个字节**
（玩家种族字段）。48 张图 = 16 份逻辑 × 3 个两字节变体。这个“MapInfo 变体”思路可以用在
我们的多难度/多阵营模板上，避免复制整张图。

---

## 4. 代码组织：真相源与生成物

`CMRE_Core_Triggers.SC2Mod/Triggers` 里只有 **7 个 `CustomScript` 元素**，没有 GUI 触发器、
变量或函数元素（`grep FunctionDef|TriggerDef|VariableDef` = 0）。逻辑全在 7 个库的
`<ScriptCode>` 里：

| 库 | 生成文件 | ScriptCode 字符数 |
|---|---|---|
| COOC | `LibCOOC.galaxy` | 686,883 |
| COMI | `LibCOMI.galaxy` | 4,022,017 |
| COUI | `LibCOUI.galaxy` | 2,681,632 |
| COMU | `LibCOMU.galaxy` | 1,317,179 |
| COTF | `LibCOTF.galaxy` | 1,020,278 |
| CMFE | `LibCMFE.galaxy` | 136,960 |
| CMST | `LibCMST.galaxy` | 24,848 |

关键规矩（`docs/editor-registration.md` 与源码注释一致）：

- **`Triggers` 是真相源，`Lib*.galaxy` 是生成产物。** 手改 `Lib*.galaxy` 在编辑器下一次保存时
  会静默消失。
- 要改逻辑：改 `Triggers` 的 CustomScript，或改被它 include 的
  `Base.SC2Data/scripts/*.galaxy`；游戏加载 mod 时会编译。
- 跨库调用通过 `Base.SC2Data/CMHeaders/CMInterface_*.galaxy` 的“只含声明”的头文件，
  由生成器从各库 ScriptCode 抽出，避免循环 include。
- `cm_pointer_events.galaxy`、`cm_commander_feature_gate.galaxy` 等 271 字节文件是兼容层，
  内容已并入库，只保留旧 include 路径。
- `cmui_console_commands.galaxy` 文件头写明由 `scripts/generate-cmui-console.ps1` 生成；
  该生成器不在仓库里。

编辑器侧还有两个容易踩的登记点（文档描述的是上游编辑器树；本仓库的 Triggers 已压平成
纯脚本，元素本身不在 XML 里）：

- GUI 调脚本函数要建 `FunctionDef`，勾 **固有函数（FlagNative）** +
  **无脚本前缀（FlagNoScriptPrefix）**，返回类型要选“游戏链接 - 单位”而不是字符串。
- 初始化入口填在 Custom Script 元素的 `InitFunc` 里；`InitCustomScript()` 在
  `InitTriggers()` **之前**执行，事件订阅必须赶在触发器初始化前。

---

## 5. 指挥官系统：完全是数据驱动

`CMRE_Core_Triggers/Base.SC2Data/GameData/UserData.xml` 定义了整套 schema。核心类型：

| CUser | 实例数 | 关键字段 | 作用 |
|---|---:|---|---|
| `PlayerCommanders` | 25 | `CS - Ability Commands`(26)、`CS - Upgrades`(15)、`Auto - Prestige`(10)、Hero/GlobalPower 链接、皮肤/语音/头像 | 指挥官身份与科技树 |
| `PlayerLevels` | 360 | `Level`、`Life`、`Damage`、`Armor`、`Energy`、`Commander` | 1–15 级每级属性 |
| `CoopCampaignPerk` | 270 | `AbilityCommand`、`Upgrade`、`Effect`、`ArmyCategoryOn/Off`、`UISlot`、`Button`、`Level` | 每级解锁 |
| `MasteryUpgrades` | 6/指挥官 | `Upgrade`、`TalentData`、`PointIncrement`、`Category`(3 类)、`Commander` | 精通 30 点/项 |
| `PlayerPrestige` | 3/指挥官 | 主升级、自身/共享升级、补充升级、禁用/启用技能与单位、皮肤、语音、补给 | 威望 |
| `PlayerPrestigeUpgradeSupplements` | — | `Upgrade`、`Supplement` | 按原升级等级复制补充升级 |
| `CampaignPerkUnit` | 206 | `Unit`、`Level`、`UnlockLevel`、`Slot`、`IconOverride` | 选择界面单位格 |
| `CoopTechUnit` | 191 | `RequiredLevel`、`UIOrder`、`Prefix/Suffix`、`MorphArmyUnit`、`Commander` | 科技树 UI |
| `SharedUpgrades` | 14 | `Upgrade` | 跨指挥官共享升级 |
| `CoopMapOptions` | 21 | `Options`(Random/Top/Bottom)、`Description`、`Current Selection` | 每图选项 |
| `CoopAICommanders` | 39 | `UnitTiers`、`StartingTech`、`AIAbility`、`AIHero`、`RetreatThreshold`、`ResourceModifier` | 敌方 AI 人格 |
| `Mutators` | — | 33 字段（池、难度、增强、图标、自定义） | 突变 |
| `CoopDifficultySettings` | 6 | `DamageTakenRatio`、`DifficultyModifier`、`Icon` | 难度 |

常量（`LibCMST.galaxy`）：`MAXPLAYERS=15`、`COMMANDERCOUNT=25`、`PLAYERLEVELMAX=15`、
`MASTERIES_PER_COMMANDER=6`、`MASTERY_CATEGORIES=3`、`MASTERY_MAX_LEVEL=180`、
`MASTERY_UPGRADE_MAX_LEVEL=30`、`BankVersion=8`。

### 应用流程（可直接照抄）

AI 指挥官（`LibCOMI.galaxy:2611`）：

1. `PlayerSetCommander(player, commanderData)`；
2. `TechTreeUpgradeAddLevel(player, "PlayerCommander", 1)` 和 `"EnemyCommander"`；
3. 遍历 `PlayerCommanders/CS - Ability Commands` → `TechTreeAbilityAllow(player, cmd, true)`；
4. 遍历 `CS - Upgrades` → `SetUpgradeLevelForPlayer(player, upgrade, 1)`；
5. 所有 `PlayerLevels` 设 15 级，`CommanderLevel` 设 15；
6. 遍历 `CoopCampaignPerk` 中 `Commander` 匹配的项 → 按 `Level` 应用；
7. `CM_ApplyAIMasteryTech`：遍历 `MasteryUpgrades`，把对应升级直接设 30 级。

玩家威望（`LibCOOC.galaxy:1477`）按固定顺序：

1. `Commander.Prestige.Before` 事件；
2. `UM - Disable Abil` → `TechTreeAbilityAllow(false)`；
3. `UM - Enable Abil` → `true`；
4. `PM - Suppress Upgrade` / `Shared` → `SetUpgradeLevelForPlayer(..., 0)`；
5. `UM - Disable Unit` → `TechTreeUnitAllow(false)`；
6. `Addition - Upgrade Supplements` → 按原升级等级复制；
7. `Necessary - Primary Upgrade` → 1 级；
8. `Commander.Prestige` 事件；
9. `Addition - Upgrades Self` → 1 级；
10. `Addition - Upgrades Shared` → 给所有友军指挥官 1 级；
11. 皮肤、语音、补给等。

精通（`LibCOOC.galaxy:1230`）：`Commander.Mastery.Before` → 若精通启用，遍历该指挥官的
`MasteryUpgrades`，`SetUpgradeLevelForPlayer(upgrade, 已投点数)` → `Mastery` / `.After`。
精通点上限 30/项、3 类、6 项，总 180。

### 事件总线 CMPE

`CMPE_*`（实现并进 `LibCOUI.galaxy:7602+`）是一个固定容量的发布/订阅：

- 组件：Commander / AI Commander / Prestige / Hero / Hero Structure / Global Power；
- 事件：Initial / Tech / Prestige / Mastery / GlobalPower.UI / Hero.Spawn/Death/Revive…；
- 存储：`funcref` 三维数组 + “空函数”兜底，调用前不判 null；
- 字符串→整数：一长串 `if` 别名（兼容旧事件名），指挥官→槽位按 UserData 实例顺序；
- 注册表在 `libCOMI_gt_CM_CommanderFuncInitial_Func`（`LibCOMI.galaxy:25063`）一次性接好：
  18 个指挥官的 Initial、Initial.After、Mastery.After、GlobalPower.UI/Caster.Created、
  少量 Prestige/Hero 事件。

这套东西的价值不在“抄代码”，而在**接口分层**：指挥官内容只注册回调，
主流程只负责在正确时机 `RunCommanderEvent`。

---

## 6. 自定义单位/技能链（三个可复用案例）

### 6.1 单位定义：`BattlecruiserMengsk`

`CMRE_Core_Mengsk/Base.SC2Data/GameData/UnitData.xml`：

- `AbilArray`：Yamato、YamatoTwoCharges、Hyperjump、HyperjumpTwoCharges（成对“普通/双充能”版本）；
- `BehaviorArray`：`BattlecruiserMengskVeterancyController`、`BonusRangeSource` 等；
- `WeaponArray`、`CardLayouts`（命令卡逐格绑定 AbilCmd/Passive + Requirements）；
- `TacticalAI value="Battlecruiser"`、`TacticalAIThink value="AIThinkBattleCruiser"`；
- `TechAliasArray`、`HotkeyCategory`、`ReviveInfoBase`。

这条“单位 = 数据 + 命令卡 + AI 标签 + 别名”的清单，可以直接做我们生成器的完整性检查表。

### 6.2 EMP：可见弹道 + 区域效果 + 自定义 Actor

- `CAbilEffectTarget GhostMengskEMPShortStun`：Effect 0 = `GhostMengskEMPSmallLM`，
  Cost Energy 75 / Cooldown 8 / AutoCast / 3 个敌人以上才自动放，按钮 Requirements 绑定
  `UseMengskVeterancyGhostMengskLTLevel3`。
- `CEffectLaunchMissile GhostMengskEMPSmallLM`：`AmmoUnit=EMPMengskWeapon`，
  `ImpactEffect=GhostMengskEMPSmallSearch`。
- `CEffectEnumArea GhostMengskEMPSmallSearch`：半径 2，Effect=`GhostMengskEMPSet`。
- 视觉三件套（`ActorData.xml:4048`）：

```xml
<CActorAction id="GhostMengskEMPAttack" parent="GenericAttack"
              effectImpact="GhostMengskEMPSmallSearch"
              effectLaunch="GhostMengskEMPSmallLM">
  <LaunchAssets Sound="Ghost_EMPAttackLaunch"/>
  <ImpactMap index="None" Sound="Ghost_EMPAttackImpact"/>
</CActorAction>
<CActorMissile id="GhostMengskEMPAttackMissile" parent="GenericAttackMissile"
               unitName="EMPMengskWeapon"/>
<CActorModel id="GhostMengskEMPSmallImpactEffect"
             parent="ModelAnimationStyleOneShot">
  <On Terms="Effect.GhostMengskEMPSmallSearch.Start" Send="Create"/>
</CActorModel>
```

**对我们的意义**：`custom_unit` 现在的 `visual=missile` 只是借 `CycloneMissile` 的默认 actor。
加上 `CActorAction` + `CActorMissile` + `CActorModel`，就能给每个技能配独立的发射音、
命中音和命中特效，而不需要新模型；若再建 `CUnit parent=MISSILE_INVULNERABLE` + `CMover`，
还能换弹速/弹道。

### 6.3 折跃：Precursor + 行为门控

`HyperjumpMengsk`（`EffectData.xml:1743` 起）：

1. `CEffectCreateUnit` 在目标点创建一个 **Precursor**（占位/动画替身），
   `SpawnEffect=HyperjumpMengskTeleportOutABSet`；
2. `TeleportOutABSet` 给替身加 `TeleportOut`（隐身/无敌/不可选中/禁移动）+
   `TeleportOutTargetSuppressCollision`（0.0625 秒后自杀移除）；
3. `TeleportOut` 到期后 `ExpireEffect=TeleportSet`；
4. `TeleportSet` = `CEffectTeleport`（把施法者移到目标点）+ `TeleportAB`（给施法者加
   `HyperjumpMengskTeleport`，0.0625 秒无敌/不可选中，到期再加 `TeleportIn` 0.6 秒）；
5. Actor 层在 Behavior On/Off 时创建/停止 `HyperjumpOut/In/Placement` actor。

这套链不需要引擎传送技能，纯 GameData 就能做出“消失—落地—现身”的完整表演。

### 6.4 老兵等级：`CBehaviorVeterancy`

- 4 级：0 / 3000 / 7000 / 12000 XP，`XPFraction Kills=0`（击杀经验由脚本给？）；
- 每级 `Modification`：三种伤害 +25%、护甲 +1、生命 +200；
- `BattlecruiserMengskVeterancyController` 是 0.0625 秒的隐藏 buff，出生时
  `InitialEffect=BattlecruiserMengskVeterancySwitch`，按 `RoyalGuardMengskLevel4Allowed`
  选择“可升级”或“封顶”版本；
- 能力用 `CmdButtonArray Requirements` + `CRequirementCountBehavior...
  CompleteOnlyAtUnit` 按等级门控（1 级/2 级解锁不同技能）。

**对我们的意义**：可以给 `custom_unit` 增加 `veterancy`/`rank` 选项：
`CBehaviorVeterancy` + 每级 `Modification` + Requirement 节点，不需要写脚本。

---

## 7. UI：整套合作界面都是自定义的

- `Base.SC2Data/UI/Layout`：187 个 `.SC2Layout`；核心布局 1.4 MB，`Glue/` 2.5 MB。
- 根屏幕：`CMUIX_CreateScreenCoopDialog`（`LibCOUI.galaxy:22084`）
  `DialogCreate(500,400,center)` → `DialogSetFullscreen` → `DialogSetRenderPriority(550)` →
  `DialogControlCreateFromTemplate(..., "CM_ScreenNavigationSC2/CM_ScreenNavigationSC2Template")`。
- 子面板：`DialogControlHookup(parent, type, "ScreenCoopPanel/ScreenCoopCampaign")`；
  再往下 `CommanderSelectionPanel`、`CommanderSelectionContainer`、`CommanderTileList`、
  `DetailsContainer`、`UnitsContainer/UnitTileList`、`UpgradesContainer/TalentTileList`。
- 动画状态是主要表现手段：`SelectionState`(Self/Ally/Both/None)、`LockState`、
  `RandomState`、`ReadyInputState`、`CommanderTileList`(ListEnabled/Disabled)。
- 指挥官预览用 **Cutscene**：`CutsceneAddFilter(..., CommanderAvatarFilter)` +
  `CutsceneGoToBookmark("CharacterBirthStart")` + `CutscenePlay`。
- 顶栏：每个指挥官一套布局（Mengsk 42 KB、Stetmann 105 KB、Tychus 104 KB、
  Zeratul 86 KB、Fenix 52 KB），挂到
  `UIContainer/FullscreenUpperContainer`，按玩家单独显隐；进度条用
  `DialogControlHookup(panel, ProgressBar, "EnergyProgressBar")` 绑隐藏施法者单位的
  Energy；tooltip 用 `TextExpressionSetToken` 注入动态数值。
- 结算：`cmui_result_session.galaxy` 自建 4 页签（Stats/Damage/Players/Overview）、
  柱状/环形图、突变历史，数据来自遥测 Bank。

这套 UI 的工程量很大，但方法很朴素：**模板 + Hookup + 动画状态 + 逐玩家显隐**，
没有黑科技。我们做合作指挥官时可以先只做“顶栏 + 选择面板”两块。

---

## 8. AI

- `TriggerLibs/tactical/tacticalai.galaxy` 直接声明引擎 native：

```galaxy
native aifilter AIFilter (int player);
native void AISetFilterAlliance (aifilter filter, int want);
native void AISetFilterRange (aifilter filter, unit center, fixed radius);
native void AISetFilterLife (aifilter filter, fixed min, fixed max);
native void AISetFilterLifeSortReference (aifilter filter, fixed value, fixed distance);
...
```

- 地图用 `libNtve_gf_SetTacticalAIThink(player, "Diamondback", "AIDiamondback", false)` 把
  某个单位类型接到一个每帧 think 函数；think 函数是**地图脚本**里的
  `gf_AIDiamondback(owner, unit, nearbyUnits)`，做走位/技能/停手。
- `CoopAIUnitTacticalAI` UserData 把单位类型映射到 `AutoCastOffAbility`；
  `CoopAICommanders` 定义 AI 的兵种层级、起始科技、英雄、 detector、运输、撤退阈值、
  资源系数。AI 是“数据选兵 + 地图微操函数”的组合。

---

## 9. 遥测/验收：比我们现在的 Bank 计数器强一档

- 默认关闭；聊天命令 `-baltrace on` 才启用；捕获触发器初始 `TriggerEnable(false)`。
- 事件注册（`scripts/cm_balance_telemetry.galaxy:4496`）：

```galaxy
CMBT_DamageTrigger = TriggerCreate("CMBT_DamageHandler");
TriggerEnable(CMBT_DamageTrigger, false);
TriggerAddEventUnitDamaged(CMBT_DamageTrigger, null, c_unitDamageTypeAny, c_unitDamageEither, null);
```

- 事件 API：`EventUnitDamageAmount/Attempted/Effect/SourceUnit/SourcePlayer`、
  `EventUnit()`、`GameGetMissionTime()`；另有 UnitDied/Healed/Ability/Behavior 事件。
- 槽位表按单位类型线性查找（合并 morph 对）；累加器 `[slot][player]`；一次攻击溅射多目标用
  `(source tag, effect, mission time)` 去重；记录 overkill（超出剩余生命+护盾的部分）、
  mitigation（吸收/护甲/减伤）、友军/中立/未知阵营分类。
- 两个 Bank：`CMCombatTelemetry<epoch>` + `CMCombatTelemetryX<epoch>`；
  每 6 帧一个 key `C<n>`，最多 128 key、720 样本；每个样本都写“当前未满 chunk”，
  崩溃最多丢 5 秒；Meta 区写 schema/measure 版本、格式说明、溢出计数。
- 结算界面的 Stats/Damage 页直接消费这些 Bank。

**对我们的意义**：现在 `custom_unit` 的 Bank 是“脚本自己数自己”（casts/slowed/…），
能证明“代码路径跑了”，但不能证明“真实伤害/击杀成立”。接
`TriggerAddEventUnitDamaged/UnitDied` 后，验收可以加
`min_damage_dealt`、`min_kills`、`min_skill_hits`，而且能按技能 effect 归因。

---

## 10. 工程坑与限制

1. **不要手改 `Lib*.galaxy`**：编辑器保存会从 `Triggers` 重新生成，手改内容静默消失。
2. 本仓库 `Triggers` 只有 7 个 CustomScript；`docs/editor-registration.md` 描述的 GUI 树
   （`ToolFix`、两个 Native 函数元素）在这一版里不存在，别照文档去 XML 里找。
3. 编辑器保存的已知噪声：匿名局部变量重命名、`ComponentList` 的 `<Optimized/>` 可能被移除、
   `TriggerStrings` 随动；保存前后要哈希对账。
4. `Mods\CMRE\...` 目录名不能改；已有 junction/符号链接要先核对目标。
5. 依赖同时写在 `DocumentInfo`（可读 XML）和二进制 `DocumentHeader`；不要只改一处。
6. 仓库没有构建脚本：`scripts/generate-cmui-console.ps1`、接口头生成器都不在；
   想复现生成流程得自己补。
7. 仓库没有编辑器编译/起局/录像验证；README 明确说“GitHub 源码更新不等于战网发布”。
8. 48 张图 = 3 份 759 MB 的近似副本（MapInfo 两字节差异），体积换简单。
9. 客户端授权码（`cmui_auth_license.galaxy`）是离线哈希校验，不是安全边界；
   开源最小版已移除私有授权覆盖，不要把它当可复用功能。

---

## 11. 许可

- 代码/数据首先受 **Blizzard EULA + Custom Game Acceptable Use Policy** 约束；
- **GPL-3.0 只覆盖“可与游戏内容分离、且贡献者有权授权”的原创部分**；
- 模型、贴图、音频、UI 素材仍属 Blizzard 或第三方，不因放在仓库里就变成 GPL；
- 结论：**只学结构/模式，不复制代码和素材**。要引用就保留出处与许可说明，
  不要把 CMRE 文件直接并进我们的生成器或发布包。

---

## 12. 对我们（sc2-vibe）的落地清单

### P0：指挥官系统数据化（最大缺口）

现状：`analysis/coop_commander_editor.py` 里 3 个指挥官、每人 4 个技能全是硬编码
（`COMMANDERS` 字典），没有 15 级天赋、精通、威望、科技树。
CMRE 已给出完整 schema 与通用应用循环。建议做 `coop_commander` v2：

- 生成 `UserData.xml`：`PlayerCommanders`、`PlayerLevels`、`CoopCampaignPerk`、
  `MasteryUpgrades`、`PlayerPrestige`（先做 1–2 个指挥官，15 级、3×2 精通、3 威望）；
- 通用脚本：`PlayerSetCommander` → 遍历 `CS - Ability Commands`/`CS - Upgrades` →
  按等级应用 Perk → 精通按点数设升级 → 威望按固定顺序 enable/disable；
- 保留现有 3 指挥官对话框作为 fallback，数据化后可选原生/自定义选择面板；
- 验收：`min_perks`、`min_mastery_levels`、`min_prestige_upgrades`，
  Bank 记录 `commanderLevel`、`perksApplied`、`masteryPoints`、`prestigeActive`。

### P0：技能视觉 Actor 化

- 给 `visual=missile` 增加 `CActorAction`（LaunchAssets/ImpactMap 音效）+
  `CActorMissile parent=GenericAttackMissile` + `CActorModel` 命中特效；
- 可选：自定义 `CUnit parent=MISSILE_INVULNERABLE` + `CMover` 控制弹速；
- 先复用现有模型/音效，不引入新素材；验收看 ActorData 条目与真机截图。

### P1：真实战斗遥测

- 在 `custom_unit` 脚本里注册 `TriggerAddEventUnitDamaged` / `UnitDied`；
- 按 `EventUnitDamageEffect()` 把伤害归因到技能槽；
- Bank 增加 `damageDealt`、`kills`、`skillHits0..3`；
- 验收加 `min_damage_dealt`、`min_kills`，比现在的 `casts` 更接近“技能真的生效”。

### P1：顶栏资源绑定

- 用一个隐藏施法者单位的 Energy 当指挥官资源（CMRE 的 `CoopCasterMengsk` 模式）；
- 顶栏模板 + `DialogControlHookup(ProgressBar, "EnergyProgressBar")` +
  0.0625 秒刷新循环；
- 这比现在脚本里自增 `gv_resource` 更贴近原生合作 UI。

### P2：老兵等级 / 特性门控

- `veterancy` 选项：`CBehaviorVeterancy` + 每级 Modification + Requirement 门控技能；
- 特性门控：DataTable key + 触发器槽位（CMRE 的 `CMCT_*` 简化版），
  用于威望/突变开关；
- 聊天命令注册表：先做 10 条以内（`-vibe on/off/status/...`），不必学 155 条。

### P3：暂不做

- 整套自定义合作大厅/选择/结算界面（工程量太大，先借动画状态与模板方法）；
- 自定义模型/贴图/语音包（素材与许可成本高）；
- 客户端授权码（不是安全边界，也不符合我们开源工具的定位）。

---

## 13. 证据索引

以 `$CMRE` 为根，`$T = $CMRE\Mods\CMRE\CMRE_Core_Triggers.SC2Mod`：

- 包表：`$CMRE\PACKAGES.md`；依赖：各 mod `DocumentInfo`
- 编辑器登记与真相源：`$CMRE\docs\editor-registration.md`
- 触发器库：`$T\Triggers`（7 个 CustomScript）
- 接口头：`$T\Base.SC2Data\CMHeaders\CMInterface_*.galaxy`
- 指挥官 schema：`$T\Base.SC2Data\GameData\UserData.xml`
  （`PlayerCommanders` 50548、`PlayerLevels` 52843、`PlayerPrestige` 55744、
  `MasteryUpgrades` 34369、`CampaignPerkUnit`、`CoopTechUnit`）
- 指挥官应用：`$T\Base.SC2Data\LibCOOC.galaxy:1477`（威望）、`:1230`（精通）、
  `$T\Base.SC2Data\LibCOMI.galaxy:2611`（AI 科技）、`:25058`（事件注册）
- 事件总线：`$T\Base.SC2Data\LibCOUI.galaxy:7602`、`:8004`
- 选择界面：`$T\Base.SC2Data\LibCOUI.galaxy:22084`、`:22104`
- 顶栏：`$T\Base.SC2Data\LibCOUI.galaxy:3696`（Mengsk）
- 遥测：`$T\Base.SC2Data\scripts\cm_balance_telemetry.galaxy:4496`（注册）、
  `:3159`（伤害处理）、`:2801`（chunk 写入）
- 折跃链：`$CMRE\Mods\CMRE\CMRE_Core_Mengsk.SC2Mod\Base.SC2Data\GameData\EffectData.xml:1743`
- 老兵：同目录 `BehaviorData.xml:915`、`RequirementData.xml:113`
- EMP 视觉：同目录 `ActorData.xml:4048`
- 战术 AI native：`$T\Base.SC2Data\TriggerLibs\tactical\tacticalai.galaxy:63`
- 地图加载：`$CMRE\Maps\CM_CoopUnpackedMaps\<race>\<map>.SC2Map\MapScript.galaxy`
  （`gt_Init01LoadData`）
