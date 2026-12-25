# 03 · SC2EditorToolkit

快照：`f8eef1c`（2026-12-22），SC2 Native Toolkit Attribution License
（使用/修改可以，公开产品/服务要写 “Uses SC2 Native Toolkit by VoVanRusLvSC2”）。
规模：191 files / 1.4 MB；101 个 Python 文件 / 8,327 行；19 个 C++ / 1,721 行；
7 个 PowerShell。
仓库：<https://github.com/VoVanRusLvSC2/SC2EditorToolkit>

## 1. 定位

它是 SC2EditorMCP 的**原生后端**，也可以单独通过 HTTP / MCP 使用。
核心不是“文件格式”，而是“把原版编辑器变成可编程服务”：

```text
Python worker (app/sc2native/)
  ├─ session.py        启动/持有隐藏 Editor
  ├─ data.py / data_audit.py   全量 catalog 遍历
  ├─ document_validation.py     保存/关闭/重开
  ├─ map_images.py / map_cameras.py / cutscenes.py / video.py
  ├─ jobs.py / report.py / revisions.py
  └─ mcp.py / http_transport.py
native/
  ├─ bridge.cpp / controller.cpp
  ├─ data_bridge.inc / data_audit_bridge.inc
  ├─ graphics_bridge.cpp / d3d_proxies.inc
  └─ cutscene_bridge.inc
```

## 2. 隐藏编辑器怎么跑

`docs/INPUT_ISOLATION.md` + `docs/NATIVE_DISPATCH.md` 记录得很细：

1. host 创建原版 `SC2Editor_x64.exe` 子进程，挂在私有桌面 `SC2Native-…`，
   放在 Job Object 里；
2. bootstrap DLL 在 Editor 进程内解析真正的初始化地址，确认主线程属于该进程，
   在恢复线程前排队初始化；
3. 只给**当前线程**装 CBT / CALLWNDPROC / GETMESSAGE 回调，模块参数为 null，
   不做跨进程 DLL hook；
4. 请求带文档、PID、GUI 线程、协议版本校验；不匹配 fail closed；
5. D3D9/D3D9Ex 代理丢弃鼠标光标定位/显示请求，光标逻辑上保持隐藏；
6. 不注入鼠标键盘、不切输入桌面、不 attach 用户正在用的 Editor；
7. 请求结束移除 request-local guard，DLL 和三个启动回调活到 Editor 退出。

它明确区分“看起来在跑”和“真的编译了”：Job SUCCEEDED 只代表执行完成，
还要看 validation/compilation/coverage 字段。

## 3. 能力模块

| 模块 | 内容 |
|---|---|
| Jobs | 每 server FIFO、进度、取消、deadline、持久历史、worker 恢复 |
| Data | 109 个 catalog 全量遍历、原始字段值序列化、精确字段查询/diff、类型化引用、JSONL 报告 |
| Editor | 私有副本启动、加载/Data 诊断、原生 save→close→disk reopen、组件比对 |
| Triggers | 原版 `Triggers XML → Galaxy` 生成 + 原生编译 |
| Galaxy | 精确 `.galaxy` 字节、SHA-256、artifact 下载、覆盖保护 |
| Objects | 不需 Editor，按 ID/type/name/owner/XY 搜索已保存放置物 |
| Terrain | 当前视口/保存相机/指定 XYZ 角度距离 FOV 的 PNG；完整 overhead PNG |
| Cutscene | 加载 `.SC2Cutscene`、选相机/时间、导出 PNG / H.264+AAC MP4 |
| MCP | 31 个工具的 windowed stdio 可执行文件 |

## 4. 证据口径（最值得学）

`docs/VALIDATION.md` 的 v1.0 验收：

- 109 catalogs、50,129 objects、7,367,409 次 field getter、0 getter failure；
- 103,197 条 typed catalog references；
- 26,041 个唯一 canonical file path，22,592 present / 3,449 absent；
- 新 Editor error 0；source/private archive hash 不变；
- 可见窗口 / 前台采样 / 输入桌面切换 = 0 / 0 / 0；
- 但 `validationPassed` 仍然是 **null**，因为
  `referenceAndFileValidationComplete=false`，存在未覆盖的 native 值类型。

这是“不知道就说不知道”的典范：不把“遍历完了”包装成“Data 全健康”。

## 5. 强项

- 原版编辑器真值：GUI 触发器编译、Data 全量遍历、保存/重开，别的工具很难替代。
- 输入隔离工程扎实：私有桌面、线程级 hook、D3D 光标抑制、文件身份校验。
- 证据完整：哈希、组件比对、覆盖率、失败矩阵、版本 pin。
- 独立可复用：HTTP + MCP 两种入口，SC2EditorMCP 只是它的一个消费者。

## 6. 短板 / 边界

- Windows x64 + 原版 Editor + 交互式用户会话；编辑器 build 适配是持续成本。
- 它不“创作”内容：不做 brief 解析、不生成单位/技能/合作数据，只做检查/审计/渲染。
- 原生 DLL/EXE 需要签名/哈希 pin，分发和升级复杂。
- 全量审计可能跑很久（默认 deadline 4 小时），不适合每次 apply 都跑。
- 自定义署名许可；代码不能无条件搬。

## 7. 可借鉴到我们这边

| 借鉴点 | 说明 |
|---|---|
| `validationPassed=null` | 我们的 verify 也可以区分 `passed / failed / unknown / unsupported`，不把“没查”说成“过” |
| 精确 Galaxy 字节 + SHA | 我们已有 SHA；可以再把“编译出的 Galaxy 与磁盘是否一致”做成显式检查 |
| save→close→reopen | 我们已有两轮进图；可加“容器写回后再解包逐成员 hash” |
| 覆盖率字段 | Bank 断言也应有 `checked / unchecked / unsupported` 三态 |
| 私有 worker 隔离 | 如果以后要接编辑器，不要抢用户前台；用私有桌面/隐藏窗口 |

## 8. 结论

它不是我们的竞品，而是“如果哪天必须借原版编辑器做真值”的最佳底座。
当前主线不需要接它；但它的**三态证据**和**输入隔离**两张牌，
应该直接影响我们 verify 的写法。
