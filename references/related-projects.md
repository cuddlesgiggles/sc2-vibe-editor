# SC2 AI 地图/模组工具同类项目调查（2026-12-24）

目的：回答“有没有和我们的运行时 mod 线同类的项目”，并明确我们的位置。
方法：GitHub 仓库搜索 API + README 静态阅读；Hacker News Algolia；Bing/Baidu
仅作补充（中文搜索被结果污染，Reddit 直连被重置）。**没有运行任何外部仓库的代码，
没有把外部地图/模组装进游戏。** 星数是搜索当时的值，只作量级参考。

原始材料落在 `build/research/`（README 副本、搜索 JSON），属于临时取证，不是交付物。

> 逐项拆解（含代码结构、关键机制、可借鉴点）见 `references/peer-reviews/README.md`。

---

## 1. 直接同类：AI/MCP 驱动的地图与模组编辑

| 项目 | 形态 | 它强在哪 | 与我们的差别 |
|---|---|---|---|
| [erivgout/sc2-map-editor-mcp](https://github.com/erivgout/sc2-map-editor-mcp) | Node/TS MCP，约 80 个工具；StormLib 原生 sidecar | 工作区暂存、快照/回滚/diff；GameData 继承解析与引用图；触发器图重命名/克隆；SC2Layout；本地化；地形高度/纹理/pathing/cliff；放置物/区域；测试启动与日志解析 | 它是“低层工具全集”，由 agent 自己编排；MPQ 写入依赖 StormLib，测试只到游戏日志/告警，不做局内 Bank 断言；没有 brief→plan→apply 的领域生成器，也没有自定义技能/合作成长 |
| [VoVanRusLvSC2/SC2EditorMCP](https://github.com/VoVanRusLvSC2/SC2EditorMCP) + [SC2EditorToolkit](https://github.com/VoVanRusLvSC2/SC2EditorToolkit) | Node/TS MCP + 原生 DLL；把原版编辑器跑在私有桌面当后端 | 原生编辑器编译 GUI 触发器→Galaxy；全量 Data 审计与字段差分；CASC/依赖；隐藏编辑器保存/重开校验；地形/过场截图/MP4；英雄批量生成；项目测试计划 | 它的“真值”来自原版编辑器，重、依赖本机编辑器版本；我们走文件级 MPQ + 未打包运行时 mod，不启动编辑器。它没有我们的十类技能/音效/升级/合作成长生成链，也不做两轮 Bank 验收 |
| [erivgout/strata-sc2-editor](https://github.com/erivgout/strata-sc2-editor) | Rust/WebAssembly 地图编辑器，浏览器/PWA/原生，内置 MCP | 交互式地形/单位/触发器/Data/Text 编辑；资产导入与自定义单位对话框；逐文件保存回读；AI 编辑可撤销；跨平台 | 它是“给人用的编辑器 + AI 接口”，不是 headless 产线；没有运行时 Bank 验收、技能语义生成、合作指挥官数据化 |
| [pigdoug/dsh-galaxy](https://github.com/pigdoug/dsh-galaxy) | DeepSeek Harness 插件；PowerShell 桥接 + 自写 MPQ 解析 | 与 DSH 同生态；驱动编辑器窗口/菜单；读 `.SC2Map/.SC2Mod` 成员；触发器摘要/搜索；Galaxy lint；Agent 运行中自定义新工具 | 最接近我们的“文件级 + Agent 工具”形态。但写回**只能原位且不能超过原块容量**；依赖 GUI 桥接打开地图；没有 brief 解析、领域生成、运行时 mod 与 Bank 验收 |
| [KimPlaybit/Starcraft-2-Editor-Skills](https://github.com/KimPlaybit/Starcraft-2-Editor-Skills) | Copilot/Claude Code 技能包（12 agents + 20 skills） | Galaxy/Data/AI/UI/本地化知识覆盖全；安装即用 | 纯提示词，没有执行后端；不能改图、不能验收。可作为知识库对照，不是竞品实现 |
| [NstzJC/GalaxyScriptCompiler](https://github.com/NstzJC/GalaxyScriptCompiler) | 纯 Python 独立 Galaxy 编译器/地图脚本生成器，Apache-2.0 | 2,874 个 native 签名；词法/语法/类型/链接/字节码容量检查；读 MPQ 与依赖；从 `Triggers` 重建 `MapScript.galaxy`；无需编辑器 | 正好补我们最弱的一环：静态编译预检。它不做 Data 生成、运行时验收、UI/技能设计。**最值得做前置检查集成** |
| [SuperQuail/SC2Diff](https://github.com/SuperQuail/SC2Diff) | Rust CLI + Python 判据；MIT | MPQ v4 容器事实（208 字节头、HET/BET、`dwRawChunkSize=0`）；语义 diff；git 式版本控制；重打包后编辑器可打开 | 解决“版本/差异/回滚”，不解决“生成/运行”。容器层认知与我们高度重合，可互相印证 |
| [FluffyMaguro/SC2_Coop_Overlay](https://github.com/FluffyMaguro/SC2_Coop_Overlay) | 外部 overlay，合作模式赛后统计 | 遥测与展示成熟 | 不产图、不改数据；是运行时观测，不是作者工具 |
| CMRE OpenSource（本地 zip，未确认公开仓库地址） | 完整合作任务运行时（数据 + 7 个触发器库 + 48 图） | 指挥官完全数据驱动、Actor 三件套、遥测、AI、UI | 我们只做了合作成长的一小片；不抄代码/素材，按 CMRE 架构做自有实现 |

### 只在“同一大类、不同层”的项目

- [sillysasquatchyt/claude-sc2-agent](https://github.com/sillysasquatchyt/claude-sc2-agent)：
  Claude 通过 MCP + python-sc2 **打** SC2，不是做图。
- [Vers-AI/sc2-aie-maps-patcher](https://github.com/Vers-AI/sc2-aie-maps-patcher)：
  headless 往地图里注入平衡性数据，服务 bot 比赛；只做定点 patch，不做设计/验收。
- [Cryswar/sc2-coop](https://github.com/Cryswar/sc2-coop)、
  [TomSawyer12/starcraft-all-races-mods](https://github.com/TomSawyer12/starcraft-all-races-mods)：
  合作/全种族 mod 成品，不是作者工具。
- [Sasbe93/BroodSkillForge](https://github.com/Sasbe93/BroodSkillForge)：
  同一“Agent 技能包 + 地图生成器”思路，但对象是 **星际 1 / Brood War**。
- [KimPlaybit/SC2-Comet-package-manager](https://github.com/KimPlaybit/SC2-Comet-package-manager)：
  离线 Galaxy 包管理器，解决依赖分发，不碰运行时验收。
- [charetterat/game-modding-ai](https://github.com/charetterat/game-modding-ai)：
  2026-12-12 的 AI 模组工具索引，27 项里**没有 SC2 条目**；说明这个细分仍很窄。

---

## 2. 能力对照（只列决定定位的项）

| 能力 | 我们 | sc2-map-editor-mcp | SC2EditorMCP/Toolkit | Strata | dsh-galaxy |
|---|---|---|---|---|---|
| 文件级 MPQ 读写 | 自写 v4；原位 + 块区末尾扩容 + 表区后移 | StormLib sidecar | 原生 helper/编辑器 | 自写、逐文件回读 | 自写；仅原位且不扩容 |
| 不启动编辑器改图 | 是 | 是 | 否（原生编辑器后端） | 是（自身编辑器） | 部分（打开依赖 GUI 桥） |
| 未打包运行时 mod | `-testmod` 指向 `.SC2Components` | 无 | 无 | 无 | 无 |
| 两轮进图 + Bank 断言 | 是（核心验收） | 否（日志/告警） | 测试计划 + 日志，非 Bank | 游戏内测试，非 Bank | 否 |
| brief→plan→apply→verify | 是 | 否（工具原语） | 部分（任务/计划） | 否 | 否 |
| 自定义单位技能语义 | 十类 + dot + missile + 每技能音效 + CUpgrade | 单位模板/武器 | 英雄批量 | 自定义单位对话框 | 无 |
| 合作指挥官成长 | 15 级/Perk/精通/威望（UserData+CUpgrade） | 无 | 无 | 无 | 无 |
| 地形/pathing/cliff | 弱 | 强 | 强（渲染/审计） | 强 | 弱 |
| 触发器图编辑 | 弱 | 强 | 强（原生编译） | 中 | 搜索/摘要 |
| Galaxy 静态类型检查 | 无（靠游戏编译错误） | 语法诊断，无类型 | 原生编译 | 有诊断 | lint |
| 暂存/快照/回滚/diff | 无（有备份） | 强 | 修订/报告 | 撤销/历史 | 备份 |
| 交互式可视化编辑 | 无 | 无 | 截图/过场 | 强 | 编辑器窗口 |

---

## 3. 结论

1. **同类项目确实存在，而且 2026 年明显变多**：MCP + 文件级编辑已经是共同方向，
   不是只有我们在做。
2. **但没有一个项目同时具备我们的四件事**：
   - 自写 MPQ v4 原位/扩容写入，不依赖 StormLib；
   - 未打包 `.SC2Components` 经 `-testmod` 直接进游戏；
   - 两轮进图 + Bank 键断言作为验收判据；
   - brief 驱动的领域生成（单位/技能/音效/升级/合作成长）。
   多数同类停在“能改、能开、能看日志”，我们停在“改完必须证明它真的跑了”。
3. **我们的短板要承认**：地形/触发器图/布局编辑、独立 Galaxy 编译预检、暂存与
   回滚、语义 diff、交互式可视化。这些恰好是同类项目的强项。
4. **最划算的补齐顺序**（不抄代码，只借能力/接口）：
   - 先接 Galaxy 静态编译预检（GalaxyScriptCompiler 可作外部进程，Apache-2.0，
     需保留署名）；
   - 再给 apply 加暂存/快照/一键回滚（学 sc2-map-editor-mcp 的安全模型）；
   - 语义 diff 可参考 SC2Diff 的“身份键”思路；
   - 地形/触发器图编辑不必现在做，等主线需要时再评估。

---

## 4. 给“再下载一些地图”的清单

优先收这几类，能直接压我们的验收面：

1. **带触发器库/自定义 UI 的社区图**：测 Trigger XML、SC2Layout、GameStrings。
2. **带 `.SC2Mod` 依赖的图**：测依赖链、同名覆盖、`-testmod` 与地图内数据的优先级。
3. **大图/多扇区图**（>10 MB、`t3Terrain` 多 SECTOR_CRC）：测块扩容与表区后移。
4. **合作任务图**：对照 CMRE 的指挥官/顶栏/遥测，找我们缺的 UI 钩子。
5. **不同 locale 的图**（zhCN/enUS）：测 GameStrings 与文本回退。
6. **用 Bank 存档的 Arcade 图**：测 Bank 读写与多局持久化。

下载后先做静态普查（成员表、依赖、组件类型、大小、CRC 形态），再决定哪张进
游戏跑；不直接执行来源不明的脚本。建议统一放到一个新目录，例如
`F:\SC2MapSamples\`，我按目录批量出报告。
