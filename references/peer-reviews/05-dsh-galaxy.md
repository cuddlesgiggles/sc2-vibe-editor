# 05 · dsh-galaxy

快照：`96acada`（v0.1.0，2026-11-23），MIT。
规模：15 files / 123 KB；`lib/index.js` 674 行、`scripts/mpqtool.py` 723 行、
`scripts/galaxy-bridge.ps1` 542 行、`lib/galaxy.mjs` 约 300 行。
仓库：<https://github.com/pigdoug/dsh-galaxy>

## 1. 定位

DeepSeek Harness（DSH）插件，让 Agent 直接操作银河编辑器：

- 驱动窗口/菜单/快捷键/剪贴板；
- 读写 `.SC2Map/.SC2Mod` 成员；
- 触发器摘要/搜索/按名字取 XML；
- Galaxy 结构 lint；
- **Agent 运行中给自己定义新工具**。

它是所有同类里“使用形态”最像我们的：中文自然语言、插件挂载、Agent 自动调工具。

## 2. 结构

```text
lib/index.js       工具注册（12 个）
lib/bridge.mjs     JSON-line 协议到 PowerShell 常驻进程
lib/mpq.mjs        MPQ 命令封装
lib/galaxy.mjs     lint / trigger 摘要/搜索/名字解析
lib/dynamic.mjs    运行中定义工具
lib/paths.mjs      DSH 数据目录/临时目录
scripts/mpqtool.py 自包含 MPQ 读写
scripts/galaxy-bridge.ps1 窗口桥
```

工具：`galaxy_status`、`galaxy_editor`、`galaxy_clipboard`、`galaxy_map_open`、
`galaxy_map_files`、`galaxy_map_read`、`galaxy_map_write`、`galaxy_triggers`、
`galaxy_lint`、`galaxy_tool`、`galaxy_recent_maps`。

## 3. 窗口桥

`galaxy-bridge.ps1` 是常驻 PowerShell 进程，JSON 行协议：

- `PostMessage` 发 `WM_COMMAND`（模态对话框不会阻塞）；
- `PrintWindow` 离屏截图（被遮挡也能抓，不抢前台）；
- `AttachThreadInput` 强制置前（仅在需要时）；
- STA 线程操作剪贴板；
- 枚举窗口/对话框、等待窗口。

它不做鼠标键盘注入，主要靠菜单命令/快捷键/剪贴板，属于“半 GUI 自动化”。

## 4. MPQ

`scripts/mpqtool.py` 自包含：

- 读：经典 hash/block table（解密）、zlib/bzip2/LZMA/PKWARE implode；
  不能解码的块按原始字节+flags 透传，避免 repack 丢数据；
- 写：`write_archive` 生成 **32 字节 v1 头 + 经典 hash/block table**，
  没有 HET/BET，没有 `(attributes)`；
- `replace_file` 原位替换：只覆盖原块数据并重写该条 block table 记录，
  要求新压缩数据 `<=` 原块容量；不移动任何块/表；
- `repack / pack / unpack` 走 `write_archive`。

### 静态发现的 bug

`write_archive` 在写文件时引用了 `het_bytes` 和 `bet_bytes`：

```python
fh.write(het_bytes)
fh.write(bet_bytes)
```

但整个文件里没有这两个变量的定义（grep 只在这两行出现）。
因此 `cmd_repack` / `cmd_pack` 一旦执行会 `NameError`；实际可用的只有
`replace_file`（`galaxy_map_write`）这条原位路径。仓库没有测试覆盖到 repack。
这不是“设计取舍”，是未完成/未测试的分支。

另外 `replace_file` 只更新 block table，不更新 HET/BET 里的尺寸字段。
如果替换后 `csize/fsize` 变化，HET/BET 与块表可能不一致；仓库没有给出
“尺寸变化后编辑器仍加载”的证据。它自己也在 README 里承认写回只能原位、
不能超过原块容量。

## 5. 触发器/名字解析

`Triggers` 里只有 ID，没有中文名；名字在 `TriggerStrings`。
`galaxy_triggers` 先查 `TriggerStrings`，再回落到 `Triggers` 的 ID，
支持 summary / search / 按名字或 ID 取单个元素。这个“两表关联”思路
和我们 `mapscript_generator` / `_mapscript_status` 的做法一致，但它的
**按名字搜索** 对 Agent 更友好。

## 6. 自扩展工具

`galaxy_tool` 接受 `{name, description, parameters, code}`，代码体编译成新工具；
定义存 `%USERPROFILE%\.dsh\galaxy\tools\<name>.json`，重启后仍在。
`api` 暴露 `bridge / mpq / lint / summarizeTriggers / searchTriggers /
installs / findMaps / read / write / tmp`。这是“Agent 给自己造工具”的早期形态，
比固定工具集更灵活，但也意味着安全边界靠宿主。

## 7. 强项

- 使用形态最接近我们：DSH 插件、中文、Agent 自动调工具。
- 离屏截图/窗口枚举/剪贴板，适合“看编辑器现在是什么样”。
- 触发器名字解析、搜索、摘要做得实用。
- 原位 MPQ 替换 + 备份，简单可靠（在容量允许时）。
- 自扩展工具，边际成本低。

## 8. 短板 / 边界

- 没有 brief→plan→apply→verify；没有单位/技能/音效/升级/合作生成。
- 没有运行时 Bank 断言；不能证明“技能真的生效”。
- MPQ 写回容量受限；repack/pack 有未定义变量 bug；HET/BET 不更新。
- lint 是结构启发式（括号、缺 then、未定义调用），不是类型检查。
- 依赖 GUI 桥打开地图；`galaxy_map_open` 对 Blizzard 自绘对话框成功率有限。
- 没有测试套件/验收证据；README 只有使用手册。

## 9. 可借鉴到我们这边

| 借鉴点 | 说明 |
|---|---|
| 触发器名字解析 | 我们的触发器工具可以加“按中文名搜索→ID→XML”的一条龙 |
| 离屏截图 | 我们的 `analysis/gui/ab_probe.py` 已是客户区截图；可再加 PrintWindow 兜底 |
| 自扩展工具 | 我们的 MCP 工具是固定的；可考虑“项目级自定义 recipe”而不是任意代码 |
| 原位替换的容量检查 | 我们已有扩容，反而更安全；但“容量不足明确报错”这条要保留 |
| DSH 插件形态 | 如果我们以后要做 DSH 版，这是最小骨架 |

## 10. 结论

它是“最像我们但只做了一半”的项目：交互/读取/搜索很好，
生成和运行时证明没有。它的 repack bug 也提醒我们：
**MPQ 写入分支必须有真实文档的回归测试，不能只写代码路径。**
