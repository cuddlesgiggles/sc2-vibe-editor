# SC2 大厅成熟方案 · 模式提取（第一步，2026-12-21）

> 目的：为 `sc2-vibe` 的下一阶段提供**可迁移的骨架**，不是复制别人的地图。
> 来源仅作 API/结构参考；三个源仓库都没有明确的 OSI 许可证，**不要逐段复制代码或资产**。

## 0. 一句话结论

成熟大厅图的共同点不是“塔更多”，而是：

1. **按活跃玩家循环**（`PlayerGroupActive` / `PlayerStatus`），每玩家一份状态；
2. **UI 是地图的一部分**（对话框、排行榜、HUD、聊天/快捷键），不是只靠 Bank；
3. **大厅层有元数据**（`Attributes` 变体、`MapInfo` 槽位/队伍、LoadingScreen/HowToPlay）；
4. **数据驱动**（结构体数组、波次表、单位表），而不是把数值写死在触发里；
5. **本地能验的和大厅才能验的要分开**：`-run` 单机测试无法验证多人加入/大厅 UI/地图 GameData 合并。

## 1. 参考源

| 代号 | 仓库 / 地图 | 规模 | 主要价值 | 许可 |
|---|---|---|---|---|
| **FarmTD** | `TuyauEtanche/SC2-FarmTD` · Farm TD | `main.galaxy` 4,527 行；14 个玩家槽 | 多人可用的塔防循环、每玩家 Bank/UI/难度、Attributes 变体 | 仓库无 LICENSE；仅参考模式 |
| **wing_arena** | `serpent-project/sc2maps` · WING - Space Arena | `MapScript.galaxy` 2,619 行；17 玩家结构体 | 多人竞技场、结构体数组、自定义 UI、鼠标/键盘/聊天、相机 | 仓库 README 允许研究/改进，禁止当自己的作品发布 |
| **automatronics** | `serpent-project/sc2maps` · Automatronics | `MapScript.galaxy` 63 行；26 个自定义单位 | 数据编辑器：自定义 Unit/Abil/Behavior | 同上 |

本地路径：

```text
.ref/FarmTD/FarmTD.SC2Map/scripts/main.galaxy
.ref/sc2maps/wing_arena.SC2Map
.ref/sc2maps/automatronics.SC2Map
.ref/extracted/wing_arena/MapScript.galaxy
.ref/extracted/wing_arena/Attributes
.ref/extracted/wing_arena/Base.SC2Data/GameData/*.xml
.ref/extracted/automatronics/Base.SC2Data/GameData/*.xml
```

提取方式：用本项目 `AgentMapEditor` 只读成员（`read`）落盘，未改任何源地图。

## 2. 逐图清单（8 项）

### 2.1 FarmTD

| 项 | 观察 |
|---|---|
| 玩家/槽位 | MapInfo v39，14 个槽：0 中立、1–11 玩家、12 电脑 `Terr`、13 `Hostile`（controller 15） |
| 队伍 | 玩家 1–12 的 `team=-1`；脚本不按 MapInfo 队伍，而是对每个活跃玩家 `SetAlliance(..., Enemy)` |
| 大厅属性 | `Attributes` 是 XML：`<Variant>` + `CategoryId/ModeId/ModeName/ModeDesc/MaxTeamSize=12` + `<Attribute Namespace=999 Id=...>` |
| 依赖 | `Void`、`VoidMulti`、StarCoop 两个指挥官 mod、`StarCoop.SC2Mod` |
| 每玩家状态 | 平行数组：`gv_intLives[13]`、`gv_builder[13]`、`gv_dlgDifficultySelection[13]`、`gv_ldbLeaderboards[14]` |
| 波次/经济 | `gv_intWave` + 每波 `UnitCreate` creep（玩家 13）、`gv_intDifficultyPercent[8]`、击杀给矿 |
| UI | 每玩家难度选择 `DialogCreate` + 8 个按钮；每玩家 `BoardCreate` 排行榜；`TextTagCreate` 飘字 |
| 存档 | `BankList.xml` 声明每玩家 1–12 的 Bank；`BankLoad(name, playerId)` + `BankVerify` + `BankValueGetAsFixed`；保存时 `BankOptionSet(Signature, true)` |
| 胜负 | 第 71 波遍历活跃玩家，`GameOver(player, Victory/Defeat, true, true)` |

关键片段（`main.galaxy:409`）：

```galaxy
allPlayers_g = PlayerGroupAll();
selectedPlayer = -1;
while (true) {
    selectedPlayer = PlayerGroupNextPlayer(allPlayers_g, selectedPlayer);
    if (selectedPlayer < 0) { break; }
    if ((PlayerStatus(selectedPlayer) == c_playerStatusActive)) {
        gv_intPlayersOnline += 1;
        UnitCreate(1, "SCV", 0, selectedPlayer, ...);
        ...
        libNtve_gf_SetAlliance(selectedPlayer, lv_playerIndex, libNtve_ge_AllianceSetting_Enemy);
    }
}
```

Bank 读取（`main.galaxy:639`）：

```galaxy
BankLoad("Starcraft2TimwsFarmTD", lv_playerIndex);
if ((BankVerify(BankLastCreated()) == true)) {
    gv_realEXP[lv_playerIndex] = BankValueGetAsFixed(BankLastCreated(), "Player", "XP");
    ...
}
```

### 2.2 wing_arena

| 项 | 观察 |
|---|---|
| 玩家/槽位 | MapInfo **v25**（本项目解析器只支持 v39，报“暂不支持 MapInfo version 25”）；DocumentHeader 有 Player00–15、Team00/01 名称 |
| 队伍 | 脚本不调用 `SetAlliance`/`PlayerGetTeam`；队伍来自大厅/MapInfo。`gs_PlayerData.lv_team` 只做本地字段 |
| 大厅属性 | `Attributes` XML：全局 `<Attribute>` 定义（Name/Description/Availability/Visibility/Access/Value/Default）+ `<Variant MaxTeamSize=9>` |
| 依赖 | Liberty、LibertyMulti、Liberty Campaign、LibertyStory |
| 每玩家状态 | `struct gs_PlayerData { ... unit lv_ship; int lv_credits; int lv_score; int lv_kills; ... }`，`gs_PlayerData[17] gv_players`；`gs_ShipHUD[17]`、`gs_MoveandAttackInfo[17]` |
| 数据驱动 | `struct gs_ShipData { string lv_unit; int lv_class; string lv_icon; text lv_name; ... }`；`gs_ShipData[21] gv_shipTypes` 初始化成飞船表 |
| UI | 12 个 `DialogCreate`、41 个 `CreateDialogItem*`、95 处 `PlayerGroupSingle`；`gf_BlueDialog` 统一面板；商店/船选择/市场/护盾/装甲 HUD |
| 输入 | `TriggerAddEventChatMessage(..., "-repick", true)`；`TriggerAddEventMouseClicked`；`TriggerAddEventKeyPressed(..., c_key1, ...)`；用 `PlayerType(EventPlayer()) == c_playerTypeUser` 过滤电脑 |
| 性能 | `PlayerGroupLoopBegin/Current/Step/End` 每 0.08s 跑一次移动；`UnitGroupLoopBegin/...` 批量操作；只有一个 `TriggerAddEventTimePeriodic` |
| 胜负/存档 | 原型图：**没有 Bank、没有 GameOver**；`-repick` 用聊天命令重选 |

关键片段（`MapScript.galaxy:161` / `:913`）：

```galaxy
gs_PlayerData[17] gv_players;
gs_ShipData[21] gv_shipTypes;

PlayerGroupLoopBegin(PlayerGroupActive());
while (!PlayerGroupLoopDone()) {
    int p = PlayerGroupLoopCurrent();
    if (UnitIsAlive(gv_players[p].lv_ship)) { ... }
    PlayerGroupLoopStep();
}
PlayerGroupLoopEnd();
```

聊天命令（`:2098`）：

```galaxy
gt_Repick = TriggerCreate("gt_Repick_Func");
TriggerAddEventChatMessage(gt_Repick, c_playerAny, "-repick", true);
```

对话框点击（`:1234`）：

```galaxy
if (testConds) {
    if (!((EventDialogControl() == gv_marketButton.lv_button))) { return false; }
}
lv_player = EventPlayer();
```

### 2.3 automatronics（数据编辑器参考）

| 项 | 观察 |
|---|---|
| 脚本 | `MapScript.galaxy` 只有 63 行；实际逻辑在二进制 `Triggers` 里，文本不可读 |
| 自定义单位 | `UnitData.xml` 26 个 `<CUnit>`：`Automatron`、`Buggy`、`Energizer`、`ForceGate` 等 |
| 自定义能力 | `AbilData.xml` 12KB：`CAbilEffectInstant CreateAutomatron` 等；单位用 `<AbilArray Link="MoveLeft"/>` 组合移动 |
| 自定义行为 | `BehaviorData.xml` 20KB：`CBehaviorBuff ConstantMovement`，`Period=0.001` + `PeriodicEffect=SwitchDirection4Way` |
| 结论 | 数据编辑器能做出完全不同的移动/战斗模型，地图内 GameData 在本地 `-run` 下不合并（实测读回 45），但 v1.32 起用 `-testmod` 指向未打包 `.SC2Components` 可在本地运行时验收 |

## 3. 可复用模式（按优先级）

| # | 模式 | 出处 | 用在哪 | 本地可验收 |
|---|---|---|---|---|
| P1 | 活跃玩家循环 | FarmTD `PlayerGroupAll`+`PlayerStatus`；wing `PlayerGroupLoopBegin(PlayerGroupActive())` | 每玩家初始化/经济/生命 | ✅ 单玩家；多人 ⚠️ |
| P2 | 每玩家结构体数组 | wing `gs_PlayerData[17] gv_players` | 替换单例 `gv_lives/gv_towers` | ✅ 编译；多人 ⚠️ |
| P3 | 大厅属性变体 | FarmTD/wing `Attributes` XML | 模式/难度/队伍数的大厅展示 | ⚠️ 大厅 UI 不可本地截图；XML 往返可验 |
| P4 | 大厅文案/加载页 | FarmTD/wing `DocumentHeader` | `LoadingScreen/Title/Subtitle/TextBody/Tip`、HowToPlay、Team 名 | ✅ 读回；大厅展示 ⚠️ |
| P5 | 每玩家 Bank | FarmTD `BankList.xml` + `BankLoad(name, playerId)` | 每玩家进度/存档 | ✅ 单玩家；多人 ⚠️ |
| P6 | 游戏内难度/模式对话框 | FarmTD 8 按钮难度面板 | 替代“只能在大厅选” | ✅ 渲染；点击自动化 ⚠️ |
| P7 | 排行榜/HUD | FarmTD `BoardCreate/BoardItemSetText`；wing 每玩家面板 | 波次/生命/矿/击杀可见 | ✅ 截图 |
| P8 | 聊天/鼠标/键盘输入 | wing `TriggerAddEventChatMessage`、`MouseClicked`、`KeyPressed` | 建造/升级热键、调试命令 | ⚠️ 无输入注入；handler 可直接调用验证 |
| P9 | 数据驱动表 | wing `gs_ShipData[21]`；FarmTD `gv_strWaveIcon[wave]` | 塔型/波次/图标表 | ✅ 现有单位；自定义 UnitData ❌ |
| P10 | 统一 UI helper | wing `gf_BlueDialog` + `DialogLastCreated` | 建造/升级面板风格统一 | ✅ 截图 |
| P11 | 相机控制 | wing `CameraApplyInfo/CameraFollowUnitGroup`；FarmTD `CameraPan` | 开局聚焦防线/基地 | ✅ |
| P12 | 逐玩家胜负 | FarmTD 第 71 波 `GameOver` 循环 | 合作模式每人结算 | ✅ 单玩家；多人 ⚠️ |

### P1 · 活跃玩家循环

```galaxy
// 旧式：适合“按玩家下标初始化”
PlayerGroupLoopBegin(PlayerGroupActive());
while (!PlayerGroupLoopDone()) {
    int p = PlayerGroupLoopCurrent();
    // gv_players[p] ...
    PlayerGroupLoopStep();
}
PlayerGroupLoopEnd();
```

注意：FarmTD 用 `PlayerGroupAll` + `PlayerStatus == c_playerStatusActive`，wing 用 `PlayerGroupActive()`。
两者都**不遍历 0–15 的所有槽**，避免给未加入玩家建单位/弹窗。

### P2 · 每玩家结构体数组

```galaxy
struct gs_PlayerData {
    unit lv_ship;
    int lv_credits;
    int lv_lives;
    int lv_score;
};
gs_PlayerData[17] gv_players;
```

对塔防的映射：

```text
lv_ship   -> 每玩家的塔列表/建造者
lv_credits-> 每玩家矿
lv_lives  -> 每玩家漏怪生命
lv_score  -> 每玩家击杀/得分
```

### P3 · 大厅属性（Attributes）

FarmTD 的 `Attributes`（XML）核心结构：

```xml
<Attributes>
  <DefaultVariants Value="0"/>
  <Variant>
    <Id Value="1"/>
    <CategoryId Value="4"/>
    <ModeId Value="1"/>
    <ModeName Value="Variant001/ModeName"/>
    <ModeDesc Value="Variant001/ModeDesc"/>
    <MaxTeamSize Value="12"/>
    <Attribute Namespace="999" Id="1001">
      <Default><Slot Id="Global"/><Value Id="7955827"/><Locked/></Default>
    </Attribute>
  </Variant>
</Attributes>
```

要点：

- `Attributes` 是**大厅展示/筛选**用的变体，不等于脚本里的难度变量；
- FarmTD 和 wing 的脚本都**没有**读 `GameAttribute`，实际难度/模式在游戏内对话框/大厅队伍里；
- 我们能做的是：写 XML + 用 `DocumentHeader` 文案配合；大厅 UI 本身本地无法截图。

### P4 · 大厅文案

FarmTD/wing 的 `DocumentHeader` 里有：

```text
DocInfo/Name, DocInfo/Author, DocInfo/DescShort, DocInfo/DescLong
LoadingScreen/Title, LoadingScreen/Subtitle, LoadingScreen/TextBody, LoadingScreen/Tip
DocInfo/HowToPlayBasic00.., HowToPlayAdvanced00.., HowToPlayWinning00
MapInfo/PlayerNN/Name, MapInfo/TeamNN/Name
```

我们当前只写了 `DocInfo/Name/Author/DescLong`；`LoadingScreen/*` 和 `HowToPlay*` 是下一步低成本高观感的补充。

### P5 · 每玩家 Bank

```galaxy
BankLoad("Starcraft2TimwsFarmTD", playerId);
if (BankVerify(BankLastCreated())) {
    xp = BankValueGetAsFixed(BankLastCreated(), "Player", "XP");
}
...
BankValueSetFromFixed(BankLastCreated(), "Player", "XP", xp);
BankOptionSet(BankLastCreated(), c_bankOptionSignature, true);
BankSave(BankLastCreated());
```

配套：`BankList.xml` 声明每个玩家的 Bank：

```xml
<BankList>
  <Bank Name="Starcraft2TimwsFarmTD" Player="1"/>
  ...
</BankList>
```

我们当前是单 Bank、单 `wave` section；合作模式应改成 `section = "p" + playerId` 或每玩家 Bank 名。

### P6 · 游戏内难度/模式对话框

FarmTD 给每个活跃玩家建一个 600x600 面板、8 个按钮、按玩家显示：

```galaxy
gv_dlgDifficultySelection[p] = DialogCreate(600, 600, c_anchorCenter, 0, 0, true);
DialogSetVisible(gv_dlgDifficultySelection[p], PlayerGroupSingle(p), true);
gv_dlgitmPlayerButtons[p][0][1] = libNtve_gf_CreateDialogItemButton(..., "Easy", ...);
```

点击处理用 `EventDialogControl()` + `EventPlayer()`；难度存 `gv_intDifficulty[p]`，波次数值查 `gv_intDifficultyPercent[]`。

**对我们的意义**：难度选择先放游戏内对话框，比“只写大厅 Attributes”更可验收；大厅 Attributes 作为展示层。

### P7 · 排行榜/HUD

FarmTD：

```galaxy
BoardCreate(4, gv_intPlayersOnline + 0, GameMapName(), Color(100,100,100));
BoardItemSetText(board, row, col, TextWithColor(PlayerName(p), ...));
BoardSetAnchor(board, c_anchorTopLeft, 0, 0);
```

wing：每玩家一个 `BoardCreate` + `BoardPlayerAdd` + 颜色/字号；商店/HUD 用 `DialogCreate` + 图片/文本。

**对我们的意义**：现在验收只看 Bank；下一步把 `wave/lives/minerals/kills` 放进排行榜，玩家和 agent 都能直接看到。

### P8 · 聊天/鼠标/键盘

```galaxy
TriggerAddEventChatMessage(gt, c_playerAny, "-repick", true);
TriggerAddEventMouseClicked(gt, c_playerAny, c_mouseButtonLeft, true);
TriggerAddEventKeyPressed(gt, c_playerAny, c_key1, false,
    c_keyModifierStateIgnore, c_keyModifierStateIgnore, c_keyModifierStateIgnore);
```

wing 在条件里过滤真人：

```galaxy
if (testConds) {
    if (!((PlayerType(EventPlayer()) == c_playerTypeUser))) { return false; }
}
```

**对我们的意义**：建造/升级可以加热键；聊天命令可用于调试（如 `-wave 5`）。但本地自动验收没有输入注入，handler 需要能被脚本直接调用（像我们的 `auto_build_wave`）。

### P9 · 数据驱动表

wing 的飞船表：

```galaxy
struct gs_ShipData {
    string lv_unit;
    int lv_class;
    string lv_icon;
    text lv_name;
    text lv_description;
};
gs_ShipData[21] gv_shipTypes;
```

FarmTD 的波次图标表：

```galaxy
gv_strWaveIcon[0] = "Assets\\Textures\\...dds";
...
```

**对我们的意义**：塔型不要写死在 `tdBuildAt` 里；用 `struct gs_TowerData { string unit; int cost; fixed range; int damage; string icon; }` + 数组，生成器按计划填表。

### P10 · 统一 UI helper

wing 的 `gf_BlueDialog(sizeX, sizeY, offsetX, offsetY, modal, relative)` 统一创建面板；后续用 `DialogLastCreated()` 加控件。比每处直接 `DialogCreate` 更容易保持风格一致。

### P11 · 相机

```galaxy
CameraApplyInfo(p, CameraInfoFromId(28), 2.0, -1, 10, true);
CameraFollowUnitGroup(p, UnitGroupFromUnit(ship), true, false);
UnitSelect(ship, p, true);
```

**对我们的意义**：开局 `CameraPan` 到防线/基地；合作模式每人看自己的区域。

### P12 · 逐玩家胜负

FarmTD 最后一波：

```galaxy
for each active player p:
    if (lives[p] > 0) GameOver(p, c_gameOverVictory, true, true);
    else GameOver(p, c_gameOverDefeat, true, true);
```

**对我们的意义**：合作模式不要只给玩家 1 结算；按活跃玩家循环。

## 4. 反模式（我们不要学）

1. **把地图 GameData 当本地测试依赖**：FarmTD/wing 的自定义单位很成熟，但本地 `-run` 不合并地图内 GameData（实测读回 45）；v1.32 起要用 `-testmod` 指向未打包 `.SC2Components` 才能本地验收，归档 `.SC2Mod` 仍无效。
2. **只写大厅 Attributes 就以为模式生效**：两图的脚本都没读 `GameAttribute`；实际选择在游戏内对话框/大厅队伍。Attributes 是展示层。
3. **所有玩家共用一个 Bank section**：FarmTD 明确按玩家 `BankLoad(name, playerId)`；合作模式必须按玩家拆。
4. **把逻辑全塞进二进制 Triggers**：automatronics 的 `MapScript.galaxy` 只有 63 行，逻辑在 GUI 触发里，文本不可读、agent 无法迭代；我们坚持生成 `.galaxy`。
5. **单文件巨型脚本**：FarmTD 4.5k 行、wing 2.6k 行，维护成本高；生成器应按模式/职责分块（常量、状态、波次、建造、UI、验收）。

## 5. 我们当前栈的缺口（按优先级）

| 缺口 | 影响 | 下一步 |
|---|---|---|
| MapInfo **v25** 不支持 | wing_arena/automatronics 这类老图无法读槽位/队伍 | 扩展解析器 v25，或用 Attributes/DocumentHeader 兜底 |
| `Attributes` XML 不可写 | 不能生成大厅模式/难度变体 | 增加 Attributes 读写 + XML 往返测试 |
| LoadingScreen/HowToPlay 未写 | 大厅观感弱 | 扩展 `DocumentHeader` 字符串写入 |
| 每玩家状态/Bank 无 | 只能单玩家 | 结构体数组 + `section = p<id>` |
| 自定义 UI 只有 1 个按钮 | 建造/升级/HUD 弱 | `gf_BlueDialog` 风格 + 排行榜 |
| 自定义 UnitData 不可本地验 | 塔型只能用现有单位 | 先做现有单位多塔型；数据编辑器延后 |
| 多人无法本地验收 | 合作模式不能按现有标准验收 | 等 Arcade 大厅/第二客户端，或只验脚本层 |

## 6. 建议的垂直切片（下一步）

**先做“本地可验收”的单人切片，再碰多人：**

1. **塔型表**：3 种现有单位（单目标/溅射/减速或对空），`struct gs_TowerData` + 数组，建造对话框按表显示；
2. **升级/卖塔**：每塔等级/花费表，卖塔返还 50%；Bank 记 `towerCount/levels`；
3. **难度/模式**：游戏内对话框（3 档），映射到 `hp_growth/enemy_scale/starting_minerals`；大厅 Attributes 作为展示层；
4. **HUD**：`BoardCreate` 显示 `wave/lives/minerals/kills`；
5. **每玩家化**：即使暂时单玩家，也把状态放进 `gs_PlayerData[17]`，为合作模式留结构；
6. **合作模式**：`PlayerGroupActive` 循环 + 每玩家生命/矿/塔；标注“本地只验脚本层，多人加入需 Arcade”。

这样第 3 步的每个功能都能用现有 `两次已进图 + Bank` 验收；大厅层（Attributes/LoadingScreen）单独用 XML/Header 往返验收，不冒充运行时验收。

## 7. 引用位置

- FarmTD：`.ref/FarmTD/FarmTD.SC2Map/scripts/main.galaxy:409, 433, 447, 491, 639, 832`
- wing_arena：`.ref/extracted/wing_arena/MapScript.galaxy:92, 161, 557, 913, 1234, 1880, 2098, 2210`
- Attributes：`.ref/FarmTD/FarmTD.SC2Map/Attributes`、`.ref/extracted/wing_arena/Attributes`
- DocumentHeader：`.ref/FarmTD/FarmTD.SC2Map/DocumentHeader`、`.ref/extracted/wing_arena/DocumentHeader`
- 自定义 GameData：`.ref/extracted/wing_arena/Base.SC2Data/GameData/UnitData.xml`、`.ref/extracted/automatronics/Base.SC2Data/GameData/*.xml`

## 8. 实施进展（2026-12-21）

第 6 节切片里的前三项已有本地运行时证据：

- **塔型表**：`gs_TowerData[3]`（PhotonCannon/SpineCrawler/PlanetaryFortress），
  `typeMask=7` 证明三型都建出来；击杀/漏怪有 `TextTagCreate` 飘字（Bank `textTags`）；
  仍是现有单位，不是自定义 UnitData。
- **升级/卖塔**：升级把最后一座替换成 PlanetaryFortress（150 矿），卖塔返还投入一半；
  `auto_upgrade_wave` / `auto_sell_wave` 用于无输入注入验收，Bank `upgrades/sold/levels`。
- **HUD**：`BoardCreate` 显示 wave/lives/minerals/kills/towers；截图
  `analysis/gui/probe_vibe_td_types_12s.png`。

难度对话框也已做：Easy/Normal/Hard 三档映射 `hp_growth`/`enemy_scale`/起始矿，
第 4 游戏秒自动按计划选择，Bank 记录 `difficulty/hpGrowth/enemyScale/startMinerals`。
仍未做：每玩家 `gs_PlayerData[17]`/每玩家 Bank、按塔型独立的伤害/射程表、
MapInfo v25、Attributes/LoadingScreen 写入。

## 9. 酒馆战棋复刻进展（2026-12-22，v1.20.0）

已把“星际酒馆”的**单人对 7 个 AI 可玩骨架**接进插件（`mode=tavern`）：

- 5 格商店 + 买/卖/刷新/升酒馆 + 7 格棋盘 + **244 个 1–6 星卡池条目**
  （21/31/42/46/41/43 + 20 特殊，现有单位组合，按星级区间抽卡）；
- **多单位卡**：一张卡最多 3 种单位 × 数量（Marine×4、Battlecruiser+Viking×2、
  Ravager×2+Zergling×3 等），战斗逐个生成；
- 准备/战斗回合循环、**100 生命**、伤害结算、Board HUD（2x31）、13 按钮对话框；
- **7 个 AI 对手**：独立 100 血量/淘汰，玩家每轮换一个存活对手，AI 之间有背景战损；
- 同卡三连：3 张同名同星卡自动合成 1 张金色卡；金色单位 **+10% 生命，每张金卡再叠 10%**，
  卖出返还双倍；三连同时给该卡永久 +10 HP（`cardUpgrades`）；
- **挂件**：最后一张卡花 3 金装 Reactor（+1 UnitA）/TechLab（+15 HP）/
  TechReactor（+1 单位 +10 HP），HUD 标 `[R]/[L]/[X]`；
- **任务**：买 3 张 +3 金、卖 3 张 +3 瓦斯；Bank `buyTask/sellTask/tasksDone`；
- **三选一升级池**：每商店随机出 3 个（+10 HP 全体/每商店 +1 金/+2 气/
  +5 生命/+3 金），点一个生效；auto 自动选；Bank `upgradeOffers/upgradePicks/
  upgradeLast/bonusHp/bonusGold`；
- **开局七选一英雄**：Raynor/Kerrigan/Artanis/Swann/Zagara/Vorazun/Alarak，
  各有被动与每商店一次的主动技；
- 三族羁绊：Terran/Swarm/Protoss，2 张一档、4 张二档，战斗时全体加生命；
  Terran 4 张每商店 +3 金、Swarm 4 张召唤 Zergling、Protoss 2/4 张召唤 1/2 个 Zealot；
- **战报飘字**：`WIN +d` / `LOSS -d` TextTag；Bank `textTags`；
- **独立排行榜**：第二个 Board（2x8，右上角）按 存活 > 血量 排序 7 AI + 玩家；
  Bank `leaderboardRows/leaderboardTop`；
- **晶体矿 + 瓦斯**：`gold` 买卡/刷新/升级，`gas` 每商店 +1、升酒馆消耗 1；
- `auto_play` 自动买卡/升本/开战/装挂件，用于无输入注入的两次进图验收；
- Bank `VibeTavern` 记录 round/gold/gas/gasSpent/tier/health/board/boardUnits/
  bought/triples/goldenPct/attachments/cardUpgrades/upgradeOffers/upgradePicks/
  upgradeLast/bonusHp/bonusGold/textTags/buyTask/sellTask/tasksDone/hero/heroPicked/
  opponent/opponentChanges/aiDefeated/aiAliveCount/aiHealth0..6/
  tribeSummons/heroSummonBonus/placement/bonds/bondBonus/combats/wins/losses。

证据：`build/ab/vibe_tavern_244_verify.json` 两次已进图，round=9, board=7,
boardUnits=28, bought=11, triples=1, goldenPct=10, attachments=3, cardUpgrades=1,
upgradeOffers=3, upgradePicks=9, upgradeLast=1, bonusHp=30, bonusGold=0,
textTags=9, leaderboardRows=7, leaderboardTop=1, tasksDone=3,
hero=1, heroPicked=1, opponentChanges=8, aiDefeated=7,
aiAliveCount=0, aiHealth=[0,0,0,0,0,0,0], tribeSummons=17, placement=1,
bonds=2, combats=9, health=100, gold=16, gas=16, gasSpent=1, tier=2,
wins=9, losses=0, status=1；截图 `analysis/gui/probe_vibe_tavern_244.png`。

仍缺：真正多人 PvP、动画/音效、自定义卡牌 UnitData。
“单一兵种作战”的神器能量/真正 10 人匹配也还没做（Boss 奇偶轮/高低级已做）。

## 10. 单一兵种作战复刻进展（2026-12-22，v1.19.0）

已接进插件的 **5v5 团队**兵种对抗骨架（`mode=single_unit`）：

- MapInfo 10 个玩家槽：P1 玩家 + P2/P5/P6/P7 四个 AI 队友 vs
  P3/P4/P8/P9/P10 五个 AI 敌人；6 个兵种选择，本局不能换；
- 玩家每 4 秒产兵，四个 AI 队友每 10 秒各产 1 个，五个 AI 敌人每 12 秒各产 1 个；
- 自动产兵、每 15 秒升级生命；三路 **6 座 Xel'Naga 哨站**按团队占领，
  提供晶体矿与瓦斯收入；收入科技 150 矿 + 5 瓦斯/最高 3 级；
- 每队 **4 座 PhotonCannon 防御塔**（800 团队耐久）保护核心（HUD 标 Artifact）；
  拆完防御塔前核心有护盾，拆完后核心 800/500 HP 才可被摧毁；
- **中立 Boss** 每 `boss_seconds`（默认 150）刷一轮：奇数轮中路 1 个
  （第一轮低级 +10，之后 1.5x HP 高级 +20），偶数轮上下路 2 个低级（各 +10）；
  双方单位优先攻击；HUD 显示 `W<wave> HP`/倒计时；
- 团队瓦斯池每 15 秒 +`5 + 占塔数×3`；击杀/占塔记胜利点，
  45 分钟后每座己方哨站 +2/秒，10000 点判胜（计划可覆盖）；
- HUD 16 行 + 8 按钮对话框；单位优先打附近敌方单位/防御塔，无目标打核心；
- Bank `VibeSingleUnit` 记录 choice/chosen/spawns/allySpawns/enemySpawns/kills/
  gas/gasEarned/winPoints/upgrades/captures/incomeLevel/towersPlayer/towersEnemy/
  defTowersA/defTowersB/towersLostA/towersLostB/playerCoreHp/enemyCoreHp/
  bossesSpawned/bossKills/bossHp/bossWave/textTags/status。

证据：`build/ab/vibe_single_unit_rotation_verify.json` 两次已进图，passed=true；
choice=1, spawns=17, allySpawns=28, enemySpawns=25, kills=6, gas=49,
gasEarned=74, winPoints=46, captures=1, defTowersB=0, towersLostB=4,
bossesSpawned=4, bossKills=3, bossHp=221, bossWave=3, textTags=9,
playerCoreHp=95, enemyCoreHp=0, status=1；截图
`analysis/gui/probe_vibe_single_unit_rotation.png`。

仍缺：真正 Battle.net 10 人匹配、神器能量、瞭望塔视野、
5 种模式/BanPick/观战。这些是 Arcade 阶段能力。

## 11. 原图拆解校正（2026-12-21）

从 Battle.net 下载缓存解包了《星际酒馆正式版》《单一兵种作战》本体，取证与方法见
`references/arcade-teardown.md`。这一节只记录**推翻旧假设**的部分，避免后续再按想象写功能：

- 星际酒馆是 **8 个玩家槽位、默认全部 `(电脑)`**，即 1 真人 + 7 AI（或 8 AI）的淘汰赛，
  不是 5v5 真人 PvP；此前“缺真正多人 PvP”的判断作废。
- 酒馆生命上限 **100**（已对齐），角色 **7 选 1**（已对齐），卡池 **244 张、1–6 星**
  （当前 244 个条目，现有单位组合），且一张卡最多 **3 种单位 × 数量**（已实现 A/B/C × 数量）。
- 酒馆金色不是“生命 ×2”，而是 **金色单位 +10% 生命/+10% 伤害，每张金色卡再叠一层**
  （生命已按每张金卡 +10% 叠加；伤害仍由原单位武器决定，未单独乘算）。
- 单一兵种作战是 **10 人 5v5**：每队 4 座防御塔保护神器，拆完才解除神器无敌；
  经济是 **高能瓦斯队伍奖金池**，瞭望塔收入随时间成长；45 分钟后按 **10000 胜利点**判胜；
  中立 Boss 每 150 秒轮换。我们当前是 **5v5、每队 4 塔 + 核心、三路 6 座团队哨站、
  中立 Boss（奇偶轮/高低级）、瓦斯池/胜利点**（v1.19.0，本地 1 真人 + 9 AI），
  真正 Battle.net 10 人匹配、神器能量仍未做。
- 因此下一阶段的优先级改为：酒馆动画/音效/自定义 UnitData；
  单一兵种 5 模式/BanPick/观战/神器能量。具体矩阵与原文证据在拆图报告里。
