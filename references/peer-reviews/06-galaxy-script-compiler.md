# 06 · GalaxyScriptCompiler

快照：v0.7.0（main tarball，2026-12-20），Apache-2.0（原创代码/文档）
+ `libraries/blizzard/98370/` 暴雪素材（**Apache 不覆盖，不可再分发**）。
规模：1,298 files / 148 MB；175 个 Python 文件 / 39,222 行；
随附 1,052 个 `.galaxy` / 24 个 `.sc2lib`（主要是暴雪库）。
仓库：<https://github.com/NstzJC/GalaxyScriptCompiler>

## 1. 定位

“AI 写完 Galaxy/触发器，怎么知道它写得对不对？”
它把银河编辑器 Build 98370 的编译规则用 Python 重实现，不需要启动编辑器：

```text
Galaxy 源码 / SC2Map / SC2Mod
  → include 与依赖解析
  → 词法/语法（LALR 表）
  → 作用域/符号/类型/l-value/const/内存上限
  → 函数引用/控制流/内联/优化
  → 链接/跳距/字节码容量
  → 诊断 + JSON 报告
```

也支持从 `Triggers` 重建 `MapScript.galaxy`、生成 AI 波次、构建地图副本。

## 2. 编译器深度

`galaxy_script_compiler/` 的模块：

- `lexer.py` / `compiler.py`：LALR(1) 状态机，`tables.json` 驱动；
- `typesys.py` / `symbols.py` / `expressions.py` / `control_flow.py`；
- `linker.py` / `inline_scan.py` / `inline_body.py` / `optimizations.py`；
- `emission.py` / `bytecode.py` / `jump_bounds.py` / `jump_conditions.py`；
- `diagnostics.py`：105 个编译期错误码；
- `official.py` / `trigger_libraries.py` / `battlenet.py`：
  官方库索引、公开依赖下载（需用户授权）、私有库登记；
- `mpq.py` / `mpq_extended.py` / `mpq_writer.py`；
- `map_build.py` / `map_script.py` / `map_package.py` / `ai_waves.py`；
- 内置 **2,874 个 native 函数签名**。

`README` 明确边界：它不导出可独立执行的 Galaxy 虚拟机字节码，
只判断“编译结果”；游戏运行/战网发布不在范围内。

## 3. 验证数据（它自己给的）

| 项目 | 结果 |
|---|---|
| 132 份历史原版实编样本 | 接受/拒绝结论全部相符 |
| 独立对照中原版接受 16 例 | 14 例严格通过，2 例模组保存未确认 |
| 独立对照中原版拒绝 10 例 | 10 例首错码相符，7 例位置相符 |
| 88 份地图归档 | 默认入口严格通过 70 份，12 份只能核验保存稿 |
| 58 份具备完整构建条件的地图 | 58 份构建成功并新进程读回复检 |

这不是“任意地图 100%”，但足以做我们的前置闸门。

## 4. CLI / API

常用：

```text
GalaxyScriptCompiler MyMap.SC2Map --offline --verify-compile --summary
GalaxyScriptCompiler MyMap.SC2Map --offline --verify-compile --json
GalaxyScriptCompiler export-script 开发.SC2Map -o MapScript.galaxy --json
GalaxyScriptCompiler build-map 开发.SC2Map -o 测试.SC2Map --json
GalaxyScriptCompiler dependencies MyMap.SC2Map --package-root "D:\StarCraft II" --json
python -m galaxy_script_compiler.compare_coverage before.json after.json
```

- `--verify`：日常改错（`--strict --require-verified`）；
- `--verify-compile`：再加链接、全部跳转、8 MiB 字节码上限；
- `--offline`：禁止下载/询问，适合无人值守；
- `--candownload`：允许本次运行下载缺失公开依赖（与 `--offline` 互斥）；
- `--json`：完整诊断、加载路径、依赖锁、`stats.suppressed_errors`；
- `--require-verified`：预检不完整时返回 1；
- 退出码 0/1/2（通过/失败/报告不可用）。

诊断里有 `trigger_object` 和 `xml_path`，能把错误定位回 GUI 触发器对象，
这对“AI 改触发器→自己修”很关键。

## 5. 强项

- 真正的类型/链接/布局检查，不是括号 lint。
- 不需要编辑器，纯 Python 核心，可离线。
- 依赖解析完整：官方库、私有库、公开下载授权、依赖锁。
- 能把错误映射回触发器 XML 对象。
- 有 `compare_coverage` 做前后回归，适合 iterate。
- 132 份真实样本的对照数据，可信度有据。

## 6. 短板 / 边界

- 不做游戏运行/玩法表现；编译通过 ≠ 地图好玩/技能生效。
- 不做 Data/单位/技能生成；它是“检查器”，不是“作者”。
- 以 Build 98370 为参考，其他版本可能有差异；我们正好是 98370，匹配。
- 随附暴雪库的许可复杂：代码 Apache-2.0，但 `libraries/blizzard/98370/`
  不能当我们的资产再分发。
- 依赖不完整时可能只给 warning；需要 `--require-verified` 才严格。
- 大仓库/大依赖可能慢；不适合每次 tick 都跑。

## 7. 怎么接进我们的主线

建议做成**可选前置闸门**，不 vendor 它的代码/暴雪库：

```text
vibe_editor.apply / iterate
  → 生成 mapscript / GameData / 运行时 mod
  → [可选] GalaxyScriptCompiler <map> --offline --verify-compile --json
       ├─ 0：继续进游戏两轮
       ├─ 1：把 errors[] 的 trigger_object/xml_path/line 回给生成器修
       └─ 2：报告不可用，标记 unknown，不冒充通过
  → 游戏 -testmod 两轮 + Bank 断言
```

实现要点：

1. 外部进程调用，超时/取消/路径白名单；
2. 配置项 `galaxy_preflight: off | warn | strict`，默认 `warn` 或 `off`，
   不改变现有 162 测试的行为；
3. 只解析 `--json` 的 `errors/warnings/verification`，不解析人类摘要；
4. 依赖缺失时按 `warnings` 处理，`strict` 才失败；
5. 报告里保留 `checker_version` + `checker_sha256` + 输入 hash；
6. 文档写清 Apache-2.0 署名与“暴雪库不随我们分发”。

## 8. 可借鉴的具体点

| 借鉴点 | 说明 |
|---|---|
| `--verify` vs `--verify-compile` 两档 | 我们也可以把 lint 分“结构检查/完整检查” |
| `trigger_object` / `xml_path` 诊断 | 我们的 `galaxy_lint` 目前只有行号，可以映射回触发器 ID |
| `compare_coverage` | iterate 前后各存一份报告，比较入口/include/跳转覆盖 |
| `--require-verified` | 明确“预检不完整”与“通过”是两种状态 |
| 依赖锁 | 我们生成 mod 的依赖也可以记 `dependency_lock` |

## 9. 结论

这是当前最值得接的同类项目：它补的正是我们最弱的“Galaxy 静态真值”，
而且不要求编辑器、版本匹配、许可允许外部调用。
先做 `warn` 档，跑通后再考虑 `strict`；不要把它随附的暴雪库搬进仓库。
