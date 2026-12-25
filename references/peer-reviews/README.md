# 同类项目逐个拆解（2026-12-24）

快照来源：`G:\bigAgentTeamWork\VibeTeam\STARCARFT\.ref\peers\`。
全部为 `git clone --depth 1`（GalaxyScriptCompiler 为 codeload tarball），
**只做静态阅读，没有编译、没有运行任何外部仓库代码，没有把外部地图/模组装进游戏。**

| # | 项目 | 快照 | 许可 | 规模 | 一句话 | 拆解 |
|---|---|---|---|---|---|---|
| 01 | sc2-map-editor-mcp | `5a1391c` / 2026-12-20 | MITNC-1.0 | 167 files / 1.37 MB；126 TS / 26.5k LOC | 最完整的文件级地图 MCP，强在安全模型与编辑面 | [01](01-sc2-map-editor-mcp.md) |
| 02 | SC2EditorMCP | `80ae6a9` / v1.22.0 / 2026-12-22 | 自定义署名许可 | 6,787 files / 72 MB；1,480 TS / 253k LOC | 把原版编辑器、原生 Toolkit、游戏测试都接进来的巨型 monolith | [02](02-sc2editor-mcp.md) |
| 03 | SC2EditorToolkit | `f8eef1c` / 2026-12-22 | 自定义署名许可 | 191 files / 1.4 MB；101 Py / 8.3k LOC + 19 C++ | 隐藏桌面里的原版编辑器后端，原生 Data 审计最强 | [03](03-sc2editor-toolkit.md) |
| 04 | strata-sc2-editor | `053bc6d` / v0.3.0 / 2026-12-20 | MITNC-1.0 | 165 files / 3.6 MB；122 Rust / 69k LOC | Rust/WASM 交互式编辑器 + MCP，地形/视觉强 | [04](04-strata.md) |
| 05 | dsh-galaxy | `96acada` / v0.1.0 / 2026-11-23 | MIT | 15 files / 123 KB；约 2.6k LOC | DSH 插件，形态最像我们；GUI 桥接 + 原位 MPQ | [05](05-dsh-galaxy.md) |
| 06 | GalaxyScriptCompiler | v0.7.0 / 2026-12-20 | Apache-2.0 + Blizzard 数据除外 | 1,298 files / 148 MB；175 Py / 39k LOC | 独立 Galaxy 编译器/类型检查，最值得当前置 | [06](06-galaxy-script-compiler.md) |
| 07 | SC2Diff | `d4c458b` / 2026-10-08 | MIT | 72 files / 432 KB；42 Py / 5k + 10 Rust / 2.9k | MPQ v4 HET/BET 逐字节重生成 + 语义 diff/VCS | [07](07-sc2diff.md) |
| 08 | Starcraft-2-Editor-Skills | `16b468c` / 2026-10-06 | 未见 LICENSE | 36 files / 383 KB；33 md / 9.3k 行 | 12 agents + 20 skills 的知识包 | [08](08-kimplaybit-skills.md) |
| 09 | SC2-Comet-package-manager | `e291b63` / 2026-04-12 | 未见 LICENSE | 6 files / 61 KB；1.3k JS | 源码级 Galaxy 包管理器/lockfile | [09](09-comet.md) |
| 10 | sc2-aie-maps-patcher | `edc82a2` / 2026-06-25 | MIT | 5 files / 22 KB；222 LOC | StormLib 16 MB 扇区重打包 + 109 个 XML 注入 | [10](10-sc2-aie-maps-patcher.md) |

## 三种架构

1. **文件级**：我们、sc2-map-editor-mcp、dsh-galaxy、Strata、SC2Diff。
   直接读写 `.SC2Map/.SC2Mod` 或组件目录，不依赖编辑器进程。
2. **编辑器原生**：SC2EditorMCP + SC2EditorToolkit。
   把原版编辑器跑在私有桌面/隐藏窗口里，用原生 DLL 调它的编译、Data 审计、保存/重开。
3. **编译器/预检**：GalaxyScriptCompiler。
   不产图、不跑游戏，只回答“这段 Galaxy/触发器能不能编译”。

## 对我们最有价值的五个发现

1. **HET/BET 可以逐字节重生成**（SC2Diff）。
   我们现在的 `rebuild_het_bet_hashtable` 故意不动 HET，新增成员只进经典哈希表；
   SC2Diff 在 5 个真实文档上把 HET/BET 重新序列化到逐字节相同。它给出的关键语义：
   HET 只存 64 位名字哈希的高 8 位，命中是候选，必须用 BET 的完整名字哈希复核，
   不匹配要继续探测；BET 的 flags 数组在 SC2 产物上是小端；`unknown08` 要保留。
   这足以把“HET 不动”的临时方案升级成真正的 add/delete/attributes 全量重建。
2. **独立 Galaxy 编译预检**（GalaxyScriptCompiler）。
   2,874 个 native 签名、105 个错误码、链接/跳距/容量检查；132 份历史样本
   接受/拒绝结论全部相符。我们现在只靠游戏进图后的红字 `Script compile error`
   兜底，接它是性价比最高的质量提升。
3. **事务化工作区**（sc2-map-editor-mcp）。
   open→staging→每次 mutation 快照→dry_run→all-or-nothing→commit；
   失败自动回滚，revision 防 stale。我们的 apply 目前只有备份，没有统一事务。
4. **原版编辑器作为真值**（SC2EditorToolkit）。
   109 个 catalog、50,129 个对象、7.3M 次字段访问、103k 条类型化引用；
   `validationPassed=null` 而不是把“没查完”说成“全绿”。这种证据口径值得照搬。
5. **交互式感知**（Strata）。
   `render_map` 返回俯视图、`check_path` 回答“能不能走过去”、
   `preview_edits` 先模拟 1–32 步再提交。我们目前靠截图/Bank，缺少“给模型看地图”的轻量接口。

## 许可红线

- `sc2-map-editor-mcp` / `strata`：MIT + NO CLAUDE（MITNC-1.0），不是普通 MIT。
- `SC2EditorMCP` / `SC2EditorToolkit`：自定义署名许可，派生/公开服务要署名。
- `GalaxyScriptCompiler`：代码 Apache-2.0，但 `libraries/blizzard/98370/` 是暴雪素材，
  **Apache 不覆盖、不可再分发**；只能本地引用/让用户自备。
- `KimPlaybit` 技能包、`Comet`：仓库未见 LICENSE，按“保留所有权利”对待，只读不抄。
- 本目录所有拆解只记录事实与设计，不复制代码/文本/素材。
