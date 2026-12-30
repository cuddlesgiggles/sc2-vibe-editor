---
name: sc2-vibe-editor
description: SC2 氛围编程（vibe coding）主技能：用户用自然语言描述一张星际争霸2 大厅/街机图想要的样子，agent 生成计划、分阶段安全写入、用游戏运行时两次「已进图」+ Bank 推进验收，并根据自然语言反馈迭代。含 wave_defense 计数骨架、tower_defense 真实塔防骨架、tavern 酒馆战棋骨架（7 个 AI 对手/100 生命/七选一英雄/244 张 1–6 星多单位卡/挂件/任务/合并升级/三选一升级池/三族羁绊/晶体矿+瓦斯）与 single_unit 单一兵种作战骨架（5v5 团队/9 AI/三路 6 座团队占塔/每队 4 防御塔+核心/中立 Boss 奇偶轮/瓦斯池/胜利点）、custom_unit 自定义单位/技能（最多八份 catalog + 主模型 + 十类技能 + 每技能音效 + 技能升级 + Board 演示）、coop_commander 合作任务/指挥官（简报/目标/传讯/阶段/核心攻坚）；含 prompt→界面能力映射（HUD/Dialog/选英雄/升级池/占塔/Boss 条），plan 会写 `ui_features`。
---

# SC2 Vibe Editor（氛围编程）

## 0. 这个技能解决什么

用户说目标，不写代码：

> “做一个单人星际塔防，Char 地图，4 波，3 座防御塔，20 点生命，每 6 秒一波，
> 敌人是虫族小狗，标题叫 Char Tower Defense。”

Agent 负责把它变成：

```text
brief -> plan -> 建图/元数据/槽位/MapScript/视觉氛围 -> 两次进图 + Bank -> 迭代
```

用户只在两个门做决定：**方向对不对**、**验收过不过**；不逐行读 Galaxy/MPQ。

## 1. 固定循环

1. **plan**：`sc2_vibe_plan` / `python -m analysis.vibe_editor plan ...`
   - 输出 `mode/template/players/lobby/atmosphere/gameplay/script/acceptance/warnings`；
   - 只生成计划，不写文件；
   - 把 `warnings` 原样告诉用户（例如“没有光照资产”）。
2. **确认方向**：把计划里的 3-5 个关键点复述给用户（玩法、波数、经济、氛围、标题），
   得到“可以”再写。
3. **apply**：`sc2_vibe_apply` / `python -m analysis.vibe_editor apply plan.json out.SC2Map`
   - `new` 建图 → `MapScript.galaxy` 替换 → `atmosphere` 视觉层；
   - 同时把生成的脚本落到 `out.galaxy`，方便排查；
   - 失败不留半成品。
4. **verify**：`sc2_vibe_verify` / `python -m analysis.vibe_editor verify ...`
   - 连续 N 次（默认 2）都必须是「已进图」；左上角出现 Galaxy 编译错误红字浮层
     一律判「脚本错误」，不算进图；
   - `wave_defense`：Bank `VibeWaveDefense` 的 `wave/kills/enemies/minerals/tick` 必须推进；
   - `tower_defense`：Bank `VibeTowerDefense` 的 `wave/kills/spawned/resolved/lives/leaks/status`
     必须存在且 `spawned>0`、`resolved>=1`；
   - 只认游戏运行时像素 + Bank，不拿静态 validate 顶替。
5. **iterate**：`sc2_vibe_iterate` / `python -m analysis.vibe_editor iterate plan.json "反馈"`
   - 自然语言反馈 → 改计划字段（波数/经济/敌人强度/节奏/塔数/生命/氛围/标题）；
   - 不直接改地图；确认后再 apply 一张新图，保留旧图做对比。

## 2. 工具

### MCP

| 工具 | 用途 |
|---|---|
| `sc2_vibe_plan` | brief → 计划 |
| `sc2_vibe_apply` | 计划 → 地图 |
| `sc2_vibe_verify` | 两次进图 + Bank |
| `sc2_vibe_iterate` | 反馈 → 新计划 |
| `sc2_vibe_run` | plan + apply 一步 |
| `sc2_vibe_capabilities` | 模式/验收/边界 |

### CLI

```bash
python -m analysis.vibe_editor plan "<brief>" --out plan.json
python -m analysis.vibe_editor apply plan.json out.SC2Map --force
python -m analysis.vibe_editor verify out.SC2Map --plan plan.json --tries 2 --wait 45
python -m analysis.vibe_editor iterate plan.json "敌人更多，节奏更快，改成 12 波" --out plan2.json
```

## 3. brief 能识别什么

- 人数：`2 人` / `2 player`；塔防默认 1 人（骨架只让玩家 1 拥有塔）；
- 波数：`10 波` / `10 waves`；
- 经济：`每波给 100 矿` / `100 minerals`（塔防暂不生效，只记录）；
- 节奏：`每 3 秒一波` / `3 seconds`；
- 生命：`20 点生命` / `20 条命` / `20 lives`；
- 塔数：`3 座塔` / `3 个防御塔` / `3 towers`（1..8）；
- 塔型：`三种塔` / `多塔型` → Cannon+Spine+Fortress 轮换；单个关键词
  `光子/炮台`、`脊针/地刺`、`要塞/fortress` 可指定；
- 难度：`简单/普通/困难` / `easy/normal/hard`；映射到
  `hp_growth`、`enemy_scale`、起始矿（easy 700 / normal 500 / hard 350）；
- 血量成长：`每波血量成长 15` / `hp growth 15`（每波额外最大生命）；
- 击杀奖励：`击杀奖励 40` / `每杀 20 矿` / `bounty 40`（每杀给矿）；
- 自动补塔：`第 3 波自动补塔`（仅一次，需矿≥成本）；
- 自动升级/卖塔：`第 2 波自动升级`、`第 3 波自动卖塔`（各一次，用于运行时验收）；
- 敌人：`虫族` `小狗` `蟑螂` `刺蛇` `星灵` `叉子` `追猎` `不朽` `机枪` `劫掠` `坦克`；
- 防守单位：`不朽` → Immortal，其余默认 Marine；
- 模式：`塔防/防御塔/炮塔/造塔/建塔/漏怪/tower defense/td` → `tower_defense`；
  `星际酒馆/酒馆/自走棋/战棋/autobattler/tavern` → `tavern`；
  `单一兵种/兵种作战/single unit` → `single_unit`；
  `合作任务/合作指挥官/coop/CMRE/指挥官` → `coop_commander`；否则 `wave_defense`；
- 酒馆：`6 回合` / `40 点生命` / `准备 6 秒` / `战斗 6 秒` / `不自动`；
- 单一兵种：`机枪/小狗/叉子/蟑螂/追猎/刺蛇` 选兵种；`每 4 秒出兵`、`90 秒内`；
  `每 60 秒刷 Boss` 改 `boss_seconds`；
- 氛围：`废土/锈/残骸`、`干净/金属`、`岩石`、`夜晚/更暗`、`更亮`；
- 标题：`标题叫 XXX` 或引号里的文本。

不认识的词不报错，落到默认值并把假设写进 `warnings`。

## 4. 两个玩法骨架

### 4.1 tower_defense（真实战斗，推荐）

生成 base5 派生图 + 真实塔防 Galaxy：

- 三种静态建筑塔：`PhotonCannon`（100，需 Pylon 供电）、`SpineCrawler`（75）、
  `PlanetaryFortress`（250）；`gs_TowerData[3]` 存 unit/name/cost/power；
- 1..8 个固定 pad：前 3 个 y=60，后 5 个 y=57；PhotonCannon 的 Pylon 左移 3 格供电，
  避免与模型重叠、也不堵 y=64 的路径；其他塔型不耗电；
- 右上角对话框：3 个建造按钮 + “升级最后一座”（150 矿，替换成 PlanetaryFortress）+
  “卖掉最后一座”（返还已投入的一半）；
- 中央难度对话框：Easy / Normal / Hard 三个按钮；第 `min(4, wave_seconds-1)` 个游戏秒若未选，
  自动按计划里的 `difficulty` 选择（`TD_DIFF_AUTO_TICK`），然后隐藏；
  起始矿在难度选定后才发放，第一波默认第 6 秒，不会漏掉映射；
- 左上角 `BoardCreate` HUD：Wave / Lives / Minerals / Kills / Towers（总等级）/ Difficulty；
- 敌人归属玩家 2，脚本用 `libNtve_gf_SetAlliance(..., Enemy)` 强制敌对；
- 每 `wave_seconds` 秒刷 `wave * gv_enemyScale` 个敌人，沿 `gameplay.path` 的四个点移动；
- 每波敌人最大生命 +`gv_hpGrowth`（`UnitSetPropertyFixed(c_unitPropLifeMax/Life)`）；
  这两个全局值由难度选择写入；
- 每杀 +`kill_bounty` 矿；`auto_build_wave=N` 在第 N 波自动补一座，
  `auto_upgrade_wave=N` 在第 N 波自动升级最后一座，`auto_sell_wave=N` 在第 N 波自动卖一座
  （三个 auto 钩子用于无输入注入的运行时验收）；
- 塔自动索敌；脚本另带 `tdAcquire` 显式攻击兜底（自动索敌失效时用）；
- 漏怪进入终点半径 3 → `leaks+1`、`lives-1`、`UnitRemove`；
- 击杀显示 `+bounty`、漏怪显示 `LEAK -1` 的 TextTag 飘字；Bank 记 `textTags`；
- `lives<=0` → `status=2`（失败）；全部 `resolved` → `status=1`（胜利）；
- 每秒写 Bank：

```text
section "wave": wave, kills, leaks, spawned, resolved, lives, towers, status, tick,
                owner, aliveN, ehp, minerals, nextPad,
                upgrades, sold, levels, typeMask,
                difficulty, hpGrowth, enemyScale, startMinerals, diffPicked, textTags
```

`typeMask` 是按塔型索引的位掩码（Cannon=1, Spine=2, Fortress=4），用来验收
“三种塔都真的建出来了”。

### 4.2 wave_defense（计数骨架）

生成一张 base5 派生图 + 一段 Galaxy 脚本：

- 玩家 1 出生 3 个防守单位；
- 玩家 3 每 `wave_seconds` 秒刷 `wave * enemy_scale` 个敌人；
- 每波 `+income_per_wave` 矿，`kills/enemies` 按刷怪数推进（**没有真实战斗**）；
- 第 `waves` 波后 `status=1`（胜利）；
- 每秒写 Bank：

```text
section "wave": wave, kills, enemies, minerals, tick, status
```

### 4.3 tavern（酒馆战棋骨架，单人对 7 个 AI）

brief 含 `星际酒馆/酒馆/自走棋/战棋/autobattler/tavern` 时生成：

- 5 格商店；买/卖/刷新/升酒馆；7 格棋盘；**244 个卡池条目**、1–6 星
  （21/31/42/46/41/43 + 20 张特殊/6 星）；全部由 base5 现有单位组合而成，
  按星级区间抽卡（`gv_tierStart/gv_tierCount`），不是 244 个自定义 UnitData；
- **一张卡最多 3 种单位 × 数量**（如 Marine ×4、Battlecruiser + Viking ×2、
  Ravager ×2 + Zergling ×3）；战斗按数量逐个生成；
- 回合循环：准备 `shop_seconds` 秒 → 战斗 `combat_seconds` 秒 → 结算 → 下一回合；
- 单人对 7 个 AI（对齐原图 8 槽、1 真人 + 7 AI）：每个 AI 有独立血量/淘汰状态；
  玩家每轮换一个存活对手，AI 之间也有背景战损；当前对手按回合生成
  Marine/Marauder/Roach，玩家棋盘单位自动索敌；
- 生命值默认 100；打输按 `存活敌方数 + round/2` 扣血；生命归零失败，
  撑过 `rounds` 胜利；
- 对话框 13 个按钮：5 个购买（显示卡名/数量/费用）、刷新、升酒馆、卖最后一座、
  开战、英雄主动技、Attach（给最后一张卡装挂件，3 金）、3 个三选一升级按钮；
- **开局英雄七选一**：`Choose Hero` 对话框（Raynor/Kerrigan/Artanis/Swann/
  Zagara/Vorazun/Alarak）；5 个游戏秒内未点就按 brief 的英雄（默认 Raynor）自动选；
- **英雄被动**：Raynor 每回合 +2 金；Kerrigan 每回合回 2 生命（不超过初始值）；
  Artanis 战斗时全体 +10 HP；Swann 升酒馆省 1 金且每商店 +1 瓦斯；
  Zagara 每场战斗免费 1 个 Zergling；Vorazun 全体 +5 HP；Alarak 胜利伤害 +3；
- **英雄主动技**（每商店一次）：Raynor +3 金；Kerrigan 对当前 AI 造成 3+回合/2；
  Artanis 下场战斗 +15 HP；Swann +2 金 +1 瓦斯并刷新；Zagara 下场 +2 Zergling；
  Vorazun 对全部 AI 造成 3；Alarak 对当前 AI 造成 6+回合；
- **种族羁绊**：卡池分 Terran/Swarm/Protoss 三族；2 张同族激活一档、4 张激活二档，
  战斗时给全体玩家单位加生命（T 10/20、S 5/15、P 10/25）；金色卡按 2 张计数；
  Terran 4 张每商店 +3 金；Swarm 4 张召唤 Zergling；Protoss 2/4 张召唤 1/2 个 Zealot；
- **同卡三连**：棋盘上凑齐 3 张同名卡自动合成 1 张金色卡（占 1 格）；金色卡单位
  获得 **+10% 生命，每有 1 张金色卡再叠 10%**，HUD 卡名后标 `*`，卖出返还双倍费用；
  Bank 记 `triples/goldenPct`；三连同时给该卡永久 +10 HP（`cardUpgrades`）；
  `auto_play=1` 的第 2–4 轮把 0 号商店位固定成棋盘第一张卡，保证演示局能出三连；
- **挂件**：`Attach` 花 3 金给最后一张卡装一种挂件（HUD 标记 `[R]/[L]/[X]`）：
  Reactor 战斗多 1 个 UnitA、TechLab 全体 +15 HP、TechReactor 多 1 个 +10 HP；
- **任务**：买 3 张卡奖励 +3 金，卖 3 张卡奖励 +3 瓦斯；HUD `Bx/3 Sx/3 Dx`，
  Bank 记 `buyTask/sellTask/tasksDone`；
- **三选一升级池**：每回合商店从 5 种升级里随机出 3 个（`HP +10` 全体永久 +10 HP、
  `Gold +1` 每商店多 1 金、`Gas +2` 立即 +2 气、`Heal +5` 立即回 5 生命、
  `Gold +3` 立即 +3 金）；玩家点一个，`auto_play=1` 时自动选；HUD 第 31 行显示
  `picked / 次数 (+HP +金)`，Bank 记 `upgradeOffers/upgradePicks/upgradeLast/
  bonusHp/bonusGold`；
- **战报飘字**：结算时 `TextTagCreate` 在战场中心显示 `WIN +伤害` /
  `LOSS -伤害`，Bank 记 `textTags`；
- **独立排行榜**：第二个 Board（2x8）在右上角，按 存活 > 血量 排序 7 个 AI，
  末行显示玩家；Bank 记 `leaderboardRows/leaderboardTop`；
- **双资源**：晶体矿（`gold`，买卡/刷新/升级）+ 瓦斯（`gas`，升酒馆每次 1）；
  每商店 +1 瓦斯，Swann 额外 +1；
- `auto_play=1` 时无人点击也会自动买卡/升酒馆/开战，用于本地运行时验收；
- Bank `VibeTavern` 的 `game` section：

```text
round, gold, gas, gasSpent, tier, health, board, boardUnits, bought, triples,
goldenPct, attachments, cardUpgrades, upgradeOffers, upgradePicks, upgradeLast,
bonusHp, bonusGold, textTags, leaderboardRows, leaderboardTop,
buyTask, sellTask, tasksDone, hero,
heroPicked, opponent, opponentChanges, aiDefeated, aiAliveCount, aiHealth0..6,
tribeSummons, heroSummonBonus, placement, bonds, bondBonus, wins, losses,
combats, damageTaken, lastPlayerAlive, lastAiAlive, autoActions, surrendered,
status, tick, phase, seed, shop0..shop4
```

- 当前是**玩法骨架**：没有动画/自定义音频资产（已有基础事件音效）与真正多人 PvP；
  自定义 UnitData 已可经运行时 mod 目录本地验收（v1.32）。

### 4.4 single_unit（单一兵种作战骨架，5v5 团队）

brief 含 `单一兵种/兵种作战/single unit` 时生成：

- **5v5 团队**：P1 玩家 + P2/P5/P6/P7 四个 AI 队友 vs P3/P4/P8/P9/P10 五个 AI 敌人；
  MapInfo 写成 **10 个玩家槽**（本地仍是 1 真人 + 9 AI 脚本，不是 Battle.net 匹配）；
- 开局从 6 个兵种里选一个（Marine/Zergling/Zealot/Roach/Stalker/Hydralisk），
  本局不能换；第 2 个游戏秒未选就按计划 `unit` 自动选；AI 队友用同一兵种；
- 玩家每 `spawn_seconds` 秒产兵；四个 AI 队友每 `ally_spawn_seconds` 秒各产 1 个，
  五个 AI 敌人每 `enemy_spawn_seconds` 秒各产 1 个；
- 单位优先攻击附近敌方单位/防御塔，没有目标才攻击敌方核心；
- 三路 **6 座 `XelNagaTower` 哨站**（44/84 × 40/64/88）：**团队单位**靠近且敌方单位
  不在时占领（10 点/秒，满 100 易主）；被占哨站每秒产 `1 + incomeLevel` 矿；
- 每队 **4 座 PhotonCannon 防御塔**（800 团队耐久）保护核心（HUD 标 Artifact）；
  玩家团队单位靠近敌方基地会拆塔，拆完之前核心有护盾（HUD 显示 800/500，不承伤）；
- **中立 Boss**：每 `boss_seconds`（默认 150）刷一轮；奇数轮中路 1 个
  （第一轮低级 +10，之后 1.5x HP 高级 +20），偶数轮上下路 2 个低级（各 +10）；
  双方单位优先攻击；HUD 显示 `W<wave> HP` 或下次倒计时/击杀数；
- 团队经济：晶体矿 + 瓦斯；每 15 秒 +`5 + 占塔数×3` 瓦斯；
  升级生命 100 矿 + 5 瓦斯，收入科技 150 矿 + 5 瓦斯（`incomeLevel` 1→3）；
- 击杀/占塔记 `winPoints`；`win_seconds`（默认 2700）后每座己方哨站
  +2 胜利点/秒，达到 `win_points`（默认 10000）判胜；
- HUD 17 行：Unit/Team A Artifact/Team B Artifact/Minerals/Gas/Win Pts/Upgrades/
  Spawns P-A-E/Kills/Time/Def Towers/Sites/Income/Tech/Gas/s/Boss/Artifact E/C；
- 第二个 Board（2x11，右上角）表头 Player/Kills，按每玩家击杀降序；
  击杀归属用 `EventUnitDamageSourcePlayer()`，Boss 击杀也计入，标签 A1..A5/B1..B5；
- 对话框：先弹 5 模式选择（标准/闪击/经济/攻城/Boss 狂潮），模式确定后固定 Ban 3 个兵种
  （按钮显示 `BANNED`），再从剩余兵种选一个；之后是 Upgrade - 100 + Income Tech - 150，
  Upgrade 右侧 104 宽 `Give Up`（先弹 Yes/No 确认框），底部 3 个 104 宽神器按钮
  `Heal`/`Boost`/`Bolt`（各耗 30 能量）；
- Bank `VibeSingleUnit` 的 `game` section：

```text
mode, modePicked, bans, banned0..5, choice, chosen, spawns, allySpawns,
enemySpawns, kills, minerals, gas, gasIncome, gasEarned, winPoints, upgrades,
captures, incomeLevel, towerIncome, towersPlayer, towersEnemy, defTowersA,
defTowersB, towersLostA, towersLostB, towerHpA, towerHpB, towerProgress0..5,
playerCoreHp, enemyCoreHp, bossesSpawned, bossKills, bossHp, bossWave,
bossSpawnX, bossSpawnY,
artifactEnergy, artifactCasts, artifactHeals, artifactBoosts, artifactBolts,
artifactLast, leaderboardRows, leaderboardTop, textTags, surrendered, status, tick
```

- 当前是 **5v5 团队骨架**：地图 10 槽、1 真人 + 9 AI；5 模式 + Ban 3 兵种 +
  Boss 神器能量三技能已做；原图的真正 10 人匹配、观战还没做，是下一阶段。

### 4.5 界面交互映射（prompt_map）

- 机器可读表：`analysis/prompt_map.py`（`UI_FEATURES`）。
- MCP `sc2_vibe_capabilities` 返回整张 `ui_prompt_map`；
  `sc2_vibe_plan` 把 brief 命中的条目写进 `plan.ui_features`，`iterate` 也会合并新命中。
- 每条含 `id/title/modes/cues/implemented/how/acceptance`；未实现的界面能力
  （观战）明确标 `implemented: false`，不要假装修好。
- 典型映射：`HUD/面板`→`hud_board`、`三选一/升级池`→`upgrade_pool`、
  `选英雄/七选一`→`hero_select`、`占塔/瞭望塔`→`watchtower_capture`、
  `Boss/血条`→`boss_hud`、`难度/简单/普通/困难`→`difficulty_select`、
  `5 模式/闪击/经济/攻城`→`mode_select`、`Ban/禁用`→`banpick`、
  `神器/ArtifactCast/Heal/Boost/Bolt`→`artifact_energy`、`投降/认输`→`surrender`、
  `排行榜/名次`→`tavern_leaderboard`（酒馆）/`leaderboard`（单兵）、
  `音效/声音/SFX`→`sfx`。
- 界面配方与坑（按钮高度 ≥30、Board 行数、auto 必须自己选、Bank 才是验收通道）
  见 `references/ui-patterns.md`。

### 4.6 自定义 UnitData（本地可运行时验收）

- brief 显式写 `UnitData`/`单位数据` + `生命/血量/LifeMax N` 时，计划生成
  `plan.gamedata.operations`：`xml_set` 写 `CUnit` 的 `LifeMax/LifeStart`，
  `add` 写 `Base.SC2Data\GameData.xml` 登记 `GameData/UnitData.xml`。
- `apply` 在 atmosphere 之后追加 `gamedata:N` 阶段，输出
  `validation.unit_data=ok`、`gamedata_operations=N`，块偏移不变。
  同一组操作还会生成 `gamedata_mod:N`：以 `mod/runtime_mod/AgentVibeBase.SC2Mod`
  为模板，解包到 `I:\StarCraft II\Mods\AgentVibe_<map>.SC2Components`。
- `verify` 自动设置 `SC2_TEST_MOD`，由客户端 `-testmod` 加载该目录；
  单兵脚本的 Bank `unitBaseLife` 可断言 `120`（两轮 passed 已实测）。
  `.SC2Mod` 归档、`file:` 依赖、地图内 GameData 在 `-run` 下仍不合并；
  **必须用未打包 `.SC2Components` 目录**。
- 只允许 UnitData/AbilData/GameData.xml 三个成员；其他 GameData 目录不在白名单。
- MCP `sc2_vibe_plan`/`sc2_vibe_run` 可直接传 `gamedata` object；
  `plan_from_brief(gamedata=...)` 显式值覆盖 brief 自动生成。
- Arcade/Battle.net 发布继续使用地图内 GameData；两条产物内容一致。

### 4.7 自定义单位/技能（custom_unit）

- brief 含 `自定义单位`/`新单位`/`单位设计`/`雷兽身上挂载` 时走 `custom_unit`：
  `analysis/custom_unit_editor.spec_from_brief` 归一化 id/parent/model/life/speed/
  attach_model/skills/sound；`plan_from_brief(custom_unit=...)` 也可显式传入。
- 生成六份 catalog：UnitData、AbilData、EffectData、ButtonData、ActorData、
  SoundData（仅 brief 含音效时）；apply 走
  `mapscript:custom_unit + gamedata:N + gamedata_mod:N`，地图内给
  Arcade 发布，`Mods/AgentVibe_<map>.SC2Components` 给本地 `-testmod`。
- 演示脚本自动创建单位 + 20000 HP 靶子，每 N 秒施放；Board 显示
  Casts/Target HP/Unit HP/Mount/Sound，Bank `VibeCustomUnit` 的
  `spawned/casts/targetHp0/targetHp/unitLife/mount/soundCalls` 是验收通道。
- 已验证：`AgentVoidBeast`（Ultralisk 主模型、1500 HP、Prism Beam 80 伤害）
  两轮 `passed=true`；`c_unitPropCurrent` 才是当前 HP（`false` 是最大值）。
- 模型：主模型替换已验证；`attach_model` 默认用 **真 ActorData**：
  `CActorModel parent=ModelAddition` + `Host Subject="_Unit"` +
  `HostSiteOps Ops="SOpAttachOverhead"` + `On Terms="UnitBirth.<unit>" Send="Create"`，
  截图（`probe_vibe_actor_mount.png`）可见第二层模型叠在宿主身上。
  `mount_mode="rider"` 保留为同位置生成、每 tick 跟随的回退。
  旧写法 `Create ... ::Host/::Creator` 会报 `Content ModelLink(...) Failure to initialize`，
  不要再用。
- **模型来源边界（2026-12-25 用户确认）**：只做“现有 SC2/CMRE 模型 + 挂载 + 缩放”
  和“用户自备 `.m3`”。全新网格由用户自己找/生成；用户给 `.m3` 后我们用
  `import-asset` 放到 `Assets\Models\<name>.m3`（可带 `.dds` portrait/icon），
  再把 `custom_unit.model_path` 指过去并做两次进图+Bank 验收。
  不在插件里做文本→网格、网格→`.m3`、骨骼/动画制作。
- 自定义音效：brief 含“音效/声音/音频”时生成 `CSound` + 合成 WAV；
  WAV 只进 mod 的 `Assets\Sounds\`，不进地图容器（base5 BET 偏移 15 位，
  过 32KB 会 `BET 字段超宽`）。`soundCalls>=1` 且两轮无 ScriptError
  即证明 SoundData 被 `-testmod` 加载；Arcade 需配套 mod 依赖。
- 命令卡：CUnit 加 `CardLayouts index="0"`，首页放通用
  `Move/Stop/Attack/Hold/Patrol` + 自定义 `CButton`（`AbilCmd=...,Execute`，
  1–4 个技能在 Row1 Col1/2/3 + Row2 Col0，Q/W/E/R）；
  开局 `UnitSelect(gv_hero, CU_PLAYER, true)` 选中。技能带命名冷却
  `CooldownArray Link=...CD`，1 秒采样 `UnitAbilityGetCooldown`，Bank
  `abilityCooldownMax` 验收（实测 4）。图标要用 base 依赖里真实存在的
  `btn-ability-protoss-prismaticbeam-color.dds`，不存在的路径会显示黑块。
- **坑**：`gamedata` 文本在 plan 阶段固化；改 XML 生成器后必须重新 `plan`，
  只重跑 apply 会继续写旧 XML。
- **多技能十类效果（v1.42/1.43/1.45/1.48）**：spec 用 `skills: [1..4]`（旧 `ability`
  兼容为第一个技能），`type` 支持：
  - `damage`：CAbilEffectTarget + CEffectDamage（单体）
  - `aoe`：CEffectEnumArea（`ImpactLocation=TargetUnit`）+ CEffectDamage
  - `summon`：CEffectCreateUnit（`WhichLocation=TargetUnit`，1..N 个
    `Create`，`SpawnUnit`/`SpawnRange`）
  - `heal`：CAbilEffectInstant + CEffectModifyUnit（`VitalArray Life
    Change` + `ImpactUnit Source`），英雄以 60% 生命开局
  - `slow`/`stun`：BehaviorData 的 `CBehaviorBuff`（slow 用
    `Modification MoveSpeedMultiplier="0.5"`；stun 用
    `StateFlags index="Stun"`）+ `CEffectApplyBehavior`，由
    CAbilEffectTarget 以单位目标施加；脚本 1 秒
    `UnitBehaviorCount(target, buff)` 采样，sticky 写 Bank
    `slowed/stunned`
  - `shield`：`CBehaviorBuff` 的 `VitalMaxArray index="Shields"` +
    `VitalMaxIncreaseAffectsCurrentArray=1`（字段 `shield`，默认 200）
  - `haste`：`CBehaviorBuff` 的 `Modification AttackSpeedMultiplier`
    （字段 `multiplier`，默认 1.5）
  - `lifesteal`：`VitalDamageLeechArray index="Life"`（Spell 30% 转生命）；
    英雄 60% 生命开局，`healGain` 增长证明真的吸到血
  - `dot`：`CBehaviorBuff` 的 `Period=1` + `PeriodicEffect`，周期性
    `CEffectDamage` 每秒结算；`duration` 控制时长，Bank `dotted/dotTicks`
    增长、目标 HP 每秒下降
  这三类都是自身增益：`CAbilEffectInstant +
  CEffectApplyBehavior(WhichUnit=Caster)`；脚本采样英雄护盾属性与
  `UnitBehaviorCount`，Board 2x15 第 15 行 `Buffs` 显示
  `shielded/hasted/leeched`；Bank 增加
  `shielded/hasted/leeched/shields/shieldsMax`。每个技能还可带独立
  `sound`：多个 `CSound` + 多个 WAV，脚本 `gv_skillSound[4]` 按技能播放，
  Bank `skill0..3Sound` 分别计数
  脚本用 `gv_skillAbil/Type/Casts/Cd[4]`，按各自冷却自动施放；
  召唤数用 `TriggerAddEventUnitCreated` + `EventUnitCreatedUnit()` 统计。
  Bank 新增 `totalCasts/skillCount/skill0Casts..3/skill0CdMax..3/
  summoned/healGain/slowed/stunned/heroLifeStart`；四技能示例两轮
  `build/ab/custom_kit_verify2.out` passed（casts 54、summoned 8、
  healGain 720），控制单位两轮 `build/ab/custom_ctrl_verify.out`
  passed（slowed 1、stunned 1），截图
  `analysis/gui/probe_custom_kit.png` / `probe_custom_ctrl.png`。增益单位
  两轮 `build/ab/custom_buff_verify.out` passed（shielded 1、hasted 1、
  leeched 1、healGain 536、shields 300），截图
  `analysis/gui/probe_custom_buff.png`。
- **brief 自动设计（v1.47.0）**：不传 `custom_unit` 对象时按描述中出现
  顺序识别最多 4 个技能意图（九类去重）排 Q/W/E/R；`挂载/背着/驮着/
  驼着/头顶/身上 X` 自动选 X 作挂载模型。纯 brief 四技能单位两轮
  `build/ab/custom_design_verify.out` passed（damage/aoe/slow/stun、
  casts 59、slowed 1、stunned 1），截图
  `analysis/gui/probe_custom_design.png`。
- **坑**：多个技能的冷却相同时，若都在同一 tick 自动施放，
  `c_orderQueueReplace` 会让后一个顶掉前一个（实测只剩最后一个技能，
  targetHp 不动）。脚本必须把初始冷却按序号错开：
  `gv_skillCd[i] = i` 秒。
- **弹道视觉（v1.49.0）**：skill 加 `visual: "missile"`（或 brief 写
  导弹/飞弹/弹道/投射物）后，damage/aoe/dot 改为 `CEffectLaunchMissile`
  （`AmmoUnit=CycloneMissile`、`Movers=CycloneMissileLeft`、
  `ImpactEffect` 接原效果）。脚本把弹体单独计入 `gv_missiles`，Board
  Summoned 行显示 `summoned/missiles`，Bank `missiles`。两轮
  `build/ab/custom_missile_verify.out` passed（missiles 15、targetHp
  18522），截图 `analysis/gui/probe_custom_missile.png`。
- **自然语言覆盖（v1.50.0）**：没写“单位”也能认
  `来一个雷兽`/`给我设计一个不朽者`/`来个飞蛇`，判定要求“创建动词 +
  具体单位名”相邻，避免抢“做一个单一兵种，机枪”/塔防 brief；
  `20 秒后伤害增加 200`/`冷却减少 2 秒`/`生命增加 500` 不写“升级”也
  生成 CUpgrade；技能意图按逗号/分号切从句，升级句不再污染识别。
  富 brief 两轮 `build/ab/custom_rich_verify.json` passed：雷兽挂虚空舰、
  导弹 damage+aoe、减速、20 秒 +200 伤害、三技能独立音效；Bank
  skillCount 3、missiles 30、slowed 1、skill0..2Sound 15、upgraded 1、
  postUpgradeDamage 6513；截图 `analysis/gui/probe_custom_rich.png`。
- **坑**：自身增益判断别写 `gv_skillType[i] >= 6`——dot 的 type=9 会被
  误判成自身技能，下无目标命令后技能永不进冷却（`cdMax=0`）。用显式
  `6..8` 范围。
- **坑**：点目标技能（`OrderTargetingPoint`）在本工程会被静默拒绝
  （技能不进冷却、cdMax=0）；AoE/召唤必须用单位目标
  （`ImpactLocation/WhichLocation=TargetUnit` + `OrderTargetingUnit`）。
- **技能升级（v1.46.0）**：spec 可加 `upgrade`（`id/name/damage_bonus/
  cooldown_delta/life_bonus/armor_bonus/at_seconds`，brief 含“升级/精通/
  觉醒”也会识别）；生成 `UpgradeData.xml` 的 `CUpgrade` 四条 EffectArray：
  伤害 `Effect,<id>Damage,Amount`；冷却 `Operation="Subtract"
  Abil,<id>,Cost[0].Cooldown.TimeUse`；生命 `Unit,<id>,LifeMax`；护甲
  `Unit,<id>,LifeArmorLevel`。到 `at_seconds` 调
  `TechTreeUpgradeAddLevel(player, upgrade, 1)` 一次性生效（已验：伤害
  100→200、冷却 5→2 秒、生命上限 1800→2300；护甲 Bank 无属性可读，只做
  结构断言）。锁存 `gv_upgraded`，中央 `SYSTEM UPGRADE` 弹窗 6 秒 +
  `UPGRADE ONLINE` TextTag，Board 2x16 第 14 行 `Upgrade 1 +<累计伤害>`、
  第 16 行 `UpgStats <生命上限>/<升级后冷却>`；Bank
  `upgraded/upgradeTick/hpAtUpgrade/postUpgradeDamage/lifeMaxBefore/
  lifeMaxAfter/cooldownBefore/cooldownAfter`。全属性升级两轮
  `build/ab/custom_stats_verify.out` passed（lifeMax 1800→2300、
  cooldown 4→1、postUpgradeDamage 2396），截图
  `analysis/gui/probe_custom_stats.png`。
- **坑**：Galaxy 的 dialog 句柄要声明成 `int`；写 `dialog gv_x;` 会在
  MainScript.galaxy 报语法错误。弹窗要放文字就别设标题，否则标题栏与
  label 重叠（用 520x64 无标题 + 单行 label 已验证）。

### 4.8 合作任务/指挥官（coop_commander）

- brief 含 `合作任务`/`合作指挥官`/`coop`/`CMRE`/`指挥官` 时走
  `analysis/coop_commander_editor.py`。任务是湮灭快车：
  **全屏选择指挥官**（3 tiles + 详情 + 内嵌难度 + DEPLOY，10 秒自动）
  → 简报（主目标/奖励/Deploy，8 秒自动）→ 第 1 阶段拦截 2 辆火车
  （2 辆逃脱失败）→ 第 2 阶段 Amon 核心暴露（HP 5000）+ Hybrid Boss
  → 核心归零胜利。
- 三个指挥官各有独立 caster（`AgentCoopCasterMengsk/Stetmann/Tychus`，
  parent `CoopGlobalCaster`，Sight 1000）和 4 个技能（共 12 个
  Abil/Effect/Button，id 带指挥官前缀）：

  | 指挥官 | 资源（起始/上限/回复） | Q / W / E / R |
  |---|---|---|
  | Mengsk | Imperial Mandate 50/100/2 | 炮击 25 / 虫群空投 50 / 核弹 80 / Bunker 30 |
  | Stetmann | Egonergy 40/100/2 | Gary Orb 20 / 机械空投 40 / 过载 70 / Mecha Bunker 30 |
  | Tychus | Gear 40/100/3 | 破片手雷 20 / 亡命徒集结 40 / 轨道轰炸 70 / 炮塔 30 |

  每个技能 `Cost.Charge` 2 格 + 命名冷却；第 4 槽投
  Bunker/Mecha Bunker/MissileTurret。
- **数据驱动成长（v1.51.0）**：brief 含 `等级/成长/精通/威望/天赋/
  progression` 时，`gamedata:8` 额外生成 `UpgradeData.xml`（33 个
  CUpgrade）和 `UserData.xml`（`AgentCommanders` / `AgentCommanderPerks` /
  `AgentCommanderMasteries` / `AgentCommanderPrestiges`）。脚本不写死
  指挥官名：`ccProgCommander` 按 Index 找实例，Perk 按 Level、精通按
  Track、威望按 Index 匹配后 `TechTreeUpgradeAddLevel`。默认 15 级、
  Perk 3/6/9/12/15、精通三条各 3 点、威望 1/2/3 =
  +200 伤害 / -3 秒冷却 / +50 资源上限。Bank 除脚本计数外，还用
  `TechTreeUpgradeCount` 写 `levelUpgradeActual/mastery*Actual` 回读真实
  升级等级；两轮 `build/ab/coop_progression_verify.json` passed
  （Level 15、actual 15、Perks 5、Mastery 9、Prestige 2），截图
  `analysis/gui/probe_coop_progression.png`。旧 brief 保持 0 不漂移。
- **互操作/搜索（v1.53.0）**：读端支持 StormLib 加密 `(listfile)`（FILE_KEY/KEY_V2）；
  `validate --allow-header-md5-mismatch` 识别外部重打包；`trigger-search` 支持字面量/正则；
  `verify` 新增 `bank_fresh_each_load`。
- **运行时模板 + 语义 diff（v1.53.0）**：custom_unit 默认模板改为 `runtime`
  （`mod/coop_melee_exp.SC2Map`）；base5 补 `GameData.xml` 会触发旧 catalog
  `e_fileCorrupt: AbilData`。`diff --semantic` 输出对象/字段级变化；
  `verify` 对“窗口不在前台”自动重试；replace 放不下时只 grow_tail，不再紧凑重排。
- **HET/BET 精确重建（v1.52.0）**：新增/删除成员时不再只写经典哈希表，
  按 SC2Diff 语义重建 HET/BET/经典哈希/块表：HET 只存名字哈希高 8 位
  （0x00 空槽），BET 低 56 位复核，不匹配继续探测。干净 v4 图重建结果与
  原表逐字节相同；add/delete 两轮进图通过
  `build/ab/het_rebuild_verify.json`。所有既有块 offset 仍不动。
- **apply 事务化 / Galaxy 预检 / 资产 recipe**：`apply` 支持 `dry_run`、
  覆盖前 `.bak-<token>`、`rollback`；`sc2_editor galaxy-preflight` 可接外部
  GalaxyScriptCompiler（`--offline --verify-compile --json`）；
  `custom_unit` 支持 `model_path/portrait/icon/scale` -> `CModel` +
  `CActorUnit` 的 `Model/PortraitModel/UnitIcon`/`ScaleMin-Max`；
  `sc2_editor map-preview <map> <out.png>` 输出俯视 PNG。

- **顶栏是原生 CoopUI**：地图依赖先移除 Liberty 再加
  `bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod`；
  `ccOpenNativeTopBar` 用 `DialogControlHookupStandard(...,
  "UIContainer/FullscreenUpperContainer")` + Terran 模板
  （`TerranCasterPanelTemplate` + `TerranGlobalCommandPanelTemplate`）；
  对 `TerranCommandCutscene` 先
  `libNtve_gf_SetDialogItemCutscene(..., "Cutscenes\\UI_TerranCastingPanel
  .SC2Cutscene", ...)` 挂官方过场，再 `FourButtons`/`SetTime(0)`/`Play`/
  `GoToBookmark("LoopStart")`；`AbilityArrow01..04` 用
  `DialogControlSetPositionRelative` 贴到按钮下方。把当前指挥官的
  caster（`ccSpawnCaster` 按选择结果生成）用
  `libNtve_gf_SetDialogItemUnitGroup` 绑到命令卡。按钮来自 CUnit
  `CardLayouts` Row0 Col0/1/2/3（Q/W/E/R），每个技能 `Cost.Charge` 2 格，
  按钮右下角显示剩余充能；脚本用
  `UnitAbilityChargeInfo(..., c_unitAbilChargeCountLeft)` 判空。
  Zerg 换 `ZergCasterPanelTemplate`/`ZergGlobalCommandPanelTemplate` +
  `UI_ZergCastingPanel` 过场（Stetmann）；自动选人/难度用
  `@@DEFAULT_COMMANDER@@`/`@@DEFAULT_DIFFICULTY@@` 从 plan 注入。
- **全屏选择界面**：`DialogCreate` + `DialogSetFullscreen` +
  全屏背景 image（`DialogControlCreate` + `DialogControlSetFullDialog` +
  `libNtve_gf_SetDialogItemImage`）；3 个 tile 用
  `libNtve_gf_CreateDialogItemImage` 放头像、按钮放名字（选中态
  `> X <`），下方详情/技能组 label、难度三按钮、DEPLOY。
  选择结果决定 caster 变体、顶栏技能组、资源名/上限/回复。
- **按钮参数坑**：`libNtve_gf_CreateDialogItemButton(dialog,w,h,anchor,
  x,y,tooltip,buttonText,hoverImage)` —— **tooltip 在前、按钮名在后**。
  写反时按钮上显示 tooltip 文本（实测 “Lock in commande...”）。
- **InitGlobals 坑**：本图实测把全局数组赋值写在 `InitGlobals` 里运行时
  不生效（Bank `kitProbe` 读到 0）；把 12 个技能的字符串/费用/冷却表
  放到 `InitMap` 开头后 `kitProbe=25`。别把 kit 表放 InitGlobals。
- 界面：Board 2x20 目标 HUD（18–20 行是 Level/Perks/Mastery/Prestige）；底部 `TRANSMISSION` Dialog + label，
  `ccNarrate` 显示 8 秒。
- Bank `VibeCoopCommander`：`mission/phase/trainsSpawned/trainsDestroyed/
  trainsEscaped/fastSpawned/fastDestroyed/fastEscaped/bonusDone/narrativeStep/
  commander/difficulty/caster/mandate/mandateSpent/resourceMax/resourceRegen/
  selectScreen/selectDismissed/kitSlots/kitProbe/bossSpawned/
  calldownCasts/strikeCasts/summonCasts/nukeCasts/bunkerCasts/
  progression/commanderLevel/levelUpgradeActual/perksApplied/
  masteryPoints/masteryDamageActual/prestigeActive/prestigeChoice/
  enemyCoreHp/status`。
- 真机两轮：Mengsk `build/ab/coop_kits_verify3.out`（tick 80、2/2 火车、
  phase 2、bossSpawned 1、strikeCasts 5、mandateSpent 125、全检查通过）；
  Stetmann `build/ab/coop_kits_zerg_verify.out`（commander 2）；
  Tychus `build/ab/coop_kits_tychus_verify.out`（commander 3）。截图
  `analysis/gui/probe_coop_kits.png`、
  `probe_coop_kits_zerg_select.png`、`probe_coop_kits_tychus.png`。
- 已知遗留：StarCoop 合并有橙色 catalog 告警（不影响进图）、按钮左上角是
  热键对 `Q/Z`/`W/X`/`E/C`/`R/V`，充能数在右下角、手动点击未自动验收。
- 大脚本会推高块偏移；v1.37 的 `_build_bet` 在写表前加宽 offset 位宽，
  不再报 `BET 字段超宽`。

### 关键 Galaxy 约束（踩过坑）

- **所有局部变量声明必须放在函数最前面**。`int i;` 写在 `if` 里面会编译报错
  “解析函数行出错”。
- **函数必须先定义后调用**（单遍解析，没有前向声明）。`tdTick` 调用后面才定义的
  `tdBuildAt()` 会报 `MapScript.galaxy (198), 解析函数行出错`。
- **`UnitCreate` 签名是 `(count, type, flags, player, point, facing)`**：第 1 位是数量，
  第 4 位才是玩家。写反会静默造出 N 个归玩家 1 的单位（2026-12-21 实际踩过：
  `UnitCreate(2, "Zergling", ..., 1, ...)` 得到 2 只玩家的狗，`kills` 永远 0）。
- 玩家 2 未激活时 `UnitCreate(2, ...)` 可能落到中立 16；`SetAlliance` 后才可交战。
  仍不攻击时，`UnitIssueOrder(t, OrderTargetingUnit(AbilityCommand("attack", 0), e), ...)`
  是可靠兜底。
- Bank 跨局持久化是唯一可靠通道；`BankLoad` → `BankValueSetFromInt` → `BankSave`。
- 周期触发：`TriggerCreate("vdTick")` + `TriggerAddEventTimePeriodic(..., 1.0, c_timeGame)`。

- **原创指挥官（v1.61）**：`vibe_editor.plan_from_brief(..., custom_commander=spec)`（MCP
  `sc2_vibe_plan` 也支持）可生成第 4 名指挥官：name/resource/units(3)/abilities(4，
  damage|spawn)/portrait/color/blurb；脚本已数组化支持 4 名，选择界面 4 tile，
  CUnit/Abil/Effect/Button/UserData 同步生成；默认 `runtime` 模板。实测 Vesper — 星海余烬
  两轮进图+Bank `passed=true`（`references/coop-commander-vesper.md`）。

### 4.9 触发器图节点增删（trigger-plan，v1.54.0）

- 入口：`python analysis/editor_agent.py trigger-plan <图> <plan.json> <输出>
  --regenerate --function-map <map.json> --library-map <lib.json>`。
- 支持 `add_call` / `add_parameter` / `add_ref`（kind=Condition/Action/Event）/
  `remove_ref` / `remove_call` / `add_function` / `remove_function`；`--regenerate`
  与 XML 编辑在同一次原子写入里重生成 `MapScript.galaxy`。
- 引用本图自定义函数时 `add_call` 只写 `function_id`、不写 `library`（引用不存在的本地
  `FunctionDef` 会被拒绝）；外部触发器库用 `--function-map` 映射 `Library:Id -> Galaxy 函数名`，
  `--library-map` 映射 `library -> {init, include}`。
- 条件必须是 bool：本图 `add_function return_type=bool` + `Return`，或 Ntve 的 bool 原生函数。
- 真机验收模板：`build/ab/trigger_nodes_2026-12-25/`。`vibe verify --plan <acceptance>`
  新增 `trigger_graph` 模式：加节点图 `passed=true`、两次“已进图”、
  `bank_fresh_each_load=[true,true]`、`triggerAction=1 / triggerToken=20261225 /
  triggerMarker=1`；删节点图 `passed=true`、`triggerMarker=1` 且 `triggerAction` 为空。
  库里的 `AgentProbeInit` 在 `InitLibs` 先清空动作键，所以键存在=本轮动作真执行，
  键不存在=动作已删。

### 4.10 地形二进制编辑（terrain-plan，v1.55.0）

- 入口：`python analysis/editor_agent.py terrain-plan <图> <plan.json> <输出>`；
  回读用 `terrain-info` / `terrain-vertex <x> <y>` / `terrain-cell <x> <y>`。
- 支持操作：`set-height`、`raise-area`、`set-flags`、`set-flags-area`、
  `set-texture-name`、`set-texture`、`set-cliff`、`patch-raw`
  （`t3VertCol`/`t3Water`/`t3HardTile`/`t3FluffDoodad` 同长度补丁，默认拒绝改头）。
  一次计划可同时改
  `t3Terrain.xml` + `t3HeightMap` + `t3SyncHeightMap` + `t3CellFlags` +
  `t3TextureMasks` + `t3SyncTextureInfo` + `t3SyncCliffLevel`，走同一次原子写入。
- 高度是**量化值**：本机 runtime 模板 `quantizeScale=0.0001525902`、
  `quantizeBias=1.0`、`scaleZ=1.0`，可表示上限约 9.0；写 12.0 会报
  `heightRaw 超出 uint16`。顶点高度是 render+sync 双写，`raise-area` 方便做平台。
- 纹理：`set-texture-name` 同时改 XML `textureList` 与 RTXT 名字表；
  `set-texture` 的 `weights` 是 8 个 0..15，`texture` 是同步纹理索引。
  本机 Char 图用 `CharDirtLight` + `CharDirt` 验证过。
- 悬崖：`set-cliff` 写 `cliffCellList` 的 `cc i/f/cid/cvar` 和 CLIF 2x2 格；
  运行时 `CliffLevel` 是派生值：未编辑=1，`cliffLevel=6` 编辑后=2。
- 验收模式：`vibe verify` 的 `terrain` 模式，acceptance 用
  `section=terrain` + `min_ground/max_ground/expect_cliff/expect_texture`。
  `ground` 是 `WorldHeight(c_heightMapGround,p)*256`；`PointGetHeight` 在本机
  返回 0，不要拿它当地面高度。
- 边界：`t3CellFlags` 0/1/2/3/4/8/128/255 可精确写回，但
  `PathingType/PointPathingPassable` 都不变，**不要承诺改寻路**；寻路可能还需要
  painted pathing 层。水面/VertCol/HardTile/FluffDoodad 只支持 `patch-raw`，
  不做语义解码。
- 回归模板：`build/ab/terrain_2026-12-25/`；全量 185/185。

### 4.11 交互式可视化编辑器（visual-editor，v1.57.0）

- 启动：`python analysis/sc2_editor.py visual-editor --map <图> --port 8765`
  （或 `python analysis/visual_editor.py --map <图>`）；浏览器打开
  `http://127.0.0.1:8765/`。**界面全中文**。
- **AI 生成 Mod（v1.58/1.59）**：顶部“AI 生成”可选完整游戏类型（自动/塔防/酒馆/
  单一兵种/合作指挥官/自定义单位/波次防守）与示例 brief → `/api/generate` 调用
  `vibe_editor.plan_from_brief(mode=...)` + `apply_plan`，生成地图+运行时 mod 并自动打开；
  生成后 `info.generatedAcceptance/generatedPlan` 可用，“验证 2×”自动使用计划验收。
- 布局参考 Strata：左侧地图/图层/对象/触发器/历史/概览，中间可缩放俯视地图，
  右侧检查器/小地图/检查结果；顶部新建/打开/另存/地图属性/撤销/重做/适应/缩放/验证/主题；
  Ctrl+K 中文命令面板。
- 工具：选择(V)、高度(H)、路径标记(F)、纹理(T)、悬崖(C)、放单位(U)、
  放装饰物(D)、出生点(P)、区域(R)。地形笔刷松开鼠标提交；右键拖拽平移、滚轮缩放。
- 新建/打开/另存/地图属性（名称/作者/描述）；对象列表搜索、对象属性编辑
  （X/Y/Z/朝向/缩放/玩家）、定位/删除；圆形区域创建/选中/删除；小地图点击定位。
- 触发器：搜索、显示事件/条件/动作名、增删无参动作（重生成 MapScript；自定义
  MapScript 会拒绝）。数据/资源只有成员列表，尚无编辑面板。
- 图层叠加：路径标记（0 红/1 橙/2 默认/3 蓝/其它紫）、悬崖等级（基线不叠加）。
- 所有编辑走工作副本 + 全量快照历史（最多 64 步），历史标签中文；原图不覆盖；
  另存走 HET/BET 保偏移写入。
- `验证 2×` 内嵌 `vibe_editor verify`（两轮进图 + Bank），支持 basic/terrain/
  trigger_graph/custom_unit/wave_defense；后台 job 轮询显示中文状态。
- **UI 设计（v1.60）**：`UI 设计` 对话框编辑 JSON（Dialog/Label/Button/Image/
  Board/TextTag）→ SVG 预览 → 生成探针地图 → `验证 2×` 用 `ui` 模式断言
  dialog/controls/buttons/labels/boardRows/textTags。
- **触发器图（v1.60）**：原生函数搜索、带字面量参数的 Action/Condition 节点增删、
  Trigger→Event/Condition/Action 节点图 SVG、`编译预检`（GalaxyScriptCompiler saved 模式，
  需环境提供编译器）。
- **逻辑图与原生编辑器（v1.62）**：`逻辑图` 从 GameData Catalog 提取
  单位→技能→效果→Behavior→Actor→Button/Upgrade/UserData 引用图（搜索/节点字段）；
  `原生编辑器` 启动真实 `SC2Editor_x64.exe` 打开工作副本快照，PrintWindow 界面 +
  GfxViewClass 窗口 DC BitBlt 合成真实 3D 视口，支持定时刷新/重载/关闭；遇到
  `Downloading Data` 自动取消避免大体积下载。原生编辑器改动不自动回写。
- **MCP→网页实时同步（v1.63）**：MCP `sc2_vibe_apply`/`sc2_vibe_run` 写图成功后
  主动 POST 本地编辑器 `/api/mcp/notify`（环境变量 `SC2_VIBE_EDITOR_URL`，默认
  `http://127.0.0.1:8765`）；网页通过源地图文件监听（1s）与 `GET /api/sync` 轮询
  （1.5s）感知外部变化：干净时自动重载、有本地编辑时弹「重载外部版本/忽略」
  （`POST /api/reload`，force=true 强制且可撤销找回）、MCP 生成新图时提示「打开新地图」。
  未运行编辑器则静默跳过；dry-run 不通知。证据 `build/visual_editor/sync_e2e_result.json`
  / `sync_ui_result.json` / `sync_ui_pending.png`。
- **触发器图增强（v1.64）**：触发器面板可新建（默认 MapInit 事件）/检查器改名/删除；
  「变量/函数」弹窗管理全局/局部变量与自定义 FunctionDef（Action/Function 自动 Return）；
  节点参数支持字面量/变量引用/触发器引用，节点可来自原生函数或自定义函数；
  增强节点图显示 `AgentHeal(变量:Counter)` 参数解析、自定义函数/变量区，支持搜索与点击定位。
  编辑入口加会话锁（避免 `/api/info` 并发导致 `WinError 5`）；证据
  `build/visual_editor/trigger_ui_result.json` / `trigger_graph_enhanced.png` /
  `trigger_lib_dialog.png`。v1.69 起参数支持「函数表达式」嵌套调用 GUI（`call_expression`，
  如 `IntToString(变量)`）；原版编辑器保存通过原生回写/三方合并回写网页。
- **自定义 MapScript 模式（v1.66）**：`info.mapScriptCustom` 检测自定义脚本；触发器面板
  「MapScript 模式」`regenerate`（默认重生成，自定义图上会被明确拒绝）/`xml-only`
  （仅改 Triggers/TriggerStrings XML，不改 MapScript）/`overwrite`（显式覆盖并重生成，
  可从历史撤销）。真实 Vesper 副本验证 xml-only 后自定义性保持、overwrite 后
  MapScript 变为生成脚本且校验 ok；证据 `p0_trigger_ui_result.json` / `p0_custom_mapscript_ui.png`。
- **资产引用保护（v1.66）**：删除被 Catalog/Preload 引用的资产需 `force=true`
  （前端确认框列出引用）；重命名默认 `updateRefs=true` 同步更新 Catalog/Preload 引用
  （前端开关默认勾选），历史标签标「同步引用 N 处」。证据 `p0_assets_ui_result.json`。
- **真机两轮验收（v1.66）**：Vesper 副本同时做 Catalog 加字段、导入 WAV、
  自定义 MapScript 下 xml-only 加变量，`vibe_editor.py verify --bank VibeCoopCommander --tries 2`
  → `passed=True/two_loads=True`，两次均“已进图”，Bank 两次均找到且新鲜；
  证据 `build/visual_editor/p0_verify_prepare.json` / `p0_two_load_verify_result.json` /
  `p0_two_load_verify_screen.png`。
- **数据/资产面板（v1.65）**：`数据/资产` 按钮打开双标签对话框：
  GameData Catalog 浏览/搜索记录，叶子字段编辑、加/删字段、克隆/删除/新建记录、
  整份 Catalog XML 替换（`analysis/data_editor.py`，`/api/data*`）；
  Assets 列表+Catalog/Preload 引用分析、本地文件/base64 导入、图片(DDS/PNG)预览、
  音频播放、重命名/删除、生成提示音 WAV（`/api/asset*`）。证据
  `build/visual_editor/data_ui_result.json` / `data_panel_catalog.png` / `data_panel_assets.png`。
- **Data/Assets 收尾（v1.67）**：`add_catalog` 从零新建 11 种标准 Catalog 并自动维护
  `GameData.xml` Includes；资产导入/生成可选 `addPreload=true` 登记 `Preload.xml`
  `<Asset path Type=Texture|Sound|Model>`，详情可 `preload_add/preload_remove`；
  字段编辑支持 `AssetArray File` 等自定义属性；DDS 合成图真实解码预览、M3 降级提示回归。
  证据 `build/visual_editor/p1_ui_result.json` / `p1_data_assets_ui.png`。
- **单位深度定制 + 模型导入（v1.68）**：`custom_unit` 新增 `armor/shields/shield_regen/
  shield_regen_delay/life_regen/energy/energy_regen/radius/sight/food/cost_minerals/
  cost_vespene/scale_x/scale_y/scale_z`；`custom_unit.assets=[{member,data_base64|source_path}]`
  校验并内嵌 `Assets\Models|Portraits\*.m3`、`Assets\Textures\*.dds`（单项≤32MB/总≤64MB），
  随地图与运行时 mod 打包；可视化「单位定制」对话框（属性表单/模型肖像图标导入/技能升级 JSON/
  `/api/unit/preview`/`/api/unit/build`）。证据 `build/visual_editor/unit_ui_result.json` /
  `unit_designer_preview.png` / `unit_ui_deep.SC2Map`。注意：面板/生成不做 .m3 合法性转换，
  仅按字节打包与路径接线；真实模型需用户提供合法 SC2 .m3。
- **工作流收尾（v1.69）**：原生编辑器另存改动可 `POST /api/native/writeback` 回写
  （成员级三方合并，策略 auto/prefer_native/prefer_web，前端「回写改动」按钮+策略选择）；
  `STORE.sync_native()` 自动同步：网页改动自动重载原生编辑器、原生保存且网页未变自动回写、
  双方改动提示选择策略；单位定制新增自然语言 brief 解析回填（`/api/unit/parse`）；
  触发器参数新增「函数表达式」嵌套 GUI（`call_expression` 递归创建嵌套 FunctionCall）。
  证据 `build/visual_editor/v169_ui_result.json`、`unit_brief_parse.png`、`trigger_nested_expr.png`。
- 边界：2D 俯视，不是 3D 模型视口；没有原生编辑器保存校验。端到端生成+验证证据
  `build/visual_editor/ai_mod_api.SC2Map` / `cn_v5_ai.png`；v1.62 逻辑图/原生截图
  `cn_v9_logic_graph.png` / `cn_v9_native_editor.png`。

## 5. 验收口径

- `verify` 连续 N 次 `verdict="已进图"`；失败条件是 `black>0.85 且 colors<80`。
- **左上角出现 `Script compile error` 红字浮层时一律判「脚本错误」**，即使游戏已进图；
  `script_error()` 检测「左上 50%x22% 大片暗底 + 饱和红字」。
- `wave_defense`：Bank 必须找到，且 `wave >= min_wave`、`kills >= min_kills`、`minerals > 0`、`tick > 0`。
- `tower_defense`：Bank 必须找到，且 `wave >= min_wave`、`kills >= min_kills`、
  `spawned > 0`、`resolved >= min_resolved`、`lives/leaks/status/ehp/minerals` 存在、
  `towers >= acceptance.min_towers`（初始塔数 + 自动补塔 - 自动卖塔）、
  `upgrades >= min_upgrades`、`sold >= min_sold`、`levels > 0`、
  `typeMask` 的置位数 `>= min_types`、`diffPicked == 1`、
  `textTags >= min_text_tags`；
  计划带 `expected_*` 时还要精确匹配 `difficulty/hpGrowth/enemyScale/startMinerals`。
- `tavern`：Bank `VibeTavern` 必须找到，且 `round >= min_round`、`board >= min_board`、
  `boardUnits >= min_board_units`（多单位卡）、`bought >= min_purchases`、
  `combats >= min_combats`、`health > 0`、`tier > 0`、
  `triples >= min_triples`（计划默认 `auto_play` 时为 1）、
  `goldenPct >= min_golden_pct`（默认 10，金色按金卡数叠加）、
  `attachments >= min_attachments`、`cardUpgrades >= min_card_upgrades`、
  `upgradeOffers >= min_upgrade_offers`、`upgradePicks >= min_upgrade_picks`、
  `upgradeLast` 在 1..5、`bonusHp/bonusGold` 存在、`textTags >= min_text_tags`、
  `leaderboardRows >= min_leaderboard_rows`、`leaderboardTop` 在 1..7、
  `tasksDone >= min_tasks_done`、`bonds >= min_bonds`（默认 `auto_play` 时为 1）、
  `hero == acceptance.hero`、
  `heroPicked == 1`、`opponentChanges >= min_opponent_changes`、
  `aiDefeated >= min_ai_eliminated`、`aiHealth0..6` 存在、
  `tribeSummons >= min_tribe_summons`、`gas >= min_gas`、`gasSpent >= min_gas_spent`、
  `status in (0,1,2)`、`phase in (0,1,2)`、`tick > 0`。
  只有计划指定 `auto_tribe` 时才强制对应种族的召唤数（Protoss/2 或 Swarm/3）。
- `single_unit`：Bank `VibeSingleUnit` 必须找到，且 `choice == min_choice`、`chosen == 1`、
  `spawns >= min_spawns`、`allySpawns >= min_ally_spawns`、`enemySpawns > 0`、
  `upgrades >= min_upgrades`、`captures >= min_captures`、
  `incomeLevel >= min_income_level`、`gasEarned >= min_gas_earned`、
  `winPoints >= min_win_points`、`towersLostB >= min_towers_lost_b`、
  `bossesSpawned >= min_bosses_spawned`（计划里 boss_seconds 落在 max_seconds 内才 >0）、
  `bossWave >= min_boss_waves`、`textTags >= min_text_tags`、
  `playerCoreHp > 0`、`enemyCoreHp < acceptance.enemy_core_hp`（或已拆掉 B 塔）、
  `status in (1,3)`、`tick > 0`。5v5 测试允许 150 秒超时（status=3），
  但必须已经拆塔/记胜利点，不能拿未开局当通过。
- 结构：底层写入器保证块偏移不动、块后 MD5 重算、SECTOR_CRC 空槽保留。
- 只跑静态 `validate` 或只在编辑器里打开，不算验收。

## 6. 迭代反馈怎么落到字段

| 用户说 | 改什么 |
|---|---|
| “敌人更多/更难” | `gameplay.enemy_scale += 1` |
| “敌人更少/更简单” | `enemy_scale -= 1`（最低 1） |
| “节奏更快/更慢” | `wave_seconds -=/+= 1` |
| “改成 12 波” | `gameplay.waves=12`，同步 `acceptance.min_wave` |
| “每波 200 矿” | `income_per_wave=200` |
| “再加两座塔/更多塔” | `gameplay.towers += 2/1`（夹到 1..8），`tower_types` 自动补到同样长度 |
| “三种塔/换脊针/换要塞” | 重写 `tower_types`，同步 `acceptance.min_types` |
| “难度改成简单/普通/困难” | `gameplay.difficulty`，同步 `expected_hp_growth/enemy_scale/start_minerals` |
| “第 2 波自动升级/第 3 波自动卖塔” | `auto_upgrade_wave` / `auto_sell_wave`，同步验收门槛 |
| “改成 8 回合/生命改成 50/准备 8 秒/战斗 7 秒” | tavern 的 `rounds/start_health/shop_seconds/combat_seconds`，同步 `min_round/min_combats` |
| “英雄换成凯瑞甘/阿塔尼斯/雷诺” | tavern 的 `hero`，同步 `acceptance.hero` |
| “兵种换成小狗/每 3 秒出兵/120 秒内” | single_unit 的 `unit/spawn_seconds/max_seconds`，同步 `min_choice` |
| “生命改成 30/更多生命” | `gameplay.lives=30` / `+5`（夹到 1..100） |
| “血量成长 15/敌人更肉” | `enemy_hp_growth=15` / `+5`（夹到 0..100） |
| “击杀奖励 40/奖励更高” | `kill_bounty=40` / `+10`（夹到 0..100） |
| “第 3 波自动补塔” | `auto_build_wave=3`，`acceptance.min_towers=towers+1` |
| “更暗/夜晚” | `atmosphere.preset=char-detail` + warning（没有光照资产） |
| “更亮” | `atmosphere.preset=char-wide` |
| “标题叫 XXX” | `lobby.name=XXX` |

迭代只改计划；要落地就再 `apply` 到新文件，保留旧图对比。

## 7. 已知边界（不要承诺做不到的）

- 两个骨架：`tower_defense` 是真实战斗（单玩家、固定 pad、固定路径）；`wave_defense`
  是计数骨架，敌人只用于画面，kills 由脚本累加。
- 塔防有三塔型、建造/升级/卖塔、三档难度、HUD 与三个 auto 钩子；升级是“最后一座塔
  替换成 PlanetaryFortress”，没有逐塔数值表/独立升级路线；仍只支持单玩家，多人合作未做。
- tavern 是单人对 7 个 AI 的酒馆战棋骨架：有商店/买/卖/刷新/升酒馆/棋盘/
  自动战斗/回合/100 生命/同卡三连/挂件/买 3 卖 3 任务/合并升级/
  三选一升级池/战报飘字/独立排行榜/七选一英雄/三族 2-4 人口羁绊/
  244 张 1–6 星卡池/多单位卡/晶体矿+瓦斯/投降确认框；
  7 个 AI 有独立血量/淘汰、每轮换对手，金色卡按 +10% 生命/张叠加；
  但还没有动画/自定义音频资产（已有基础事件音效）与真正多人 PvP。
  卡池是现有单位；自定义 UnitData 另走 gamedata/mod 管线。本地 `-run` 能验玩法脚本，不能验多人匹配。
- single_unit 是 5v5 团队兵种对抗骨架：1 真人 + 4 AI 队友 vs 5 AI 敌人、
  5 模式（标准/闪击/经济/攻城/Boss 狂潮）/Ban 3 兵种/自动产兵/升级生命/
  三路 6 座团队哨站/每队 4 防御塔+核心/
  中立 Boss（奇数轮中路高级/偶数轮上下路两个低级；每轮 +10% HP、
  刷新 x 按占塔差 52/64/76 偏移）/击杀飘字/瓦斯池/胜利点/
  神器能量三技能（Heal/Boost/Bolt）/投降确认框/击杀排行榜；
  还没有真正 Battle.net 10 人匹配、观战。
- 自走棋/对战会退回 `wave_defense` 并 warning。
- 没有光照/雾/天空资产写入；`夜晚` 只是更细的地表纹理。
- 本地 `-run` 不合并地图内 GameData；自定义 UnitData 必须用 apply 生成的
  `Mods/AgentVibe_<map>.SC2Components`，verify 会自动加 `-testmod` 做运行时验收（v1.32）。
- `Minimap.tga` 是大厅缩略图，游戏内小地图运行时重绘，不读它。
- BET 位宽不足时（MapScript 变大把 t3Terrain 推过 32KB），写入器会加宽 BET 位域、
  把 7B/文件哈希整体后移，只改 BET 表不动块偏移（v1.18.0 实测，游戏/Bank 正常）；
  6.7 MB 大成员仍受“文件尾预留空间”限制，必要时另做表区扩容。

## 8. 排错

- **ScriptError.txt**：`Documents\StarCraft II\GameLogs\<时间> ScriptError.txt`。
  最常见是局部变量声明不在函数最前面，或函数在定义之前被调用。
- **红字编译错误但 probe 曾判已进图**：2026-12-21 已修；`ab_probe.script_error()`
  检测左上角半透明黑底 + 饱和红字，`sc2_editor._verdict()` 优先判「脚本错误」。
- **`解析函数行出错` 指向某个调用**：Galaxy 单遍解析，被调函数必须已定义；
  把 `tdBuildAt/tdPad` 这类辅助函数移到首次调用之前。
- **敌人不攻击/不掉血**：先查 `UnitCreate` 参数顺序（count, type, flags, player）；
  再查 `UnitGetOwner(unit)` 是否等于请求的玩家（未激活玩家会落到 16）；
  最后用显式 `OrderTargetingUnit` 验证武器/敌对关系。
- **Bank 找不到**：先看 `Documents\StarCraft II\Banks\<Bank名>.SC2Bank`
  是否存在；不存在说明脚本没执行（编译错）或 Bank 名写错。
- **进图黑屏**：`sc2_verify` 会自动 Alt 解锁/桌面裁剪；仍 `NotForeground` 看诊断行。
- **“文件已损坏”**：看 `GameLogs\... Error\*.txt` 的 `File:` 与 `HandleMD5BlockError`；
  `t3Terrain.xml`/`Minimap.tga` 是 SECTOR_CRC 块，块后 MD5 与空 CRC 槽由底层处理。

## 9. 代码地图

| 文件 | 职责 |
|---|---|
| `analysis/vibe_editor.py` | brief 解析、计划、Galaxy 生成、apply/verify/iterate |
| `analysis/prompt_map.py` | 界面提示词 -> 能力/验收键映射（capabilities + plan.ui_features） |
| `analysis/tavern_editor.py` | tavern 酒馆战棋模板（商店/棋盘/自动战斗/Bank） |
| `analysis/single_unit_editor.py` | single_unit 兵种对抗模板（选兵种/产兵/核心） |
| `analysis/atmosphere.py` | 视觉氛围（纹理/uv/缩略图/元数据） |
| `analysis/sc2_editor.py` | new/terrain-set/run/verify、运行时判据 |
| `plugins/sc2-vibe/server.py` | MCP stdio 服务器 |
| `plugins/sc2-atmosphere/` | 视觉氛围子插件 |
| `references/arcade-patterns.md` | 大厅成熟方案模式库（FarmTD / wing_arena / automatronics） |
| `references/ui-patterns.md` | 界面交互配方：HUD/Dialog/选择/升级池/占塔/Boss 条 |

## 10. 大厅成熟方案（先读模式库）

做“像大厅图”的功能前，先读 `references/arcade-patterns.md`。三条最重要的结论：

1. **按活跃玩家循环**：`PlayerGroupLoopBegin(PlayerGroupActive())` 或
   `PlayerGroupAll` + `PlayerStatus == Active`；不要给未加入槽位建单位/弹窗。
2. **每玩家一份状态**：结构体数组 `gs_PlayerData[17]` + 每玩家 Bank section；
   全局单例只适合单玩家骨架。
3. **大厅层和游戏层分开验收**：`Attributes`/LoadingScreen 只能做 XML/Header 往返；
   游戏内对话框/排行榜/建造才是 `-run` 能验的。多人加入、地图 GameData 合并必须
   标注“需 Arcade 大厅”，不要冒充本地验收。

已知缺口：MapInfo v25 解析、Attributes 写入、LoadingScreen/HowToPlay 写入、
每玩家状态/Bank；自定义 UnitData 已通本地运行时验收，卡牌 UI/美术仍缺。

更细的 MPQ/地形格式见 `sc2-galaxy-editor` 技能。
