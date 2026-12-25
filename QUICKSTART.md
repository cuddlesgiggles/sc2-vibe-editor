# SC2 Vibe 一键安装 / 快速开始

目标：让 agent 在 ZCode 里直接拥有 `sc2_vibe_*` 与 `sc2_atmosphere_*` 工具，
用户只描述想要的大厅/街机图，agent 负责生成、写入、进游戏验收、按反馈迭代。

## 0. 前置

| 项 | 要求 |
|---|---|
| 系统 | Windows 10/11（运行时验收依赖 Win32 窗口探测/截图） |
| 游戏 | 已安装 StarCraft II；本机默认 `I:\StarCraft II` |
| Python | 3.10+；推荐 3.13 |
| 依赖 | `pip install pillow mpyq`；截屏另需 ffmpeg |
| ZCode | 0.18.4+（用户级 MCP 配置位于 `~/.zcode/cli/config.json`） |

如果游戏不在默认路径，先改路径：

```bash
python fix_paths.py --game "D:\StarCraft II" --proj "G:\bigAgentTeamWork\VibeTeam\STARCARFT"
```

## 1. 安装（一条命令）

在项目根执行：

```bash
python install.py --apply
```

它会：

1. 对 `sc2-vibe` / `sc2-atmosphere` 两个 MCP server 做 stdio 冒烟（initialize + tools/list）；
2. 把两个 server 写入 **用户级** `~/.zcode/cli/config.json` 的 `mcp.servers`，
   同时更新项目 `.zcode/config.json`；写前按时间戳备份，写临时文件回读校验后原子替换；
3. 在 `~/.zcode/skills/` 建两个 **junction** 指向插件内技能（不复制、不覆盖真实目录）；
4. 把 `references/arcade-patterns.md` 同步进插件技能，保证技能自包含。

先预览而不写任何文件：

```bash
python install.py            # dry-run
python install.py --check    # 只跑两个 server 的 MCP 冒烟
```

安装完成后 **重启 ZCode 或开新会话**，再让 agent 调 `sc2_vibe_capabilities`。
看到 `modes: ["wave_defense", "tower_defense"]` 即注册成功。

## 2. 第一次对话

对 agent 说：

> 做一个单人星际塔防，Char 地图，4 波，3 座防御塔，20 点生命，每 6 秒一波，
> 每波血量成长 5，击杀奖励 25，第 3 波自动补塔，敌人是虫族小狗，标题叫 Builder TD。

想要难度就在 brief 里加 `简单/普通/困难`（或 `easy/normal/hard`）；游戏里会出现
Easy/Normal/Hard 三按钮，未选时按 brief 的难度自动选择。

想开一局酒馆战棋，说：

> 做一个星际酒馆，10 回合，100 点生命，准备 4 秒，战斗 4 秒，标题叫 Vibe Seven。

会生成 5 格商店、买/卖/刷新/升酒馆、7 格棋盘、244 个 1–6 星卡池条目、
单人对 7 个 AI（独立 100 血量/淘汰、每轮换对手）、七选一英雄、三族羁绊、
晶体矿 + 瓦斯、挂件（Reactor/TechLab/TechReactor）、买 3/卖 3 任务、
三连合并升级、每回合三选一升级池。
`auto_play=1` 时无人点击也会自动买卡/开战，方便本地验收；想手动玩就在 brief 里说“不自动”。

想打一局单一兵种：

> 做一个单一兵种作战 5v5，机枪，经济模式，150 秒内，每 4 秒出兵，每 60 秒刷 Boss，Boss 血量 150，标题叫 Single Unit 5v5。

会先生成 5 模式选择（标准/闪击/经济/攻城/Boss 狂潮）并 Ban 3 个兵种，再选兵种；
10 个玩家槽（1 真人 + 4 AI 队友 vs 5 AI 敌人）、自动产兵、
每 15 秒升级生命、三路 6 座团队哨站、每队 4 座防御塔保护核心、中立 Boss、
晶体矿 + 瓦斯与胜利点；第 2/4 个游戏秒未操作会自动按计划选模式和兵种。

想把兵种基础生命写进地图 UnitData：

> 做一个单一兵种作战 5v5，机枪，UnitData 生命改成 120，经济模式，120 秒内。

计划会生成 `gamedata.operations`，apply 输出 `gamedata:4`、`gamedata_mod:13`
和 `unit_data=ok`，同时写两份：地图内 GameData（Arcade 发布用）和
`Mods/AgentVibe_<map>.SC2Components`（本地运行用）。verify 会自动用
`-testmod` 加载这个目录，并断言 Bank 的 `unitBaseLife=120`；不再只是结构验收。

想设计一个自定义单位/技能：

> 设计一个自定义单位：雷兽身上挂载虚空舰，生命 1500，技能是 Prism Beam，造成 80 伤害，射程 9，冷却 5 秒。

会生成 `custom_unit` 模式：UnitData/AbilData/EffectData/ButtonData/ActorData
五份 catalog，地图里放一个 `AgentVoidBeast`（雷兽主模型、1500 HP），
带 `Prism Beam` 主动技；Board 显示单位/技能/施放次数/目标 HP。
本地两轮验收断言 `spawned=1, casts>=1, targetHp<targetHp0, unitLife>0`。
复合挂载（雷兽身上再挂虚空舰）默认用真 ActorData：
`CActorModel parent=ModelAddition` + `Host Subject=_Unit` +
`SOpAttachOverhead` + `UnitBirth` 事件，截图可见第二层模型叠在雷兽身上；
`mount_mode="rider"` 是同位置跟随的回退方案。

想要自定义音效，在 brief 末尾加“施放时播放自定义音效”：

> 设计一个自定义单位：雷兽身上挂载虚空舰，生命 1500，技能是 Prism Beam，造成 80 伤害，射程 9，冷却 5 秒，施放时播放自定义音效。

会生成 `SoundData.xml` 与一段合成 WAV，写进运行时 mod 的
`Assets\Sounds\`，脚本用 `SoundLink("AgentVoidBeastCast")` 播放；
验收键 `soundCalls>=1`，两轮无 ScriptError 即说明 `-testmod` 已加载自定义
SoundData。WAV 只进 mod 目录、不进地图容器（小模板 BET 偏移位宽限制），
Arcade 发布时需要配套 mod 依赖，暂不作为默认路径。
英雄开局会被选中，命令卡首页用 `CardLayouts` 放上 Prism Beam 按钮（Q）；
技能带命名冷却，1 秒采样 `UnitAbilityGetCooldown`，Bank
`abilityCooldownMax` 应 ≥1（实测 4）。

不写 JSON 也能让插件自己设计：描述里按出现顺序识别技能意图，最多 4 个，
自动排 Q/W/E/R；`挂载/背着/驮着/驼着/头顶/身上 X` 会选 X 作挂载模型。

> 设计一个单位，雷兽，发射光束造成伤害，命中后爆炸，并减速敌人，还能眩晕

会得到 damage/aoe/slow/stun 四技能，两轮验收
`build/ab/custom_design_verify.out`（casts 59、targetHp 17623、slowed 1、
stunned 1），截图 `analysis/gui/probe_custom_design.png`。注意多个技能冷却
相同时脚本会把初始冷却按序号错开（`gv_skillCd[i] = i` 秒），否则同一 tick
多道命令会被 `c_orderQueueReplace` 互相顶掉。

想一次设计多个技能（1–4 个，类型可混搭）：

```json
{"id": "AgentKitBeast", "parent": "Ultralisk", "model": "Ultralisk",
 "life": 1800, "attach_model": "VoidRay", "mount_mode": "actor",
 "skills": [
   {"id": "AgentKitBeam", "name": "Prism Beam", "type": "damage", "damage": 80, "cooldown": 4},
   {"id": "AgentKitNova", "name": "Void Nova", "type": "aoe", "damage": 60, "radius": 3, "cooldown": 6},
   {"id": "AgentKitDrop", "name": "Void Drop", "type": "summon",
    "summon_unit": "VoidRay", "spawn_count": 2, "cooldown": 8},
   {"id": "AgentKitMend", "name": "Nano Mend", "type": "heal", "heal": 300, "cooldown": 5}
 ]}
```

`type` 九类都走本地真机验收：`damage`（单体）、`aoe`（范围伤害）、
`summon`（`CEffectCreateUnit` 召唤）、`heal`（`CEffectModifyUnit` 自疗）、
`slow`（`CBehaviorBuff MoveSpeedMultiplier` 减速）、`stun`
（`CBehaviorBuff StateFlags Stun` 眩晕）、`shield`（`VitalMaxArray
Shields` 护盾）、`haste`（`AttackSpeedMultiplier` 攻速）、`lifesteal`
（`VitalDamageLeechArray Life` 吸血）——后五类会额外生成
`BehaviorData.xml`，用 `CEffectApplyBehavior` 施加（自身增益
`WhichUnit=Caster`），脚本用 `UnitBehaviorCount`/护盾属性采样。
命令卡 Row1 Col1/2/3 + Row2 Col0 放四个按钮（Q/W/E/R），Board 显示技能组、
总施放数、自疗量、召唤数、控制状态；两轮验收
`build/ab/custom_kit_verify2.out`（casts 54、summoned 8、healGain 720）与
`build/ab/custom_ctrl_verify.out`（slowed 1、stunned 1、healGain 720），
截图 `analysis/gui/probe_custom_kit.png` / `probe_custom_ctrl.png`。
注意点目标技能在本工程会被静默拒绝，AoE/召唤必须用单位目标
（`ImpactLocation/WhichLocation=TargetUnit` + `OrderTargetingUnit`）。

想让技能在局内自动升级，加 `upgrade`（伤害/冷却/生命/护甲都能升）：

```json
{"id": "AgentStatsBeast", "parent": "Ultralisk", "model": "Ultralisk",
 "life": 1800,
 "skills": [{"id": "AgentStatsBeam", "name": "Prism Beam",
             "type": "damage", "damage": 100, "cooldown": 5}],
 "upgrade": {"id": "AgentStatsBeastUpgrade", "name": "War Frame",
             "damage_bonus": 100, "cooldown_delta": 3,
             "life_bonus": 500, "armor_bonus": 2, "at_seconds": 15}}
```

生成 `UpgradeData.xml`（`CUpgrade` + 四条 `EffectArray`）：伤害改
`CEffectDamage.Amount`、冷却用 `Operation="Subtract"` 改
`Abil Cost[0].Cooldown.TimeUse`、生命改 `Unit LifeMax`、护甲改
`Unit LifeArmorLevel`。15 秒时 `TechTreeUpgradeAddLevel` 施加，实测
伤害 100→200、冷却 5→2 秒、生命上限 1800→2300；护甲 Bank 读不到，
只做结构断言。中央 `SYSTEM UPGRADE - War Frame +100 DMG -3s CD +500 HP
+2 ARM` 弹窗 6 秒，Board 第 14 行 `Upgrade 1 +<累计伤害>`、第 16 行
`UpgStats 2300/<升级后冷却>`。两轮验收
`build/ab/custom_stats_verify.out`（lifeMaxUpgrade 2300 vs 1800、
cooldownDrop 1 vs 4、postUpgradeDamage 2396），截图
`analysis/gui/probe_custom_stats.png`。brief 里写“升级后伤害增加 200，
冷却减少 2 秒，生命增加 400”也会被自动识别。

想要护盾/攻速/吸血这类自身增益，`type` 用 `shield`/`haste`/`lifesteal`：

```json
{"id": "AgentBuffBeast", "parent": "Ultralisk", "model": "Ultralisk",
 "skills": [
   {"id": "AgentBuffBeam", "name": "Prism Beam", "type": "damage",
    "damage": 90, "cooldown": 3},
   {"id": "AgentBuffShield", "name": "Void Barrier", "type": "shield",
    "shield": 300, "duration": 12, "cooldown": 8},
   {"id": "AgentBuffHaste", "name": "Chrono Surge", "type": "haste",
    "multiplier": 1.5, "duration": 12, "cooldown": 8},
   {"id": "AgentBuffLeech", "name": "Vampiric Edge", "type": "lifesteal",
    "duration": 12, "cooldown": 8}
 ]}
```

护盾走 `VitalMaxArray Shields`（默认 200，`shield` 可改），攻速走
`AttackSpeedMultiplier`（默认 1.5，`multiplier` 可改），吸血把 Spell 伤害
的 30% 转成生命（英雄以 60% 生命开局，`healGain` 增长即证明生效）。
两轮验收 `build/ab/custom_buff_verify.out`（shielded 1、hasted 1、leeched 1、
healGain 536、shields 300），截图 `analysis/gui/probe_custom_buff.png`。

持续伤害和“每个技能各自的音效”也可以直接写在 spec 里：

```json
{"id": "AgentDotBeast", "parent": "Ultralisk", "model": "Ultralisk",
 "skills": [
   {"id": "AgentDotBurn", "name": "Acid Burn", "type": "dot",
    "damage": 40, "duration": 10, "cooldown": 10, "sound": true},
   {"id": "AgentDotShield", "name": "Void Barrier", "type": "shield",
    "shield": 300, "duration": 8, "cooldown": 8, "sound": true}
 ]}
```

`dot` 用 `CBehaviorBuff` 的 `Period=1` + `PeriodicEffect` 每秒结算，
Bank `dotted/dotTicks` 增长、目标 HP 每秒下降；每个 `sound` 会生成独立
`CSound` + WAV，脚本按技能播放，Bank `skill0..3Sound` 分别计数。两轮验收
`build/ab/custom_dot_verify.out`（dotted 1、dotTicks 69、targetHp 17303、
skill0Sound 8、skill1Sound 10），截图
`analysis/gui/probe_custom_dot.png`。brief 里写“持续伤害和护盾，每个技能
有自己的音效”也会自动生成。

想让伤害技能有可见弹道，加 `visual: "missile"`：

```json
{"id": "AgentMissileBeast", "parent": "Ultralisk", "model": "Ultralisk",
 "skills": [{"id": "AgentMissileBeam", "name": "Prism Missile",
             "type": "damage", "damage": 100, "cooldown": 5,
             "visual": "missile"}]}
```

生成 `CEffectLaunchMissile`（`AmmoUnit=CycloneMissile`、
`Movers=CycloneMissileLeft`），命中后再结算伤害/范围/DoT；脚本把弹体
单独计入 Bank `missiles`（不再算进 `summoned`）。brief 里写“导弹/飞弹/
弹道/投射物”会自动加。两轮验收 `build/ab/custom_missile_verify.out`
（missiles 15、casts 15、targetHp 18522），截图
`analysis/gui/probe_custom_missile.png`。

想打一局合作任务：

> 做一个合作任务，湮灭快车，Mengsk，普通难度。

会生成 `coop_commander` 模式：开始先出**全屏指挥官选择界面**（3 个 commander
tile + 详情/技能组 + 内嵌难度 + DEPLOY，10 秒无操作自动推进）→ 任务简报
（主目标/奖励/Deploy，8 秒自动）→ 第 1 阶段拦截 Moebius 火车（2 辆逃脱失败）
→ 第 2 阶段 Amon 核心攻坚（HP 5000）+ Hybrid Boss → 核心归零胜利。
选择结果决定 caster 变体、顶栏技能组和宏观资源：

| 指挥官 | 资源 | Q / W / E / R |
|---|---|---|
| Mengsk | Imperial Mandate | 炮击 / 虫群空投 / 核弹 / Bunker |
| Stetmann | Egonergy | Gary Orb / 机械空投 / Gary Overcharge / Mecha Bunker |
| Tychus | Gear | 破片手雷 / 亡命徒集结 / 轨道轰炸 / 炮塔空投 |

顶部是 **原生 CoopUI 顶栏**：地图自动加
`bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod` 依赖，
用 `FullscreenUpperContainer` + Terran 模板（Mengsk/Tychus）或
Zerg 模板（Stetmann：`ZergCasterPanelTemplate` /
`ZergGlobalCommandPanelTemplate` + `UI_ZergCastingPanel` 过场）；
`TerranCommandCutscene` 先
`libNtve_gf_SetDialogItemCutscene` 挂对应过场，再 `FourButtons` 过滤/
`GoToBookmark("LoopStart")`，箭头用
`DialogControlSetPositionRelative` 贴按钮下方。隐藏施法者按指挥官切换
`AgentCoopCasterMengsk/Stetmann/Tychus`（parent `CoopGlobalCaster`），
Row 0 四个 calldown 按钮（Q/W/E/R），每个 2 格 `Cost.Charge`，右下角显示
剩余充能。Bank `VibeCoopCommander` 验收
`phase/trainsDestroyed/narrativeStep/enemyCoreHp/strikeCasts/summonCasts/
nukeCasts/bunkerCasts/selectScreen/selectDismissed/kitSlots/kitProbe/status`。
三个指挥官分支都已两轮真机通过：
`build/ab/coop_kits_verify3.out`（Mengsk）、
`build/ab/coop_kits_zerg_verify.out`（Stetmann，commander 2）、
`build/ab/coop_kits_tychus_verify.out`（Tychus，commander 3）；
截图 `analysis/gui/probe_coop_kits.png`、
`analysis/gui/probe_coop_kits_zerg_select.png`、
`analysis/gui/probe_coop_kits_tychus.png`。
自动选人会按 brief 里的指挥官（不再写死 Mengsk）。注意 StarCoop 合并会带橙色
catalog 告警（如 `CAbilAttack技能过多`），不影响进图；按钮左上角小字是
热键对 `Q/Z`/`W/X`/`E/C`/`R/V`，充能数在右下角。全屏选择界面用
`DialogSetFullscreen`；按钮创建参数是 `(tooltip, buttonText)`，别写反。
三个指挥官复用 base 单位，但技能组/资源/caster 是分开生成的。

agent 的固定循环：

```text
sc2_vibe_plan     -> 计划（不写文件）
用户确认方向
sc2_vibe_apply    -> 新 .SC2Map + 同名 .galaxy
sc2_vibe_verify   -> 连跑两次游戏，必须「已进图」且 Bank 推进
sc2_vibe_iterate  -> “再加两座塔 / 生命改成 30 / 节奏更快” -> 新计划
```

## 3. 命令行等价用法

```bash
python -m analysis.vibe_editor plan "<brief>" --out build/ab/plan.json
python -m analysis.vibe_editor apply build/ab/plan.json build/ab/demo.SC2Map --force
python -m analysis.vibe_editor verify build/ab/demo.SC2Map --plan build/ab/plan.json --tries 2 --wait 85
python -m analysis.vibe_editor iterate build/ab/plan.json "再加两座塔，生命改成 30" --out build/ab/plan_v2.json
```

视觉氛围子插件也可单独用：

```bash
python -m analysis.atmosphere info build/ab/demo.SC2Map
python -m analysis.atmosphere apply build/ab/demo.SC2Map build/ab/demo_night.SC2Map \
  --preset char-detail --name "Night Ops" --minimap heightmap --force
```

## 4. 验收口径（不要用静态检查顶替）

- 必须由游戏运行时 `analysis/gui/ab_probe.py` 连续 N 次判「已进图」；
  左上角出现 Galaxy 编译错误红字浮层一律判「脚本错误」，不算进图。
- `tower_defense` 还要读 Bank `VibeTowerDefense`：`wave/kills/spawned/resolved/
  lives/leaks/status/ehp/minerals/towers/upgrades/sold/levels/typeMask/
  difficulty/hpGrowth/enemyScale/startMinerals/diffPicked` 必须存在并推进；
  `typeMask` 的置位数用来确认三种塔型都真的建出来了；难度四元组必须与计划里的
  `expected_*` 精确一致。
- `tavern` 读 `VibeTavern`：`round/board/boardUnits/bought/triples/goldenPct/
  attachments/cardUpgrades/tasksDone/hero/heroPicked/opponent/opponentChanges/
  aiDefeated/aiAliveCount/aiHealth0..6/tribeSummons/heroSummonBonus/bonds/
  bondBonus/combats/health/gold/gas/gasSpent/tier/wins/losses/status/phase/tick`
  必须推进；
  计划默认要求至少 1 次三连（金色 ≥10%）、至少 1 个挂件/任务/合并升级、
  至少 1 个种族羁绊、至少 6 次换对手、10 回合局至少淘汰 1 个 AI、
  英雄已选且与计划一致、瓦斯收入/消耗有记录；
  指定 `auto_tribe` 时才强制对应种族的召唤数，避免随机卡池导致误判。
- `single_unit` 读 `VibeSingleUnit`：`mode/modePicked/bans/banned0..5/choice/chosen/
  spawns/allySpawns/enemySpawns/gas/gasEarned/winPoints/upgrades/captures/
  incomeLevel/defTowersA/defTowersB/towersLostB/towersPlayer/towersEnemy/
  playerCoreHp/enemyCoreHp/artifactCasts/artifactEnergy/leaderboardRows/
  leaderboardTop/surrendered/status/tick`
  必须推进；5v5 默认要求模式已选、Ban 3 个兵种、至少 1 个 AI 队友出兵、
  拆掉 B 队至少 1 座防御塔、拿到瓦斯与胜利点、Boss 局至少施放 1 次神器技能；
  150 秒测试允许 `status=3` 超时，但不能没拆塔/没记分。
- `wave_defense` 读 `VibeWaveDefense`：`wave/kills/enemies/minerals/tick` 必须推进。
- 本地 `-run` 不合并地图内 GameData；自定义 UnitData 由 apply 生成的
  `Mods/AgentVibe_<map>.SC2Components` + verify 自动 `-testmod` 验收。
  多人加入、Attributes 大厅变体仍属「需 Arcade 大厅」能力，不要冒充本地验收。

## 5. 可视化编辑器（可选）

不经过对话，直接打开本地 Web 编辑器：

```bash
python analysis/sc2_editor.py visual-editor --map mod/coop_melee_exp.SC2Map --port 8765
```

浏览器打开 `http://127.0.0.1:8765/`：

- 左栏 Map/Layers/Triggers/History；中间俯视地图；右栏 Inspector/Problems
- 工具：Select / Height / Flags / Texture / Place unit / Place doodad / Start loc / Region
- 右键拖拽平移，滚轮缩放，Ctrl+K 命令面板
- 所有编辑走工作副本 + undo/redo；原图不覆盖
- `Verify 2×` 直接做两次进图 + Bank 验收

边界：2D 俯视，不是 3D 模型视口；触发器/Data/Assets 编辑仍走 CLI/技能。

## 6. 卸载 / 回退

```powershell
# 只拆 junction，不碰插件真源
cmd /c rmdir "$HOME\.zcode\skills\sc2-vibe-editor"
cmd /c rmdir "$HOME\.zcode\skills\sc2-atmosphere-editor"
```

配置回退：删掉 `~/.zcode/cli/config.json` 与项目 `.zcode/config.json` 里
`mcp.servers.sc2-vibe` / `sc2-atmosphere` 两条，或从同目录
`config.json.bak-sc2-*` 恢复。

## 7. 常见问题

| 现象 | 处理 |
|---|---|
| 重启后看不到工具 | ZCode 只读用户级配置；确认 `install.py --check` 通过，并在设置里看 MCP server 是否启动 |
| 工具调用报 `ModuleNotFoundError` | 用安装时同一个 Python；`pip install pillow mpyq` |
| 进图黑屏/`NotForeground` | 运行时验收会抢前台；不要同时开全屏游戏或遮挡窗口 |
| `脚本错误（Galaxy 编译失败）` | 看 `Documents\StarCraft II\GameLogs\<时间> ScriptError.txt`；局部变量必须在函数最前、函数必须先定义后调用 |
| “文件已损坏” | 底层写入器保护块偏移/块后 MD5/CRC 槽；不要手改 `.SC2Map` 容器结构 |

更细的容器/地形格式见 `.zcode/skills/sc2-galaxy-editor/`；
大厅成熟方案模式库见 `references/arcade-patterns.md`。
