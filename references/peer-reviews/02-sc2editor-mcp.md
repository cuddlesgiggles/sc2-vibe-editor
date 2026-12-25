# 02 · SC2EditorMCP

快照：`80ae6a9`（v1.22.0，2026-12-22），自定义署名许可
（“Projects using our code or modules must credit VoVanRusLvSC2 …”）。
规模：6,787 files / 72 MB；1,480 个 TS 文件 / 253,549 行；152 篇 md / 29,722 行；
另有 `generated/` 下 39 MB JSON schema。
仓库：<https://github.com/VoVanRusLvSC2/SC2EditorMCP>

## 1. 定位

它不是“文件级 MCP”，而是**模块化 monolith + 多种外部运行时**：

```text
MCP (stdio) ─┐
GUI (localhost) ─┼─ 同一个 Workspace / Project
                 ├─ ModKit（快速预览/地形渲染）
                 ├─ EditorLive（可见编辑器窗口桥）
                 ├─ Native Toolkit（隐藏的原版编辑器 worker）
                 ├─ Game Toolkit（游戏内测试/录像/采样）
                 ├─ CASC（暴雪内容库）
                 └─ Trigger Recovery（Galaxy → GUI 触发器）
```

`docs/ARCHITECTURE.md` 明确：profile 决定注册哪些模块（`minimal` /
`focused-data` / `general`），provider 懒加载；MCP 和 GUI 共享一个 Workspace。
运行时依赖只有 4 个：`@modelcontextprotocol/server`、`@xmldom/xmldom`、`sharp`、`zod`。

## 2. Data 层

`src/modules/data/` 是它最成熟的部分：

- `catalogRepository`：发现、活动层、解析缓存；
- `effectiveData`：继承、token、数组不确定性；
- `referenceGraph`：catalog / script / GUI / 对象消费者；
- `recipePlanner` + 一组 recipe：
  - `unitCopyRecipe`：复制一个 CUnit，生成独立 primary Actor，保留原机制
    （明确说“不是递归复制武器/morph 图”）；
  - `spellRecipe`：`damage / pulse / line / ring / burn / projectile` 六种，
    projectile 走 `recipe.projectileEffect` + `CEffectLaunchMissile` + Actor；
  - `actorRecipes` / `projectileRecipe` / `veterancyRecipe` /
    `abilityCharges` / `cardBindings` / `unitPresentation`；
- mutation 走 `mutationPreflight` → `applyChanges`，共享对象先 `isolation`；
- 每次计划有预算：Document 4 个/512 MiB、Terrain 8/512、Trigger 32 个等
  （`PlanStore`，按插入顺序淘汰）。

`veterancyRecipe` 值得注意：它用原生 `CBehaviorVeterancy` + 每级累计
life/damage delta，检查 XP 阈值严格递增、累计值 < 524288、必须有本地 Unit、
必须提供 levelEffect。这比我们“按时间加 CUpgrade”的等级更贴近合作指挥官的老兵机制。

## 3. Trigger 层

`src/modules/trigger/` 是一个完整的 GUI 触发器工具链：

```text
ast / builder / declarations / functions / typeSystem / variables
guiGraph / guiRegistry / guiContracts / organization
nativeProfile / nativeImport / runtime / runtimeGraph
planGuiTriggers / xmlFragments / recipes
```

`triggerRecovery/` 做 Galaxy→GUI 的恢复：把一段 Galaxy 任务拆成可编辑的
触发器文件夹，产出 `strictExact` / `typedComplete` 和 comparison report。
它把“GUI 编译”和“保存校验”分开，承认二者可能产生不同脚本。

## 4. World / 视觉

`src/modules/world/` 体量很大（地形、建筑、植被、灯光、任务、过场、预览），
支持从 brief 生成整张战役图；`terrain/`、`placement/`、`cutscene/`、`lighting/`
各自有原生 codec /  seeded 算法 / ownership。它不只是“改数据”，而是“生成地图”。

## 5. 测试与证据

`docs/PROJECT_TESTS.md` 描述了一套比我们更“实验科学”的验收：

- `project.test.plan` 规划战斗、时间表现、视觉校正；
- `project.test.combat` 用原生 game-time 采样，断言 last-alive/first-dead 区间；
- `project.test.presentations` 录制前后帧，产出 PNG/MP4，断言事件时间；
- `project.test.observe` 把发现绑定到图像；
- `project.test.compare` 对比 baseline/candidate，要求历史 artifact hash 仍匹配；
- `evidence:check` 要求 source digest、native acceptance、人工美术批准三者齐全，
  缺失就是 not ready，不把 partial 说成 passed。

这套“证据门”比我们的 Bank JSON 重，但思路一致：**验收不是跑完，是可复核**。

## 6. 生成物与知识资产

- `generated/data-observed-schema.json` 8.8 MB：从真实编辑器观测到的 Data schema；
- `generated/trigger-authoring-registry.json` 6.4 MB；
- `generated/galaxy-native-api.json` 1.45 MB；
- `schema/core-observations.json` 1.6 MB；
- `resources/authoring-catalog/` 大量作者向 JSON。

这些是它最有价值的知识资产，但许可是自定义署名，不能直接复制进我们的仓库。
可以“读结构、自己生成”，不能“搬文件”。

## 7. 强项

- 原版编辑器作为真值：GUI→Galaxy 原生编译、Data 全量审计、保存/关闭/重开比对。
- 覆盖完整：Data、Trigger、Terrain、Placement、Cutscene、World、CASC、本地化。
- 生成能力：英雄批量、法术、Actor、老兵、任务图、地形。
- 测试体系：游戏内采样、图像/视频证据、source fingerprint、人工审批分离。
- 依赖少、模块边界清楚、fail-closed。

## 8. 短板 / 边界

- 极重：72 MB 工作树、253k 行 TS、原生 DLL/EXE、编辑器版本 pin（98310/98745）。
- Windows + 原版编辑器 + 交互式会话是硬依赖；不是纯文件级、不可跨平台。
- 学习/维护成本远高于我们；很多能力是“编辑器能做什么”的封装，不是独立实现。
- 没有我们的 `-testmod` 未打包运行时 mod 路径；运行时验证靠 Game Toolkit，
  不是局内 Bank 键。
- 没有合作指挥官 `UserData/CUpgrade` 成长生成；Data 侧重单对象/小批量 recipe。
- 自定义署名许可，代码复用有署名义务。

## 9. 可借鉴到我们这边

| 借鉴点 | 说明 |
|---|---|
| recipe 抽象 | 把“单位/法术/Actor/老兵”拆成可组合 recipe，而不是一个巨型 generator |
| plan→preflight→apply | 我们的 `validate_plan` 可以再加“预算/共享对象/依赖缺失”预检 |
| `veterancyRecipe` | 用 `CBehaviorVeterancy` 做击杀 XP 成长，补我们“按时间升级”的单一模式 |
| `spellRecipe` 几何种类 | pulse/line/ring/burn 可作为我们十类技能之外的几何扩展 |
| 证据门 | 把我们的 Bank JSON + 截图 + SHA 做成“缺一项就不能说 passed”的检查器 |
| 生成 schema | 用真实观测生成自己的 domain/field 表，而不是手写猜测 |

## 10. 结论

它是“编辑器原生 + 游戏测试”这条线的天花板，能力强但重。
我们不应该追它的体量；应该借它的**recipe 化**和**证据门**，
继续把“brief→生成→运行时证明”做窄做深。
