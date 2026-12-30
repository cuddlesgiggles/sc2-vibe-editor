# 游戏内 UI 设计 + 复杂触发器图：五竞品对照（2026-12-28）

## 结论

- 五个竞品里，**只有 SC2EditorMCP** 同时具备“游戏内 Dialog/控件设计（含静态预览）”和
  “完整 GUI 触发器图编辑 + 原版编辑器编译/保存校验”。
- **Strata** 触发器是 typed draft / AST，能建自己的触发器，但 README 明确说原版编辑器
  触发器保持只读、draft 不能合并进原图；没有游戏内 UI 设计器。
- **sc2-map-editor-mcp** 触发器只有解析/搜索/重命名/克隆/删除子图，没有节点作者能力；
  没有游戏内 UI 设计。
- **dsh-galaxy** 触发器只读，UI 只能通过写 Galaxy/剪贴板间接实现。
- **SC2Diff** 两项都不做。

## 矩阵

| 项目 | 游戏内 UI 设计 | 复杂触发器图 | 关键边界 |
|---|---|---|---|
| SC2EditorMCP | Dialog/控件/UnitModel 预览、heroSelection recipe、`ui.preview_dialogs` 静态预览 | 完整 AST/类型系统/自定义函数/变量/GUI graph/triggerRecovery + 原版编辑器原生编译 | 许可自定义署名；Windows + 原版编辑器；没有 HUD/Leaderboard/TextTag 专用 recipe |
| Strata | 无（仅 custom unit CButton） | typed TriggerLibrary/AST，可创建/编辑 draft | 不能合并原版触发器；无 native compile/Bank |
| sc2-map-editor-mcp | 无 | 引用图/搜索/重命名/clone/delete subgraph | 不能 add_call/add_ref/参数作者 |
| dsh-galaxy | 无结构化 UI | 只读 summary/search/XML | 只能写 Galaxy/剪贴板 |
| SC2Diff | 无 | 无 | diff/VCS |

## 我们 v1.60.0 后的位置

- **UI 设计**：新增 `ui_designer.py` + 编辑器“UI 设计”：
  - JSON spec：Dialog / Label / Button / Image / Board / TextTag
  - SVG 静态预览 + 控件计数
  - 生成 Galaxy 库 + UI 探针地图
  - `vibe_editor verify` 新增 `ui` 模式，两轮进图 + Bank 断言
  - 实测：`ui_probe_test.SC2Map` Galaxy 预检 0 错误；两轮进图 + Bank `passed=true`
    （dialog=1/controls=5/buttons=2/labels=2/boardRows=3/textTags=2）
- **触发器**：
  - 原生函数搜索（action/condition）
  - 带字面量参数的 Action/Condition 节点增删
  - 节点图 SVG（Trigger → Event/Condition/Action → 参数）
  - GalaxyScriptCompiler saved 模式编译预检按钮
  - v1.64 增强：GUI 新建/改名/删除触发器；变量与自定义 FunctionDef 管理（自动 Return）；
    节点参数支持字面量/变量/触发器引用、自定义函数节点；增强节点图可搜索、点击定位。
  - v1.69 增强：嵌套函数表达式参数 GUI（`call_expression`，支持嵌套变量/触发器/字面量），
    节点图显示 `表达式:IntToString(变量:Counter)`；原版编辑器另存改动支持成员级三方合并回写与
    网页↔原生自动同步重载。

## 证据

- `analysis/ui_designer.py`
- `build/visual_editor/ui_probe_test.SC2Map`
- `build/visual_editor/ui_probe_gsc.json`（compile_verified=true, error_count=0）
- `build/visual_editor/ui_probe_verify.json`（passed=true）
- `build/visual_editor/cn_v7_ui_designer.png`
- `build/visual_editor/cn_v8_trigger_graph.png`
- 全量回归 194/194（`build/visual_editor/full_tests_194.out`）
