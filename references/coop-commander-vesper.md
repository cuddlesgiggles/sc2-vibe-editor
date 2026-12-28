# 原创合作任务指挥官：Vesper — 星海余烬（2026-12-28）

## 设计

- 名称：Vesper（维斯珀）
- 定位：流亡 Protoss 工程师，用 Aether 驱动远程打击与机械军团
- 资源：Aether，起始 60 / 上限 100 / 回复 3
- 兵种树：Zealot → Stalker → Immortal
- 台词/简介：A rogue Protoss engineer channeling Aether into lance strikes and starfall.
- 头像：`Assets\Textures\btn-unit-protoss-carrier.dds`

| 槽 | 技能 | 费用 | 冷却 | 充能 | 效果 |
|---|---|---:|---:|---|---|
| Q | Aether Lance | 30 | 9s | 2 / 30s | 420 伤害 |
| W | Wraith Cadre | 45 | 18s | 2 / 45s | 召唤 4 个 Stalker |
| E | Starfall | 75 | 40s | 2 / 110s | 1100 伤害 |
| R | Aegis Bastion | 35 | 28s | 2 / 50s | 召唤 1 个 PhotonCannon |

任务：湮灭快车；普通难度；等级成长 15 级；三项精通各 3 点；威望 1。

## 生成管线

- `vibe_editor.plan_from_brief(..., custom_commander=spec)`（也通过 MCP `sc2_vibe_plan` 的
  `custom_commander` 参数）→ `coop_commander_editor` 第 4 名指挥官。
- 选择界面 4 个 tile；CUnit `AgentCoopCasterVesper`；4 个 `CAbil` + Effect/Button；
  UserData 进度数据包含 Index 4；运行时模板 `runtime`。
- 产物：`build/visual_editor/coop_vesper_rt.SC2Map`（模板 runtime，避免 base5 大 AbilData
  触发的 `e_fileCorrupt`）。

## 验收

- GalaxyScriptCompiler saved 模式：`coop_vesper_rt_gsc.json` → `compile_verified=true, error_count=0`
- 两轮进图 + Bank：`coop_vesper_rt_verify.json` → `passed=true`
- 游戏截图：`coop_vesper_try1.png`（HUD 显示 Vesper，等级 15、Perks 10、Mastery 9/P1）
  - commander=4 / kitSlots=4 / selectScreen=1 / caster=1
  - trainsSpawned=2 / trainsDestroyed=2 / phase=2 / narrative=4 / wave=4
  - calldowns=4 / mandateSpent=120 / bossSpawned=1
  - commanderLevel=15 / levelUpgradeActual=15 / perksApplied=10 / masteryPoints=9 /
    masteryUpgradeActual=6 / prestigeActive=1
- 全量回归：195/195（见 `build/visual_editor/full_tests_195.out`）
