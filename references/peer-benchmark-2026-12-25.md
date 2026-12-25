# 同类工具任务基准（2026-12-25）

> 更新：本文记录的是 v1.52 当时的状态。新图进图失败已在 v1.53 修复
> （base5 模板缺 `GameData.xml`，custom_unit 改用 `runtime` 模板）。
> 最新结论与 100 分任务集见 `references/peer-benchmark-v2-2026-12-25.md`。

问题：本插件是否比五个同类更会“处理任务”？

结论先说：**不是全面更强。**
- 在“brief → 自定义单位/技能 → 改图 → 进游戏”这条**纵向闭环**上，只有我们提供了完整入口；
  但本次实测中，新生成的 custom_unit 地图仍会在进图时报
  `e_fileCorrupt: GameData/AbilData.xml`，所以这条闭环**还没有通过验收**，不能算赢。
- 在通用地图编辑上，`sc2-map-editor-mcp` 的暂存/快照/组件编辑、`SC2Diff` 的语义 diff/VCS、
  `SC2EditorMCP`/`Strata` 的地形/触发器/交互编辑都比我们强。
- `dsh-galaxy` 的地图增删（repack）在本机直接报 `NameError: het_bytes`，但原位 replace 可用，
  产物能进游戏，代价是 `(attributes)` CRC 不更新。

## 1. 口径

同一张图：`mod/coop_melee_exp.SC2Map`（26,872 B，36 块，sha256
`af790524e36fcc9fe5ef532ea0d342537f73f452789ca46d59418227681f354b`）。

五个同类（按“作者会拿来替代我们的工具”选）：

1. `erivgout/sc2-map-editor-mcp`（Node MCP，StormLib sidecar）
2. `SuperQuail/SC2Diff`（Rust CLI，git 式语义 diff/VCS）
3. `pigdoug/dsh-galaxy`（DSH 插件，自写 MPQ 读写）
4. `VoVanRusLvSC2/SC2EditorMCP` + `SC2EditorToolkit`（原版编辑器后端）
5. `erivgout/strata-sc2-editor`（Rust/WASM 交互式编辑器 + MCP）

未列入：`GalaxyScriptCompiler` 是我们预检依赖的编译器，不是终到编辑工具；
`Starcraft-2-Editor-Skills` 是纯提示词包；`Comet` 是包管理器；`sc2-aie-maps-patcher`
是 Linux 单用途平衡补丁器。这样选是为了避免“拿编译器/知识包和编辑产线比任务”。

可执行环境：Windows，Node 24 / pnpm 10 / Rust 1.99 / Python 3.13；
`sc2-map-editor-mcp` 的 StormLib sidecar 和 TypeScript 已现场构建成功。
`SC2EditorMCP` 依赖原版编辑器进程，`Strata` 是 GUI/WASM 编辑器，本轮只做静态能力核对，
不冒充“已运行”。

## 2. 实测结果

| 任务 | 我们 | sc2-map-editor-mcp | SC2Diff | dsh-galaxy |
|---|---|---|---|---|
| 读图/列成员 | 通过（inspect 0.28 s，read 0.16 s） | 通过（open 0.10 s，read 0.003 s） | 通过（init/unpack） | 通过（list/read 0.06 s） |
| 新增成员 | 通过；39 块；产物进图 | 通过；35 文件；产物进图 | 通过；pack 0.15 s；产物进图 | **失败**：`NameError: het_bytes` |
| 删除成员 | 通过；37→36 成员 | **部分**：只删组件声明，文件仍打包 | 通过（rm + commit + pack） | **失败**：同一 repack 缺陷 |
| dry-run/回滚 | 通过；dry-run 不落盘，支持 `.bak`/rollback | 通过；默认 dry_run，快照 + revision 防 stale | 通过；git 式 restore/commit | 部分：仅备份 |
| 语义 diff | 仅成员级 | 对 packed source 的 diff 调用失败（该调用报 helper 不可用） | **通过**：1 个实体/1 个属性 | 无 |
| 自定义单位/技能 | plan+apply 通过；**新图进图失败** | 单位模板/目录操作，无十类技能语义 | 无 | 无 |
| 运行时验证 | 加成员/替换通过；新 custom_unit 失败 | 加成员产物进图通过 | pack 产物进图通过 | 原位替换产物进图通过，但 attributes CRC 过期 |
| 地形/触发器/布局 | 弱（terrain-info/preview/有限 set） | 强（静态能力） | 无 | 触发器摘要/lint |

`SC2EditorMCP` 与 `Strata` 未运行，按源码能力记：前者强在原生编辑器编译、Data 审计、
隐藏保存/重开、地形/过场；后者强在交互式地形/单位/触发器/Data 编辑和撤销。
这两项都不是“headless 产线”，和我们的主任务不同层，不能用一个分数硬压。

## 3. 本次暴露的自有缺陷

基准过程中发现 `analysis/editor_agent.py` 的原位替换路径有一个真实 bug：

- 一次 `replace` 会连带更新 `GameData.version`，于是 `replacements` 数量 > 1；
- 当某个成员变大、原位置放不下时，旧代码只在“只有一个替换”时才 `grow_tail`，
  否则抛出“空洞不足”，`_replace_many` 捕获后**退回紧凑重排分支**；
- 重排会移动所有块偏移。游戏按原偏移/块级 MD5 读取，直接报
  `e_fileCorrupt`（本次是 `GameData/AbilData.xml`）。这也解释了为什么单独 replace
  AbilData 能进图，而带 `GameData.version` 的替换会崩。

已改：

1. `replace`-only 不再退回重建分支，只走原位/grow_tail；
2. 放不下时一律在块区末尾扩容，**不复用本事务刚释放的旧块区域**
   （旧区域可能仍被游戏按原块 CRC/MD5 校验）。

回归：`171/171 OK`（`logs/full_tests_after_fix.out`）。
最小替换复测：`replace_abil_fixed.SC2Map` 已进图。

仍未闭环：新 custom_unit 图（`bench_beast4.SC2Map`）仍报同一文件 corrupt；
Bank 里已有 `spawned=1, casts=4, targetHp=19685`，说明脚本/单位至少跑起来过，
但窗口判定失败，且有 crash dump。这是下一步要查的，不应在对比结论里算通过。

## 4. 证据

- `build/ab/peer_bench_2026-12-25/summary.json`
- `build/ab/peer_bench_2026-12-25/ours_results*.json`
- `build/ab/peer_bench_2026-12-25/dsh_results.json`
- `build/ab/peer_bench_2026-12-25/out/sc2diff_diff_edit.stdout`
- `build/ab/peer_bench_2026-12-25/out/mapeditor_tasks.json`
- `build/ab/peer_bench_2026-12-25/out/*_game_run.json`
- `build/ab/peer_bench_2026-12-25/logs/full_tests_after_fix.out`
- 崩溃取证：`C:\Users\cuddl\Documents\StarCraft II\GameLogs\2026-12-25 03.12.24 ... Error\`

所有对端仓库只在本机隔离目录内构建/调用；未复制其代码、文本或资产。
`sc2-map-editor-mcp` 为 MITNC-1.0，`SC2Diff` 为 MIT，`dsh-galaxy` 为 MIT；
`SC2EditorMCP`/`Strata` 的许可边界见 `references/peer-reviews/`。

## 5. 回答

**在本机这组任务上，不能说“本插件比五个同类更优秀”。**

更准确的位置是：

- **只有我们**把自然语言 brief、自定义单位/技能、容器写入、运行时 Bank 断言串成一条链；
- **但不是只有我们会改图**：sc2-map-editor-mcp 和 SC2Diff 的容器写入同样能进游戏，
  SC2Diff 的语义 diff 明显更好，sc2-map-editor-mcp 的暂存/快照更成熟；
- **我们当前还有阻塞缺陷**：新 custom_unit 图进图失败。修好之前，
  “端到端更强”只是设计目标，不是已验证事实。
