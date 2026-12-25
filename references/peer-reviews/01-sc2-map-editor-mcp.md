# 01 · sc2-map-editor-mcp

快照：`5a1391c`（2026-12-20），MIT + NO CLAUDE（MITNC-1.0）。
规模：167 files / 1.37 MB；126 个 TS 文件 / 26,538 行；12 篇文档。
仓库：<https://github.com/erivgout/sc2-map-editor-mcp>

## 1. 结构

pnpm monorepo，三层：

```text
apps/sc2-mcp-server/   MCP 协议层：tools、schema、stdio
packages/sc2-core/     领域层：workspace、archive、gamedata、triggers、terrain…
packages/sc2-test-utils/
native/sc2mpq/         C++ StormLib sidecar
vendor/                bootstrap.ps1 拉取的 sc2-galaxy-toolkit（固定 commit，不入库）
```

工具按域拆在 `apps/sc2-mcp-server/src/tools/`：
`catalog / catalogMutation / triggers / terrain / mapdata / layout / text /
components / mapInfo / galaxy / validation / workspace / changes / editor`。

## 2. 核心机制

### 2.1 工作区与事务

`packages/sc2-core/src/workspace/` 把打开的文档复制到 server-owned staging，
所有编辑只落 staging，`commit` 是唯一出口。`changes/transaction.ts` 统一保证：

- 第一次写之前先做全量快照（不是增量，“SC2 文档小，正确性比磁盘值钱”）；
- 多文件写 all-or-nothing，任一失败恢复已写文件；
- `dry_run` 走同一条代码路径，只算 diff 不落盘；
- 每次事务 revision +1，`expected_revision` 拒绝 stale 视图；
- `snapshot / restore / revert / diff` 都是一等工具。

这是它最值得我们学的部分：把“改坏了怎么办”做成引擎，而不是每个工具自己备份。

### 2.2 无损 XML

`packages/sc2-core/src/xml/parse.ts` 是自写的 span-tracking XML reader。
每个元素/属性/属性值记录源字符串的精确区间；修改时只 splice 目标字节，
注释、属性顺序、缩进、CRLF、文件末尾换行全部保持。ADR 0002 说得很直白：
通用 XML 库会丢掉这些信息，重新序列化 200 KB 的 `UnitData.xml` 只为改一个数字，
就是工具悄悄重写用户地图的开始。

GameData 层没有用 vendored toolkit 的 `sc2-data`，因为那只是按行正则的声明索引，
没有字段、继承和引用图。它自己在 span parser 上做了：

- `CatalogEntry / CatalogField / CatalogFile`；
- 109 个 catalog domain 的静态表；
- 继承解析（最近定义获胜）、字段路径（`FlagArray[ArmySelect]`）；
- 引用图与 shared-object 检测；
- 只索引“当前文档自己的 catalog”，依赖归档里的对象标成 `unresolved` 而不是“不存在”。

### 2.3 MPQ sidecar

`native/sc2mpq` 用 StormLib，命令 `info / list / extract / pack / verify`。
`pack` 会读取源归档的 sector size 和 format version 再回写，重新生成 `(listfile)`，
不写 `(attributes)`（时间戳不可复现）。ADR 记录：在 6 张 ladder 图上做过
byte-identical round trip，产物能被编辑器打开；打包用 `SFileCreateArchive2`，
`dwRawChunkSize=0`。

它没有做 in-place 扩容：编辑流程是 unpack→staging→pack 新档，而不是我们的
“原块不动、块区末尾扩容、表区后移”。这是两条不同的容器路线。

### 2.4 触发器 / Galaxy

- Triggers：完整本地引用图、名字解析、搜索、重命名、graph-safe clone、
  shared-node-aware delete；
- Galaxy：parse、symbols、syntax diagnostics、安全文本 patch；
  **没有类型检查**（需要游戏 natives），Galaxy 语言服务来自 vendored
  `sc2-galaxy-toolkit`，锁在 `vendor/PINS.json`。
- 这条“语法诊断 + 无类型检查”的边界，正好是 GalaxyScriptCompiler 能补的。

### 2.5 测试启动

ADR 0006 记录了原版编辑器的 Test Document 协议：
复制到 `Maps\Test\EditorTest.SC2Map`、写 `EditorTest.SC2TestConfig`、
调 `SC2Switcher_x64.exe`，参数形如：

```text
-run Test\EditorTest.SC2Map -displaymode 2 -preload 1 -NoUserCheats
-reloadcheck -meleeMod Void -difficulty 2 -speed 2 -testconfig <abs>
```

它用固定的 `SC2MCPTest` 地图和 config 复刻这套流程；测试后解析 GameLogs、
Alerts、ScriptError。**没有 Bank 断言**，也没有“两轮加载”概念。

## 3. 强项

- 编辑面最宽：地形高度/纹理/pathing/cliff、放置物/区域、MapInfo v39 槽位、
  SC2Layout、本地化、触发器图、GameData 继承/引用。
- 安全模型最完整：staging、snapshot、dry-run、revision、rollback、diff、
  shared-object 隔离。
- 无损写入：span splice，不是整文件重写。
- 真实文档测试：6 张 ladder 图往返、编辑器打开、Gauntlet 验收图。

## 4. 短板 / 边界

- 不做运行时玩法断言：能证明“游戏起来了、日志没红字”，不能证明“技能真的造成伤害”。
- 没有 brief→plan→apply 的领域生成：没有单位/技能/音效/升级/合作指挥官生成器。
- 依赖 catalog 只读、不解析：父对象在依赖里时只能标 `unresolved`。
- 没有未打包 `.SC2Components` + `-testmod` 这条运行时迭代路径。
- MPQ 写入依赖 StormLib 编译产物；没有自写容器层。
- MITNC 的 “NO CLAUDE” 条款不是普通 MIT，不能直接搬代码。

## 5. 可借鉴到我们这边

| 借鉴点 | 落到我们哪 |
|---|---|
| 事务引擎（snapshot/dry_run/all-or-nothing/revision） | `analysis/vibe_editor.py` 的 apply/iterate：现在只有备份，应该包一层事务 |
| span-tracking XML splice | `analysis/editor_agent.py` 修改现有 catalog 时，避免整文件重序列化 |
| shared-object 检测 | 我们改 base unit 的 LifeMax/Armor 前，先判断这个对象是否被别的条目共享 |
| catalog domain 静态表 | 我们的 gamedata 生成器可以补全 109 个 domain，减少 `null domain` |
| 编辑器 Test Document 协议 | 我们已用 `-run/-testmod`，可对照它的 `SC2Switcher` 参数做兼容 |
| `unresolved` 语义 | 我们读依赖时，缺对象要区分“依赖没装”与“真的不存在” |

## 6. 结论

它是“地图编辑器 MCP”这条线里完成度最高的**通用工具层**。
我们和它的关系不是替代，而是上下半场：它把“改图”做深，我们把“改完证明它跑了”做深。
最值得先抄的是事务模型，不是工具清单。
