# 交互式可视化编辑器 v1（2026-12-25）

本地 Web 编辑器，参考 `strata-sc2-editor` 的交互模型，但按本插件“运行时优先”的路线实现。
不是 Strata 的代码移植；Strata 为 MITNC 许可，未复制其代码/资产。

## 启动

```bash
python analysis/sc2_editor.py visual-editor --map mod/coop_melee_exp.SC2Map --port 8765
# 或
python analysis/visual_editor.py --map mod/coop_melee_exp.SC2Map
```

浏览器打开 `http://127.0.0.1:8765/`。服务只绑定 loopback。

## 结构

```text
analysis/visual_editor.py                 会话/历史/API/JobManager/HTTP
analysis/gui/visual_editor/index.html     三栏布局 + 对话框 + 命令面板
analysis/gui/visual_editor/style.css      Strata 风格 token（深/浅主题）
analysis/gui/visual_editor/app.js         Canvas 视口/工具/Inspector/历史/验收
```

- 工作副本：`build/visual_editor/<session>/working.SC2Map`；原图只读复制，不覆盖。
- 历史：每次编辑保存整图快照（最多 64 步），undo/redo/jump 统一恢复。
- 预览：`atmosphere.render_map_png(include_objects=False)` 生成 1024×1024 PNG；
  前端叠加单位/装饰物/出生点/区域标记。
- 地形：复用 `terrain_editor`（高度/纹理/flags 笔刷都走同一次原子写入）。
- 对象/区域：复用 `editor_agent` 的 `place_object` / `remove_object` /
  `move_object` / `create_region` / `remove_region`。
- 保存：`copyfile` 到目标后 `validate`；底层替换保持既有块偏移与 HET/BET。

## 相对 Strata 的取舍

| 能力 | Strata | 本版 |
|---|---|---|
| 视口 | 3D 模型/地形渲染 | 2D 俯视 + 高度 hillshade + 可交互标记 |
| 地形笔刷 | 高度/崖/纹理/pathing 连续笔刷 | 高度/纹理/flags 笔刷，鼠标释放提交 |
| 对象 | 放置/移动/删除/散布/镜像 | 放置/删除/帧定位（移动 API 已有，UI 暂未接） |
| 区域/相机 | 完整 | 圆形区域创建/删除；无相机编辑 |
| 触发器 | GUI 触发器编辑 | Triggers 列表只读，编辑走 `trigger-plan` |
| Data/Assets | Data/Text/Assets 面板 | 只显示结构校验；Data/Assets 仍用 CLI |
| 历史 | 全编辑统一 undo/redo | 全编辑统一快照 undo/redo |
| 命令面板 | Ctrl+K 全命令 | Ctrl+K 常用命令/工具 |
| 运行时验收 | `test_in_game` 只启动游戏 | **Verify 2× 内嵌两轮进图 + Bank** |
| 自定义单位/技能 | recipe 只到 stats/actor/button | 复用 custom_unit 全技能/音效/升级生成 |
| 合作指挥官 | 无 | 复用 coop_commander/UserData 线 |

## 优化点

1. **Runtime-first**：编辑器内直接跑 `vibe_editor verify`，两轮“已进图”+Bank 新鲜度；
   Strata 的 `test_in_game` 不读局内 Bank。
2. **保留 HET/BET/块偏移**：保存沿用本插件原位替换路径；Strata 写新 v4 归档不带 HET/BET。
3. **复用生成器**：custom_unit / coop_commander / single_unit / tavern 等能力不在编辑器里重写，
   由同一套 analysis 模块提供。
4. **零第三方 UI 依赖**：Python stdlib HTTP + 原生 Canvas/JS，不需要 npm/Rust/WASM 工具链。

## 验收

- Playwright/Edge 截图：`build/visual_editor/initial2.png`、`height_edit2.png`、
  `place_object.png`、`command_palette.png`。
- 单测：`VisualEditorTests`（会话/地形/对象/历史/保存/HTTP/JobManager）。
- 全量回归：**188/188**，`build/visual_editor/full_tests_188_final2.out`。

## 已知边界

- 不是 3D 视口；模型/动画不在编辑器里渲染。
- 触发器/Data/Text/Assets 面板尚未做编辑。
- 对象移动已有后端 API，UI 暂未接入拖拽。
- 区域只支持圆形；无相机、灯光、过场编辑。
- 没有原版编辑器的保存/编译真值校验；仍以两次进图+Bank 为运行时验收。

## v1.57.0 更新（2026-12-27）

- 界面全中文；新增新建地图、地图属性编辑、对象列表/搜索/属性编辑、
  触发器搜索与无参动作增删、悬崖等级笔刷、路径/悬崖叠加层、小地图、
  缩放/适应、区域选中/删除、常用单位下拉。
- 后端新增 `/api/new`、`/api/metadata`、`/api/trigger/action`、
  `/api/native/actions`；`terrain_grids` 返回 `cliffLevels`。
- 剩余边界：仍是 2D 俯视；Data/Assets 编辑未做；触发器仅无参动作；
  没有原生编辑器保存校验。

## v1.58.0 更新（2026-12-27）

- 可视化编辑器新增 **AI 生成 Mod**：自然语言 brief → `vibe_editor` plan/apply →
  新地图 + 运行时 mod，自动打开；保存 `generatedAcceptance/generatedPlan`。
- `验证 2×` 可勾选“使用生成计划验收”，自动采用计划 Bank/section/mode/gamedata/testmod。
- 端到端实测：雷兽+虚空舰双技能 6.5 秒生成，`use_plan` 两轮进图 + Bank `passed=true`。

## v1.60.0 更新（2026-12-28）

- 新增 **游戏内 UI 设计器**：Dialog/Label/Button/Image/Board/TextTag 的 JSON spec，
  SVG 静态预览，Galaxy 代码生成，UI 探针地图与 `ui` 模式 Bank 验收。
- 触发器增强：原生函数搜索、带字面量参数的 Action/Condition 增删、节点图 SVG、
  GalaxyScriptCompiler 编译预检按钮。
- 实测 UI 探针：编译 0 错误，两轮进图 + Bank `passed=true`。
