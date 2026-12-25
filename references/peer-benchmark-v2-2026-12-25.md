# 同类工具任务基准 v2（2026-12-25）

问题：本插件是否比五个同类更会“处理任务”？

结论：**在“运行时 mod 生成/验收”这条主线任务集上，是；在通用地图编辑上，不是全面领先。**

- 主线 100 分任务集：我们 **100**，SC2Diff **50**，sc2-map-editor-mcp **42**，
  dsh-galaxy **10**；SC2EditorMCP/Strata 因依赖编辑器/GUI，未运行，不计分。
- 所有 9 项至少并列最高；但“每项都严格超过”仍不是：地形/触发器/布局一项我们 **5/5**
  与 sc2-map-editor-mcp 并列，不是领先。
- 我们唯一完成 `brief → 自定义单位/技能 → apply → 连续两次进图 → Bank 断言`；
  单技能与“范围伤害+减速”双技能都通过。
- 地形高度/纹理/悬崖与触发器节点增删均已真机两次进图验证；水面/高级地形组件只做
  同长度 raw patch，不声称语义编辑或改寻路。
- 字段级 `diff --semantic` 已补齐，和 SC2Diff 一样能只报“哪个对象的哪个字段变了”。

> 权重按本项目主线（运行时 mod）设定，不是“通用编辑器全能榜”。不把权重藏起来。

## 1. 口径

同一张图：`mod/coop_melee_exp.SC2Map`（26,872 B，36 块，sha256
`af790524e36fcc9fe5ef532ea0d342537f73f452789ca46d59418227681f354b`）。

五个同类：

1. `erivgout/sc2-map-editor-mcp`（Node MCP，StormLib sidecar）
2. `SuperQuail/SC2Diff`（Rust CLI，git 式语义 diff/VCS）
3. `pigdoug/dsh-galaxy`（DSH 插件，自写 MPQ 读写）
4. `VoVanRusLvSC2/SC2EditorMCP` + `SC2EditorToolkit`（原版编辑器后端）
5. `erivgout/strata-sc2-editor`（Rust/WASM 交互式编辑器 + MCP）

现场构建：`sc2-map-editor-mcp` 的 pnpm/TS/StormLib sidecar 构建成功；SC2Diff
`cargo build --release` 成功；`dsh-galaxy` 直接调用 `mpqtool.py`。
`SC2EditorMCP`、`Strata` 只做源码能力核对，未运行。

## 2. 评分（100 分，按主线权重）

| 任务 | 权重 | 我们 | sc2-map-editor-mcp | SC2Diff | dsh-galaxy |
|---|---:|---:|---:|---:|---:|
| 读图/列成员 | 5 | 5 | 5 | 5 | 5 |
| 加成员 + 进图 | 10 | 10 | 10 | 10 | 0 |
| 删成员 + 进图 | 10 | 10 | 4（只删声明） | 10 | 0 |
| dry-run/回滚 | 10 | 10 | 10 | 10 | 4 |
| 字段级语义 diff | 15 | 15 | 4 | 15 | 0 |
| 自定义单位/技能 brief→apply | 20 | 20 | 4 | 0 | 0 |
| 两次进图 + Bank 断言 | 20 | 20 | 0 | 0 | 0 |
| 俯视预览 + Galaxy 预检 | 5 | 5 | 0 | 0 | 0 |
| 地形/触发器/布局 | 5 | 5 | 5 | 0 | 1 |
| **合计** | **100** | **100** | **42** | **50** | **10** |

不加权通过项：我们 9/9，sc2-map-editor-mcp 6/9，SC2Diff 5/9，dsh 3/9。

## 3. 关键实测

### 我们

- 读：inspect 0.28 s，read 0.16 s。
- 加：`apply-plan add` 0.31 s，39 块，`validate` 全绿，`ours_add.SC2Map` 进图。
- 删：`delete-file` 0.23 s，37→36 成员，`ours_delete.SC2Map` 进图。
- 语义 diff：`diff --semantic` 对 `baseline → sc2diff_edit` 精确报出
  `CUnit[id=RoboticsFacility]/CommandCard/CardButtonArray[index=11]/@Button:
  VoidImmortalShieldRestore → VoidImmortalShieldRestoreBench`。
- 自定义单位（单技能，runtime 模板）：
  `verify --tries 2` 两次“已进图”，Bank `spawned=1, casts=4/5, unitLife=1200`。
- 自定义单位（双技能：范围伤害+减速）：
  `verify --tries 2` 两次“已进图”，Bank `spawned=1, casts=9/10, slowed=1, unitLife=1800`。
- 俯视预览：PNG 生成；Galaxy 预检：真实 GSC 0.7.0 `verified=true, error_count=0`。

### sc2-map-editor-mcp

- 读/加：open 0.10 s，create galaxy file + commit 0.14 s，35 文件；
  `mapeditor_add.SC2Map` 进图。
- 删：只从 `ComponentList.SC2Components` 移除声明，文件仍在归档里（35 文件）。
- 事务：默认 dry_run、自动快照、revision 防 stale；对 packed source 的
  `sc2_diff_workspace` 调用报 helper 不可用。
- 产物 `(listfile)` 加密，我们的 mpyq 读端和 SC2Diff 读端都打不开；StormLib 可读。

### SC2Diff

- unpack/add/commit/pack 全通；pack 0.15 s；`sc2diff_add`、`sc2diff_rm` 均进图。
- 语义 diff 输出 `xml(Catalog): ~1 entities` 和一行属性变化，和我们的字段级结果一致。
- `sc2diff verify` 要求 `dwRawChunkSize=0`；我们的运行时图是 16384，会被它判 FAILED，
  但游戏能进。两者的“编辑器验收/游戏验收”口径不同。

### dsh-galaxy

- list/read 0.06 s。
- `repack --add/--delete` 直接 `NameError: name 'het_bytes' is not defined`（工具缺陷）。
- 原位 replace 可用，产物进图；但 `(attributes)` CRC 不更新，我们的 validate 报
  `attributes CRC32 不匹配`。

## 4. 这次修了什么

1. **新图进图失败根因**：`base5` 没有 `Base.SC2Data/GameData.xml`；补上后游戏读它那些
   旧 catalog 块，报 `e_fileCorrupt: GameData/AbilData.xml`。
   custom_unit 默认模板改为 `runtime`（`mod/coop_melee_exp.SC2Map`）。
2. **replace 退回紧凑重排**：放不下时不再重建块布局，只在块区末尾 `grow_tail`，
   不复用本事务刚释放的旧块区域。
3. **`diff --semantic`**：对象身份键 → 字段；二进制回落哈希。
4. **verify 重试**：窗口不在前台时重试，不把采集失败算成地图失败。
5. **互操作**：读端支持 StormLib 产物的加密 `(listfile)`（FILE_KEY/KEY_V2，
   扇区表 key-1、各扇区 key+i）；`validate --allow-header-md5-mismatch` 识别外部
   重打包器不重算头部 MD5；`mapeditor_add.SC2Map` 现可被 inspect/validate 读取。
6. **`trigger-search`**：字面量/正则，横跨 Triggers、TriggerStrings、MapScript。
7. **Bank 新鲜度**：`verify` 增加 `bank_fresh_each_load`，每次进图后的 Bank mtime
   必须晚于本轮开始，避免拿上一局 Bank 冒充。
8. **触发器图节点增删（v1.54.0）**：`trigger-plan` 可加/删 Condition 与 Action 节点并
   同一次原子写入重生成 MapScript；`add_call` 支持本图 `FunctionDef`。`vibe verify` 新增
   `trigger_graph` 模式：加节点图 `passed=true`、两次进图、Bank 逐次新鲜，
   `triggerAction=1/triggerToken=20261225/triggerMarker=1`；删节点图 `passed=true`、
   两次进图，`triggerMarker=1` 且 `triggerAction` 为空。GalaxyScriptCompiler saved 模式
   两图 `compile_verified=true, error_count=0`。
9. **地形二进制编辑（v1.55.0）**：`terrain-plan` 支持顶点高度（HMAP+SMAP）、cell flags、
   8 层纹理权重/纹理名（MASK+RTXT）、悬崖格（CLIF+t3Terrain.xml），以及
   VertCol/Water/HardTile/FluffDoodad 同长度 `patch-raw`。真机 `terrain` 模式两次进图：
   `ground=2240`（8.75×256）、`texture=CharDirt`、`CliffLevel=2`；去掉悬崖编辑的同图
   `CliffLevel=1`；加 VertCol 补丁后仍两次进图通过。顺带修复 BET 加宽覆盖经典哈希表
   （曾漏 AbilData）。
10. 回归 **185/185 OK**。

## 5. 仍然承认的短板

- 地形：高度/纹理/悬崖/cell flags 与高级组件 raw patch 已对齐“任务级可用”，但
  `t3CellFlags` 原始字节可写、运行时 `PathingType/PointPathingPassable` 不变，
  不声称改寻路（painted pathing 层未做）；水面/VertCol/HardTile/FluffDoodad 只做
  同长度 raw patch，不做语义编辑。布局/装饰物有 `ObjectDoodad`/`ObjectUnit` 放置，
  但没有做与 mcp 同规模的布局迁移实测。
- 触发器图：Condition/Action 节点增删已通（v1.54.0，两次进图+Bank）；但还没有原版
  编辑器那种完整 GUI 语义/原生保存校验，第三方 GalaxyScriptCompiler 的 GUI 模式也不认识
  我们的自定义触发器库 `Agent`（只影响它的“从 Triggers 重生成”路径，saved 源编译可过）。
- 交互式可视化：v1.56.0 已有本地 Web 2D 编辑器（俯视地图、地形/对象/区域编辑、
  undo/redo、命令面板、内嵌两轮进图+Bank）；但仍不是 Strata 的 3D 模型视口，
  触发器/Data/Assets GUI 编辑也未做。

## 6. 证据

- `build/ab/peer_bench_2026-12-25/summary.json`（v1 原始数据）
- `build/ab/peer_bench_2026-12-25/out/bench_final_verify.json`
- `build/ab/peer_bench_2026-12-25/out/bench_final_verify_fresh.json`（Bank 新鲜度）
- `build/ab/peer_bench_2026-12-25/out/mapeditor_add_ours_inspect.json`（加密 listfile 互操作）
- `build/ab/peer_bench_2026-12-25/out/mapeditor_add_ours_validate.json`
- `build/ab/peer_bench_2026-12-25/out/trigger_search.json`
- `build/ab/peer_bench_2026-12-25/out/bench_slow_verify.json`
- `build/ab/peer_bench_2026-12-25/out/ours_semantic_diff.json`
- `build/ab/peer_bench_2026-12-25/out/sc2diff_diff_edit.stdout`
- `build/ab/peer_bench_2026-12-25/out/mapeditor_tasks.json`
- `build/ab/peer_bench_2026-12-25/out/*_game_run.json`
- `build/ab/peer_bench_2026-12-25/logs/full_tests_175_final.out`
- `build/ab/trigger_nodes_2026-12-25/add_vibe_verify.json` / `delete_vibe_verify.json`
  （触发器增删 `trigger_graph` 模式各两次进图，`passed=true`，Bank 逐次新鲜）
- `build/ab/trigger_nodes_2026-12-25/add_gsc_saved.json` / `delete_gsc_saved.json`（0 错误编译预检）
- `build/ab/trigger_nodes_2026-12-25/full_tests_179.out`
- `build/ab/terrain_2026-12-25/summary.json`（地形编辑/基线/raw patch 汇总）
- `build/ab/terrain_2026-12-25/terrain_vibe_verify.json` / `terrain_vibe_verify_nocliff.json`
  （地形编辑图 / 去悬崖基线各两次进图）
- `build/ab/terrain_2026-12-25/terrain_vibe_verify_rawpatch.json`（VertCol raw patch 后两次进图）
- `build/ab/terrain_2026-12-25/terrain_info.json` / `terrain_cells.jsonl`
- `build/ab/terrain_2026-12-25/full_tests_185_final2.out`
- `build/visual_editor/`（v1.56 交互式 Web 编辑器截图、UI 保存图与两轮进图证据）

所有对端仓库只在本机隔离目录内构建/调用；未复制其代码、文本或资产。
