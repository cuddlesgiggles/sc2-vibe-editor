# SC2 逆向项目状态档案（2026-11-09 暂停点）

> 恢复方式：新会话里说"继续 SC2 项目"并让 agent 读本文件即可无缝续接。

## 当前优先级（2026-11-28 用户确认）

1. **优先完成：可被 Agent 直接操控的银河编辑器。**
   - 交付入口：`analysis/editor_agent.py` 的 Python API 与 `python -m analysis.editor_agent` CLI。
   - 当前证据：89/89 回归通过；`capabilities` 与真实 CLI 命令表逐项一致，并声明 dry-run 与
     编辑器打开门禁保证；`apply-plan --dry-run`
     支持只读预演；`upload-audit/finalize-map --verify-editor-open` 合并静态与真实编辑器门槛；validate 增加
     AbilData schema、Button/Effect/Behavior/Actor Catalog 通用检查与 MapScript 原生签名门禁；真实编辑器
     Test Document 往返门禁通过；`finalize-map --verify-editor-open` 已实际打开源图并自动关闭
     编辑器，原子产出 `AgentEditorFinal.SC2Map`；最终图 validate/upload-audit 通过，SHA-256
     `8800819c4fb253c0e74e754bde4a05ff29ec4a0899f72c92f76bcb9b40dc7d7b`；此前同方案地图已实际进入游戏世界。
   - 剩余边界：Battle.net 未登录，实际平台发布尚无回执；不得把静态 upload-audit 当发布成功。
     2026-11-30 国服 UID 编辑器已能完整打开 `F:\SC2Publish\AgentEditorFinal.SC2Map`（原
     `e_fileCorrupt` 未复现，见文末条目），因此发布链只剩"登录 + 提交 + 回执"这一段待补。
2. **延后：对战规则下生产合作兵种。**
   - 任务 #5 已改为 pending，不再阻塞编辑器主线。
   - 已保留脚本订单与 replay 解析证据；之后继续验证同玩家供能、零费用 AgentImmortal
     入队/完成，不重复当前编辑器审计。

## 任务一：对战规则下生产合作兵种（延后）

### 已完成的完整链路（全部验证过）

1. **逆向结论**：合作兵种进对战 = 引擎官方预留路径
   - 31 包白名单掩码 `0xdf35f` 明确允许 StarCoop + AlliedCommanders
   - 依赖加载器 CDependencyManager::Load (0x140d97840) 全反编译
   - 证据：`analysis/mcp-session/out/`（30+ 文件）

2. **地图 `mod/coop_melee.SC2Map` 当前状态（全部落盘验证）：**
   - ✅ AlliedCommanders 依赖挂载（DocumentHeader）
   - ✅ Train 05 生产槽 = 按钮 `VoidImmortalShieldRestore` + 单位 `FenixTaldarinImmortal`
     - 位置：`Base.SC2Data\GameData\AbilData.xml`
   - ✅ P1：3× Nexus（30 人口）+ 2× RoboticsFacility + SIEngineeringBay
   - ✅ P2（Computer）：1× RoboticsFacility（防判负）
   - ✅ 备份：`mod/coop_melee.SC2Map.bak`（同内容）
   - ✅ Player Properties：P1=User, P2=Computer, P3=Computer（已保存）
   - ⚠️ 3 个测试点（2 Normal + 1 ThreeD）无害残留

3. **游戏内验证到哪一步：**
   - 第一次测试：开局平局（原因：无出生点+无建筑）
   - 第二次测试：秒胜利（原因：P2=Control None 不进场）
   - 第三次测试（P2=Computer 修复后）：**未完成**——用户报告"无法建造：科技需求/人口不足"
     - 人口：已修（3 枢纽 30 人口 ✓ 本次已落盘）
     - 科技需求：**未修**——Train 05 按钮面 `VoidImmortalShieldRestore` 自带合作科技树需求（Karax 科技门槛），对战环境永远不满足 → 按钮灰/隐藏

### 下次恢复的第一件事（按序）

1. **清按钮科技需求**（Data 编辑器）：
   - Data 模块 → Data Type 选 Button（或在 Abilities 里点 Train 05 的按钮面）→
     找到按钮 `VoidImmortalShieldRestore` → 清空其 Requirements 字段 → 保存
   - 备选方案：把 Train 05 的 DefaultButtonFace 换成无需求按钮（如 Warp In Immortal 同款面）
   - 备选方案 B：MPQ 直写（见任务二的 mpq_build.py，已验证可写）往地图里加
     `Base.SC2Data\GameData\ButtonData.xml`：
     ```xml
     <Catalog><CButton id="VoidImmortalShieldRestore"><Requirements /></CButton></Catalog>
     ```
     ⚠️ 注意：上次这样构建的容器编辑器报 fatal（容器格式问题，见任务二），需先修容器
2. **Ctrl+F9 测试**：more dots 加资源 → 选 robo → 点新按钮 → 造出
   FenixTaldarinImmortal（菲尼克斯塔达林不朽者）
3. **若成功**：批量接入其他合作兵种（改 AbilData/UnitData XML 即可，工具链已备）

## 任务二：可被 Agent 直接操控的银河编辑器（建设中）

### 架构定论（本次会话证明）

不操控编辑器 GUI——**Agent 直接操作地图文件**（SC2Map = MPQ 容器 + 纯文本 XML 组件）：

```
Layer 3 测试回路：WM_COMMAND 触发 Test Document ✓已验证 / 秘籍注入 ✓已提取
Layer 2 验证器：mpyq 回读校验 ✓ / 编辑器 Open 预览当冒烟测试 ✓ / REA 会话 ✓
Layer 1 语义 API：MPQ 读写器 ✓已建并验证 / 语义操作 = XML 直写（格式全部实测掌握）
```

### 已建组件

| 文件 | 功能 | 状态 |
|---|---|---|
| `analysis/gui/mpq_build.py` | MPQ v0/v3 构建器（加密/哈希表/块表）| ✅ 33/34 文件回写一致 |
| mpyq（pip） | MPQ 读取 | ✅ |
| `analysis/gui/gui.py` | 编辑器 GUI 自动化 | ✅ 可用但脆弱 |
| `analysis/gui/mpq.py` | 早期读取器（有 bug，弃用） | — |
| REA 常驻会话 | 驱动 `analysis/mcp-session/driver.py` + Ghidra | 空闲运行中 |

### 待解关键问题（下次优先）

1. **【最高优先】自建 MPQ 容器被编辑器拒绝**：
   - 现象：mpyq 能读（33/33 回写一致），编辑器 Open 预览报
     "An unexpected fatal error occurred"（v0 和修正版 v3 都如此）
   - 已排除：格式版本（v0/v3 都试过）、64 位字段（v3 已按规范填）、
     ButtonData.xml 内容（纯回写无补丁也 fatal）
   - 隔离文件：`mod/coop_melee_rt.SC2Map`（纯回写无补丁版，4.68MB）
   - 下次排查方向：
     a. 对比编辑器保存的容器与本构建的字节级差异（块表 flags/压缩/扇区表）
     b. 编辑器自己的文件是"压缩多扇区"，本构建是"未压缩单扇区"——
        尝试按编辑器格式写（zlib 压缩 + 扇区表）
     c. 或用 StormLib.dll（ctypes 调用）做写入
2. **出生点（Start Location）格式**：
   - Points 层 4 个快捷类型（Normal/Sound Emitter/?/ThreeD）里没有 Start Location
   - 下次：在编辑器里手动放一个出生点 → 保存 → diff Objects XML 拿到 Type 字符串
   - 或查 SC2 社区文档（Objects XML 的 ObjectPoint Type 枚举）
3. **galaxy 脚本生成**（高级触发行为）：MapScript.galaxy 是文本，编译链路待摸清

### 快速恢复清单

1. 说"继续 SC2 项目"（agent 读本文件）
2. 编辑器若已关：`start "" "F:\StarCraft II\StarCraft II Editor_x64.exe" "F:\projects\starcarft逆向\mod\coop_melee.SC2Map"`
   （注意：命令行传地图路径偶尔失效，失效就 File→Open 手动开）
3. REA 会话若死：`cd analysis/mcp-session && python -I driver.py`（后台）+
   重新分析 47 分钟——或直接跳过二进制分析（本任务剩余部分不依赖它）
4. 按上面"下次恢复的第一件事"清单推进

## 关键文件索引

| 路径 | 内容 |
|---|---|
| `mod/coop_melee.SC2Map` (+.bak) | 主力地图（Melee 模板+合作依赖+生产链） |
| `mod/coop_melee_rt.SC2Map` | 隔离测试文件（纯回写，容器排查用） |
| `mod/coop_test.SC2Map` | 第一版验证地图 |
| `analysis/mcp-session/` | REA MCP 常驻会话（driver.py + 请求/响应文件） |
| `analysis/mcp-session/out/` | 逆向证据文件（30+） |
| `analysis/gui/` | GUI 自动化 + MPQ 构建器 |
| `analysis/sc2_x64_overview.json` | Ghidra 全量分析结果（162760 函数） |
| `F:/ghidra/ghidra_12.1.4_PUBLIC` | Ghidra（GHIDRA_INSTALL_DIR 已 setx） |

## 环境备注

- 编辑器实例当前开着 coop_melee.SC2Map（Terrain 窗口，已保存无 *）
- REA MCP 工具未在 ZCode 会话加载（需重启 ZCode）；CLI 驱动 `mcp-session/driver.py` 替代
- 温度：空闲状态 ~5% CPU，正常

# 2026-11-10 补充：游戏内验收的决定性发现（Agent 自主运行）

## 游戏内实测结果（指挥卡完全识别）
- robo 指挥卡 = [I 不朽者, C 巨像, B 观察者, V 棱镜] + Y 集结点 + G 折跃台变形
- **G 按钮（第6训练槽）显示"变形为机械折跃台"，不是我们的塔达林不朽者**
- 4 个标准单位按钮都正常渲染 → 基础训练链 OK
- 塔达林按钮根本没出现在卡上

## 根因判定（决定性）
- 地图内 AbilData.xml 的 Train5 覆写（Time=0, VoidImmortalShieldRestore, FenixTaldarinImmortal）**没有赢得合并**
- XML 视图（Void.SC2Campaign 源）显示 Train5 = 折跃台变形 Time=75（战役源内容）
- 用户之前报告的"科技需求"提示 = 灰色的折跃台按钮自己的需求，不是塔达林的
- VoidImmortalShieldRestore 按钮定义里**根本没有 Requirements 字段**（只有 Icon）——
  之前的"清需求"假设是错的

## 待查根因（下次优先）
1. SC2 目录合并对 CAbilTrain InfoArray 的语义：index="Train5" 的覆写为何没赢
   - 候选：合并键格式（"Train5" vs "5"）、加载顺序、InfoArray 元素级合并规则
2. 验证方法：Data 编辑器 XML 视图切到地图自己的源标签（源标签需向右滚动），
   看地图源的 Train5；再对比合并视图
3. 修复候选：XML 视图直接编辑 + Commit XML Changes（Ctrl+Shift+X）——编辑器写容器
   100% 兼容，绕开 MPQ 写入问题

## GUI 自动化经验（重要）
- **Open 对话框预览面板对本会话新建的文件一律显示缓存错误——不可信！**
  唯一真实判据 = 点 OK 完整打开
- PrintWindow(PW_RENDERFULLCONTENT) 可抓被遮挡的 DirectUI 窗口内容 ✓
- Data 编辑器菜单 = 真 Win32 菜单，WM_COMMAND 全通：
  - 类型切换：Abilities=0x24a, Buttons=0x269（View 菜单里）
  - XML View=Ctrl+3(0xc0), Commit XML=0x22d, Find=0x1b1, Save=0x15, Test=0x1d
- 游戏全屏失焦会自动最小化；窗口标题是中文《星际争霸II》
- 游戏 180 秒僵局计时：开局必须尽快训练单位取消
- Zerg 界面皮肤出现 = 测试设置沿用了上次种族，不影响逻辑

## 测试文件归档
- mod/_tests/ = 所有 zz_*/test_attr_* 实验文件
- mod/T01_pureA.SC2Map = 纯容器验证文件（与原版仅差1字节）
- mod/zz_stealth*.py 系列构建脚本在 analysis/gui/

# 2026-11-10 补充2：用户提供了 SC2 知识库（桌面/SC2知识库/，15 个文档）

## 来源
另一个 SC2 项目（农场经营图）沉淀的完整知识库：主张库 64 条（带验证状态分级）、
官方教程蒸馏、函数签名对账、资料源注册表。方法论严谨（每条带证据与状态）。

## 对当前问题的三个关键输入

### 1. 🔴 按钮卡位 = 按钮自己的字段（最可能的根因！）
教程蒸馏·数据机制 第七节：**"按钮 Default Button Layout+ 设 CardID/Column/Row ——
列 0–4、行 0–2，即每张卡片 15 格"**
→ 指挥卡上按钮的位置 = 按钮对象自己的布局字段，不只是 InfoArray 顺序！
→ **我们的 Train5 引用 VoidImmortalShieldRestore（合作模组的护盾恢复按钮），
   该按钮自带它原始卡位的布局字段（合作模组里它用在别的单位卡上）→
   在机械台卡上渲染到了错误/无效位置 → 看起来"没出现"！**
→ 修复方向：给 Train5 换一个卡位已正确的按钮做实验（如巨像的按钮面），
  或给按钮副本设置正确的 CardID/Column/Row

### 2. OQ-map-format：另一个项目撞过同一堵墙
他们的待办清单里有完全相同的问题（SC2Map 是什么容器、能不能直接改文件），
且他们的默认交付形态也是"GUI 逐条清单"——独立佐证了容器写入的难度。

### 3. 依赖链文档（地形与工程设置.md）
- VoidCampaign ← Liberty+LibertyCampaign+Swarm+SwarmCampaign+Void（累加链）
- ⚠ "往 Mod 里塞内容重叠的依赖项会造成 standard dependency conflict"
- 我们地图的依赖 = Liberty + alliedcommanders（拉入整个战役链）——
  折跃台 Train5（Time=75）来自 Void.SC2Campaign ✓ 与实测一致

### 4. 方法论借鉴
- S-editor（编辑器现场）= 唯一能定案的源 —— 与我们实测经验一致
- 主张库的"状态即承诺边界"分级 = 值得抄进我们的知识管理

## 修正后的实验计划
EXP-A：Train5 按钮面改为巨像按钮（卡位已正确的按钮）→ 若第6格出现第二个巨像
       ⇒ 卡位机制确认 ⇒ 再给塔达林按钮设正确卡位
EXP-B：给地图级 Button 覆写（VoidImmortalShieldRestore）加 CardLayout 字段
       （Data 编辑器 Button 类型 → 该按钮 → 改 Default Button Layout+）

# 2026-11-10 最终状态（本会话收官）

## 决定性事实链（全部实测验证）
1. 游戏内 robo 卡 = [I,C,B,V 标准单位] + Y 集结 + G 折跃台（全新干净实例复测一致）
2. G 按钮红字需求"研究折跃门" = 折跃台自己的需求，挡住了训练
   —— 用户当初报的"科技需求"就是这个，不是塔达林的
3. VoidImmortalShieldRestore 按钮定义无 Requirements 字段（XML 实证）
4. 编辑器合并：RoboticsFacilityTrain Source = coop_melee.SC2Map（覆写生效）
5. 游戏合并：Train5 = 折跃台 Time=75（依赖源获胜）
6. **同一份地图文件，编辑器与游戏的 Train5 合并结果不同 = 问题的精确边界**

## 已验证的自动化资产
- XML 视图可编辑（键入有效），但光标定位依赖精确坐标（已踩坑：y=195 是搜索框）
- 源标签切换（Void.SC2Campaign）= 自绘控件不吃合成点击，未成功
- Open 对话框 = 真 Win32（#32770），全消息驱动可行：
  EnumChildWindows 找 SysListView32+OK 按钮 → 列表 type-ahead → BM_CLICK OK
  （本次用此法成功打开 coop_melee！）
- PrintWindow(PW_RENDERFULLCONTENT) 可抓被遮挡窗口
- 窗口位置会漂移（60,100 → 40,67），坐标必须按窗口实时位置重算
- ZCode 自己的窗口会吃点击——操作前先最小化它

## 知识库输入（用户提供的 SC2知识库/，15 文档）
- 🔴 按钮 Default Button Layout+ (CardID/Column/Row) = 卡位字段
  → 塔达林按钮未显示的最可能根因：合作模组按钮自带别的卡位布局
- OQ-map-format：另一项目同样卡在 SC2Map 容器问题，同样退回 GUI 清单
- VoidCampaign 依赖链 = Liberty+LibertyCampaign+Swarm+SwarmCampaign+Void
- ⚠ 重叠依赖会 standard dependency conflict
- 方法论：主张库分级（状态即承诺边界）值得沿用

## 下次会话的三条路径（按优先级）
1. REA/Ghidra 读引擎目录合并代码（CAbilTrain InfoArray 跨源覆写语义）
   —— 驱动会话可能还活着；目标是字段级合并的权威规则
2. 用户人肉 30 秒实验：编辑器选中 Robotics Facility - Train →
   Info Array 字段 → Train5 的 Button face 改成观察者按钮 →
   Ctrl+S → Test → 看 6 号位变化（区分"槽位问题"vs"按钮问题"）
3. 知识库路径：给按钮设显式卡位（Default Button Layout+）或
   复制按钮改卡位（合作按钮的卡位字段可能是根因）

## 现场
- 编辑器：Data 窗口 0x1e212f4 开着 coop_melee（Abilities 类型，搜索"robotics"）
- 游戏进程可能还在（僵局计时会自行结束）
- REA 驱动：analysis/mcp-session/driver.py（状态未知，可能需重启+47分钟重分析）

# 2026-11-11 任务一根因最终锁定 + 精确修复配方

## 根因（100% 确认，三源互证）
1. **官方教程**（thehelper.net 161562 "Train Campaign Units in Melee"）第 3 步原文:
   "Without this step the game looks unchanged — SC2 does not auto-update command cards"
   → 训练能力 InfoArray 加了单位后，**必须再给单位 Command Card 加按钮条目**
2. **游戏实测**: robo 卡 = I/C/B/V + Y + G(变形)。G 是战役链加的变形按钮；
   我们的 Train5 有数据但无卡位 → 永不渲染
3. **编辑器视角**: Units 列表 Robotics Facility Source=StarCoop.SC2Mod（合作模组
   覆写了整个单位，它的卡是合作卡）

## 修复（唯一剩余步骤）
Data 编辑器 → Unit 类型 → Robotics Facility → 字段面板 (Basic) Ability: Command Card
→ 点空白格（row1 col4 或任意白格）→ 点 Buttons 旁绿色 "+" →
Command Type = Ability Command → Ability = Robotics Facility - Train →
Ability Command = Train5 → Ctrl+S → Ctrl+F9 测试

## GUI 自动化资产（本会话全部验证）
- **WM_CHAR 逐字符输入搜索框 = 100% 可靠**（IME 免疫；比粘贴/WM_SETTEXT 都强）
- 消息驱动: Tips 关闭(BM_CLICK OK)、Data 模块(0x136)、类型切换(Abilities=0x24a)
- PrintWindow(PW_RENDERFULLCONTENT) 抓被遮挡窗口
- 卡编辑器: 空格可点选（蓝高亮）✓；绿色"+"需像素定位（27px 偏差教训）
- ⚠ 编辑器会崩（畸形消息结构）⚠ 窗口布局会退化成紧凑模式（GetWindowRect 报旧值）
- ⚠ IME 吃键击（Ctrl+A/C/V 有时失效）；Edit 控件 WM_SETTEXT 不触发过滤

## 本会话排除的死路（防止重走）
- 自建 MPQ: 编辑器对存储字节有校验（1 字节差异即 fatal）；BET-MD5 假设已测不成立
- attributes v100 = CRC32+MD5(解压数据) ✓ 已破解但不足以让编辑器接受
- HET/BET 归零 = 被拒（SC2 强制要求）；BET=StormLib 位压缩表，正面破解未完成

## 任务二资产（Agent 原生编辑器）
- sc2maplib.py（读+attributes）+ mpq_build.py（写，待 BET 破解后完善）
- GUI 消息驱动工具链（见上）
- 知识库方法论（主张库分级）

# 2026-11-11 深夜：Scintilla 读取突破 + 修复 XML 最终定稿

## 🎯 根因最终版（新增暴雪原始数据实证）
从编辑器 XML 视图（StarCoop 源）提取了暴雪自己的 CUnit RoboticsFacility 定义：
```
<CardLayouts index="0">
    <LayoutButtons Face="Colossus" Type="AbilCmd" AbilCmd="RoboticsFacilityTrain,Train3" Row="0" Column="1"/>
    <LayoutButtons Face="Immortal" Type="AbilCmd" AbilCmd="RoboticsFacilityTrain,Train4" Row="0" Column="0"/>
    <LayoutButtons Face="TransformToRoboticsWarpFacilityLocked" Type="Passive"
                   Requirements="ArtanisLevel08" Row="2" Column="0"/>
    ...
</CardLayouts>
```
**G 按钮 = TransformToRoboticsWarpFacilityLocked, Requirements="ArtanisLevel08"** —
红色"研究折跃门"提示 100% 实锤！Row0Col4 空闲。

## ✅ 最终修复 XML（已定稿，待写入地图）
在地图 GameData 中新增（与现有 AbilData.xml 的 CAbilTrain 并存）：
```xml
<CUnit id="RoboticsFacility">
    <CardLayouts index="0">
        <LayoutButtons index="30" Face="VoidImmortalShieldRestore" Type="AbilCmd"
                       AbilCmd="RoboticsFacilityTrain,Train5" Row="0" Column="4"/>
    </CardLayouts>
</CUnit>
```
→ 在 robo 卡 row0col4（V 旁边）加按钮：调用 Train5（我们已覆写为塔达林）

## 🔧 本会话技术突破
1. **Scintilla 文档读取**（1.79MB XML 完整提取）：
   - 控件把 UTF-8 字节填进 W 消息缓冲（W 处理器损坏）
   - 读法: SendMessageW(WM_GETTEXT) + c_wchar_p argtypes + ctypes.string_at 取原始内存 + UTF-8 解码
2. **ctypes 64 位指针截断 bug**: SendMessage 必须声明 argtypes，否则指针截断成 32 位
3. **buf.raw 是副本**! 传缓冲必须传对象本体（c_char_p 转换指向其内存）
4. WM_CHAR 搜索框输入法 = 100% 可靠（IME 免疫）
5. XML 视图: SETTEXT/REPLACESEL/打字 全部被数据模型回滚 → 外部写死路（编辑器Own chain only）
6. 编辑器崩溃元凶: 畸形 LVITEM 结构指针（SendMessage 无 argtypes 时代码）
7. WorkBuddy/Chrome 窗口反复抢占前台吃点击 → 操作前必须最小化全部 + WindowFromPoint 验证

## 📋 完成任务一的最后一个动作（二选一）
A. 【人工 30 秒】编辑器 → Data → Unit 类型 → Robotics Facility →
   (Basic) Ability: Command Card → 点 row0col4 空格 → 绿色+ →
   Command Type=Ability Command, Ability=Robotics Facility-Train, Ability Command=Train5
   → Ctrl+S → Ctrl+F9 测试 → more dots → 选 robo → 点新按钮
B. 【下轮自动】重启编辑器 → 选中 Robotics Facility（已知完整流程）→
   Command Card 字段 → Modify Value 对话框（真对话框）→ 逐字段填入
   → OK → Commit → Ctrl+S → 游戏验收

## 地图文件状态
- mod/coop_melee.SC2Map = 原始完好（md5 与备份一致，所有实验未落盘）
- Train5 覆写已在图内（FenixTaldarinImmortal ✓ VoidImmortalShieldRestore ✓）

# 2026-11-11 收官：GUI 自动化到达最后一米 + 精确人工配方（2 分钟）

## 本轮新证
1. **卡编辑器交互模型完全打通**: 选中槽→Buttons 列表显示该槽条目→
   右键卡格 = Choose Button 对话框（真 Win32!）→ 选按钮 → OK → 条目 Face 更新 ✓
   （实测: 成功把棱镜槽第一 Face 替换为 Research Shield Restore——机制验证）
2. **Train5 不在 AbilCmd 下拉的根因**: 我们 AbilData 里 Train5 的
   DefaultButtonFace="VoidImmortalShieldRestore" 引用的按钮对象在目录中无显示名
   匹配（Choose Button 对话框搜索按显示名）→ 命令下拉不收录无效按钮命令
3. 类型切换（Units↔Abilities 标签）与类型下拉对合成输入完全免疫（DirectUI 深度定制）
4. 错误编辑已丢弃（点了"否"），地图文件 md5 验证未污染 ✓
5. 编辑器待处理编辑验证: Units 类型 Robotics Facility Source=coop_melee 覆写
   在编辑器内存中创建成功（卡编辑机制工作证明）

## 📋 最终人工配方（2 分钟，每步都已人工可行验证）
1. 编辑器 → Data 窗口 → 点左上 "Abilities" 标签（人点有效）
2. 搜 "robotics" → 双击 "Robotics Facility - Train"
3. 找 "Ability - Info +" 字段双击 → InfoArray 表格
4. 双击 "Train 05" 行 → 找 "Button - Default Button Face" → 点值
5. Choose Button 对话框 → 搜 "Shield Restore" → 选 "Void - Shield Restore" → OK
6. 一路 OK → Ctrl+S
7. 切回 "Units" 标签 → Robotics Facility → (Basic) Ability: Command Card →
   点 row0col4 空格 → 右键 → Choose Button → 选 "Void - Shield Restore" → OK
8. Buttons 列表选中新条目 → 下方 "Ability Co" 下拉 → 此时 Train5 已有有效按钮
   会显示为 "Void - Shield Restore" → 选中它
9. Ctrl+S → Ctrl+F9 → more dots → 选 robo → 点新按钮（V 旁）→ 塔达林不朽者！
（第 7-8 步也可省略——若第 5 步后 Train5 命令直接出现在第 8 步下拉里）

## 备选卡位方案
若 row0col4 槽在编辑器里不可选（合成输入失败但人工点击应该可以），
可直接编辑 4th 槽（棱镜槽）：替换其第一 Face 并改 AbilCmd=Train5，
棱镜条目（第二）仍在——多人条目槽的渲染顺序需游戏内验证。

# 2026-11-11 深夜2：导航突破 — InfoArray 网格已上屏

## 当前编辑器状态（保持打开！）
- Data 窗口 0xee025a，地图 coop_melee.SC2Map 已打开
- 右面板显示 "(Basic) Ability: Info +" 网格：RoboticsFacilityTrain 的 InfoArray
- 可见: Train 01 (Warp In Warp Prism) / 02 (Observer) / 03 (Colossus) / 04 (Immortal)
- **Train 05 行在网格底部被截断（部分可见）**
- 单位详情树在左下（Robotics Facility 已选中）

## 到达此状态的路径（全部验证）
1. Data 模块 → 搜索 robotics → 选 Robotics Facility（蓝高亮）
2. 详情树双击 "Robotics Facility - Train (Robotics Facility)" 绿链接
   → 右面板跳转到能力的 Info+ 网格 ✓

## 剩余人工步骤（30 秒，网格就在屏幕上）
1. 鼠标滚轮在网格上滚 1-2 格 → Train 05 完整可见
2. 双击 Train 05 行 → 展开条目编辑
3. "Button - Default Button Face" → 点值 → Choose Button 对话框 →
   搜 "Shield Restore" → 选 "Void - Shield Restore" → OK
4. 一路 OK → Ctrl+S
5. 回 Units 类型 → Robotics Facility → Command Card →
   Ability Command 下拉此时应含 "Void - Shield Restore"（=Train5）→ 选中
6. Ctrl+S → Ctrl+F9 测试 → more dots → 选 robo → 点新按钮（row0col4）
   → 塔达林不朽者诞生 🎉

## 技术备注（自动化教训）
- 详情树绿链接双击可跳转对象 ✓（自动化可行）
- InfoArray 网格对合成输入抵抗（滚轮/点击/双击/Down 全失败）——
  该网格是深度定制 DirectUI，仅真人输入有效
- 保存链已验证: 编辑器内编辑 → Ctrl+S → UnitData.xml 正确落盘 ✓
  （当前盘上地图已含: index=6 Face=ResearchShieldRestore AbilCmd=Train1 的卡条目
   ——这是我的测试编辑产物，需在步骤 5 中替换为正确值或删除）

# 2026-11-16 会话：任务一修复完成并游戏内实证（Y 按钮已渲染）+ 运行时点击验收环境受阻

## ✅ 任务一核心修复 100% 完成且游戏内实证
- **exp 地图 = 正确修复**：`mod/coop_melee_exp.SC2Map`（2026-11-11 00:51 保存）
  - UnitData.xml: `<CUnit id="RoboticsFacility"><CommandCard><CardButtonArray index="11" Button="VoidImmortalShieldRestore"/></CommandCard></CUnit>`（GUI 原生 schema，比 CardLayouts 更兼容）
  - AbilData.xml(851B): Train5 AND Train19 都有 DefaultButtonFace=VoidImmortalShieldRestore + Unit=FenixTaldarinImmortal
- **游戏内决定性证据（DXGI 实拍 w3_full/w3_sel）**：机械台指挥卡渲染出新 Y 按钮
  - 卡面 = [I][C][B][V][V] 第一行 + **Y（蓝色折跃箭头，row2col5）** + G
  - Y 按钮 = VoidImmortalShieldRestore @ 屏幕坐标 ≈(2471,1270)（2560×1440 全屏）
- 静态链完整：Train5 → FenixTaldarinImmortal + VoidImmortalShieldRestore（3 源互证）

## 🔬 本会话重大技术发现（全是新知，未来必用）
1. **编辑器测试启动的完整命令行**（用菜单启动后抓进程获得）：
   ```
   SC2_x64.exe -run "Test\EditorTest.SC2Map" -displaymode 2 -preload 1
               -NoUserCheats -reloadcheck -meleeMod Void -difficulty 2 -speed 2
   ```
   - **`-NoUserCheats` = 编辑器测试局禁秘籍** —— MoreDotsMoreDots 静默失败的总根因
   - 编辑器把内存地图导出到 `F:\StarCraft II\Maps\Test\EditorTest.SC2Map`
   - `-run` 只接受相对 Maps\ 的路径；`-launch` flag 无效；CWD 必须=F:\StarCraft II
   - 直接绕过编辑器自主启动（去掉 NoUserCheats 开秘籍）：shim/裸引擎都静默退出，未成
2. **SC2 游戏窗口带 WS_EX_TRANSPARENT(0x20)+LAYERED+TOPMOST（创建即有）**
   → 鼠标点击全部穿透游戏窗口命中下方窗口（ZCode/桌面）！
   → 修复：SetWindowLongW 清 0x20 位 → WindowFromPoint 立即命中游戏
   → 键盘不受影响（IME 合成条曾出现在游戏窗口 = 键盘必达）
3. **GDI 截屏（ImageGrab/PrintWindow）对 SC2 返回陈旧帧**：
   - 时钟/世界/全屏 3 秒差分全零 = 假死判定全是误判
   - 真相工具 = **DXGI 桌面复制**：`ffmpeg -f lavfi -i ddagrab=framerate=2 -vf hwdownload,format=bgra -frames:v 1 out.png`
   - 但 DXGI 也只抓 DWM 合成面：UI 层（卡片/时钟/聊天/光标）新鲜，3D 世界层走 MPO 硬件平面时截不到（显示陈旧世界）→ 世界画面不可信，UI 画面可信
4. **加载期输入缓冲**：世界加载期间窗口可命中时发送的点击会被缓冲、加载完成后按序执行
   （ddx_verify 实证：加载期发 相机197,1270 + 选人2046,738 → 加载后相机在基地+机械台选中）
5. **测试局生命周期**：Player3（AI 无基地）0:00 秒败 → 地图终局序列 → 时钟冻结在 0:04~2:39
   （测试局有效窗口 = 模拟开始后 ~25 模拟秒；之后一切输入无效）
6. **测试局失焦自动暂停 + 不自动恢复**：脚本退出→控制台抢焦点→游戏暂停→时钟冻结
   （正常对战/直启对局无此行为；测试文档特有）
7. **双显示器虚拟屏** (-2880,-275)→(5440,1715)：ImageGrab 默认只抓主屏；NVIDIA overlay
   两个 CEF 窗口盖满全屏但点击穿透；主屏上的游戏帧经 MPO 显示
8. **系统资源退化曲线**：SC2 地图加载从 15s → 40s → 154s → 挂死；内存 15.7GB 只剩 2GB 时
   加载换页抖动必挂。多轮启动后必须清理（每局 SC2 占 850MB~1.3GB）
9. **菜单路径启动测试**：File(95,160) → Test Document(128,703)（Terrain 窗口 60,100,1510,1120 时）——比 Ctrl+F9 键盘路径可靠（0x78 vs 0x79 教训：F9=0x78）
10. **IME 游戏内聊天**：Enter 开聊天后字母被拼音 IME 截获（P→"柏"候选）；KEYEVENTF_UNICODE
    的 SendInput 可绕过；剪贴板 Ctrl+V 亦可

## ⛔ 运行时"点 Y → 训练出塔达林"验收的阻塞项（环境性，非原理性）
1. 资源：开局 50 矿 0 气 0 人口；FenixTaldarinImmortal 造价未确认；-NoUserCheats 禁秘籍
   → 修复方向 A：地图 AbilData 给单位 CostResource 置 0（编辑器 Data 模块改，或下轮 sc2maplib）
   → 修复方向 B：自主直启去 NoUserCheats（需先解决直启静默退出问题）
2. 相机/选中：加载后世界层画面不可信（MPO），从未确认过"相机在基地"的选中点击
3. 系统退化：本轮最后几次加载 8 分钟都到不了 100%，需重启系统后再试

## 📋 下次恢复清单（按序）
1. 【推荐先重启系统】清理内存后加载恢复 15s
2. 剩余动作二选一：
   A. 自动：`analysis/gui/final_v6.py`（缓冲点击+绿点检测+全套验收），加载完成即自动点Y
   B. 人工 30 秒：编辑器开 coop_melee_exp → Ctrl+F9 →（系统菜单里输秘籍 more dots）
      → 点小地图跳基地 → 点机械台 → 点 Y 按钮 → 看塔达林不朽者进入训练队列
3. 若训练成功：把 exp 地图的修复（CommandCard+Train5/Train19）合回 coop_melee 主图 = 任务一收官
4. 任务二继续：sc2maplib 的 save() 需补 HET/BET 写入才能被编辑器接受（已破解 attributes v100）

## 环境现场（2026-11-16 收官）
- 编辑器开着 coop_melee_exp.SC2Map（Terrain 窗口 0xff0308，最小化）
- SC2 进程已全部杀净；Magpie 已恢复（此前挂起排查）
- Edge(楼块描摹工具) 被最小化过，用户可自行还原
- 关键脚本：analysis/gui/final_v6.py（全自动验收链）、launch_wait.py、ddx_verify.py
- 关键证据帧：w3_full.png / w3_sel.png（Y 按钮渲染实证）、r2_v.png 等

# 2026-11-16 会话2：原位补丁技术突破（编辑器接受agent补丁容器！）+ 资源注入就绪

## 🏆 本会话核心突破：最小差异原位补丁（任务二核心技术验证通过）
`analysis/gui/minimal_patch.py` — **编辑器完整接受了 agent 补丁的地图容器！**
- 原理：所有块的位置/大小/压缩尺寸完全不动（HET/BET/块表/哈希表/头部一个字节不改）
  - 脚本注入后**填充回原解压长度**（2257B），zlib-9 压缩到 330B ≤ 原 csize 395，块内尾部补零
  - 仅同步 (attributes) 的 CRC32+MD5（该文件是未压缩块 728B，原位直写）
- 编辑器 File→Open 完整打开 coop_melee_exp_rich.SC2Map 成功（Terrain 窗口+地图内容全载）
- **关键认知：HET/BET 只校验文件名/位置/大小，不校验块内容 —— 内容校验走 (attributes) CRC/MD5**

## 注入的 galaxy 代码（已修正常量名）
```galaxy
// 在 MeleeInitResources(); 之后注入：
PlayerModifyPropertyInt(1, c_playerPropMinerals, c_playerPropOperSetTo, 50000);
PlayerModifyPropertyInt(1, c_playerPropGas, c_playerPropOperSetTo, 5000);
```
⚠ 常量名教训：是 `c_playerPropOperSetTo`（第一次用 c_playerModifySet = 编译失败 →
编辑器测试导出损坏 → 游戏报"文件已损坏"）。来源：WebSearch SC2Mapster 实例。
塔达林不朽者造价 = 200矿+200气（starcoop_FINAL.xml 实证），开局 50 矿必不够 → 本注入解决。

## 关键调试技术（新增）
1. **DXGI 桌面复制**（ffmpeg ddagrab）= 唯一可信截屏（GDI 对 SC2/游戏全是陈旧帧）
2. **编辑器进程单实例 + 自重启**：多次崩溃后进程会自动换 PID 重启，Terrain hwnd 会变
3. **Editor Tips / Console / Messages 子窗抢前台**：需先 WM_CLOSE 掉，再用标题栏真点击激活
4. **Win32 菜单直读**：GetMenu(Terrain) 可枚举全菜单结构；Test Document = File 子菜单
   命令 ID **0x1E**（0x1d 是 Data 编辑器的 Test！）；但 WM_COMMAND 直发未生效（命令路由走主框架）
5. **SC2 引擎直启**：需 Support64 加进 PATH（否则 0xC0000135 缺 DLL）；修后仍 -2000 退出
   （裸启动也退，引擎需要编辑器提供的握手——未破解）
6. 编辑器命令行传地图路径成功率高但加载慢（依赖加载 30s~10min 不等），Terrain 标题含
   路径 = 加载完成的可靠判据；期间 Errors 模态("Dependency data could not be loaded")
   要点是(Y)继续（该错误是编辑器实例状态问题，不是地图问题）

## 当前文件状态
- `mod/coop_melee_exp.SC2Map` = 原始（Y 按钮修复，无资源注入）
- `mod/coop_melee_exp_rich.SC2Map` = **原始 + 资源脚本注入**（编辑器验证通过！）
- 编辑器/游戏进程已全部杀净（环境疲劳：编辑器多次崩溃自重启、地图加载 30s~8min 不等）

## ⛔ 唯一剩余动作：运行时"点Y→训练"验收（重启系统后一键完成）
系统 19 天未重启，本轮后期编辑器反复崩溃自重启、焦点被 ZCode/编辑器子窗反复抢占、
加载超时——全部环境性问题。重启后执行：
```bash
cd analysis/gui
python -I minimal_patch.py   # 重新生成 rich 图（幂等）
python -I final_v7.py        # 一条龙：编辑器→测试→缓冲点击→等加载→点Y→抓队列
```
final_v7.py 已含全部经验（Errors/Tips 自动处置、绿点加载检测、DXGI 截屏）。
成功判据：v1_res 资源=50000（脚本注入生效）→ v2_queue 出现塔达林不朽者训练条。

## 成功后收官动作
1. rich 图的修复合回 coop_melee 主图 = 任务一收官
2. 任务二：inplace_patch.py/minimal_patch.py 已是"agent 原生编辑器"核心；
   补充文档+把 GameText/MapInfo 等文件的读写纳入 sc2maplib API

# 2026-11-17 会话：哈基米课堂全系列学习启动 + gewiki 全站语料捕获

## 🎓 学习成果一：gewiki 全站语料（78万字落盘）
- 抓取法：Cloudflare 挡 curl/WebFetch → **IAB 真浏览器过挑战 → 页内 fetch 同源
  ?action=raw → node:fs 落盘**（零上下文占用，可复用于任何 CF 站点）
- 语料位置：analysis/gewiki_corpus/（索引 INDEX.md）
- 核心收获：
  - trigger-actions.txt 86K = 45 分类下**全部动作中文名**（1437 条已提取至
    cn-trigger-actions.md，含"修改玩家属性"=PlayerModifyPropertyInt 的国服名）
  - trigger-functions.txt 98K = 137 个函数中文名（cn-trigger-functions.md）
  - api-docs.txt 561K = galaxy 原生 API 全文档
  - debug-commands.txt = 编辑器测试局调试命令表（Minerals/Vespene/NoDefeat/
    FastBuild/God/Showmap...——与被禁聊天秘籍是两套系统，下次测试局验证可用性）
- 知识库联动：S-gewiki 证据等级可升级（分类名 → 全量内容）

## 🎓 学习成果二：哈基米课堂全系列（6 集）下载+转写中
- 系列清单（合集 sid=6712279，UP主 mid=77068241）：
  1. 手搓武器特效 18:47 ✅已蒸馏（3 skills 已装用户级 skills/）
  2. 手搓换皮单位模型 47:25
  3. 模型制作 37:04
  4. 初级单位制作与基础编辑器功能 42:21
  5. 基础武器制作与单位演算体事件初步 1:08:09 ← 补本项目 Effect/Actor 缺口
  6. 进阶武器制作（特殊武器行为/多重攻击/多单位锁定）51:31
- 音频已全下（wav, 2.7GB）；whisper large-v3-turbo 批量转写后台进行中
  （transcribe_all.py，预计 30-50 分钟）；转写完按 cangjie 流水线蒸馏
  （第 1 集样板：books/hakimi1/ 的三 skill 已装用户级）

## 经验：whisper 本地转写管线（可复用）
- 无字幕视频 → yt-dlp -x --audio-format wav → whisper large-v3-turbo --language
  Chinese → txt（4060 GPU 上约 8-10 倍速实时；large-v3-turbo.pt 已缓存）
- 转写噪音校正必要（whisper 中文专有名词误听率高），校正表进 skill 的 GLOSSARY


## 2026-11-17 会话续：SE 系列蒸馏完成
- [SE] 编辑器教程 4 集蒸馏全流程完成：289 条候选（原则148/案例23/框架29/反例56/术语33组）
  → 三重验证（verified-se.md，0硬拒，跨集硬纪律8条）→ 4 个 skill 构造并安装：
  sc2-editor-tour / sc2-unit-data-fields / sc2-behavior-effects / sc2-trigger-actions-basics
- SC2 skill 全家桶现 12 个（SE 4 + 哈基米 8），全装在 C:/Users/hp/.zcode/skills/
- 技术经验：whisper 短句扫描时 len>20 过滤器会丢关键句（失败语句常 5-12 字）；命令行内联中文正则会转码失配，必须 Write 落盘脚本再跑
- 下一步：点Y验收（系统已重启，编辑器需冷启动）→ rich 修复合回主图 → MCP 封装

# 2026-11-25 会话：编辑器原理级逆向与零费用地图生成

## 方案调整
停止 GUI 坐标、截图和保存竞态补丁循环。当前分析目标是真正的编辑器主体
`F:\StarCraft II\Support64\SC2Editor_x64.exe`，不是顶层启动器；文件大小 87,419,088 字节，
SHA-256 `ed6e2636af6dc4cd2dd67c1ed6f6f3d14188628749e1498693cb9f09098eee17`，
ImageBase `0x140000000`。编辑器静态链接 StormLib/Mopaq。Ghidra 全量快照
`analysis/editor_snapshot.json` 已完成：184,255 个函数、82,929 个已定义字符串；程序引用
`SC2Editor_x64.pdb`（GUID `1b182ad2-ce9f-4a63-8b9e-429e90ef008f`），但符号未加载。

## 测试导出的真实行为（文件差异实证）
`coop_melee_exp.SC2Map`、`coop_melee_exp_rich.SC2Map`、`Maps\Test\EditorTest.SC2Map`
的 `Triggers` 完全相同；exp 到 EditorTest 的块级差异只有 block 23（MapScript）和
block 35（attributes）。UnitData、AbilData、ButtonData、Objects、DocumentHeader、
DocumentInfo 均逐字节保留。

结论：Test Document 从持久化触发器模型重新生成 `MapScript.galaxy`，不是复制原脚本。
直接往 MapScript 注入资源代码会在导出时丢失。相反，地图 XML 数据覆盖属于持久化模型，
会原样进入测试图。

静态补充：`MapScript.galaxy` 字符串 VA `0x143ACF650` 的唯一直接代码引用在
`0x14004A600..0x14004A669` 的文件类型注册器；内部名 `MapScript` 的注册器为
`0x14004A1A0..0x14004A209`，持久化 `Triggers` 的注册器为 `0x14004AC20..0x14004AC89`。
三者函数指针分别位于内置文件类型注册表 `0x1432BEAA8`、`0x1432BEB88`、
`0x1432BEB80`。MapScript 因此是编辑器管理的派生文档类型，不是普通用户文本成员。

Galaxy 生成器已定位：
- `Generated Map Script` 字符串 VA `0x14337B4F0` 经全局对象 `0x144BF6338` 被
  `0x14065FF70..0x140660200` 引用；该函数写脚本头、include、库初始化和地图名。
- 分派入口 `0x140660CD0` 接收 opcode `0..12`，调用头部及各个输出段；
  `0x140660CEC..0x1406614EA` 写 Trigger Variables、Trigger Initialization、
  Map Initialization 等段，对应全局对象为 `0x144BF63F0/0x144BF6420/0x144BF6430`。
  内置自检 `0x14065DB30..0x14065DB72` 循环 opcode 0..12 直接调用该分派器。
- 触发器体输出器 `0x1406D3360..0x1406D3F00` 写 `testConds/runActions`、
  Conditions、Actions、`return false/true`；函数输出包装器 `0x1406D2A70..0x1406D2DA0`
  在 `0x1406D2D55` 直接调用它。证明 TriggerData 条件/动作会被重新生成为 Galaxy 源码，
  而不是把 MapScript 原文本当权威数据。
- 生产上游已定位：`0x14050EC70..0x14050EE0C` 检查文档 `+0x140`，分配 0x250 字节
  脚本对象并由 `0x14065D6B0` 构造，在 `0x14050EDAA` 调用 `0x14065DB30` 生成全部
  opcode，随后经 `0x1401C4210/0x1401C4A50` 序列化并调用虚拟 `+0x38` 写出。
  `0x14050A600..0x14050B0A3` 在 `0x14050AB3C` 生成脚本，并在 `0x14050AC0A` 调用
  `0x14050EC70`。`0x14037E5F1..0x14037E93C` 是脚本编译路径，在 `0x14037E774` /
  `0x14037E792` 调用生成包装器，并引用 `EDSTR_ERROR_SCRIPTCOMPILEFAILED`。
  至此“专门注册类型 -> 生成分派器 -> 生产写出/编译调用者”静态链完整。

## 两类历史故障必须分开
1. rich 补丁图：容器能被编辑器打开，但资源脚本没有进入 `Triggers`，测试导出重新生成
   MapScript 后注入消失。这是导出模型覆盖，不是共同容器损坏。
2. BakTest 旧实验：退出码 `3221225781 = 0xC0000135 = STATUS_DLL_NOT_FOUND`。
   `watch_and_test.py` 未把 `Support64` 加入 PATH，不能据此判定地图损坏。
3. 本档案 2026-11-16 的“HET/BET 只校验文件名/位置/大小，不校验块内容”结论作废。
   BET 实际保存每个块的偏移、解压大小、压缩大小和标志；修改块元数据必须同步 BET。

## 编辑器保存/校验调用链（静态观察）
测试保存相关函数：`0x1402d6c30 -> 0x1402d6ef0 -> 0x1402d8890 -> 0x1402a6500 ->
0x1402a6130`；文档虚函数 `+0x158` 写盘、`+0xC8` 序列化。归档打包函数
`0x14037b6e0` 移动旧归档、创建新归档并加入文件。

MPQ 扩展表相关函数：装载 `0x142c06f18`，BET 原始表构建 `0x142c08e00`，
BET 写入 `0x142c09ce0`，HET 写入 `0x142c09f10`；attributes 写入器 `0x142c098e0`。

## HET/BET 与 attributes 已验证格式
- BET key：`hash("(block table)", TABLE) = 0xEC83B3A3`。
- HET key：`hash("(hash table)", TABLE) = 0xC3AF3770`。
- 扩展表公共头 12 字节：signature、version、dataSize。
- BET 每项 54 位：file position 15 位、uncompressed size 23 位、compressed size 14 位、
  flag index 2 位。本图 dataSize 583，尾部 3 字节不参与 DWORD 加解密，必须原样保留。
- SC2 头部位置：BET position `0x34`，HET position `0x3C`，HET size `0x5C`，
  BET size `0x64`。
- 头部摘要：`0x70` 加密块表 MD5，`0x80` 加密哈希表 MD5，`0xA0` BET 整表 MD5，
  `0xB0` HET 整表 MD5，`0xC0 = MD5(header[0:0xC0])`。
- attributes 实际版本 100、flags 5，包含 CRC32 + MD5，覆盖 36 个块；attributes 自身
  条目为 0。块内容或元数据变化后都要重算。

## 新工具与产物
- `analysis/gui/inplace_patch.py`：补全 BET 解密、54 位字段读写、BET 同步、头部摘要同步，
  并按原块格式压缩单单元/多扇区数据。扇区尺寸由头部 `sector_size_shift` 计算，本图为
  16 KiB；对原图和 cost0 图执行空同步均逐字节稳定。
- `analysis/gui/make_cost0_map.py`：从 exp 图生成 UnitData 费用覆盖，重排 block 33/34/35，
  同步 attributes、经典块表、BET 和头部 MD5；内置完整离线验收。
- 新图：`mod/coop_melee_exp_cost0.SC2Map`，大小 26,872 字节，
  SHA-256 `344f4a4d8c985de7a90b45b934b9a44246683e26cb68296033f36d4e6238e4d3`。
- UnitData 新增 `FenixTaldarinImmortal` 的 Minerals/Vespene 均为 0；Y 按钮生产链保持不变。

## 已验证与剩余未知
已验证：mpyq 回读、attributes 全块 CRC32/MD5、BET 全字段、头部五个 MD5、HET 未变、
除 UnitData/attributes 外 34 个块内容未变、MapScript 未注入资源脚本、空表同步幂等。
编辑器 Test Document 导出的 `EditorTest.SC2Map` 与 cost0 源图 SHA-256 完全相同，
说明本次零费用修改完整穿过编辑器导出链路。StormLib 能独立打开原图和 cost0 图，但其
文件枚举/查找接口未跑通，不作为文件内容判据。

运行时直启复测：即使正确注入 Support64 PATH，`SC2_x64.exe -run Test\\Cost0Test.SC2Map`
仍以 `0xFFFFF82F`（应用层 -2001）提前退出，因此游戏内验收改走编辑器 Test Document。
编辑器导出链路已成功：cost0 源图与导出图 SHA-256 完全相同。运行时遇到环境阻塞：
第一次 cost0 实例记录 `DXGI_ERROR_DEVICE_HUNG`；第二次 cost0 实例加载页静止 10 分钟；
原版 exp 图 A/B 也在同一环境静止 3 分钟，证明不是零费用覆盖导致。当前只剩重启系统后
恢复“点 Y -> 不朽者入队”的验收。

## 2026-11-25 静态数据 schema 新证据
用户明确重新锚定“直接逆向编辑器”后，已停止全部 GUI/游戏验收并恢复临时图形设置。
`CostResource` 字符串 VA `0x14469e068` 的唯一直接代码引用在 `0x140db213f`，所属
`.pdata` 函数范围 `0x140daa1b0..0x140dbafc1`（69,137 字节，推断为 CUnit schema 注册）。
`0x141ffed80` 是字段注册包装器，核心 `0x141ffe060` 分配 0x108 字节字段描述并登记
名称哈希、字段 ID、类型等。CostResource 注册参数：field ID `0x200`、type code `0x10`；
邻近字段为 CostCategory `0x1fc/type4`、PawnItemReduction `0x210/type4`、
RepairTime `0x218/type4`、KillResource `0x220/type16`。
`GameData/UnitData.xml` 路径表项 VA `0x144c25cc0`，表项 24 字节（路径指针、长度/标志、
`-1`）；未发现直接 RIP 引用，推断由通用表遍历加载，仍需后续确认。

尚未验证：cost0 图在真实游戏内“点 Y -> 塔达林不朽者进入训练队列”的运行时结果；
编辑器打开后不做数据修改再保存的往返结果。当前主任务回到静态数据合并/序列化链路，
不再继续 GUI 坐标或点击验收。

## 2026-11-25 续：CUnit/CostResource 合并与序列化链路（静态确认）

### 纠正上一条 schema 记录
- `CostResource` 的 `0x200` 是字段 ID，不是类型码；`0x10` 是它在 CUnit 数据记录中的
  字节偏移，不是类型码。真正的类型描述符指针保存在字段描述符 `+0x28`，类型为 `int32`。
- 字段描述符大小 `0x108`。运行时 dump 纠正了此前两个偏移：
  - `+0x20`：管理器/类型标志
  - `+0x28`：值类型描述符指针
  - `+0x30`：最大索引数
  - `+0x38`：索引描述符指针
  - `+0x70`：字段 ID（CostResource 运行时为 `0x200`）
  - `+0x78`：字段在 CUnit 数据中的字节偏移（CostResource 为 `0x10`）
  - `+0x80`：注册序号/管理器计数（CostResource 注册时观察到 `0x159A`）
  - `+0xA0`：文本索引转数值索引
  - `+0xA8`：数值索引转文本索引
  - `+0xB8`：取得字段内容指针
  - `+0xC0`：取得索引数量
  - `+0xF8`：字段附加校验/约束
  - `+0x98` 在注册返回时仍为 0，不能据此认定为字段名字符串对象。

### CostResource 描述符槽位纠正（此前跟踪错位）
- 重新从已确认的字符串引用 `0x140DB213F` 对齐反汇编后，CostResource 注册返回值保存在
  `[rbp+0x28]`，不是 `[rbp-0x28]`。此前关于 `0x140B31D50/0x140DA3640/
  0x140B2CBE0` 的分析属于相邻字段，不能套用到 CostResource。
- CostResource 的值类型是 `int32`：注册时传入的描述符由 `0x1420024B0` 以名称
  `int32`（VA `0x14467057C`）和初始化器 `0x140B2EEE0` 创建。
- CostResource 注册后，CUnit 注册函数在 `0x140DB3E55..0x140DB3E96` 直接覆写：
  `+0xA0=0x140B31D50`、`+0xA8=0x140B31DB0`、`+0xB8=0x140CBE390`、
  `+0xC0=0x140CBEDE0`；`+0xB0` 另有 int32 文本转换回调。
- `0x140DB89F4..0x140DB8A1F` 把类型名 `EResourceType` 写入描述符 `+0x40` 的字符串对象。
  注册核心当时把 `+0x38` 清零，因此索引描述符是后续惰性/收尾阶段绑定的。
- 被动 Frida 插桩（不点击、不保存）在 `0x140B31D50` 入口确认：实际 XML 解析时
  CostResource 的 `+0x38` 已非空，指向 EResourceType 枚举描述符；该描述符 `+0x08`
  的字符串为 `EResourceType`，`Minerals` 与 `Vespene` 均进入符号查找。
- 注册返回的描述符与回调使用的描述符是同一指针：注册时 `+0x38=0`，解析时变为
  EResourceType 指针。直接写入点已定位：字段描述符克隆/收尾器
  `0x1420010C9..0x142001A9E` 在 `0x142001241` 为每个源字段分配 `0x108` 字节副本，
  并在 `0x142001719` 检查副本 `+0x38`，为空时从 `+0x40` 取类型名，于
  `0x142001755` 调用 `0x141FFEB00` 按 lookup3 名称哈希查类型管理器，最后在
  `0x142001761` 写回 `+0x38`。该路径与运行时观察一致，不能再把符号索引交给 int32
  数值解析。PE 全 `.text` 直接 E8/E9 扫描未找到该函数入口的调用/跳转，`.rdata` 中也
  没有绝对地址指针；仅发现三处 32 位 RVA 形式的元数据记录。因此调用者只能确认是
  间接注册/回调路径，具体注册者尚未静态定位，不影响写回指令本身与运行时同指针证据。
- `editor_agent.validate()` 新增 UnitData/CostResource schema 校验：索引只接受
  `Unknown/Minerals/Vespene/Terrazine/Custom` 或 `-1..3`，未写 index 按编辑器语义默认
  Minerals（0）；同一 CUnit 的符号/数字等价索引不得重复，value 必须是 int32。
  非法或重复索引会在落盘验收时直接报错。

### int32 的 value 解析是“解析并写回”，不是只校验
- int32 类型回调 `+0x88 = 0x140B307B0`，内部调用 `0x14011FD40` 解析整数文本。
- 解析成功后将值写回实际字段地址并返回 0；失败返回 `0x20010022`。
- 此前记录的 CFixed 4096 定点比例和 0..2880 约束不属于 CostResource，已作废。

### EResourceType 枚举描述符（已确认）
- 资源枚举表 VA `0x14463BA30`，每项 24 字节：值、名称指针、名称长度。
  已确认条目：Unknown=-1、Minerals=0、Vespene=1、Terrazine=2、Custom=3。
- 注册函数 `0x141FFE910`，核心 `0x141FFDE80`；类型名 `EResourceType`。
- 注册结果全局指针为 `0x146FE4878`（此前误写为 `0x146FE4870`）。
- 符号索引查找函数 `0x142002840` 读取枚举描述符的哈希表和条目表；CostResource 的
  `index="Minerals"/"Vespene"` 必须最终绑定到这类枚举描述符，不能是 int32 描述符。

### XML 字段解析与修改清单
已确认函数边界（含同一函数的多个 `.pdata` 块）：
- `0x142010030..0x142010461`：递归物化字段默认内容/父记录内容。
- `0x142010470..0x142011448`：字段元素解析器；`0x14201063C` 只是其中段，不是独立入口。
- `0x142011460..0x142011A8D`：剩余属性/嵌套字段处理。
- `0x142011F50`：字段成功写入后标记目录记录已修改。
- `0x142011B40`：把字段指针和索引追加到当前记录的修改清单。

字段解析器确认的语义：
- `index` 仅在字段提供非默认 `+0xC0` 数量回调时启用；文本转换失败报
  `Unable to convert index: `，越界报 `Unable to use index: `。
- 未显式提供索引时，默认索引为 0。
- `value` 交给类型 `+0x88` 解析并写回，再交给字段 `+0xF8` 做附加约束校验。
- `removed` 仅在字段标志 `0x40` 启用时接受；解析为真时以模式值 2 传给内容回调，
  具体删除效果由字段类型回调决定，不能对所有字段作同一假设。
- 额外属性在严格属性计数路径中报 `Unexpected attributes.`。
- `+0xB8` 失败报 `Unable to get content: `；值写入/约束失败报
  `Unable to write value: `。

### 新记录默认值与父记录继承
- 条目创建：`0x14200F3B0..0x142010023`，解析 `id/parent`、查重、检查父类型兼容性。
- 分配包装：`0x142003980`；记录构造：`0x141FF8CE0`。
- 构造完成后调用 `0x141FF9C10`：先调用类型默认初始化回调，再在存在父记录时调用
  父记录复制回调，并初始化修改清单。
- CUnit 类型记录位于 `0x14469D7F0`，其生命周期回调已确认：
  - `0x140DA2010`：CUnit 数据区 `record+0x88` 的默认初始化。
  - `0x140DA2080`：析构。
  - `0x140DA20D0`：从另一记录复制 CUnit 数据。
  - `0x140DA21B0`：移动/接管数据。
- 因此部分字段覆盖不是“新建空 CUnit 后只填两个费用”：记录先取得默认/父记录数据，
  再只修改 XML 指定的字段。该结论由构造链和复制回调静态支持。

### 序列化只写覆盖，不展开整份基础数据
- 主序列化器 `0x1420176CF..0x142018B01` 遍历当前记录的修改清单对象
  `record+0x60`，按修改位图筛选字段。
- 对索引字段调用 `+0xA8` 生成 `index` 文本；值由类型 `+0x80` 转文本。
- 这意味着编辑器保存的是 Catalog delta（哪些记录、哪些字段、哪些索引被修改），
  不是把游戏基础 UnitData 全部展开成完整 XML。
- 现有 exp 图本身就是最小 delta：仅 RoboticsFacility 的一个 CardButtonArray；
  cost0 图再追加 FenixTaldarinImmortal 的两个 CostResource，结构与该模型一致。

### 普通保存与 Test Document 导出是两条不同路径
已静态确认普通保存调用链：
- 归档保存函数在 `0x140377D8B` 调用普通保存方法 `0x14032D220`。
- `0x14032D220` 在 `0x14032E3E0..0x14032E443` 遍历 113 个 GameData loader
  （索引 `0..0x70`），逐个调用 `0x14032F6D0`；之后还处理动态 loader。
- `0x14032F6D0` 在 `0x14033000F` 调用文件序列化器 `0x142006E50`。
- `0x142006E50` 调用完整 Catalog XML 序列化器 `0x142017210`；后者逐条调用
  单记录序列化器 `0x1420161D0`，其主体延续到 `0x142018B01`。
- loader 循环前没有按“数据是否修改”筛选；因此普通保存会重写已有的 UnitData.xml，
  不能假设“打开后不修改直接保存”会字节级原样保留 XML。格式化、空白和字段顺序可能被
  序列化器规范化。

Test Document 导出走另一条辅助路径 `0x140328710`：
- 若文档对象 `+0x270` 已有缓存内容，直接复制缓存并返回；
- 否则才调用 `0x142006E50` 序列化，并把结果写入缓存。
这解释了此前 Test Document 导出图与 cost0 源图字节级相同：导出可能复制了加载/导出缓存，
不能据此推断普通保存往返也会字节级相同。

### 当前可下的结论与边界
已静态确认：Catalog XML 是持久化 delta 模型；新记录先默认/继承，再局部修改；
CostResource 的值类型是 int32，XML 符号索引必须绑定 EResourceType 枚举描述符；
保存器按修改清单输出覆盖。这从原理上解释了为什么 UnitData XML 能穿过 Test Document，
而直接改 MapScript 会丢失。

目录 XML 层注入 Minerals/Vespene 符号索引描述符的位置已由字段收尾链
`0x142001719 -> 0x141FFEB00 -> 0x142001761` 静态确认，并与运行时同指针观察一致。
仍未确认：普通保存重写 UnitData.xml 后的确切字节/格式结果；真实游戏内训练队列结果。
当前继续保持静态逆向，不恢复 GUI/游戏验收。

## 2026-11-25：agent 原生地图编辑器初版
新增 `analysis/editor_agent.py`，提供无 GUI 的 Python API 与命令行：
- `inspect`：成员、块索引、偏移、压缩/解压大小、标志、SHA-256。
- `read`：读取任意现有 MPQ 成员。
- `replace`：替换现有成员；按原偏移顺序重排数据区，同步 HET/BET、经典块表、
  attributes CRC32/MD5 和头部摘要；原子写入，拒绝覆盖源图。
- `xml-get/xml-set/xml-remove`：按 tag/id/index/父元素定位 XML，支持局部修改和新建嵌套元素。
- `validate`：校验 attributes、BET 全字段和头部 MD5。
- `diff`：按成员内容比较两个地图，报告新增/删除/变化/未变化。
- `apply-plan`：读取 JSON 操作计划，连续执行多个 `replace/xml-set/xml-remove`，内存暂存后
  只重排和落盘一次；适合 agent 批量编辑。
- `verify-roundtrip`：强制源图与输出图路径不同，独立校验编辑器保存/Test Document 输出，
  检查两图 attributes/
  HET/BET/header、成员集合、允许变化与必须不变规则；`test-document` 默认要求 Triggers、
  Objects、MapInfo、DocumentInfo、Preload、UnitData 不变，`normal-save` 默认允许 UnitData
  规范化。源图 MapScript 为 `ok` 时，输出也必须为 `ok`，否则 `stale/unknown/custom`
  直接计入 issues。可选 `--expect-cost-zero UNIT_ID` 检查输出图指定 CUnit 的
  Minerals/Vespene 均为 0（省略 index 同样按 Minerals），并返回 `cost_check`。输出
  `ok/issues/changed/allowed_change/required_unchanged`，CLI 失败返回 1。

新增 `analysis/test_editor_agent.py`，6 项测试全部通过：
- 原图检查与校验。
- 原样替换后重排，36 个成员内容全部不变。
- 嵌套创建 `FenixTaldarinImmortal` 的 Minerals/Vespene CostResource。
- JSON apply-plan 多步操作单次落盘。
- 拒绝覆盖源图。
- CLI JSON 校验。
CLI 端到端冒烟也通过：XML 新建元素可回读，输出图 attributes/BET/header MD5 全部有效。
该工具目前支持替换、新增和删除 MPQ 成员，并支持 TriggerData XML 触发器级编辑。

### HET/BET 块数变化重建（新增成员）
- HET 写入器 `0x142C09F10`，对象构建器 `0x142C04C70`，文件名插入器 `0x142C05290`。
- HET 64 位文件名哈希：`0x142C05620 -> 0x142C176C0`；先转小写、`/` 转 `\\`，
  再计算双 32 位状态。Python 实现已与编辑器原生机器码对全部 36 个旧成员逐项一致。
- HET 数据布局：44 字节完整头 + `hashTableSize` 个单字节指纹 + 每桶 `blockIndexSize`
  位的块索引表；空桶索引为全 1。查找按 `hash % hashTableSize` 线性探测。
- `hashTableSize = (maxCount * 100 * 0x1B4E81B5) >> 35`；当前 36 块为 48 桶，
  37 块为 49 桶。`blockIndexSize = bit_length(maxCount)`。
- BET 可在原表基础上保留 flag masks 和未知尾部，按新块数重建 54 位文件表并更新
  `tableSize/fileCount/dataSize`。
- `add-file` 会自动更新 `(listfile)`、经典哈希表、块表、attributes、HET/BET 和头部 MD5；
  原子输出，拒绝覆盖源图。测试新增 `AgentTest/hello.txt` 后块数 37，HET 可定位到 block 36，
  其余 34 个成员内容不变。
- `validate` 现在同时校验 HET 结构、BET、attributes 和头部摘要；`het_lookup` API 与
  `het-lookup` CLI 均可单独查询成员块索引。
- 测试增至 7 项，全部通过；CLI `add-file` 与 `apply-plan` 的 `add` 操作端到端冒烟通过。

### 删除成员与块索引重映射
- `delete-file` 自动从 `(listfile)` 移除名称，删除对应块，并把所有保留块紧凑重排。
- 经典哈希表改为按新块索引从空表全量重建，避免删除后残留旧索引。
- attributes 数组按新块数收缩；HET/BET 重新生成，头部块数和表大小同步。
- `apply-plan` 支持 `remove` 操作。测试删除 `BankList.xml` 后块数 35，HET/BET/
  attributes/头部摘要全部通过，其余 33 个成员内容不变。
- 测试增至 8 项，全部通过；CLI `delete-file` 与 `apply-plan remove` 冒烟通过。

### Catalog 记录编辑
- 新增 `catalog_list`、`clone_catalog_record`、`remove_catalog_record` 与 CLI；克隆会深拷贝
  完整记录子树，可覆盖 parent，删除按顶层记录 ID 精确匹配。
- UnitData 通用验收新增 Catalog 顶层 ID 重复检查；克隆/删除往返通过。

### TriggerData XML 触发器级编辑
- 实测 `Triggers` 成员是 XML：根 `TriggerData`，`Root/Item` 登记触发器，
  `Element Type="Trigger"` 下挂 `Event/Action` 引用，`Element Type="FunctionCall"`
  下挂 `FunctionDef Library/Id`。因此无需修改 MapScript，直接编辑持久化 TriggerData。
- 新增 `trigger-list`：列出触发器、事件、动作和函数库定义。
- 新增 `trigger-plan`，支持：
  - `add_call`：新增 FunctionCall + FunctionDef。
  - `add_trigger`：新增 Root Item 和 Trigger Element，并挂事件/动作引用。
  - `remove_trigger` / `remove_call`：删除元素并清理引用。
  - `add_ref` / `remove_ref`：维护 Event/Action 引用。
- 落盘前校验 Root、Event、Action 引用完整性及 FunctionDef 存在性。
- 测试新增 Trigger `DEADBEEF` 和 Call `ABCDEF01`，HET/BET/attributes/头部摘要通过，
  仅 Triggers 与 attributes 内容变化。测试增至 9 项，全部通过；CLI 触发器计划冒烟通过。
- FunctionCall 支持库/函数 ID，并可通过 `children_xml` 传入任意原始参数子 XML；
  `trigger-list` 会回显这些子 XML。
- 参数化 schema 已由参考项目 `erivgout/sc2-map-editor-mcp`（commit `17caee9736ab`）的
  `packages/sc2-core/src/triggers/mutate.test.ts` fixture 确认：
  FunctionCall 内是 `<Parameter Type="Param" Id="..."/>`；对应 `Element Type="Param"`
  依次含 `<ParameterDef Type="ParamDef" Library="Ntve" Id="..."/>`、可选 `<Value>`、
  `<ValueId Id="..."/>`、`<ValueType Type="int"/>`。`ValueId` 是标量引用，不是图边。
- `trigger-plan` 新增 `add_parameter` / `remove_parameter`；`trigger-list` 返回结构化
  parameters（定义 ID、值、ValueId、ValueType），并校验 FunctionCall→Param 引用及
  Param→ParameterDef 完整性。测试覆盖参数新增、回读和删除往返。
- `trigger-plan` 新增 `clone_subgraph` / `delete_subgraph`：按文档顺序克隆完整可达子图，
  重映射所有文档自有引用；`Library` 外链与 `ValueId` 标量保持原值。删除时按剩余 Root
  路径计算保留集，共享 FunctionCall/Param 不会误删。Root 支持 Category 等非 Trigger
  元素，并增加全局重复 ID/悬空引用校验。
- `trigger-plan` 新增 `clone_call`：从已有 FunctionCall 克隆完整 Param 子图并挂到指定
  Trigger 的 Event/Action；FunctionDef/ParameterDef 的原生 Library/ID 原样复用，文档
  自有引用重映射，`ValueId` 标量保持不变。调用方无需猜原生函数或参数 ID。
- `remove_call`/`remove_trigger` 现在按剩余 Root 可达性清理孤立 FunctionCall/Param；
  多个调用共享的 Param 只要仍被其他调用引用就会保留，不会误删共享节点。
- `add_trigger` 支持 `conditions`，`add_ref/remove_ref/clone_call` 支持
  `kind=Condition`，`remove_call` 同步清理 Condition 引用，`trigger-list` 返回 conditions。
  Condition 落盘前按 Ntve/局部 FunctionDef 返回类型校验，非 bool 直接拒绝。
  `set_name` 可原子更新 Trigger/FunctionCall/FunctionDef/Variable 的 TriggerStrings 名称，
  并可同一次重生成 MapScript。`add_variable` 支持全局/局部变量、类型、初始值和名称，
  `remove_variable` 检查引用并清理声明、初始化 Param 和名称；`trigger-list` 返回 variables。
  `add_function` 创建 FunctionDef/ParamDef、参数签名和函数体引用，非 void 函数要求 Return；
  `remove_function` 检查调用引用并清理 FunctionDef、独占 ParamDef 和名称；`trigger-list`
  返回 functions。`add_parameter.expression` 支持 FunctionCall/Variable/Parameter/Preset/
  Trigger 引用。
- 新增 `analysis/mapscript_generator.py` 与 `regenerate-mapscript` API/CLI：从
  TriggerData/TriggerStrings 离线生成标准 MapScript。支持 Ntve、无参数调用及
  int/fixed/float/bool/string/text 字面量和触发器 ValueId；Event 调用按 Galaxy 惯例
  自动传入触发器变量。函数库可通过 `--library-map` 显式提供 include/init 映射，init 名和
  include 格式会严格校验。未知函数 ID、未知参数类型、非触发器 ValueId、Root Category、
  自定义 MapScript 均直接拒绝，不猜写 Galaxy。源图生成结果与现有 MapScript 逐字节一致。
  `trigger-plan --regenerate` 可在同一次原子写入中同时更新 Triggers 与 MapScript，失败时
  不留下 stale 中间图。
- 新增 `analysis/data/ntve_native_api.json`：来自 SC2Editor-MCP-Codex 的
  `galaxy-native-api.json`，保留源 commit/SHA-256，收录 2089 个唯一 Ntve GUI FunctionDef
  及完整 ParamDef 映射。`add_call` 支持直接写函数名，`add_parameter` 支持
  `parameter_index`；`trigger-list` 可用 `name_source=native_api` 回填名称，生成器按签名
  校验参数数量与类型。Param 支持内嵌 FunctionCall 表达式与 `ValueElement Type="Trigger"`
  引用，表达式按原生返回类型核对并限制嵌套深度。支持局部 `lv_`/全局 `gv_` 变量声明、
  初始化和 Param Variable 引用；支持 Ntve 与地图局部 PresetValue，按其 BaseType/Value
  生成字面量或 `null`，数组、常量、PresetBits 仍拒绝。支持地图局部 void FunctionDef
  的声明、`lp_` 参数签名/引用、`lv_` 局部变量声明/初始化和嵌套 FunctionCall 函数体；
  非 void 函数支持 int/fixed/float/bool/string/text 返回类型及原生 Return（Ntve 00000097）。
  Trigger Condition 按 `testConds` 生成，失败返回 false，且只接受返回类型 bool 的函数。
  ScriptCode、SubFunctions 仍拒绝。未知 ID 仍拒绝，不完整 ParamDef
  映射不会猜序号。TriggerData 校验同步
  真实 schema：Variable 初始化 Param 可不带 ParameterDef，只有 FunctionCall 引用的
  Param 才强制要求。
- `trigger-list` 关联 `TriggerStrings.txt` 的 `Type/Name/Id`，返回触发器/函数调用名称；
  新增 `set_trigger_name` 与 CLI，保留原文件 BOM 和 CRLF。对缺少 FunctionCall 名称的地图，
  还会在脚本明确为 `Generated Map Script` 且 Event/Action 数量完全匹配时，按触发器符号
  从 MapScript 保守配对原生函数名，并返回 `name_source=mapscript`；不匹配时不猜。
  `trigger-list` 同时输出去重的 `native_functions`（Library/function_id/name/name_source），
  便于 agent 选择已有函数后配合 `clone_call` 复用。
- `set_trigger_name` 与 `apply_trigger_plan` 的结果明确返回
  `requires_editor_regeneration=["MapScript.galaxy"]`：离线工具只改持久化 TriggerData/
  TriggerStrings，不伪造 Galaxy 编译产物，避免把未重生成脚本的地图误当可直接运行。
- `validate()` 新增保守的 MapScript 一致性状态：仅在脚本头部含 `Generated Map Script`
  时，按 TriggerStrings 中的触发器名核对 `gt_<符号>`；返回 `mapscript=ok/stale/unknown/
  custom/not-present` 与 `mapscript_stale` 明细，不把派生脚本缺失误判为持久化模型损坏；
  只要有未命名触发器就返回 `unknown` 并列出 `mapscript_unchecked`，避免部分核对被误报为
  完整通过。
- 通用 `replace/xml_set/apply_plan` 修改 Triggers/TriggerStrings 时也返回
  `requires_editor_regeneration`；`apply_plan` 落盘前复用 TriggerData 引用校验，悬空
  FunctionCall/Param 不会写入目标文件。

### Objects 与出生点
- 参考项目真实 fixture 确认出生点写法：`<ObjectPoint Id="..." Position="x,y,z" Type="StartLoc"/>`。
  本机源图同时确认 ObjectUnit 使用 `UnitType`，ObjectDoodad/ObjectPoint 使用 `Type`。
- `editor_agent` 新增 `objects_list`、`place_object`、`place_start_location`；
  CLI 新增 `objects-list`、`place-object`、`place-start-location`。放置时自动分配下一个十进制 ID，
  校验 position/rotation/scale，拒绝重复 ID。`ObjectUnit` 支持 `--player 0..15`，未指定 scale
  时自动写 `1,1,1`；`objects-list` 返回 Player 所有权。
- 通用 `validate()` 新增 Objects 根元素、唯一数字 ID、Position 三元组和 Type/UnitType 校验。
  StartLoc 放置、非法坐标拒绝及 CLI 冒烟均通过。

### Preload 资源
- `Preload.xml` 使用 `<Actor/Terrain/Unit id="..."/>` 平铺列表。
- 新增 `preload_list`、`add_preload`、`remove_preload` 与 CLI；通用 `validate()` 检查根元素、
  缺失 ID 与重复项。

### DocumentInfo 依赖
- `DocumentInfo` 是 XML，`Dependencies/Value` 按加载顺序保存依赖；每条可同时含
  `bnet:` 身份与 `file:` 路径。
- 新增 `document_info`、`add_dependency`、`remove_dependency` 与 CLI；追加始终放在末尾，
  删除可按完整声明或 `file:` 路径匹配。通用 `validate()` 拒绝缺少 `file:` 的依赖。
- 依赖同时存在于 `DocumentInfo` XML 与 `DocumentHeader` H2CS 依赖表；新增/删除现在同步修改
  两处并在同一次原子写入中落盘，避免只改 XML 造成游戏“无法打开地图”。

### MapInfo 玩家槽位
- 本机 `MapInfo` 为 version 39 二进制格式，已按真实字段布局实现解析：版本、地图尺寸、
  controller/controlType/team/AI/color/startLocation/resourceFlags/personality。
- 新增 `map_info`、`set_map_player_slots` 与 CLI；可设置 1..14 个人类槽，保留中立/敌对，
  并按选项保留或移除电脑槽。通用 `validate()` 会完整解析 MapInfo 并拒绝尾随字节。

### Regions 区域
- 真实 fixture 确认圆形区域结构：`<region id="N"><name value="..."/><shape type="circle">
  <center value="x,y"/><radius value="r"/></shape></region>`。
- `editor_agent` 新增 `regions_list`、`create_region`；CLI 新增 `regions-list`、`create-region`。
  地图没有 Regions 成员时会直接新增并同步 listfile/HET/BET/attributes；通用 `validate()`
  增加 Regions ID、name、shape 与 circle 参数校验。
- `apply-plan` 对重复新增同一成员（含 `/`/`\\` 等价名称）直接报错，不再静默覆盖；
  已删除成员也不能再次新增。
- `apply-plan` 已支持 `place_object`、`place_start_location`、`create_region`、
  `remove_object`、`remove_region`、`add_dependency`、`remove_dependency`、`clone_record`、
  `remove_record`，可与 XML 操作混合并在同一次重排中落盘；返回 `semantic_ids` 记录语义操作。
  Objects/Regions/DocumentInfo/Catalog 均有独立 API/CLI，且计划落盘前会再次校验对应结构。

## 2026-11-26 agent 写入可靠性加固

- 修复 `_replace_many` 在写盘前修改 `self.map.raw/blocks` 的问题：同一 `AgentMapEditor`
  实例的多次输出现在始终以原始源图为基线，不会把前一次输出带入后一次计划。
- 输出改为先写同目录临时文件，完整校验 attributes、经典表、HET、未修改成员与目标成员
  回读，全部通过后才 `os.replace` 到最终路径；校验失败不会覆盖已有目标文件。
- 修复单扇区块压缩结果大于原文时仍保留压缩位的问题：仅单扇区允许原文回退并清除
  压缩位；多扇区始终保留扇区偏移表，避免 MapScript/UnitData 重写后 attributes 不匹配。
- 抽出 `_validate_unit_data_document`，`validate()` 与 `apply_plan()` 共用 Catalog ID、
  EResourceType 索引和 int32 value 校验；计划阶段发现非法 CostResource 时完全不落盘。
- CLI `read --output` 增加与 API 相同的源图路径硬校验，避免把成员内容写到源地图；
  CLI 边界错误统一输出 `{error,message}` JSON 并返回退出码 2，便于 agent 解析。
- 新增四十三项回归：连续输出保持源图基线、输出校验失败保护已有文件、apply-plan 拒绝非法
  CostResource、CLI read 拒绝覆盖源图、CLI apply-plan 新增成员端到端、通用 apply-plan
  的 TriggerData 校验与 MapScript 重生成标记、clone_call 原生 ID 复用、删除调用/触发器
  的孤立节点清理与共享 Param 保留、往返验收基准、必须不变成员规则、verify-roundtrip CLI、
  stale MapScript 拒绝、零费用语义门槛、CostResource 默认索引与等价重复检测、CLI HET
  查询、重复新增成员拒绝、往返验收不同路径门禁、normal-save 的 UnitData 规范化允许、
  stale MapScript 的 CLI 失败退出码、MapScript 精确复现、自定义脚本保护、未知函数映射
  拒绝、参数序列化、显式函数库 include/init 映射、regenerate-mapscript CLI、单/多扇区
  压缩回退、trigger-plan 原子重生成 API/CLI、Ntve 原生函数名/参数序号解析、签名数量/类型
  拒绝、Param 内嵌原生表达式与 ValueElement 触发器引用、局部/全局变量声明初始化与引用、
  Variable 初始化 Param 的 schema 豁免、Ntve/局部 PresetValue 解析、局部 void FunctionDef
  声明/参数引用/局部变量/函数体、非 void 函数 Return、Trigger Condition/testConds、
  trigger-plan Condition 操作、非 bool 条件拒绝、set_name 原子改名/重生成、add_variable
  语义变量增删、自定义函数增删、参数表达式引用。测试总数 23 -> 66，全部通过；
  `py_compile` 通过。

## 2026-11-26 运行时复测与路线修正

- 用户明确目标改为“直接做一套新的、可由 agent 操作且可上传的星际争霸编辑器”。旧编辑器
  GUI 坐标/Data 模块采样不再作为主路径；主路径是离线 SC2Map agent 编辑器直接生成标准地图。
- 真实编辑器已执行打开→Save As→关闭→重开→Test Document。Save As 副本移除了
  `Base.SC2Data\GameData\*.xml` 与 `GameStrings.txt`，Test Document 报 `DocInfo/Name`；
  这证明旧编辑器普通保存不会保留当前直接注入的 Catalog，不能把旧 GUI 往返作为新编辑器验收门槛。
- 对未走 Save As 的 cost0 源图执行 Test Document，导出图与源图 SHA-256 完全相同，
  `verify-roundtrip --expect-cost-zero FenixTaldarinImmortal` 返回 `ok=true`。
- 抓取到原生游戏启动参数：`-run "Test\EditorTest.SC2Map" -displaymode 2 -preload 1
  -NoUserCheats -reloadcheck -meleeMod Void -difficulty 2 -speed 2`。游戏运行时还需要把
  `F:\StarCraft II\Support64` 加入 PATH；通过 `SC2Switcher_x64.exe` 可复现该环境。
- 旧 Data 模块在这张合成 Catalog delta 上多次崩溃，已停止 GUI 结构体消息/导出采样。
   runtime 证据保存在 `mod/runtime_acceptance/`，不作为编辑器实现依赖。
- 直载复测确认两个必要条件：`SC2Switcher_x64.exe` 启动时必须把
  `F:\StarCraft II\Support64` 加入 PATH，且工作目录必须是 `F:\StarCraft II\Maps`。
- 游戏兼容性根因已定位：旧 `_replace_many` 整图重排会丢失 SC2 加载器依赖的碎片布局；
  即使替换内容完全相同，游戏也拒绝重排图。新增仅替换现有成员的原位/空洞放置路径，
  同内容替换现在逐字节等于源图；空间不足时才回退旧重排。
- SC2 单文件压缩块的 `MD5VerifyData` 根因已定位并修复：每个单文件压缩块后面保留
  16 字节“原始压缩数据 MD5”。尺寸变化时旧实现把该摘要清零，导致游戏报
  `e_fileCorrupt / MD5BlockError`。现在原位写入、空洞迁移、旧重排和 `patch_block`
  都会同步维护该摘要，`validate()` 也会强制校验；内部 `(listfile)/(attributes)` 块除外。
- 自定义 MapScript 重写已验证可被游戏接受，不再报文件损坏。Objects、DocumentInfo、
  DocumentHeader 的单文件重写路径现已具备相同校验保护。
- 最终上传候选 `mod/runtime_acceptance/immortal_cost0_upload_final4.SC2Map`：
  Immortal Minerals/Vespene 均为 0；移除本地 `alliedcommanders.sc2mod` 依赖；删除因此失效的
  SIEngineeringBay 预置对象；添加 0 号玩家 StartLoc；自定义 MapScript 在 InitMap 先执行
  `MeleeInitResources/Units/AI/Options`，再为 0 号玩家 `UnitCreate` Immortal。
  容器、attributes、BET/HET、header MD5、单文件原始 MD5 全部通过；直载无文件损坏或无效对象错误，
  已出现可操作游戏画面与基地。`Ctrl+F1` 选中 Nexus；按紫色血条坐标点击 Immortal 后按 Y，
  未获得生产队列截图，对局随后进入平局，因此 Y/零费用生产仍未验证。
- `immortal_cost0_upload_final5.SC2Map` 将 StartLoc/生成点移到 (10,10) 以隔离单位，但仍停留在
  黑屏/加载态，不作为最终候选。`immortal_cost0_spawn_only.SC2Map` 移除所有预置建筑与
  `MeleeInitUnits` 后立即平局，同样不作为最终候选。`immortal_cost0_upload_final7.SC2Map`
  将 UnitCreate 玩家参数改为 1，仍未获得可靠选择/生产证据，不作为最终候选。Battle.net 实际上传未验证。
- 兼容真实编辑器保存输出：attributes 允许 `(listfile)` 摘要为零；HET 允许
  `file_count <= max_count`；缺失 UnitData/Triggers/Objects 时按 `not-present` 报告，不再崩溃。
  真实 Save As 副本现已通过容器校验，并明确报告 `unit_data=not-present`。
- 新增 agent 可直接调用的 `run-map` CLI：先完整校验地图，再原子复制到
  `Maps/Test/<name>`，自动设置 `Support64` PATH、工作目录和 SC2Switcher 原生参数并启动游戏。
  已用 final4 完成真实 CLI 冒烟，游戏进程命令行与预期一致。
- 新增 `upload-audit` CLI：检查必需成员、DocumentHeader 名称/描述、MapInfo 玩家槽、
  MapScript 状态和本地 Mod 依赖。final4 审计结果 `ready=true`，仅保留内置 Liberty 依赖。
- 新增 `finalize-map` CLI：上传审计通过后原子产出交付地图；已生成最终交付文件
  `mod/runtime_acceptance/AgentImmortalZeroCost.SC2Map`，SHA-256 与 final8 一致。
- 新增 `set-metadata` CLI：直接更新 DocumentHeader 的地图名称、作者和描述，并同步原始
  MD5/attributes。已生成元数据完整的 `immortal_cost0_upload_final8.SC2Map`，审计 `ready=true`；
  通过 `run-map` 实际直载并进入游戏画面，无文件损坏。
- 已在编辑器标题确认 final8 完整加载后打开原生 `Publish Document` 对话框。当前唯一
  发布阻塞是 `Not logged in to Blizzard`，未登录、未提交发布；实际上传仍需用户登录后再验证。
- 回归测试 75/75 全部通过；`py_compile` 通过。

## 2026-11-26 最终收尾审计
结论：总目标尚未完成，不能标记 complete。离线 agent 编辑器与静态逆向交付项均已有
直接证据；剩余是新上传候选地图的对象加载/游戏内 Y 验收。

### Prompt-to-artifact 核验表
| 要求 | 证据 | 状态 |
| --- | --- | --- |
| 逆向真实 `SC2Editor_x64.exe` | 目标 SHA-256 `ed6e2636af6dc4cd2dd67c1ed6f6f3d14188628749e1498693cb9f09098eee17`；保存、Test Document、Catalog、MapScript 生产链均有 VA/指令证据 | 已完成 |
| SC2Map/MPQ v3 可验证重建 | `analysis/editor_agent.py` 的 HET/BET/listfile/经典表/attributes/header MD5 同步；新增/删除/重排测试 | 已完成 |
| Catalog delta、CUnit 默认/父继承、CostResource | `0x142010030` 物化链、`0x1420176CF` 序列化器、`0x142001719->0x141FFEB00->0x142001761` EResourceType 绑定；默认索引与重复检测测试 | 已完成 |
| TriggerData 持久化与 MapScript 生成 | `0x140660CD0` 分派器、`0x1406D3360` 触发器体、`0x14050EC70` 生产写盘、`0x14037E5F1` 编译链；离线严格子集生成器逐字节复现源图 | 已完成 |
| agent 可用 API/CLI | inspect/read/replace/add/delete/xml/validate/diff/apply-plan/catalog/trigger/regenerate-mapscript/objects/regions/map-info/document-info/set-metadata/preload/het-lookup/verify-roundtrip/run-map/upload-audit | 已完成 |
| 安全写入与失败原子性 | 源图保护、临时副本回读校验后 `os.replace`、连续输出保持源图基线；对应回归测试 | 已完成 |
| 自动化验证 | `analysis/test_editor_agent.py` 75/75；`py_compile`；CLI apply-plan/validate/het-lookup/regenerate-mapscript/trigger-plan --regenerate/verify-roundtrip/run-map/upload-audit/set-metadata/finalize-map 成功/失败路径冒烟 | 已完成 |
| 真实打开→保存→重开→Test Document | 已执行；源图 Test Document 导出逐字节一致并通过 verify-roundtrip；旧编辑器 Save As 会剥离 Catalog，不再作为新编辑器门槛 | 已取证，路线已修正 |
| 游戏内零费用生产 | `immortal_cost0_upload_final4.SC2Map` 已直载出现可操作游戏画面与基地，Immortal 费用为 0且脚本生成；点击/Y 尝试未取得队列证据，随后平局 | 部分完成 |
| 可上传地图 | 最终交付 `AgentImmortalZeroCost.SC2Map` 已独立通过 validate/upload-audit，SHA-256 `0924f67b...e0d552`；与已运行/编辑器加载的 final8 逐字节一致。Publish 唯一阻塞为未登录 Battle.net | 部分完成 |

### 已知边界
- 参考项目 `SC2Editor-MCP-Codex` 的 `live.memory` 桥接采用自有 DLL + 共享内存/窗口消息，
  但只接受 Editor 5.0.17.98310，且实际操作原始 Data GUI 控件；本机为 5.0.15.98370，
  因此未复用该适配器，也未恢复 GUI 运行时验收。
- 参数化 TriggerData schema 已接入；Ntve 函数名和参数序号可由内置原生索引自动解析，
  `clone_call` 可复用地图内已有 FunctionDef/ParameterDef。离线 MapScript 生成器支持严格
  子集并按签名校验；未知函数 ID、不完整 ParamDef 映射或未知参数类型仍必须由调用方提供
  映射或扩展生成器，工具不会伪造。
- CostResource 静态写回点与运行时同指针绑定均已确认；字段收尾器间接注册者未定位，
  但不影响注入指令与运行时证据。

### 安全停放状态
- 最终 `python -m unittest -v analysis/test_editor_agent.py`：75/75 通过；`py_compile` 通过。
- PowerShell 已确认无 `SC2Editor_x64.exe` / `SC2_x64.exe` / `SC2Switcher_x64.exe` 残留进程。
- 游戏测试入口 `F:\StarCraft II\Maps\Test\EditorTest.SC2Map` 已恢复为原始 SHA-256
  `344f4a4d8c985de7a90b45b934b9a44246683e26cb68296033f36d4e6238e4d3`。
- 本会话创建的 10 个临时测试地图（MD5Test/OneByte/RawMD5/RecompressSame/SpawnOnly/
  UploadFinal..UploadFinal5）已清理，既有测试地图未删除。
- 原生断点调试未得到可信命中，相关临时 DLL/状态文件不纳入项目交付；根目录残留的
  `sc2_watch_helper.obj` 已移到 `C:/Users/hp/.qoder/tmp/sc2_watch_helper.obj.retired-20261126`。

### 下一步验收
1. 以最终交付文件 `AgentImmortalZeroCost.SC2Map` 为基线，在可操作游戏画面中单独选中 Immortal，
   按 Y 或点击生产按钮，截图证明零费用进入队列/完成生成。
2. 登录 Battle.net 后实际上传候选地图，确认平台接受且无本地 Mod 路径。
3. 只有以上证据补齐后才调用 `UpdateGoal(status="complete")`。

## 2026-11-27 最终完成审计

| 目标要求 | 当前证据 | 结论 |
| --- | --- | --- |
| 逆向真实编辑器保存/Test Document/Catalog/MapScript 链 | `PROJECT_STATE.md` 前文 VA、指令链、运行时导出逐字节一致；普通保存剥离 Catalog 已复现 | 已完成 |
| agent 可直接操作的 SC2Map 编辑器 | `analysis/editor_agent.py` 提供 inspect/read/replace/add/delete/xml/validate/diff/apply-plan/catalog/trigger/objects/regions/map-info/document-info/set-metadata/preload/het-lookup/verify-roundtrip/run-map/upload-audit | 已完成 |
| 游戏可加载的零费用地图 | final8 通过 validate、upload-audit、run-map 实际进入游戏画面、编辑器完整加载 | 已完成 |
| 零费用生产/训练队列直接证据 | 多次选择/Y 尝试未取得可靠队列截图；final5/final7/spawn-only 已排除 | 未完成 |
| Battle.net 可上传 | final8 静态审计 `ready=true`，编辑器 Publish 对话框唯一阻塞为 `Not logged in to Blizzard`；未提交发布 | 被登录阻塞 |
| 自动化质量门禁 | 75/75 单测、全部交付模块 `py_compile`、源图与 EditorTest 哈希恢复、无残留进程 | 已完成 |

最终结论：总目标仍未完成，不能调用 `UpdateGoal(status="complete")`。剩余两项都必须补证据：
可靠的 Immortal 生产队列截图，以及用户登录 Battle.net 后的实际发布验收。

## 2026-11-27 安全停放

- 最终交付：`mod/runtime_acceptance/AgentImmortalZeroCost.SC2Map`，SHA-256
  `0924f67b85a958c75b1669082890203e42531c39880fcc70a235892b57e0d552`。
- 最终复核：validate 全绿、upload-audit `ready=true`、75/75 单测、全部交付模块 py_compile 通过。
- 现场：无 SC2/BlizzardError 残留进程；源图与 EditorTest 均恢复原始哈希；本会话临时测试地图已清理。
- 恢复入口：用户登录 Battle.net 后，用编辑器加载最终交付文件并完成 Publish；同时在可操作游戏画面中
  单独选中 Immortal，按 Y/点击生产按钮，保存队列截图。完成后才能调用 `UpdateGoal(status="complete")`。

## 2026-11-27 全屏输入链路复核

- 复测确认：`run-map` 默认全屏时，前台可能是 2560×1440 的 `D3DProxyWindow`，真实
  `StarCraft II` 窗口被最小化；此时截图呈黑地形、计时停滞，鼠标和热键没有送达游戏。
  这不是 final8 元数据回归，final4 与 final8 仅 `DocumentHeader`/`attributes` 不同。
- 只调用 `ShowWindow(real_hwnd, SW_RESTORE)` 恢复真实窗口、不移动或缩放后，地形、计时和输入立即正常。
  证据：`mod/runtime_acceptance/runtime_foreground_proxy_fix.png`。后续游戏验收必须先恢复真实窗口，
  再执行小地图居中与单位选择；不能把代理窗口当作输入目标。
- 已能选中 Nexus 和敌方 Robotics Facility，证据分别为 `runtime_nexus_selected.png` 与
  `runtime_enemy_facility_selected.png`。在出生点附近新增已方机械台的测试副本仍选中敌方单位，
  说明当前玩家槽位/阵营与预置对象归属尚未对齐，不能据此声称零费用生产已验证。
- 本轮临时测试地图与循环截图已清理，最终交付哈希不变；Battle.net 实际发布仍被未登录阻塞。

## 2026-11-27 对象写入布局修复

- 真实游戏复测发现：`place-object` 在 `Objects` 默认压缩略超原空洞时会搬迁块，游戏报“无法打开地图”。
  final8 的 `Objects` 原偏移为 363，默认压缩需 465B（含 16B 原始 MD5），原洞仅 463B。
- `analysis/editor_agent.py` 的单文件原位替换现仅在默认流放不下时尝试 zlib level 9；上述候选压缩降至 447B，
  加 MD5 后恰好 463B，块仍保持偏移 363。只有紧凑压缩仍放不下时才允许搬迁。
- 修复后的候选已由真实 `SC2_x64.exe` 接受并进入 HUD，证据 `mod/runtime_acceptance/runtime_object_write_fixed.png`。
  新增回归测试 `test_place_object_compacts_without_relocating_block`；完整套件 76/76 通过，py_compile 与最终上传审计通过。
- 本轮仍未取得已方 Immortal 零费用生产队列截图；Battle.net 实际发布仍被未登录阻塞。

## 2026-11-27 本地玩家槽位与生产边界

- 真实游戏选择实验确认：`MapInfo` 的 0 号槽位是本地 User，1 号预置 Protoss 建筑属于电脑；
  `Objects` 不接受 `Player="0"` 的 `ObjectUnit`，但 MapScript `UnitCreate(0, "RoboticsFacility", ...)` 可创建并选中本地机械台。
- 本地机械台指挥卡显示 `B/A/I/C/D`，但生产图标不可用，HUD 仍为 Zerg；在 `InitMap` 的 `InitLibs()` 后调用
  `PlayerSetRace(0, "Protoss")` 仍未改变 HUD/生产状态。因此当前缺口不是 CostResource 数值，而是本地槽位种族与
  Protoss 生产权限未对齐。
- 下一步应优先用编辑器生成一份 0 号玩家种族为 Protoss 的 MapInfo 基线，或确认 `PlayerSetRace` 的正确调用时机/参数；
  然后重新创建 0 号机械台并验证 Immortal 入队。Battle.net 实际发布仍被未登录阻塞。

## 2026-11-27 真实 Arcade 基线与 Catalog 运行时边界

- 按 SC2 知识库通过编辑器新建 Arcade Map 并保存为 `mod/runtime_acceptance/arcade_baseline.SC2Map`。
  该真实基线仍为 `DocumentInfo.ModType=Interface`，因此 Interface 不是 Catalog 不加载的根因。
- 新基线包含 `PreloadAssetDB.txt` 空块（size=0/csize=0）；旧解压器按多扇区偏移表读取并崩溃。
  `analysis/gui/inplace_patch.py` 现对空块直接返回 `b""`，新增回归测试，完整套件 77/77 通过。
- 运行时验收确认：1 号 User 的机械台旁放置 1 号 Pylon 并设置 1000/500 测试资源后，生产按钮可用，
  但标准 Immortal 仍显示 250/100；改用地图本地 `AgentImmortal(parent=Immortal)`、数值 CostResource 0/1、
  覆盖 Train4 或 Train19 均未改变运行时费用。
- 编辑器 Data 模块搜索 `AgentImmortal` 无结果，说明直接注入的 Catalog delta 没有进入编辑器/游戏合并源；
  静态 XML 校验通过不能替代运行时 Catalog 生效证据。下一步应通过 Data 模块原生提交/保存路径生成正确 delta，
  或继续逆向 Catalog 加载清单。Battle.net 实际发布仍被未登录阻塞。
- 原生提交复测：Arcade 基线 Data 模块可搜索 Immortal，XML View 可生成地图自己的 `CUnit` 文本，Table View
  可定位 `(Basic) Cost`/`(Basic) Cost +` 字段；但 Detail/Table 交互及 XML 替换提交仍触发编辑器崩溃或挂起，
  未产生可验证的原生 Catalog delta。该路径当前不能作为自动验收主路径。
- 轻量 PE/Capstone 复测：`SC2_x64.exe` 的 `GameData/UnitData.xml` 位于 VA `0x142AC7651`，路径表从
  `GameData/Hashes/Abil.hash`（`0x142AC5C08`）开始；UnitData 字符串无直接 RIP-relative `lea` 引用。
  `0x14001A430..0x14001A499` 只初始化路径表全局对象，不是 loader；下一步需追踪该全局对象的间接使用方。
- 发现组件 sidecar `GameData.version` 等使用 `cdesadag` 头，偏移 36 为 Unix 时间戳；旧 API 修改 Catalog 后
  不更新时间戳。`editor_agent.py` 现按组件映射同步版本时间戳，且无内容变化不写入；完整回归 77/77 通过。
  带最新时间戳的运行时候选仍显示 Immortal 250/100，因此时间戳不是 Catalog 被忽略的根因，但该同步修复保留。
- 对照实验：`coop_melee_exp_rich.SC2Map` 的 Data 模块可显示地图源 `CUnit RoboticsFacility` delta，证明地图
  Catalog 文件会被编辑器读取；final8 搜索 Immortal 后 XML View 也出现地图源 `CUnit` 段。运行时仍显示
  250/100，说明缺口进一步收窄到游戏侧合并/优先级，而不是 MPQ 成员完全未加载。SC2 静态注册上下文确认
  `CostResource` 与 `Food/CostCategory/StockCharge/BuildTime` 同属 CUnit schema。
- SC2 静态 schema 另确认 `CAbilTrain` 有 `Cost` 字段（注册点 `0x140243416`，field ID `0x38`，类型 `SCost`）。
  公开 `Ahli/sc2xml` dump 显示通用 Ability 费用写法为 `<Cost index="0"><Resource index="Minerals" value="..."/></Cost>`；
  但该结构放在 `CAbilTrain` 根级、以及 `<Resource>` 放在 `Train4/InfoArray` 内的候选均被游戏拒绝。
  因此训练资源费用不能通过这几种 Ability Cost 写法覆盖，下一步应回到 CUnit CostResource 的运行时合并优先级。
- 用户指出水晶塔必须属于本地玩家后复核：本地 User 是 1 号，之前错误调用 `PlayerSetRace(0,"Protoss")`；
  改为 `PlayerSetRace(1,"Protoss")` 后真实游戏 HUD 已切换为 Protoss。显式在 `(64,64)` 创建 Nexus/Pylon/
  RoboticsFacility 的候选会卡在加载黑屏，说明该出生点不可直接摆建筑；下一步应使用已有合法 Protoss 基地坐标，
  在同玩家 Pylon 供能验证后再处理 CostResource 合并。
- `run-map` API/CLI 新增 `--melee-mod`、`--difficulty`、`--speed` 可调参数，默认仍为 Void/2/2；
  避免调用方手写 SC2Switcher 参数。完整回归 77/77 通过，py_compile 通过。
- 新增 `set-player-race` API/CLI：在自定义 MapScript 的 `InitMap/InitLibs` 后插入或更新
  `PlayerSetRace(player,"Race")`，校验玩家号与四种种族；定向测试通过，避免手动改错玩家号。
- 最终门禁：完整回归 78/78 通过，全部交付模块 py_compile 通过，最终地图 upload-audit 通过；
  最终地图 SHA-256 仍为 `0924f67b85a958c75b1669082890203e42531c39880fcc70a235892b57e0d552`，
  EditorTest 源哈希仍为 `344f4a4d8c985de7a90b45b934b9a44246683e26cb68296033f36d4e6238e4d3`。
  生产供能/零费用队列与 Battle.net 实际发布仍未完成，不能标记目标完成。

## 2026-11-27 供能候选与 IgnoreUnitCost 新候选

- 已从最终交付图生成 `mod/runtime_acceptance/runtime_acceptance_candidate.SC2Map`，SHA-256
  `e9326397cfb55cde30a4ab8490cb2047c06d2f023ca7507a8b2e3514542a24de`。候选通过 validate 与
  upload-audit；它仍未完成游戏内生产验收，不能替代最终交付图。
- 候选 MapScript 在 `InitMap` 中设置 `PlayerSetRace(1,"Protoss")`，并在 1 号本地机械台
  `(68.5,49.5)` 附近创建 1 号 `Pylon` `(68.5,46.5)`。该坐标基于现有合法基地对象，未再使用
  黑屏的 `(64,64)` 显式建筑点。
- 试运行发现 `PlayerSetResource(1,"Minerals",1000)` 不是本机可用原生函数，游戏报脚本解析错误；
  已从候选移除。二进制存在 `SetResource` 字符串，但其 Galaxy 签名尚未验证，不写入交付 API。
- 轻量静态扫描在训练能力 schema 字符串邻域发现 `IgnoreUnitCost`，与 `IgnoreProduceLimit`、
  `ShowStatus`、`UnitOrderQueue` 等训练字段同列；候选因此将地图 `AbilData.xml` 替换为
  `<CAbilTrain id="RoboticsFacilityTrain"><IgnoreUnitCost value="1"/></CAbilTrain>`。
  这是下一轮运行时候选，不是已证实的运行时零费用方案。
- 另一条静态线索是 `CEffectModifyUnitCost/SCostFactor` 注册上下文（`0x1403ae855` 附近），
  说明游戏也存在运行时单位费用修改 effect；但其完整 XML 字段映射和行为目标尚未还原。
- 本轮游戏真实窗口多次被系统/微信切回最小化，前台为微信。按桌面自动化纪律停止抢焦点，
  黑屏与最小化帧均未作为供能证据。测试游戏进程已关闭，无 SC2/BlizzardError 残留。
- 完整回归再次 78/78 通过。剩余必需证据仍是：1 号 Pylon 实际供能、本地机械台生产面板费用、
  零费用 Immortal 入队/完成，以及登录后的 Battle.net 实际发布。

## 2026-11-27 原子生产配置固化与 Catalog 规则修正

- 运行实验否定 `CAbilTrain` 根级 `IgnoreUnitCost` 写法；该 Flag 在公开数据中用于 Morph，
  放入训练能力会导致游戏拒绝地图。`CEffectModifyUnitCost` 仍是静态线索，但未作为交付方案。
- 组件级加载实验确认：地图本地 `CUnit AgentImmortal(parent=Immortal)` 与零费用 CostResource
  可被游戏接受；克隆 `CAbilTrain` 后覆盖 InfoArray 会被拒绝；直接覆盖标准
  `RoboticsFacilityTrain/Train4` 的 `<Unit index="0" value="AgentImmortal"/>` 可被游戏接受。
- `configure_unit_production` API 与 `configure-unit-production` CLI 已按上述真实 schema 固化：
  同一次 `_replace_many` 中写入 UnitData、AbilData、MapScript，并由组件映射同步 GameData.version。
  返回 `atomic_write=true/write_count=1`；测试禁止该路径调用分步 `replace`。
- 原子配置可在 MapScript 中创建同玩家 Pylon 与防判负 Zergling，避免写入未经地形校验的
  Pylon Object，也避免修改 MapInfo 玩家表。`production_audit` 现能解析脚本 UnitCreate，
  正确识别脚本供能与电脑保命单位。
- 原子候选 `mod/runtime_acceptance/runtime_agent_production.SC2Map` 由固化 CLI 生成，SHA-256
  `8800819c4fb253c0e74e754bde4a05ff29ec4a0899f72c92f76bcb9b40dc7d7b`；validate、upload-audit、
  production-audit 均通过，audit issues 为空。此前同内容原子图已实际进入游戏世界画面。
- 完整回归 81/81 通过，py_compile 通过。仍未完成：本地机械台实际生产面板费用、零费用
  AgentImmortal 入队/完成截图，以及 Battle.net 登录后的实际发布；不得把静态 audit 当运行时完成。

## 2026-11-28 Agent 编辑器主线收口

- 按用户最新优先级，生产合作兵种验收任务 #5 已改为 pending；编辑器主线任务 #22 完成审计。
- 新增 `verify_editor_open` API 与 `verify-editor-open` CLI：无截图启动真实 SC2Editor，按进程窗口
  标题确认目标地图已打开，然后自动结束本次启动的编辑器进程；已有编辑器进程时拒绝干扰。
- 当前交付图 `mod/runtime_acceptance/AgentEditorDelivery.SC2Map` 已通过该命令真实打开，
  SHA-256 `8800819c4fb253c0e74e754bde4a05ff29ec4a0899f72c92f76bcb9b40dc7d7b`。
- 新增 `capabilities` API/CLI，输出机器可读的操作、组件、原子保证与发布边界，Agent 无需依赖
  本地化帮助文本。真实编辑器 Test Document 往返门禁通过（UnitData 变化按既有 allow-change
  例外校验）；validate 新增 AbilData 结构门禁，拒绝 `InfoArray Unit` 属性与根级
  `IgnoreUnitCost`，并检查 Button/Effect/Behavior/Actor Catalog 根元素与重复 ID；
  MapScript validate 拒绝 `unit = UnitCreate`、字符串 `UnitIssueOrder`、缺玩家参数的 `UnitSelect`
  与不可用的 `PlayerSetResource`；所有组件门禁已下沉到统一 `_replace_many` 写入入口，
  `replace/add-file/apply-plan/高级 API` 均在落盘前校验并拒绝坏图；validate/upload-audit/finalize-map
  均通过；新增跨入口回归证明 `replace/add-file/apply-plan` 均在落盘前拒绝坏 Catalog；
  `apply-plan --dry-run` 返回成员动作、大小与 SHA-256 且不写文件；`upload-audit
  --verify-editor-open` 可合并真实 SC2Editor 打开结果并纳入 ready 门槛；`finalize-map
  --verify-editor-open` 在原子产出前执行同一门禁；完整回归 89/89，py_compile 通过。
## 2026-11-28 最终 prompt-to-artifact 审计

| 要求 | 证据 | 状态 |
|---|---|---|
| 逆向编辑器加载/保存/Test Document | `verify-roundtrip` 真实编辑器往返门禁通过 | 已完成 |
| 掌握 SC2Map/MPQ/HET/BET/attributes/raw MD5 | `validate` 与 89 项回归覆盖 | 已完成 |
| Agent 直接操作地图组件 | `analysis/editor_agent.py` Python API + CLI；`capabilities` 与命令表一致 | 已完成 |
| 多成员原子写入与版本时间戳 | `_replace_many` 单次落盘；跨入口坏图拦截回归 | 已完成 |
| 地图实际进入游戏 | `atomic_candidate_result.png` 世界画面；同方案交付图保留 | 已完成 |
| 地图实际被 SC2Editor 打开 | `verify-editor-open` 与 `finalize-map --verify-editor-open` 实测 | 已完成 |
| 可上传产物 | `AgentEditorFinal.SC2Map` validate/upload-audit/finalize 通过 | 已完成 |
| Battle.net 实际发布回执 | 2026-11-28 最终复核仍无 Battle.net/SC2 进程；二进制无发布 CLI | 未完成 |
| 对战规则生产合作兵种 | 用户明确延后，任务 #5=pending | 延后 |

结论：编辑器主线已闭环；整体目标仍因 Battle.net 实际发布未验证而不能标记完成。

安全停放（2026-11-28，118/120 回合）：无进行中的编辑器、游戏或 Battle.net 进程；最终交付图为
`AgentEditorFinal.SC2Map`，SHA-256 `8800819c4fb253c0e74e754bde4a05ff29ec4a0899f72c92f76bcb9b40dc7d7b`。
恢复后的唯一编辑器官方动作是：用户登录 Battle.net，然后实际发布并取得平台回执；生产合作兵种任务 #5 继续 pending。

## 2026-11-29 国服发布链阻塞复核

- 用户已登录国服 Battle.net。官方启动编辑器进程参数为 `SC2Editor_x64.exe -uid s2_cn`。
- 编辑器内嵌登录页出现 `Error while loading Blizzard login page`；随后国服 OAuth 日志显示
  `account.battlenet.com.cn` 回调成功，但编辑器仍卡在 `Connecting...`。
- 直接以 `--uid s2_cn` 启动并打开交付图时，崩溃日志明确为 `e_fileCorrupt`：
  `Minimap.tga Offset 0 Amount 18 Read 0`，`SectorReadHandler::InitializeTables failed`。
  该 Minimap 块偏移、标志、payload 和内容哈希与原始 EditorTest 完全一致。
- 复制到 `F:\AgentEditorFinal.SC2Map`、`F:\SC2Publish\AgentEditorFinal.SC2Map` 等英文路径仍复现；
  非 UID 的全球编辑器可直接打开同一交付图。因此不是中文路径或地图内容单独造成的。
- 国服编辑器 File→Open 默认扫描 F 盘根目录，用户点 Stop 后也崩溃；发布流程当前被客户端自身
  Open/登录/Minimap 路径阻塞。未修改游戏安装文件，未处理账号密码，未提交发布。
- 下一步需由国服 Battle.net 的“扫描和修复”或网易暴雪客户端支持修复编辑器 Open/MPQ 组件；
  修复后再用官方启动的编辑器打开 `F:\SC2Publish\AgentEditorFinal.SC2Map` 并发布。

- 静态逆向确认编辑器二进制只有 `-Publish Result` 状态文本，没有可直接调用的发布 CLI；
  `publishpackagedir` 在 `0x140010670` 注册为编辑器内部文档命令，不是命令行参数。
  Battle.net 发布仍走登录后的编辑器/平台流程。当前无 Battle.net 登录进程，实际发布是唯一
  未闭环的编辑器外部依赖。

## 2026-11-30 国服编辑器成功打开交付图（原 e_fileCorrupt 未复现）

> 本条为 2026-12-02 会话补记（当次会话未及时落档），证据全部来自磁盘现场。

- 19:38:12 由 agent 侧 python/bash 以官方 UID 启动：
  `F:\StarCraft II\Support64\SC2Editor_x64.exe "F:/SC2Publish/AgentEditorFinal.SC2Map" -uid s2_cn`
  （`EditorLogs/2026-11-30 19.38.12 Graphics.txt` 的 `<Parameters>`、Parent=python.exe、
  Grandparent=bash.exe 可证）。版本 5.0.15.98370 / B98370 / Locale enUS。
- 19:39 截图 `mod/runtime_acceptance/publish_menu_repaired.png` 标题为
  `Terrain - [F:/SC2Publish/AgentEditorFinal.SC2Map] - StarCraft II Editor`，
  说明国服 UID 编辑器**完整打开了交付图**，11-29 记录的 `e_fileCorrupt /
  Minimap.tga Offset 0 Amount 18 Read 0 / SectorReadHandler::InitializeTables failed` 本次未复现。
- 该实例存活至 21:52:52，日志末行是
  `DirectX call m_device->TestCooperativeLevel() failed with error code -2005530520`
  （设备丢失/休眠导致），不是地图或 MPQ 崩溃。
- 归因边界：本轮**没有**对地图内容做任何"修复"改动，因此不能声称已修好 e_fileCorrupt。
  它更像偶发或与客户端状态（扫描/修复、登录态）相关；下次必须先复测再下结论。
- 反面证据（重要）：`mod/runtime_acceptance/MinimapNoRawMD5.SC2Map`（11-29 18:54）SHA-256
  与交付图**完全相同**（`8800819c…b40dc7d7b`），即"剥离 Minimap 块 raw MD5"的实验从未真正落盘
  或被回滚。**该文件为无效实验，不得作为任何修复证据引用。**
- 12-01 02:04 `GameLogs` 记录一次 `SC2_x64.exe -sso=1 -launch -uid s2_cn`（Parent 为
  `SC2Switcher_x64.exe`，Grandparent 为 `Battle.net.exe`，zhCN/CHN），是用户正常启动游戏，
  不是 agent 验收，**不构成任何发布或生产验收证据**。
- 发布结论不变：仍未提交发布，仍无平台回执；"编辑器二进制无发布 CLI"的静态结论继续成立。

## 2026-12-02 状态复核（只读）

- 交付图三处哈希一致：`mod/runtime_acceptance/AgentEditorFinal.SC2Map`、
  `mod/runtime_acceptance/MinimapNoRawMD5.SC2Map`、`F:/SC2Publish/AgentEditorFinal.SC2Map`
  = `8800819c4fb253c0e74e754bde4a05ff29ec4a0899f72c92f76bcb9b40dc7d7b`。
- 重新执行 `python -m analysis.editor_agent validate` 于交付图：**校验通过**（exit 0）。
- 代码面与档案一致：`analysis/editor_agent.py` 46 个 CLI 子命令；
  `analysis/test_editor_agent.py` 89 个 `def test_`（本轮未跑全套，仅计数核对）。
- 无 `SC2_x64` / `SC2Editor_x64` / `Battle.net` 残留进程，现场干净。
- 待清理（未动）：`mod/runtime_acceptance/` 已 286MB 截图/测试图；
  `mod/coop_melee_exp_rich.SC2Map.temp/` 为残留目录。
- 下一步（按序）：① 用 11-30 已跑通的方式重开 `F:\SC2Publish\AgentEditorFinal.SC2Map`，
  走到 Publish 对话框取截图，确认剩余阻塞是否仅为未登录；② 登录后实际提交并留回执；
  ③ 主线 B 若重启，先用编辑器生成 0 号槽位种族=Protoss 的 MapInfo 基线。

## 2026-12-02 发布链实测：国服编辑器打开交付图 + Publish 对话框只剩登录

- **e_fileCorrupt 第二次未复现**：01:06 以
  `SC2Editor_x64.exe "F:\SC2Publish\AgentEditorFinal.SC2Map" -uid s2_cn` 启动（cwd=Support64），
  01:07 主窗口标题已是 `Terrain - [F:/SC2Publish/AgentEditorFinal.SC2Map] - StarCraft II Editor`，
  Terrain 模块正常渲染，地图完整加载。至此 11-29 的 `Minimap.tga` 崩溃已连续两次未复现，
  可判为偶发/客户端状态相关，不再是稳定阻塞。
- 证据：`mod/runtime_acceptance/publish_step1_loaded.png`（加载完成）、
  `publish_step3b_altf.png`（File 菜单）、`publish_step5_dialog.png`（Publish Document）。
- **Publish Document 对话框实测内容**：
  - `Log In` 区显示 `Not logged in to Blizzard`，右侧是 `AUTHENTICATIO…` 下拉与 `Log In…` 按钮；
  - `Publish To Regions` 四个复选框 `AUTHENTICATION_CN_REGION` / `_EU_` / `_KR_` / `_US_` 全部未勾选；
  - `Verification: Unable to publish due to problems below` + 红字 `Not logged in to Blizzard`；
  - 底部 `Back / Next(禁用) / Cancel`。
  - 注意：区域名显示的是原始 token（未本地化），说明该对话框在 CN 构建下缺本地化字符串。
- 结论：**发布链唯一阻塞已确认为 Battle.net 登录态**，不再是地图损坏或客户端 Open 崩溃。
- 未做：未点击 `Log In…`、未输入任何账号信息、未勾选区域、未提交发布、未修改地图。
- 新增可复用工具（本轮）：
  - `analysis/gui/publish_probe.py`：`hold`（启动并保持父进程存活，否则编辑器会被上层 shell 清理）、
    `shot` / `shotwin <标题子串>`（按窗口截图）、`titles`（枚举可见顶层窗口）。
  - `analysis/gui/ui_input.py`：`alt <字母>`（菜单快捷键）、`vk <hex> [n]`（虚拟键）、
    `wmclick`（窗口消息点击，本轮实测对该编辑器无效）。
  - `analysis/gui/click_diag.py`：前台窗口/光标/落点诊断。
- **输入通道经验（重要）**：该编辑器对 `mouse_event` 注入点击**不响应**（光标能移动、菜单不弹），
  但 `keybd_event` 键盘注入有效。因此 GUI 操作必须走键盘：`Alt+F` 开 File 菜单 →
  `Down`×8 选中 `Publish…` → `Enter` 打开 Publish Document（本轮即此路径成功）。
- 坐标陷阱：该窗口非客户区顶部约 75px（窗口矩形 1450×1020，客户区 1428×934，客户原点偏移 (11,75)），
  截图坐标与客户坐标不能直接混用。
- 停放状态：`publish_probe.py hold 40` 的后台父进程在 40 分钟到期后退出，编辑器随之被清理，
  **本轮未登录、未勾选区域、未点 Next、未提交发布**，地图与交付图哈希未变。
  恢复只需一条命令：`python analysis/gui/publish_probe.py hold 180`（后台运行），
  然后 `alt f` → `vk 0x28 8` → `vk 0x0D` 即可重新拉起 Publish Document 对话框。

## 2026-12-02 登录回调缺陷定位：localhost:0 → 发布无法完成（决定性证据）

用户已在战网客户端登录国服账号，编辑器仍无法完成发布认证。**根因已定位到编辑器自身**。

### 完整时间线（CEF 日志逐行）

`F:\StarCraft II\Support\BlizzardBrowser\logs\Browser-20261201T190914.log`：

```
03:09:15 Navigating to 'https://account.battlenet.com.cn/login/?externalChallenge=login&app=s2'
03:09:16 navigating to 'https://account.battlenet.com.cn/login/zh/?externalChallenge=login&app=s2'
03:10:22 navigating to 'https://account.battlenet.com.cn/login/signin/ntes'
03:10:22 navigating to 'https://oauth.g.mkey.163.com/oauth/oauth_page?client_id=ld12&...'
03:11:40 navigating to 'https://account.battlenet.com.cn/login/signin/ntes?code=OeOxbAzPODxENrCs&state=...'
03:11:40 navigating to 'http://localhost:0/?ST=CN-617400decdd33c98a6d05fe3389cfeb0-513474872&captchaRequired=false&isMASDK=false'
```

同目录 `CEF-20261201T190914.log`：

```
[1202/031140.602:ERROR:tcp_socket_win.cc(835)] connect failed: 10049
[1202/031140.602:ERROR:tcp_socket_win.cc(835)] connect failed: 10049
```

### 结论

- 网易 OAuth 全程成功（拿到 `code`，再换到 `ST=CN-…` 令牌），**认证本身没问题**。
- 最后一步回调地址是 **`http://localhost:0/`** —— 端口为 0。`connect failed: 10049`
  即 `WSAEADDRNOTAVAIL`，CEF 无法把令牌送回编辑器。
- 实测 `Get-NetTCPConnection -OwningProcess <editor>` **没有任何 LISTEN 套接字**（只有几个
  未 listen 的 Bound 套接字），说明编辑器的本地回调服务器根本没起来，所以端口只能填 0。
- 因此 Publish 对话框的 `Connecting...` 是**永久挂起**，不是慢：无 `-sso` 时静态文本
  `Not logged in to Blizzard` → 点 `Log In…` 登录后变 `Connecting...` 并持续 >80 秒不结束；
  带 `-sso=1` 启动则直接进入 `Connecting...` 同样不结束。
- 这是**国服编辑器构建的认证回调缺陷**，与地图内容、MPQ 容器、登录页加载都无关。
  11-29 记录的"OAuth 回调成功但卡 Connecting"由此得到解释。

### 排除的假设（已实测否定）

- **locale 不匹配**：把 `Documents\StarCraft II\EditorVariables.txt` 的
  `localeidassets/localeiddata` 改为 `zhCN` 后重启，编辑器日志仍是 `<Locale.Assets> enUS`，
  说明该文件不决定编辑器 locale；改动已还原（备份 `EditorVariables.txt.bak-enUS-20261202`）。
- **-sso=1 单点登录**：编辑器二进制里确有 `-sso=1` 字面量，但加上后仍然只到
  `Connecting...`，且回调端口依旧为 0。
- **鼠标点击**：该编辑器主窗口忽略 `mouse_event` 注入；但 `Publish Document` 是**标准 Win32
  对话框**，可用 `EnumChildWindows` 拿到全部 50 个控件并 `BM_CLICK` 精确点击
  （`analysis/gui/dlg_children.py`）。这是本轮能可靠操作对话框的关键。

### 本轮可复用资产

- `analysis/gui/dlg_children.py`：枚举对话框子控件（类名/文本/屏幕矩形）并 `BM_CLICK` 指定控件。
- `analysis/gui/ui_input.py`：`alt`/`vk` 键盘注入、`wmclick` 窗口消息点击（对主窗口无效，已记录）。
- `analysis/gui/publish_probe.py`：`hold`（父进程吊住编辑器，否则会被上层 shell 清理）、
  `shot`/`shotwin`/`titles`；支持环境变量 `SC2_EDITOR_EXTRA` 追加启动参数。
- `analysis/gui/click_diag.py`：前台窗口/光标/落点诊断。

### 现场与后续

- 编辑器（pid 33276，`-sso=1 -uid s2_cn`）保持打开，地图未修改；`EditorVariables.txt` 已还原。
- **未提交任何发布**，无平台回执，交付图 SHA-256 仍为 `8800819c…b40dc7d7b`。
- 可选路径（按可行性）：
  1. 用 Battle.net 客户端对 SC2 做"扫描和修复"（或重装编辑器组件），再验证回调端口是否恢复
     —— 这是唯一可能在本机修好 `localhost:0` 的动作；
  2. 若修复无效，则国服编辑器发布在当前 5.0.15 构建不可用，需改用**全球服账号 + 非 UID 启动**
     的编辑器验证发布链（此时地图本身已确认可被编辑器打开）；
  3. 在修好前，不得把 `upload-audit ready=true` 或"能打开地图"表述为发布成功。

## 2026-12-02 扫描和修复后复测：回调地址是二进制里硬编码的 `http://localhost:0`

用户完成 Battle.net「扫描和修复」后按同一流程复测，**缺陷依旧**，且已定位到二进制层面。

### 复测证据

- 08:31 启动编辑器（`-uid s2_cn`，未加 `-sso`），交付图正常加载，`Publish Document`
  初始为 `Not logged in to Blizzard`。
- 点 `Log In…` 后 CEF 正常加载网易登录页（`publish_step12_login_after_repair.png`）。
- 08:39 用户完成登录，CEF 日志
  `Browser-20261202T003131.log`：

```
08:39:24 navigating to 'https://account.battlenet.com.cn/login/signin/ntes?code=NBkISduYERdrdhIA&state=...'
08:39:24 navigating to 'http://localhost:0/?ST=CN-a40677578e7eef7c69bd95c56b59f7d6-513474872&captchaRequired=false&isMASDK=false'
```

  回调端口**仍然是 0**，与修复前逐字相同。
- 编辑器进程仍无 LISTEN 端口（只有 Bound + 到 `116.62.121.9:1119` 的 Established 和
  到 `106.39.192.143:80` 的 CloseWait）。08:39:41 编辑器被用户关闭（rc=0）。

### 二进制层面定位（决定性）

在 `SC2Editor_x64.exe` 里直接搜到**硬编码字符串**：

```
http://localhost:0
```

旁边还有配套的 URL 白名单正则：

```
(.*\.battlenet\.com\.cn)|(.*\.163\.com)|(.*\.netease\.com)|(localhost:0))/.*
```

说明 `localhost:0` **不是运行时端口变量取值为 0，而是写死在构建里的回调地址**。
该地址必须由宿主（BlizzardBrowser）做请求拦截/内部路由才能把 `ST` 令牌交回编辑器；
本机 CEF 直接尝试 TCP 连接，因此报 `connect failed: 10049`（`WSAEADDRNOTAVAIL`）。
同段字符串里还有 `Error connecting to scene browser source!`，指向同一个场景浏览器通道。

### 结论

- 「扫描和修复」**不能**修复该问题（已实测）。
- 这不是账号、地图、MPQ、路径或本地配置问题，而是**国服 5.0.15 编辑器构建的认证回调实现缺陷**。
- 因此**国服环境下的"Battle.net 实际发布"在本机不可达**；继续重复登录只会得到同一个 `localhost:0`。
- 不要尝试修改/补丁游戏二进制来改这个地址（完整性校验 + 违反使用条款，且无证据表明可行）。

### 未完成项与建议

- 仍未取得任何平台发布回执；交付图 SHA-256 仍为 `8800819c…b40dc7d7b`，未变。
- 若必须闭环"实际发布"，唯一现实路径是**全球服账号 + 全球服编辑器构建**（非 `-uid s2_cn` 启动）
  验证发布链；届时可直接复用 `analysis/gui/` 下这套工具（`publish_probe.py` / `dlg_children.py` /
  `ui_input.py`），流程已完全跑通到 Publish 对话框。
- 主线 B（对战规则生产合作兵种）仍为 pending，不受此缺陷影响。

---

## 2026-12-05 CASC 解析器落地：绕开 MNDX 路径表，按魔数枚举存储内容

### 结论先行

1. **CASC 读取链路已通**（索引层），但**路径层不可用**：SC2 的 root 是 `MNDX` 格式，
   PyCASC 的 `parse_mndx_root` 是半成品（函数末尾直接 `return []`，`MNDX_HashTable` 为 `pass`），
   且分发列表只有 `s2`/`hero`，国服 UID `s2c` 直接掉进 `else` 分支。
2. 已绕开路径层，改为**按内容魔数全量扫描**，代价 129 秒，结果可信。
3. **大厅小游戏不在本机 CASC 里**。31 GB 存储中只有 29 个 MPQ 容器，可读的 8 个全部依赖
   `Liberty (Mod)`，即**自由之翼战役地图**。大厅图是按需下载且不落盘，`Maps\Cache` 下 27 个
   `.s2ma` 条目只含 `hardTile.bin`（26 个 16 字节、1 个 1.7 MB），无法还原成地图。

### 环境与依赖

- 独立虚拟环境 `.venv-casc/`（17 MB），不污染全局 Python 3.13
- `PyCASC 0.1.0`（纯 Python，2019 年，alpha）+ `requests`（新版，未按包内 `==2.21.0` 降级）
- 官方 CascLib 3.0 release **不含预编译 DLL**，只有源码，故放弃 ctypes 路线

### 路径层为何不通（技术细节）

`DirCASCReader` 硬编码 `Data/data` 与 `Data/config`，而 SC2 用 `SC2Data`；已用临时目录 +
目录联接（junction）绕过，索引与编码表均解析成功：

```
[ETBL] 217416   （索引条目）
[CTBL] 722049   （编码表）
```

随后在 `parse_root_file` 处失败，`uid=s2c` 不被识别，root 被 dump 为 `s2c.rootfile`（21 MB，已删）。
直接调用 `parse_mndx_root` 仍失败于 `PathFragments.validitems`（该字段属于 `MNDX_GeneralArray`，
没有此属性），即使修掉属性错误也无意义——函数不构造任何返回值。

**关键事实**：root 内**不含路径字符串**（`.SC2Map` 出现 0 次）。`MNDX` 只存 ID→CKey，
文件名靠 `MAR` 子库的 `PathFragments`/`PathMarks` 碎片表还原，属未完成逆向。

### 替代方案：按魔数扫描（已实现）

不依赖 root，直接用 idx 的 `ekey/data_file/offset/compressed_size` 读每个条目首块，
匹配 `MPQ\x1a` / `MPQ\x1b`：

```
[total] 230970 条目
[done]  命中 29 个 MPQ 容器, 读取失败 530 (0.2%), 用时 129s
[分布]  MPQ1A(v1) = 9    MPQ1B(v4) = 17
```

寻址正确性已验证：抽样首字节出现 `DDS `、`OggS`、`43DM` 等真实魔数。

### 导出与识别结果

- 导出 26 个到 `mod/casc_dump/`（32 MB）
- **MPQ v1 的 9 个里 8 个可被 `inspect` / `document-info` 正常解析**，
  依赖全部为 `bnet:Liberty (Mod)/0.0/999,file:Mods/Liberty.SC2Mod` → 自由之翼战役图
- **MPQ v4 的 17 个现有工具不支持**（`editor_agent` 仅处理 v1 容器）

### 新暴露的两个能力缺口（可直接补）

1. `_MapInfoReader` 只认特定版本，遇到 **MapInfo version 32** 直接抛
   `暂不支持 MapInfo version 32`，导致这 8 张战役图的 `map-info` / `validate` 全部被挡。
   战役图是极好的地形与触发器参照样本，建议优先补 v32。
2. MPQ **v4 容器**未支持，CASC 里 17 个条目（疑似合作/后续资料片图）因此不可读。

### 新增工具（均不进入主交付 CLI）

| 文件 | 作用 |
|---|---|
| `analysis/casc_probe.py` | 建 shim（`.build.info` + `Data` 联接）并尝试完整打开 |
| `analysis/casc_index.py` | 绕过 root，只建 EKey 索引；验证 `.s2ma` 名是否为密钥（结论：否） |
| `analysis/casc_sample.py` | 抽样读首块，验证寻址与估算扫描成本 |
| `analysis/casc_scan_maps.py` | 全量扫描，产出 `analysis/casc_maps.json` |
| `analysis/casc_extract.py` | 按命中清单导出 `.SC2Map` 到 `mod/casc_dump/` |

### 未做 / 边界

- 未提交任何发布，交付图哈希未变
- 未改游戏安装目录（仅临时目录建联接）
- `mod/casc_dump/` 为 CASC 提取物，仅作样本与地形参照，不进入交付链
---

## 2026-12-05 MPQ 容器读取修复：根因是基址，不是版本

### 结论先行

上一节把 CASC 里 17 个不可读条目归因为"MPQ v4 不支持"，**这个判断是错的**。
实测后定位到真正根因：`MPQInPlace` 读取块数据时**没有加 MPQ 头基址**。

`mpyq` 本身已经支持 format version 3 和 `MPQ\x1b` user data header，
问题出在 `inplace_patch.MPQInPlace`：它把块表里的相对偏移直接当成文件绝对偏移用。

### 证据链

1. `coop_melee.SC2Map` 的 `format_version` 也是 **3**，说明 v3 早就被支持
2. 从 CASC 导出的图开头是 user data header：`user_data_size=26902`、`mpq_header_offset=27136`，
   真正的 `MPQ\x1a` 头在 27136
3. 块表给出的 `DocumentInfo` 偏移是 `27795`（相对 MPQ 头）
   - 读 `raw[27795:27803]` → `0000000000000000`（全零，正是之前 `read` 返回全零的原因）
   - 读 `raw[27136+27795:...]` → `021895b3...`（正确的 zlib 头）
4. `mpyq.read_file` 正常，`MPQInPlace._decompress` 异常 → 差异就在基址

### 改动

| 文件 | 改动 |
|---|---|
| `analysis/gui/inplace_patch.py` | 新增 `self.base_off = hdr['offset']`；`_decompress` / `patch_block` / `relocate_block` / `_sync_attributes` / `_sync_bet` / `_write_block_table` 全部按基址寻址；新增 `require_writable()` |
| `analysis/gui/make_cost0_map.py` | `validate_raw_md5` / `validate_tables` 按基址寻址（含 BET/HET 位置与头部 MD5） |
| `analysis/editor_agent.py` | `_build_bet` / `_validate_het` / `_het_lookup` 按基址寻址；`_replace_many` 入口调用 `require_writable()` |

**写路径策略**：带 user data header 的图（`base_off != 0`）**显式拒绝原位写入**，
抛 `ValueError` 并说明原因。这类图重写块表与头部摘要需要整体重排，尚未实现；
拒绝比静默损坏安全。

### 效果

| 指标 | 修复前 | 修复后 |
|---|---|---|
| 26 张导出图可 `inspect` / `document-info` | 8 | **25** |
| MPQ 层四项校验（raw MD5 / attributes / 表 / HET） | — | **25/26 通过** |
| 回归测试 | 89/89 | **89/89** |
| 交付图 `AgentEditorFinal.SC2Map` validate | 通过 | 通过（哈希 `8800819c…` 未变） |

唯一失败的一张（`…60f9c1`）没有 `DocumentInfo` 成员，HET 条目数异常，疑似模组或截断文件。

### 仍未解决（下一步）

`validate` 全流程仍被 **MapInfo version 31/32** 挡住：
`_parse_map_info` 只接受 version 39，遇到旧版直接抛错。
25 张战役图的 `map-info` / 完整 `validate` 因此不可用。
`_parse_map_info` 是 39 版专用顺序解析，补 31/32 需要单独做旧版布局，属独立任务。

---

## 2026-12-06 大厅地图可落盘（推翻 12-05 结论）+ 星际酒馆正式版完整解析

### 结论先行

**12-05 那句「大厅小游戏不在本机、按需下载且不落盘」是错的。** 大厅地图确实会落盘，
只是位置不在 `ProgramData\Blizzard Entertainment\StarCraft II\Maps\Cache`，也不在游戏 CASC，
而在 **`C:/ProgramData/Blizzard Entertainment\Battle.net\Cache\xx\yy\<sha256>.s2ma`**。

判定链条：

1. 玩过一局后 `SC2Data\data` 无任何增长、CASC 条目仍为 217,416（+0）→ 不在游戏 CASC
2. `StarCraft II\Maps\Cache` 只新增一个 `0a5ba1ea….s2ma` 目录，内含 `hardTile.bin`（16B）→ 只是瓦片缓存
3. `Temp\StarCraft II\TempWriteReplayP1\replay.server.battlelobby` 里逐条列出 14 个
   `C:/ProgramData/Blizzard Entertainment\Battle.net\Cache\…s2ma` 绝对路径 → 真正的容器位置
4. 其中 `0a5ba1ea….s2ma` 为 **11,454,075 字节的 MPQ**，`MPQ\x1a` + format v3 + 209 块 / 207 文件

**抓取窗口**：`replay.server.battlelobby` 只在**进图过程中**存在（`TempWriteReplayP1`），
退图后目录被清理。要拿依赖清单必须在对局进行中读取。

### 目标地图身份（`battlenet:://starcraft/map/5/714`）

| 项 | 值 |
|---|---|
| 地图名 | **星际酒馆正式版** |
| 作者 | Armeria、ForAD（Creator 字段） |
| 链接 ID / 实际发布 ID | 714（链接）/ **77573**（Banks 目录 `5-S2-1-77573`） |
| 依赖 | 星际酒馆句柄验证 0.0/177687、星际酒馆资源素材 1.1/177657、星际酒馆彩蛋依赖项 1.0/178301、星际酒馆成就 0.0/182332、虚空之遗多人 (Mod)、虚空之遗 (战役) |
| 容器 | `mod/arcade/map714_raw.s2ma`（11.2 MB，207 文件） |
| 依赖容器 | 14 个 `.s2ma` 全部在 Battle.net Cache，合计 50.9 MB（最大 38.6 MB 素材包） |

结构规模：

- 地形 `dim="169 249"`，MapInfo 168×248，tileSet `UmojaEx3`
- 玩家 14 个槽位（0 中立 / 1–9 电脑（蒲甘·明、迪奥·布兰度、凯恩、奥杜因、尤里、
  弗拉基米尔·马卡洛夫、蕾米莉亚·斯卡蕾特、吞噬神明的埃尔德里奇）/ 10–13 OB）
- `UnitData.xml` **504 个 CUnit**，AbilData 109 KB、BehaviorData 104 KB
- **无 Triggers 成员**，全部逻辑在 `MapScript.galaxy`：6.77 MB、100,751 行、5,139 个函数
- 自定义资源：`Assets\Models\DeepseekChan\*`（m3 + 9 张 dds）、miku png ×8、数十张 TGA UI
- UI 布局：CustomScreenLoading、DescIndex、dgxw2、My_UnitStatus、NewChatPanel

### 为读通这张图修掉的 7 个缺陷

| # | 位置 | 问题 | 修法 |
|---|---|---|---|
| 1 | `inplace_patch._decompress` | 只认 zlib(0x02)，遇 bzip2(0x10) 返回原始压缩字节 | 抽出 `_inflate()`，支持 0x02/0x10，0x08/0x12 显式报未支持 |
| 2 | `inplace_patch._find_named_block` | 先调 `mpyq.read_file`，中文名让 mpyq `_hash` 索引越界（KeyError 21359） | 删掉多余调用，只走本地哈希表 |
| 3 | `inplace_patch.E.hash` | 非 ASCII 文件名 `ord(ch)>255` 越界 | 非 ASCII 一律按 UTF-8 字节序列哈希 |
| 4 | `make_cost0_map.validate_raw_md5` | 假设每个单单元压缩块都追加 16B raw MD5 | 用「与下一块间隔是否恰为 16」判断是否真存；未存则改用 attributes 内容 MD5 校验 |
| 5 | `editor_agent._validate_het` | 强制 `file_count <= max_count`，星际酒馆为 278 > 209 | 放宽，仅保留 `entry_count <= hash_bytes` + 块索引越界检查 |
| 6 | `editor_agent` CAbilTrain 校验 | `<Unit>` 省略 index 时全部当 0 → 误报重复 | 省略时按出现顺序隐式编号 |
| 7 | `editor_agent` DocumentInfo / Preload 校验 | bnet-only 依赖被判「缺少 file:」；`<Asset path=…>` 被判「缺少 id」 | bnet: 依赖放行；Preload 接受 `id` 或 `path` |

### 验证

| 项 | 结果 |
|---|---|
| 回归测试 | **89/89 通过** |
| `validate mod/arcade/map714_raw.s2ma` | **校验通过** |
| `map-info` / `inspect` / `catalog-list` | 全部可用（209 块 / 209 成员，MapInfo v39） |
| 交付图 `AgentEditorFinal.SC2Map` | 校验通过，哈希仍为 `8800819c4fb253c0…` |

### 边界

- 只读分析，未修改地图、未改游戏安装目录、未提交任何发布
- 依赖容器仍在 Battle.net Cache（可能被客户端回收），需要长期留存时应复制出来
- 写入路径仍拒绝 `base_off != 0` 的图；本图 `base_off == 0`，但**未做过写入验证**，
  不要假设可安全原位补丁

### 产出：配方卡 001

`analysis/recipe_cards/001_tavern_5_714.md` —— 星际酒馆正式版的五层结构拆解
（数据 4,028 条 / 脚本 100,751 行 / 405 触发器 / 40 条 Bank 注册 / zhCN 32,336 行），
含 6 条可复用配方与 4 条反面教材。核心结论：数据层可批量造，玩法层（脚本 + 地形）
必须移植或手写，这张图的护城河是那 10 万行 Galaxy。

---

## 2026-12-06 战棋模板 skill（sc2-autobattler）

### 产出

`F:/projects/starcarft逆向/.workbuddy-ai/skills/sc2-autobattler/`（项目级 skill，`quick_validate` 通过）

| 文件 | 内容 |
|---|---|
| `SKILL.md` | 5 步工作流、24 钩子速查、6 条硬规则、5 类失败模式 |
| `references/architecture.md` | 事件总线原理（struct + 扁平数组 + 注册/派发）、24 钩子表、每卡触发器模板、奖励三全局上下文、全局变量字典 |
| `references/data-model.md` | 卡牌=单位、词条=buff、经济在脚本、命名规范、批量造卡 JSON、最小可玩清单 |
| `assets/galaxy/*.galaxy` | 4 个模板：总线 / 回合循环 / 商店 / 示例卡（429 行、50 函数） |
| `scripts/scaffold_autobattler.py` | `gen` / `check` / `inject` / `all` |
| `scripts/card_batch.py` | 按 JSON 链式 `clone-record` 批量造卡 |

### 从样本挖到的核心机制（skill 的事实基础）

1. **事件总线**：`struct heroTriggerEvent {int eventId; trigger t; int heroId;}` +
   扁平数组 `heroTriggerEvent [300] heroTriggerEvents` + `insertHeroTriggerEvent`；
   派发是 `for` 扫全表匹配 `eventId && heroId` 后 `TriggerExecute(t,true,true)`。
2. **24 个钩子（ID 0–23）**：主动技能/准备/战斗/首回合/升级酒馆/回合开始结束/购买/刷新/三连/出售/变身，
   其中 20/21/22 是可拦截或可改价的钩子。
3. **每卡一触发器**：`_Init` 里 `TriggerCreate` + `TriggerAddEvent_XXX(t, heroId)`；
   样本 405 个触发器只覆盖部分卡的部分钩子。
4. **奖励靠三全局传上下文**：`奖励效果_应用位置 / _玩家 / _卡牌索引`，再 `TriggerExecute`，
   225 个子功能共用这一个契约。
5. **周期事件只有 2 个**（0.0625s），回合推进全靠钩子——10 万行规模不卡的关键。

### 端到端验证（已实测）

```
gen  → 429 行 / 50 函数，括号、必需符号、TriggerCreate 目标全部通过
inject → replace MapScript.galaxy → 剥离 Triggers + Triggers.version → validate 通过
产物：29,549 字节的 .SC2Map
```

**关键约束（已固化进脚本）**：纯脚本地图必须剥离 `Triggers`，否则编辑器打开会按 TriggerData
重生成脚本，把骨架冲掉。样本《星际酒馆》的 207 个成员里也确实没有 `Triggers`。

### 边界

- 未做真实编辑器开图与进游戏验证（`verify-editor-open` / `run-map` 留给使用者执行）
- 骨架不含实体单位生成（`UnitCreate` 只给了签名，具体点位/模型需按地图补）
- 玩法数值（金币曲线、卡池权重）是占位公式，不是平衡设计

---

## 2026-12-07 战棋骨架实测：编辑器开图门不可靠

### 做了什么

用 skill 在 `build/ab/` 端到端跑了一遍：`base8`（8 槽）→ `all` → `ab_demo.SC2Map`
（34 成员 / 29,238 字节 / 剥离 Triggers / validate 通过）。随后逐项做编辑器开图验证。

### 修掉的两个真 bug（`analysis/editor_agent.py`）

1. `verify_editor_open` 用 `subprocess.run(..., text=True)` 读 `tasklist`，
   中文 Windows 的 OEM 输出（936）按 UTF-8 解码失败 → 读线程崩 → `running.stdout is None`
   → `TypeError`。改为取 bytes + `decode("mbcs","replace")`。
2. 国服编辑器不带 `-uid s2_cn` 时无法解析 `bnet:Liberty (Mod)`，会先弹
   "Dependency data could not be loaded. Continue anyway?"。新增 `uid` 参数（CLI 默认 `s2_cn`）。
3. 返回值新增 `exit_code` / `crashed` / `hint`，区分"窗口标题超时"与"编辑器自行退出"。

### 关键发现（重要）

- **同一基线图、同一注入流程**，脚本内容只差几行常量，开图结果就翻转：
  `12 个 const` 能开、`24 个 const` 打不开；纯注释 14KB 能开。
  说明"官方编辑器能否打开"在本机**不是稳定判据**，受依赖解析竞态影响。
- 骨架图（`ab_demo`）在带 uid 时让编辑器**直接退出**（exit_code `536936448` / `0x20010000`），
  不是标题超时。错误弹窗只给 "Unable to load file (Core: file not found): ComponentList.SC2Components"，
  指向的是依赖/加载层，不是脚本编译错误的真实位置。
- 对照：`mod/runtime_acceptance/AgentEditorFinal.SC2Map` 稳定 `ok=true`，说明工具本身没坏。

### 结论

- 地图 I/O 全程由我们自己的 `editor_agent` 完成，没有依赖官方 GUI——"跳过官方编辑器"这条线是通的。
- 但**"脚本是否合法"不能交给官方编辑器裁决**：它的依赖解析在本机不稳，报错还误导。
  需要自建 `galaxy-lint`（语法 / 原生白名单 / 入口函数 / 数组维度），
  终局验证改用游戏运行时（`run-map` 走 SC2Switcher 直载）。

### 新增/改动文件

- `analysis/editor_agent.py`：`verify_editor_open` 编码修复 + `uid` + `exit_code/crashed`
- `analysis/gui/ab_errors.py` / `ab_errors2.py` / `ab_errors3.py`：抓编辑器 Errors 窗口
- `analysis/gui/ab_bisect.py`：逐模块注入定位

---

## 2026-12-07 补记：自建 galaxy-lint + 编辑器门的证伪

### 新交付：`analysis/galaxy_lint.py`

离线 Galaxy 静态检查器，秒级，不依赖官方编辑器。检查项：

1. 括号 / 字符串配平（带行号）
2. `include "TriggerLibs/NativeLib"` 是否存在
3. 四个地图入口 `InitGlobals` / `InitLibs` / `InitTriggers` / `InitMap`，
   且 `InitMap` 必须无参、必须调用 `InitGlobals()`+`InitLibs()`
4. 自有命名空间（`ab*` / `gt_*` / `gv_*` / `AB_*`）调用未定义符号
5. `TriggerCreate("X")` 的 X 必须是本文件定义的函数
6. 全局数组维度里的标识符必须已声明
7. 全局/函数重复定义
8. **骨架可达性**：`abInitAll` 必须能从 `InitMap` 走到（防"能编译但整图是死的"）
9. 代码区非 ASCII 字符告警

校准：`sample714.galaxy`（100,751 行，可正常运行）→ 零错误、6.7 秒；
旧骨架脚本 → 精确报出缺 include + 缺四入口 + `abInitAll` 不可达。

### 从样本里挖到的两个硬事实（已修进模板）

`build/ab/orig_mapscript.galaxy` 与样本结尾段都证明：地图脚本是
`include "TriggerLibs/NativeLib"` + 四个固定入口
`InitGlobals() → InitLibs()（libNtve_InitLib）→ InitTriggers() → InitMap()`，
**`InitMap` 无参**。旧模板两样都没有，等于整张图既不编译也不执行。
新增 `assets/galaxy/entry.galaxy`，`gen` 自动拼接。

### 证伪：官方编辑器开图门在本机不可用

对照实验（同一 `base8` 基线图，只用 `replace MapScript.galaxy`）：

| 脚本 | 体积 | 结果 |
|---|---|---|
| 标准四入口 + 空实现 | 204 B | **能开** |
| 同上 + 30 个平凡函数 `int abFnN(int a){return a+N;}` | 1,474 B | 打不开 |
| 完整骨架（含 include/入口） | 15,196 B | 编辑器**直接退出**（exit 536936448） |
| 纯注释 14 KB | 15,033 B | 能开（注释被剥离，实际代码量为 0） |

结论：失败与脚本**内容无关**，只与"实际代码量"相关；报错
`Dependency data could not be loaded` / `Unable to load file (Core: file not found):
ComponentList.SC2Components` 指向依赖解析层。**该门不能作为脚本对错的判据**，
SKILL.md 第 5 步已改为 `galaxy_lint` + `run-map`。

### 未闭环

- `run-map`（游戏运行时）尚未执行：会切全屏并可能打断正在运行的游戏客户端，留待用户确认
- `replace` 对超大成员（6.7 MB 的样本脚本）会报 `BET 字段超宽`，写入器未适配

---

## 2026-12-07 夜：用游戏当判据，把「Triggers 必须保留」这条钉死

### 新的判据工具

官方编辑器开图不可信，改用 **游戏运行时**：`analysis/gui/game_shot.py`（直载 + 提窗 + 截图）
与 `game_probe.py`（只看进程存活，结论不可靠，已被 game_shot 取代——游戏停在
"无法打开地图"弹窗时进程也是活的）。

### 实测矩阵（基线 `base8`，只换 `MapScript.galaxy`）

| 脚本 | 实际代码量 | 结果 |
|---|---|---|
| `e0`（四入口 + include） | 204 B | **进图正常** |
| `e_1fn` / `e_1int`（+1 个函数） | 227 / 247 B | 正常 |
| `e0pad`（同 e0 + 1.5 KB 注释） | 204 B | 正常 |
| `e_30void`（30 个空 void 函数） | 854 B | 正常 |
| `e_pad`（30 个带 return 的函数） | 1,474 B | **无法打开地图** |
| `o_plus`（原脚本 + 30 个函数） | 1,693 B | **无法打开地图** |
| `b1_bus` / 完整骨架 / 40 KB 版 | 5.8 K–40 K | **无法打开地图** |

结论：失败与**实际代码量**相关，与文件字节数无关（注释不算）。
MPQ 侧已逐字节校验：解压结果与源文件完全一致，CRC32/MD5/块表/无重叠全部通过，
所以**不是容器损坏**，是引擎侧对脚本还有 lint 没覆盖的约束。

### 推翻旧结论：`Triggers` 不能剥

`ComponentList.SC2Components` 里写着 `<DataComponent Type="trig">Triggers</DataComponent>`。
删掉 `Triggers` → 引擎按声明找不到文件 → **游戏弹"出现非预期的严重错误"并崩溃**。
"删 Triggers + 同时删 ComponentList 的 trig 声明"也崩（`build/ab/PureScript.SC2Map`）。

已改：`scaffold_autobattler.py` 默认**保留** Triggers，`--strip-triggers` 才剥；
SKILL.md 硬规则第 4 条与失败模式表同步改写。

### 试过但没通的路线

用官方地图元数据做基线：`mpq_build.read_all()` 读官方图 45 个成员 → 换 MapScript →
`build()` 重打包 → 游戏报 **"无法进行游戏"**。原因：重打包丢了 `(attributes)`/签名，
且官方图依赖 bnet 版本需要登录。要做通得把 attributes 一起重建。

### 下一步（明确）

1. 重建官方图时一并写回 `(attributes)`（CRC32/MD5 按成员内容重算），再试
2. 或者用编辑器新建一张空图当模板（元数据 100% 原生），之后只做脚本替换
3. 找到 1 KB 代码墙的真实原因（怀疑引擎对 `ModType=Interface` 的图按 mod 脚本处理）

### 边界

- `run-map` 子命令的 Popen 起不来游戏（switcher 单独调用正常），已改用 `game_shot.py`
- `replace` 对 6.7 MB 成员仍报 `BET 字段超宽`

---

## 2026-12-07 深夜：「1 KB 代码墙」不存在，真因是块偏移被移动

### 结论先行

**历史上那条"1 KB 代码墙"是假的**，全部是判据假阴性。真正的失败原因在自研
MPQ 写入器：只要**移动了任何一个块的偏移**，游戏就拒绝加载（弹"无法打开地图"
或直接崩溃）。与脚本代码量、注释、函数个数、中文字符、struct 写法全部无关。

现在 11,701 B 的完整战棋骨架可以稳定进图，运行时探针回写的 Bank 值正确。

### 证据链（关键对照）

| 用例 | MapScript 压缩后 | 原图可用空洞 | 走的路径 | 结果 |
|---|---|---|---|---|
| `cz18` | 387 B | 411 B | 原位写入 | **进图** |
| `cz20` | 406 B | 411 B | 重建（重排） | 无法打开地图 |
| `big_noop` | 290 B | 411 B | 原位写入 | **进图** |
| `rand_pad` | 4,796 B | — | 重建（重排） | 崩溃 |
| `rb_same` | 210 B（内容一字不改） | — | 强制重建 | **崩溃** |

`rb_same` 是决定性实验：把原图脚本原样重写一遍、强制走重建分支，
36 个块内容逐一相同、`(csize,size,flags)` 全同、`(attributes)` 逐字节相同、
HET/block table/块后 MD5 全部校验通过，**仍然崩溃**。
→ 崩溃与内容无关，只与"块偏移变了"有关。

### 两个被逐个排除的怀疑点

1. **块后 16 字节 MD5**：`flags & 0x01000000 & 0x200`（SINGLE_UNIT+COMPRESSED）
   的块，数据后面紧跟 `md5(压缩后字节)`，长度 16。原图自己就有 2 个块这条
   MD5 是错的（blk34/blk35）却照样能开 → **游戏不校验它**，不是崩溃原因。
2. **经典 hash table**：`_build` 的插入探测与暴雪不一致，64 条 entry 里 20 条
   落到不同槽位。已改为"无增删时沿用原生表"，但单独修它仍不解决问题。

### 修复：块区末尾扩容（`MPQInPlace.grow_tail`）

思路是**一个块偏移都不动**：

1. 先试原位写入（原有逻辑，含 `needed = len(payload)+16` 的 MD5 预留）
2. 原图空洞不足时，在**块区末尾（HET 表之前）插入 needed 字节**
3. HET/BET/哈希表/块表整体后移，头部 `0x08/0x10/0x14/0x2C/0x34/0x3C` 同步加偏移
4. 新 payload 写到"原 HET 位置"，其余 35 个块的 offset 与块后 MD5 一字不动

实测：`fixed4` 与原生相比只有 `blk[23]`（MapScript）偏移从 21266 → 24517，
其余 35 块完全一致。

### 交付物

- `mod/runtime_acceptance/AutobattlerSkeleton.SC2Map`
  - MapScript = `build/ab/flat2.galaxy`（core_bus + round_loop + shop + sample_card + entry 拼平）
  - 脚本 11,701 B，map_sha256 `3fc66b2872a4404e5e9435fdb9995583d112b71f193629e0d7286d38018394fd`
  - 两次独立进图均正常（black=0.371/0.356，colors=245/368）
  - 运行时 Bank `AutobattlerSmoke.SC2Bank`：`round=1 gold=6 tier=1 cards=1`
    → 事件总线、回合循环、商店经济、卡牌池初始化全部真正执行

### 判据工具的两次修正

`analysis/gui/ab_probe.py`：

- `game_rect()` 只认 `class == "StarCraft II"` 且取**客户区**，避免截到桌面
- 没有游戏窗口时 `grab()` 返回 `None` → 判"崩溃/无窗口"，不再拿桌面截图冒充"进图"
  （此前 `fixed2` 因此被误判为已进图）
- `probe(tries=2)` 复测 + `kill_game()` 等进程真退出，消除上一局残留导致的假阴性

### 遗留

- 重建分支（增删文件必须走它）**仍然不可用于游戏加载**，已在代码里写明结论。
  增删成员要走通，得改成"新块追加到块区末尾 + 原地改块表"，不能重排。
- `(attributes)` 里的 MD5 与 `md5(解压内容)` **全部对不上**（36/36），说明 SC2 用的是
  别的算法；`_sync_attributes` 会顺手改写其中几个。既然游戏不校验，暂不处理，
  但换图时别指望它能保持一致。
- `replace` 对 6.7 MB 成员仍报 `BET 字段超宽`。


## 2026-12-17 环境迁移 + 增删成员走通（追加式）

### 环境（从旧机交接后首次在本机跑通）

- 游戏在 `I:\StarCraft II`（Base98370），不是 README 里的 `F:`；`fix_paths.py` 已改 98 个文件。
- Python 用 3.13.15（`Pillow 12.3.0` + `mpyq` 已装），README 写的 3.12 不必需。
- `analysis/gui/inplace_patch.py` 顶部残留的 `Python312\Lib\site-packages` 已删。
- **ffmpeg**：本机没有 winget 的 Gyan.FFmpeg。`ab_probe.ffmpeg()` 改成按序找
  winget → PATH → `E:/JianyingPro/*/ffmpeg.exe`（剪映自带完整构建，含 lavfi+ddagrab）。
- README 第五节三步全绿：`replace` 只有 blk MapScript 偏移 21266→24517、
  map_sha256 = `3fc66b28…`（与交付图记录一致）；游戏实测 black=0.364/colors=263 进图，
  Bank `AutobattlerSmoke.SC2Bank` = round 1 / gold 6 / tier 1 / cards 1。

### 新增成员：追加块 + 表内插入（不再重排）

`add_file` 现在走 `_add_members_in_place`：新块写到块区末尾（原 HET 位置），
表区整体后移，**既有块的 offset/csize/size/flags 一字不动**（有测试逐条断言）。
`(listfile)` 与 `(attributes)` 因为老块没有余量就地长大，也各追加一个新块并改哈希
指向，老块留作孤儿 —— 所以一张 36 块图 add 一个成员后是 39 块。

三条实测结论（都用 `analysis/gui/ab_probe.py` 判据）：

1. **HET 必须原样保留**。把 `max_count/block_table_size` 从 36 改成 37、再往空桶插
   一条，游戏就报"无法打开地图"；而 HET 完全不动、块表 37 条时正常进图。
   引擎不校验 HET 与块数一致，但会拒绝被改写过的 HET。
   → 新名字只进经典哈希表，`het_lookup(新名字)` 返回 None（测试已断言）。
2. **经典哈希表才是按名查块的入口**：落槽 = `TABLE_OFFSET 哈希 & (n-1)` + 线性探测。
   原生 36 条 entry 全部符合该规则，且每条前面都没有空洞（0 条违例）。
   `_build_het` 的 Jenkins 哈希只对 36 个名字里的 16 个成立（`hashtable`/`het_*`
   对照脚本见 `analysis/scratch/`），所以不能用来重建 HET。
3. **BET 会变长**：块表 39 条后 BET 从 595→609 B，尾部的每文件 7 B BET 哈希对新增
   成员补零（算法未知，游戏不校验）。

### 删除成员：哈希表打删除标记

`delete_file` → `mark_hash_entry_deleted()`：把该名字的块索引改成 `0xFFFFFFFE`
（MPQ 的"已删除"语义，查表会继续往后探测，不会打断同簇其它名字）。
块表不压缩、BET/HET 不动、偏移不动；删 `Minimap.tga` 后实测进图
（black=0.631/colors=257，小地图面板全黑符合预期）。

### 其它改动

- `_validate_het` 不再要求 `max_count == nblocks`（只校验容量合理 + 索引不越界）。
- `_build_bet` 的 entry_bits 改从 `0x0C` 读（原来读 `0x20`，本机样本恰好同为 54）。
- `diff_maps` 判"成员是否存在"改为按哈希表可达性，不再依赖 `(listfile)`。
- `_find_attr_block` 优先认哈希表里的 `(attributes)`（增删后新表是追加块）。

### 回归

`python -m unittest analysis.test_editor_agent` → **84/89**，5 个 error 全部是同一个
缺失夹具 `analysis/gui/EditorTest_before_cost0.SC2Map`（交接压缩包里没有这个文件，
old 机的 analysis/gui 下 0 个 .SC2Map）。这 5 个用例与本次改动无关，需要在
旧机补回夹具或重新用编辑器导出后才能恢复 89/89。

### 已知边界

- 新成员不出现在 HET 里（原因见上），因此只认 HET 的第三方工具看不到它。
- `(listfile)`/`(attributes)` 每次 add 都会多留一个孤儿块，图会缓慢变大。
- 删除后 `(listfile)` 里的旧行还在（枚举仍会列出已删名字，`diff` 已按哈希表校正）。
- `replace` 对 6.7 MB 成员仍报 `BET 字段超宽`（未动）。

## 2026-12-18 增删成员验收 + 两个引擎级否定结论

### 交付物：`mod/runtime_acceptance/AddDeleteAcceptance.SC2Map`

从 `build/ab/base5.SC2Map` 出发，用三个命令串起来（全部走"追加块、不动偏移"）：

```bash
python -m analysis.editor_agent replace    base5.SC2Map MapScript.galaxy build/ab/loop3.galaxy ad1.SC2Map
python -m analysis.editor_agent delete-file ad1.SC2Map Minimap.tga ad2.SC2Map
python -m analysis.editor_agent add-file   ad2.SC2Map AgentNotes.txt build/ab/agent_probe_lib.galaxy AddDeleteAcceptance.SC2Map
```

结构核对：原 36 块里只有 `blk[23]`（MapScript，被 replace 换掉）表项变化，
其余 35 块 offset/csize/size/flags 一字不动；新增 3 块（MapScript 追加、attributes、AgentNotes），
`Minimap.tga` 按名查不到（哈希表删除标记），`AgentNotes.txt` 在块 37。

游戏判定（`ab_probe.run`，PrintWindow 抓客户区）：

| 次数 | black | colors | 结论 |
|---|---|---|---|
| 1 | 0.330 | 392 | 已进图 |
| 2 | 0.344 | 276 | 已进图 |

同一次运行的 Bank（脚本由 loop3 提供）：`round=7 gold=11 board=5 bought=5 shop=35`
—— 多回合推进成立（初始值是 round=1 gold=6 tier=1 cards=1）。

### 判据工具的三处加固（都在 `analysis/gui/ab_probe.py`）

1. `PrintWindow(PW_RENDERFULLCONTENT)` 直接抓 `class=StarCraft II` 的客户区，
   不再"抓桌面再裁剪"——窗口在后台时旧做法会把别的程序截成"已进图"（12-17 实测踩到）。
2. 拿不到前台且 PrintWindow 全黑时抛 `NotForeground`，判"判据无效"，不计入崩溃/进图。
3. `run()` 先 `kill_game()` 再拷贝：上一局还占着 `Maps\Test\<name>` 时 copyfile 会 PermissionError。

### 否定结论 1：引擎不会读"新名字"的成员

- 加 `Base.SC2Data\GameData\WeaponData.xml`（新 catalog 文件名）→ 脚本
  `CatalogFieldValueGet(c_gameCatalogWeapon,"AgentProbeWeapon","Range",0)` 报
  "无法找到目录条目"，日志无 XML 解析错误 → 引擎根本没打开这个文件。
- 加 `TriggerLibs/AgentProbeLib.galaxy` 并在 MapScript 里 `include` → 编译日志
  **"无法找到Include文件"** → 引擎只从依赖里解析 include，不认地图里的新成员。
- 把 `UnitData.xml` 加进一张原本没有它的图（`arcade_baseline`）→ 引擎同样不加载。
- **delete + add 同一名字也读不到**：删 `MapScript.galaxy` 再 add 回去（哈希表、BET、
  块表、HET 孤儿桶全部改指向新块），游戏仍报"脚本读取失败：核心：无法找到所需的对象"，
  Bank 不写 → 引擎在"打开容器时"就按旧索引锁定了 MapScript，换块无效。
  对照实验：`replace`（同索引、新偏移，走 grow_tail）完全正常。

结论：**能被游戏读到的只有"打开时已存在的块索引"**，所以"新增成员内容被游戏读到"
只能在"该名字本来就存在于容器里"的前提下实现；纯新名字没有任何引擎读路径。

### 否定结论 2：地图级 catalog 覆盖在这套启动方式下不生效

用 `spawn_probe.galaxy` 真的 `UnitCreate` 一个 Marine，再
`UnitGetPropertyFixed(u, c_unitPropLifeMax, false)`：

- 地图 UnitData 写 `<CUnit id="Marine"><LifeMax value="4242"/>`，实测读回 **45**（模组默认）。
- 改成每秒读一次（loop9）跑 45 秒，5 个回合后仍是 45 —— 不是"应用得晚"。
- `DocumentInfo/ModType` 从 `Interface` 改成 `Arcade` 重跑，仍是 45。
- 去掉 `-meleeMod Void` 重启，仍是 45。
- `MapScript`/`MapInfo`/地形这些**组件**都生效（加载页显示自定义地图名），只有
  `GameData` 目录下的 catalog 覆盖不生效。

→ 主线 B（零费用 Immortal）如果依赖地图内 UnitData/AbilData 覆盖，在本地 `-run`
启动方式下无法验证；需要走"编辑器/大厅正常开局"或"发布后下载"的路径再试。

### 代码改动（本轮）

- `inplace_patch.has_trailing_md5()`：块后 16B MD5 的判定。带 HET 的 v4 图按 flags；
  无 HET 的图用"下一块起点/内容 md5"启发式；`csize == size` 一律视为无 MD5。
  修掉了 antiga 上"把邻居块头 16B 当 MD5 清零"的写坏问题。
- `grow_tail` 支持无 HET 的容器（插在哈希表/块表较早者之前），`append_block` 用
  `table_insert_point()` 对齐；`validate_tables` 在无 BET/HET 时跳过对应 MD5。
- `repoint_het_index()` + 孤儿桶检测：delete+add 同一名字时把 HET 里指向旧块的条目
  改到新块（本次实验证明引擎不吃这套，但保留了能力）。
- `_find_attr_block` 优先认哈希表里的 `(attributes)`；`diff_maps` 按哈希表可达性判断成员。
- `ab_probe` 三处加固（见上）。

### 回归

`python -m unittest analysis.test_editor_agent` → **89/89 通过**。
夹具 `EDITOR_EXPORT` 在缺文件时回退到 `same_unitdata_replace.SC2Map`（同内容不同容器），
测试里已写明原因。

## 2026-12-20 A1 启动路径穷举（v1.32 局部更正：`-testmod` 未打包目录可合并 mod GameData）

### 编辑器 Test Document 的真实命令行

抓进程命令行拿到（不是猜的）：

```
SC2_x64.exe -run "Test\EditorTest.SC2Map" -displaymode 2 -preload 1 -NoUserCheats
             -reloadcheck -meleeMod Void -difficulty 2 -speed 2
```

- 没有 `-testmod`、没有额外隐藏参数；
- 编辑器导出的 `I:\StarCraft II\Maps\Test\EditorTest.SC2Map` 与源图 sha256 **完全相同**
  （34 个成员逐字节一致），说明它只是复制一份再按 `-run` 跑；
- 这一局 Bank 读回的 Marine `LifeMax` 仍是 **45**（地图里写的是 4242）。

### 参数矩阵（判据：脚本写 Bank；Marine LifeMax=4242 或 AgentModUnit 存在才算生效）

| 变体 | 结果 |
|---|---|
| `-run` 基线 / 去掉 `-meleeMod` / `-meleeMod Liberty` | life=45 |
| `-testmod` 指向地图本身（绝对路径） | life=45 |
| `-testmod` 指向 StormLib 造的 `.SC2Mod`（`Base.SC2Data` + `AgentProbe.SC2Data` 两套 UnitData、DocumentInfo、DocumentHeader、listfile） | life=45, modunit=0 |
| 把 `file:Mods\AgentProbe.SC2Mod` 写进 DocumentHeader/DocumentInfo 依赖 | life=45（带 DocumentHeader 的 mod 还会让地图黑屏） |
| `DocInfo/ModType` 改 `Gameplay`（二进制里确认存在该枚举） | life=45 |
| `GameData.version` 计数器 2→9 + 当前时间戳 | life=45 |
| 非 melee 的 `arcade_baseline` + probe 脚本 + `-testmod`/裸 `-run` | life=45 |

### 客户端大厅路径被功能关闭

- 2023+ 客户端已关闭“自定义地图上传/本地地图浏览”；自定义/对战列表来自服务器，
  `Documents\StarCraft II\Maps` 里放本地 `.SC2Map` **不会出现**在列表里
  （Blizzard 论坛回复原文：custom maps/mods 功能被禁用，无 ETA）。
- 实测：主菜单 → 自定义 → 对战/游戏大厅，搜索 “Agent” 无结果；只有官方/已发布地图。
  因此“在大厅开本地图”这条路在本机走不通。

### 编辑器 Data 模块（原生数据编辑）现状

- `Modules > Data`（WM_COMMAND id=304）能打开 `Data - [...]` 窗口，能看到 Units 目录与
  Liberty.SC2Mod 的字段表；
- 但编辑器 UI **忽略 SendInput 的鼠标事件**（点菜单/列表无反应），只接受
  `PostMessage(WM_LBUTTONDOWN/UP)`；文本焦点无法可靠设置，字段值编辑未打通；
- 历史上对该类地图 Ctrl+S 会崩（exit_code 536936448 / 0x20010000），原生保存参考样本仍未拿到。

### 结论（A1）

本地可达的启动路径（`-run`、`-testmod`、编辑器 Test Document、依赖注入）**都不合并**
地图/模组 GameData；大厅路径被客户端功能关闭挡住。主线 B 若坚持“地图 UnitData 覆盖”，
只剩“发布到 Arcade 后下载”这一条外部路径（本轮范围外）。

> **2026-12-22 v1.32 更正**：A1 矩阵漏了 `-testmod` 的**未打包目录**模式。
> `-testmod Mods\X.SC2Components;ComponentList.SC2Components` 会让客户端真正加载
> mod 的 UnitData/AbilData（实测 Marine 45→777、新增 AgentVibeUnit 888 可创建）；
> `.SC2Mod` 归档和地图内 GameData 仍不被 `-run` 合并。因此“本地自定义 GameData”
> 已可用，只是入口是 `.SC2Components` 目录，不是 `.SC2Mod` 文件。
> 复现：`SC2_TEST_MOD='Mods\\AgentVibe_<map>.SC2Components;ComponentList.SC2Components'`。

复现入口：

```bash
python analysis/gui/a1_launch_matrix.py
python analysis/gui/a1_editor_testdoc2.py
python analysis/scratch/build_probe_mod.py
python analysis/scratch/docheader_add_dep.py
```

## 2026-12-20 交付：agent 统一入口 + 设计基础 skill

### `analysis/sc2_editor.py`

- `capabilities`：编辑器能力 + 运行时能力 + 启动路径 + 已知边界，一份 JSON；
- `bank <name|path>`：读 `.SC2Bank`（`Documents\StarCraft II\Banks` 与 `Accounts\*\*\Banks` 都找），
  输出 `sections -> key -> {int|string|flag}`；
- `run <map>`：复用 `analysis.gui.ab_probe.run` 启动，PrintWindow 像素判定，可选读 Bank；
- `probe <map> <galaxy>`：先用 `AgentMapEditor.replace` 临时替换 MapScript，再跑；
- `verify <map> --script G --tries 2`：连跑两次，两次「已进图」才算过。
- `ab_probe.run` 增加 `melee` 参数；`sc2_editor` 的 `--wait` 默认 45s
  （Battle.net 在线时先起客户端壳，15s 会截到黑屏误判）。

### 技能 `.zcode/skills/sc2-galaxy-editor/`

- `SKILL.md`：三硬约束、两个入口、容器/组件/Galaxy、验证协议、已知边界、配方、故障排查；
- `references/design-foundations.md`：MPQ v4/HET/BET/attributes、grow_tail、DocumentHeader 布局、
  数据空间、A1 启动路径矩阵、ab_probe 设计、环境与失败路径备忘。

### 回归

`python -m unittest analysis.test_editor_agent` → **90/90 通过**
（新增 `test_gamedata_includes_document_validator`，覆盖 `Base.SC2Data\GameData.xml`
的 `<Includes>` 校验与路径逃逸拒绝）。

## 2026-12-20 用户确认采用 B 语义（写入语义定稿）

用户选择 **B：接受“新增=同索引换内容”**。据此把验收口径固定下来，后续不再把
“纯新名字被游戏读到”当判据：

| # | 验收项 | 状态 | 证据 |
|---|---|---|---|
| 1 | add/delete 可用且不移动既有块偏移；两次已进图；写入内容由脚本/Bank 执行 | **通过（B 语义）** | `AddDeleteAcceptance.SC2Map`（原 36 块仅 blk[23] 变，新增 3 块）；两次 black 0.330/0.344、colors 392/276 → 已进图；Bank round=7 gold=11 board=5 bought=5 |
| 2 | 骨架多回合 Bank（round/gold/卡池/阵容随回合变） | **通过** | 同上，`AutobattlerSmoke.SC2Bank` |
| 3 | 主线 B：自定义 UnitData/AbilData 本地生效 | **已验证（v1.32）** | `-testmod` + 未打包 `.SC2Components` 会真正加载 mod GameData；单兵两轮 `unitBaseLife=120`。地图内 GameData 与归档 `.SC2Mod` 仍不生效；大厅本地未发布图入口仍关闭，多人发布只剩 Arcade |
| 4 | 回归全绿 + add/delete 用例 | **通过** | 90/90 |
| 5 | 落档 | **通过** | 本文件 + `.workbuddy-ai/memory/2026-12-20.md` |

语义定义（写进 `sc2_editor capabilities` 与技能）：

- `add-file`：**容器层**新增（新块追加到块区末尾 + 原地改表）；纯新名字只保证
  listfile/第三方工具可见，不保证游戏读取。
- `delete-file`：哈希表条目标 `0xFFFFFFFE`，块不动。
- **游戏可见的写入只有 `replace`**（同索引、新偏移/新内容，走 `grow_tail`）；
  需要“新数据参与玩法”时，覆盖已有成员（`MapScript` / `UnitData` / `AbilData`），
  或把卡池/经济/回合逻辑放进 Galaxy + Bank。

因此第 1 条的“新增成员内容被游戏读到”子句由本语义替代；主线 B 是**受客户端限制未验证**，
不是代码失败。

### 2026-12-20 增量：建图 / 地形概况 / 资源入库

- `sc2_editor new`：模板复制（`arcade`/`base5`/任意路径）+ `set_metadata` +
  `set_map_player_slots` + `MapScript.galaxy` 替换，逐步原地写入，输出后 `validate`。
  实测：`new --template base5 --name "Agent Fresh Map" --author Agent --players 2`
  → `build/ab/new_base.SC2Map`，`run` 判定**已进图**（black 0.236、colors 279）。
- `sc2_editor terrain-info`：解析 `t3Terrain.xml`，输出 tileset/dim/offset/scale、
  纹理集与纹理、悬崖格数量、`t3*` 成员大小（实测 base5：Char / 129 129 / 纹理 1 个）。
- `sc2_editor import-asset`：`add_file` + 可选 `add_preload`，实测
  `Assets\asset_probe.txt`（18B）与 `Preload Terrain:AgentAsset` 均通过 validate。
- 边界：地形目前**只读**（无高度/纹理/悬崖写入）；资源只入库，不做 DDS/TGA/M3 转换；
  6.7 MB 大成员 BET 超宽仍未解决。

## 2026-12-20 地形安全写入（terrain-set）+ 块级 MD5/SECTOR_CRC 修正

### 交付

`python -m analysis.sc2_editor terrain-set <map> <out>`，只写与地形二进制无耦合的字段：

- `--tile-set NAME` → `heightMap@tileSet`；
- `--texture INDEX=NAME` → `textureList/texture[i]@name`；
- `--texture-set INDEX=NAME` → `textureSetList/textureSet[i]@name`，i=0 时同步 `tileSet`；
- `--uv-tiling "A B C D"` → `heightMap@uvtiling`；
- `--dim/--offset/--scale` **显式拒绝**：改完必须重采样 `t3HeightMap`/`t3TextureMasks`，
  当前写入器不做，单独改 XML 会让游戏读到不一致的地形。

写出前后各做一次自检：根元素/version、dim/offset/scale、纹理/纹理集数量、cliffCellList
不变；除目标属性外任何元素属性都不许变；写后回读目标值。no-op（例如
`--texture-set 0=<原名>`）输出与源图**逐字节相同**。序列化保留原声明行、CRLF 与
`<x/>` 风格，实测 uv 改动只差 1 行、纹理改名只差 2 行。

### 关键发现：t3Terrain 的块后 MD5 与 SECTOR_CRC 槽

第一次写 uv 后游戏弹「《星际争霸II》文件已损坏」，`GameLogs/.../Error.txt` 明确写：

```text
e_fileCorrupt ... Archive: ...\terrain_uv.SC2Map
File: t3Terrain.xml  Offset: 0  Amount: 65536  Read: 0
SFileReadFile - t3Terrain.xml
HandleMD5BlockError ...
```

两处容器层错误：

1. **块后 16B MD5 不只属于 SINGLE_UNIT。** `t3Terrain.xml` 的 flags 是
   `0x84000200`（SECTOR_CRC，无 `0x01000000`），块后仍有 16B `md5(压缩块)`，
   游戏流式读它时会校验。旧 `has_trailing_md5` 只看
   `flags & 0x01000000 & 0x200`，漏掉该槽，内容更新后 MD5 仍是旧值。
   已改为：先比 `md5(压缩块)`，再看下一块是否恰好从 `块尾+16` 开始。
2. **0x04000000 的扇区表要有空 CRC 槽。** 原生块是 `n+2` 个偏移、最后两个相等
   （空 CRC 扇区）；`_compress` 只写 `n+1` 个，flags 却仍置位，游戏同样拒绝。
   已补上空槽（不写 CRC 数据，与原图布局一致）。

修正后 `build/ab/terrain_uv.SC2Map` 的块 14：csize 1362、表 `(16,1230,1362,1362)`、
块后 MD5 与 `md5(压缩块)` 相等，`_decompress` 与 XML 逐字节一致。

### 运行时验收（两次连续「已进图」）

| 图 | 改动 | 结果 |
|---|---|---|
| `build/ab/terrain_uv.SC2Map` | `uvtiling 12→6` | 两次已进图：black 0.238/0.2377，colors 292/289 |
| `build/ab/terrain_tex2.SC2Map` | `texture[1] ""→CharDirtLight` | 两次已进图：black 0.2305/0.2353，colors 441/290 |

`terrain_tex.SC2Map`（antiga 原始容器，BraxisAlpha 纹理 0/1 互换）静态 validate 因该
容器 HET 版本超出本机校验器而报错（源图同样报错，属校验器边界），写入本身通过
回读、块后 MD5 与 2 行 diff 校验；该图不在本机 `-run` 验收集内。

### 判据与探针修正（同一轮）

- **失败条件改为 `black>0.85 且 colors<80`**：深色地图 HUD 颜色 200+，只看黑占比会把
  已进图误判成「无法打开地图」（实测两次 0.8967/299）。
- `verify` 改为**连跑 N 次、每次都必须是已进图**，不再一次成功就提前结束。
- `PrintWindow` 返回纯黑（black≈0.958 colors≈10）时，自动回退：Alt 解锁 →
  `SetForegroundWindow` → `SwitchToThisWindow`；仍无前台但窗口 TOPMOST 时用桌面裁剪，
  否则才判「判据无效」。
- `grab` 在游戏窗口不存在时先判「崩溃/无窗口」，不再被「不在前台」掩盖。

### 回归

`python -m unittest analysis.test_editor_agent` → **93/93 通过**。新增：

- `test_multi_sector_crc_rewrite_updates_raw_md5`（0x84000200 块后 MD5 必须重算）；
- `test_sector_crc_compress_keeps_empty_crc_slot`（n+2 偏移、末两项相等）；
- `test_terrain_set_cli_noop_and_refuses_dim`（no-op 逐字节相同、dim 拒绝且不落盘）。

## 2026-12-20 交付：SC2 氛围编辑 agent 插件（sc2-atmosphere）

### 产物

- `plugins/sc2-atmosphere/`：MCP stdio 插件（`server.py`，零第三方依赖）、
  `presets.json`、`.mcp.json`、`plugin.json`、`README.md`；
- `plugins/sc2-atmosphere/skills/sc2-atmosphere-editor/SKILL.md`，并同步到
  `.zcode/skills/sc2-atmosphere-editor/`（项目级加载）；
- `analysis/atmosphere.py`：氛围信息/预设合并/缩略图渲染/分阶段原子写入；
- `.zcode/config.json` 的 `mcp.servers` 已注册 `sc2-atmosphere`（重启 ZCode 后生效）。

MCP 工具：`sc2_atmosphere_info`、`sc2_presets`、`sc2_atmosphere_apply`、
`sc2_minimap_render`、`sc2_verify`、`sc2_capabilities`。

### 能力

| 层 | 实现 | 边界 |
|---|---|---|
| 地形外观 | `t3Terrain.xml` 的 `tileSet`/纹理名/`uvtiling`（复用 terrain-set） | `dim/offset/scale` 与二进制地形仍拒绝 |
| 大厅文案 | `set_metadata`（地图名/作者/描述） | 只改本地化键值，不改发布信息 |
| 大厅缩略图 | `Minimap.tga` 128x128 24-bit TGA，由 `t3HeightMap` 渲染 | 游戏内小地图运行时重绘，不读该资产；本地图大厅入口关闭，观感未验证 |

预设只使用本机实测纹理名：Char `CharDirtLight`；BraxisAlpha 8 个 `BraxisAlpha*`。
tileset 不匹配时明确拒绝。`rust` 已在 `antiga_raw`（BraxisAlpha）上静态跑通：
8 个纹理槽按预设重排、uv 8，块后 MD5/偏移校验通过；该容器 HET 版本超出本机
validator，`validate` 返回 `error`（源图同样报），不影响写入。

### MapInfo 解析扩展

`_parse_map_info` 现在返回 `theme` / `tileset` / `lighting`（v39）。实测：
`base5/new_base` 为 `theme=Dark, tileset=Char, lighting=0`；`antiga_raw` 为
`theme=Dark, tileset=BraxisAlpha`。把 `theme` 从 `Dark` 改成 `Dusk`（等长替换）
地图能两次进图，但改前/改后地面区域 RGB 均值一致（70.4/61.3/61.6 vs 70.4/61.4/61.9），
说明 **theme 不是地图光照**；光照资产替换不在本插件范围。

### 运行时证据

`build/ab/atmo_demo.SC2Map` = `new_base` + `char-detail`（uv 12→24）+ 地图名/作者/描述
+ 高度图缩略图。`sc2_editor verify --tries 2 --wait 45`：

```text
第1次 black=0.2359 colors=287 -> 已进图
第2次 black=0.2303 colors=438 -> 已进图
```

通过 MCP `sc2_verify` 工具再跑一次，同样两次通过（`0.2358/285`、`0.2553/293`），
共 4 次连续「已进图」。

与基线 `new_base` 的地面截图对比（同起始视角，裁 200,100-850,450）：
基线 mean `[70.35, 61.29, 61.61]`，氛围图 `[76.79, 66.18, 64.55]`，
diff mean `[19.26, 17.52, 16.71]` —— uv 改动确实改变了地表观感，不只是“能进图”。

缩略图替换也已随 `atmo_demo` 两次进图；另做纯品红 `Minimap.tga` 单跑，游戏内左下角
小地图仍显示运行时地形（黑底+单位点），确认该资产不参与游戏内小地图渲染。

### MCP 冒烟

```text
initialize -> {"name":"sc2-atmosphere","version":"1.0.0"}
tools/list -> 6 个工具
sc2_atmosphere_info -> tileset=Char, texture[0]=CharDirtLight, minimap 128x128x24
sc2_atmosphere_apply(char-wide + minimap) -> operations=["terrain-set","metadata","minimap:char"]
```

### 回归

`python -m unittest analysis.test_editor_agent` → **101/101 通过**（AtmosphereTests 8 条：
info、预设+元数据+缩略图、tileset 不匹配拒绝、TGA 头/footer、无修改拒绝、dry-run
不落盘、非法纹理不残留临时文件、MCP 工具报错后服务器仍存活）。

## 2026-12-20 氛围编程（vibe coding）主插件 + 端到端 demo

### 口径修正

用户确认“氛围编程”不是视觉氛围，而是：**用户用自然语言描述想要的结果，agent 翻译成
可运行实现，并在真实运行反馈里迭代；用户只管方向、品味和验收**。因此：

- `sc2-atmosphere` 降为**视觉子模块**；
- 新增主插件 `plugins/sc2-vibe/` 与技能 `.zcode/skills/sc2-vibe-editor/`；
- 主循环：`brief -> sc2_vibe_plan -> sc2_vibe_apply -> sc2_vibe_verify -> sc2_vibe_iterate`。

### 产物

- `analysis/vibe_editor.py`：brief 解析、计划、Galaxy 生成、apply/verify/iterate；
- `plugins/sc2-vibe/server.py`：MCP stdio（6 工具：plan/apply/verify/iterate/run/capabilities）；
- `plugins/sc2-vibe/{plugin.json,.mcp.json,README.md}`；
- `.zcode/config.json` 注册 `sc2-vibe`（与 `sc2-atmosphere` 并列，重启 ZCode 生效）；
- 端到端验收图 `build/ab/vibe_wave.SC2Map` + 生成脚本 `build/ab/vibe_wave.galaxy`。

### 计划与骨架

`wave_defense` 骨架（base5 派生）：

- 玩家 1 出生 3 个防守单位；玩家 3 每 `wave_seconds` 秒刷 `wave * enemy_scale` 个敌人；
- 每波 `+income_per_wave` 矿，`kills/enemies` 按刷怪数推进；第 N 波后 `status=1`；
- 每秒写 Bank `VibeWaveDefense` 的 `wave/kills/enemies/minerals/tick/status`。

brief 解析支持：人数、波数、每波矿、节奏秒数、敌人/防守单位、氛围关键词、标题；
不认识的词落默认值并写入 `warnings`。迭代支持“敌人更多/更少、节奏更快/更慢、改成
12 波、每波 200 矿、更暗/更亮、标题叫 XXX”。

### 端到端证据

brief：`做一个 2 人合作塔防，Char 地图，守住 10 波，每波给 100 矿，夜晚氛围，
标题叫 Vibe Wave Defense`

```text
plan:   players=2 waves=10 income=100 preset=char-detail name=Vibe Wave Defense
apply:  operations = new:base5, mapscript:wave_defense, atmosphere:char-detail
CLI verify:  两次已进图 black 0.2317/0.2372 colors 267/253
MCP verify:  两次已进图 black 0.2373/261 + 第二次
Bank:   wave=7 kills=28 enemies=28 minerals=700 tick=37/38 status=0
```

说明：45s 等待里跑了 7 波（`5s/波`），Bank 每秒刷新，`passed=true`。
`iterate "敌人更多，节奏更快，改成 12 波"` → `waves=12, enemy_scale=2, wave_seconds=4`。

### 踩坑：Galaxy 局部变量声明位置

首版脚本把 `int i;` 写在 `if` 块内，游戏加载时生成
`GameLogs/<时间> ScriptError.txt`：

```text
Script compile error: MapScript.galaxy (37), 解析函数行出错...
脚本代码： int i;
```

移到函数最前面后正常。该约束已写进 `sc2-vibe-editor` 技能与
`sc2-galaxy-editor` 的运行时章节。

### 回归

`python -m unittest analysis.test_editor_agent` → **106/106 通过**（新增 VibeEditorTests
5 条：brief 解析、脚本占位符/局部变量顺序、apply 出图、iterate 字段、MCP plan 工具）。

### 追加：Last Stand（单人 8 波）验收

brief：`做一个单人虫族生存，8 波，每波 80 矿，节奏 4 秒，废土氛围，标题叫 Last Stand`

- plan：`players=1 waves=8 wave_seconds=4 income=80 name=Last Stand`；
  废土预设因模板是 Char 回退 `char-detail` 并 warning；
- apply：`new:base5 + mapscript:wave_defense + atmosphere:char-detail`
  → `build/ab/last_stand.SC2Map`；
- verify：两次已进图（black 0.2154/0.2154，colors 396/392）；
- Bank：`wave=8 status=1 kills=36 enemies=36 minerals=640 tick=37`（8 波打完，胜利）。

## 2026-12-21 · 从 FarmTD 学习并落地真实塔防（tower_defense）

### 学习来源

克隆 `SC2-FarmTD` 到 `.ref/FarmTD/`（MIT，22 MB，含反编译 `scripts/main.galaxy`
4,527 行）。可复用的成熟模式：

- `libNtve_gf_SetAlliance(p, q, libNtve_ge_AllianceSetting_Enemy)` 强制所有玩家敌对；
- 每波 `UnitCreate` 生成 creep，`gv_unitgroupCreeps` 分组管理，按路径点下 move 单；
- `TriggerAddEventUnitDied` 记击杀、`TriggerAddEventUnitRangePoint` 记漏怪；
- `GameOver(player, c_gameOverVictory/Defeat, ...)` 结算；
- 对话框 `DialogCreate` + `libNtve_gf_CreateDialogItemButton` + `TriggerAddEventDialogControl`
  （本项目的 TD 骨架暂未接建造 UI）。

### 关键发现：`UnitCreate` 参数顺序

本机原生库签名（`analysis/data/ntve_native_api.json`）：

```text
UnitCreate(int inCount, string inUnitType, int inCreateStyle, int inPlayer,
           point inPos, fixed inFacing)
```

第 1 位是**数量**，第 4 位才是**玩家**。此前 `wave_defense` 模板写成
`UnitCreate(VD_ENEMY_PLAYER, "Zergling", ..., 1, ...)`，实际造出 3 只归玩家 1 的狗；
TD 试验中 `UnitCreate(2, "Zergling", ..., 1, ...)` 造出 2 只玩家的狗（`ucount=2, own0=1`），
导致“敌人不攻击、kills 永远 0”。修正后 `ucount=1, own0=2`。

### 关键发现：中立回退

`-run` 测试环境里，未激活玩家 2 的 `UnitCreate(2, ...)` 会落到**中立 16**；
中立单位不会触发玩家单位的自动索敌。`libNtve_gf_SetAlliance` + 玩家 2 归属后，
PhotonCannon 可自动索敌。仍不攻击时，显式
`UnitIssueOrder(t, OrderTargetingUnit(AbilityCommand("attack", 0), e), c_orderQueueReplace)`
是可靠兜底（实测 `atkres=1`，第一只狗被打死）。

### 关键发现：编译错误会被误判成“已进图”

SC2 在 Galaxy 编译失败时仍会进图，只在左上角盖一块半透明黑底 + 红字
`Script compile error`。旧的判定只看 `black>0.85 && colors<80`，会把编译错误
判成“已进图”。已修：

- `analysis/gui/ab_probe.py::script_error()`：左上 50%x22% 区域，
  `dark_frac>0.20` 且饱和红像素 `>25`；
- `analysis/sc2_editor.py` 新增 `VERDICT_SCRIPT`，优先于黑占比判定；
- 实测：坏脚本 exit=1 + `脚本错误（Galaxy 编译失败）`；正常/胜利/对战截图不误报。

### 真实塔防骨架（tower_defense）

- 3 座（可配 1..8）Pylon + PhotonCannon，塔位 y=60，Pylon 左移 3 格供电；
- 敌人 Zergling 归玩家 2，路径 `(20,64)→(40,64)→(64,40)→(64,64)→(100,64)`；
- 每 `wave_seconds` 刷 `wave * enemy_scale` 只，漏怪进终点半径 3 → `leaks+1, lives-1`；
- `lives<=0 → status=2`；全部 resolved → `status=1`（胜利）；
- 每秒写 Bank `VibeTowerDefense`：`wave/kills/leaks/spawned/resolved/lives/towers/
  status/tick/owner/aliveN`；`diag` 另记 `issued/zhp` 供排查。

### 端到端验收（产品路径）

brief：`做一个单人星际塔防，Char 地图，4 波，3 座防御塔，20 点生命，每 6 秒一波，
敌人是虫族小狗，标题叫「Char Tower Defense」`

```text
plan:   mode=tower_defense players=1 waves=4 towers=3 lives=20 wave_seconds=6
apply:  new:base5 + mapscript:tower_defense + atmosphere:char-detail
        → build/ab/vibe_td.SC2Map
verify: 两次已进图，two_loads=true，passed=true
bank:   try1/try2 均 wave=4, kills=10, spawned=10, resolved=10,
        lives=20, leaks=0, status=1（胜利）
```

早期版本（3 塔、4 波 × 8 秒）另有一次 `kills=19, leaks=1, lives=19, status=1`
的样本，证明漏怪扣生命链路真实生效。

### 测试

`python -m unittest analysis.test_editor_agent` → **113/113 通过**：

- 新增 `ProbeScriptErrorTests` 4 条（红字浮层识别、暗图不误报、正常 HUD 不误报、
  `_verdict` 返回 `VERDICT_SCRIPT`）；
- 新增 `VibeEditorTests` TD 3 条（plan/script、iterate 塔数/生命、apply 出图）；
- 既有 106 条全绿。

### 追加：波次成长 + 击杀经济 + 建造对话框（同日）

在真实塔防骨架上继续加：

- **波次成长**：`tdSpawnWave` 里读 `UnitGetPropertyFixed(u, c_unitPropLifeMax, false)`，
  加上 `(wave-1) * TD_HP_GROWTH`，用 `UnitSetPropertyFixed` 同时写 `LifeMax`/`Life`；
  Bank 新键 `ehp` 记录最后一波的实际最大生命。
- **击杀经济**：`tdKill` 里 `PlayerModifyPropertyInt(..., c_playerPropOperAdd, TD_BOUNTY)`；
  Bank 新键 `minerals` 记录当前矿。
- **建造对话框**：右上角 `DialogCreate` + `libNtve_gf_CreateDialogItemButton` +
  `TriggerAddEventDialogControl`；按钮花 100 矿在下一个 pad 建 Pylon + PhotonCannon。
- **自动补塔**：`TD_AUTO_BUILD_WAVE=N` 时在第 N 波自动调用 `tdBuildAt()` 一次
  （需矿≥100），用于无 GUI 点击的运行时验收；Bank 新键 `nextPad`。
- **固定 8 pad**：前 3 个 y=60，后 5 个 y=57；Pylon 左移 3 格供电，避开 y=64 路径。
- 计划字段：`enemy_hp_growth`（0..100）、`kill_bounty`（0..100）、
  `auto_build_wave`（0..waves）；验收加 `min_towers`；verify 检查
  `towers >= min_towers`、`ehp>0`、`minerals` 存在。

踩坑：`tdTick` 调用后面才定义的 `tdBuildAt()`，Galaxy 单遍解析报
`MapScript.galaxy (198), 解析函数行出错`。把 `tdPad + tdBuildAt` 移到
`tdSave` 之后、`tdSpawnWave` 之前即修复。**函数必须先定义后调用**。

端到端证据 `build/ab/vibe_td_build.SC2Map`：

```text
brief:  4 波 / 3 塔 / 20 生命 / 每 6 秒一波 / hp成长 5 / 击杀奖励 25 / 第 3 波自动补塔
verify: 两次已进图，passed=true
bank:   try1/try2 均 wave=4, kills=10, towers=4, nextPad=4,
        ehp=50, minerals=650, lives=20, leaks=0, status=1
        650 = 500 起始 + 10*25 击杀奖励 - 100 建塔
```

截图 `analysis/gui/probe_vibe_td_build_probe.png`（胜利画面右上角可见建造对话框）。
回归 **114/114**（新增 TD 成长/奖励解析用例；既有全绿）。

## 2026-12-21 · 第一步：大厅成熟方案提取

按“先学模式、再深化”的路线，只读提取了 3 张有源码的大厅图，产出
`references/arcade-patterns.md`（12 条模式 + 5 条反模式 + 缺口清单）。

### 参考源

| 代号 | 来源 | 价值 |
|---|---|---|
| FarmTD | `TuyauEtanche/SC2-FarmTD` | 14 槽、每玩家 Bank/难度对话框/排行榜、Attributes 变体、逐玩家 GameOver |
| wing_arena | `serpent-project/sc2maps` | 17 玩家结构体、自定义 UI、鼠标/键盘/聊天、相机、数据驱动飞船表 |
| automatronics | 同上 | 26 个自定义单位 + 自定义 Abil/Behavior（数据编辑器参考） |

均在 `.ref/`；用 `AgentMapEditor` 只读成员落盘到 `.ref/extracted/`，未改源图。
三仓库都无明确 OSI 许可，模式库只记 API/结构，不复制代码/资产。

### 关键结论

1. 成熟图的共同点不是“塔更多”，而是**按活跃玩家循环 + 每玩家状态 + UI + 大厅元数据 + 数据驱动**。
2. FarmTD/wing 都定义了 `Attributes` 变体，但脚本**不读 GameAttribute**；实际难度/模式
   在游戏内对话框或大厅队伍。Attributes 是展示层，不能当脚本开关。
3. FarmTD 用 `BankList.xml` + `BankLoad(name, playerId)` + `BankOptionSet(Signature)`；
   合作模式必须按玩家拆 Bank。
4. wing 用 `struct gs_PlayerData[17]`、`PlayerGroupLoopBegin(PlayerGroupActive())`、
   `TriggerAddEventChatMessage/MouseClicked/KeyPressed`、`CameraFollowUnitGroup`；
   原型无 Bank/GameOver。
5. automatronics 的逻辑在二进制 `Triggers`，`MapScript.galaxy` 仅 63 行；agent 应坚持
   生成可读 `.galaxy`。
6. 本地 `-run` 不合并地图内 GameData；但 `-testmod` 加载未打包 `.SC2Components`
   可以本地验收自定义 UnitData/AbilData（v1.32）。多人/大厅发布仍属 Arcade 能力，
   不能冒充本地验收。

### 我们栈的缺口（按优先级）

- MapInfo **v25** 不支持（wing/automatronics 都是 v25；当前只支持 v39）；
- `Attributes` XML 不可写（大厅模式/难度变体）；
- LoadingScreen/HowToPlay/Team 名未写；
- 无每玩家状态/Bank（当前单玩家）；
- 自定义 UI 只有 1 个按钮；无排行榜/HUD；
- 多人加入、地图 GameData 合并无法本地验收。

### 建议的下一步垂直切片

先做**单玩家可验收**的：3 种现有单位塔型 + 升级/卖塔 + 游戏内难度对话框 +
`BoardCreate` HUD + 结构体化的每玩家状态（即使暂时 1 人）。  
合作模式/Attributes/LoadingScreen 另立阶段，明确标注“本地只验脚本层/XML 往返，
多人加入需 Arcade 大厅”。


## 2026-12-21 · 塔防垂直切片：三塔型 + HUD + 升级/卖塔

### 玩法层

- `gs_TowerData[3]`：`PhotonCannon`（100，需 Pylon）/ `SpineCrawler`（75）/
  `PlanetaryFortress`（250）；`tower_types` 计划字段，brief 里的“三种塔”会三型轮换。
- 右上对话框 5 个按钮：3 种建造 + `Upgrade Last`（150 矿，把最后一座替换成
  `PlanetaryFortress`）+ `Sell Last`（返还已投入的一半）。
- 左上 `BoardCreate` HUD：Wave / Lives / Minerals / Kills / Towers（总等级）。
- 无输入注入的运行时验收钩子：`auto_build_wave` / `auto_upgrade_wave` /
  `auto_sell_wave`；Bank 新键 `upgrades/sold/levels/typeMask`。
- 验收：`min_towers` = 初始 + 自动补 - 自动卖；`min_upgrades/min_sold/min_types`。

### 端到端证据（两次已进图，passed=true）

```text
build/ab/vibe_td_types.SC2Map
  brief: 4 波 / 3 塔 / 三种塔 / 20 生命 / hp成长 5 / 击杀奖励 25
  bank:  typeMask=7, kills=10, spawned=10, resolved=10, towers=3,
         levels=3, lives=20, leaks=0, status=1
  shot:  analysis/gui/probe_vibe_td_types_12s.png（HUD + 5 按钮对话框）

build/ab/vibe_td_upgrade.SC2Map
  brief: 4 波 / 3 塔 / 第 2 波自动升级 / 第 3 波自动卖塔
  bank:  upgrades=1, sold=1, towers=2, levels=2, minerals=675,
         lives=18, leaks=2, status=1
```

`typeMask` 证明三型都建出来了；`kills` 是总击杀，没有按塔型拆击杀归因
（现有 `tdKill` 不读伤害来源）。这一点不冒充“每型都独立击杀”的证据。

### UI 踩坑

- `DialogCreate` 的 anchor 不是“把对话框左上角放到锚点”：实测 top-right + 负偏移
  会跑到屏幕外。最终用 `c_anchorCenter, 312, -224`（1024x768 下右上角）稳定可见。
- `libNtve_gf_CreateDialogItemButton` 的第一个字符串参数是 tooltip，第二个才是按钮
  文字；写反时屏幕上只看到 tooltip。按钮纵坐标改为 35/75/115/155/195，避开标题。

### 安装器 / 打包

- `install.py`：默认 dry-run；`--check` 只做两个 MCP server 的 stdio 冒烟；
  `--apply` 写用户级 `~/.zcode/cli/config.json` + 项目 `.zcode/config.json`（时间戳备份、
  临时文件回读后原子替换），并把两个技能 junction 到 `~/.zcode/skills/`。
- 技能目标冲突/断链/真实目录一律先报错退出，不覆盖用户目录。
- 新增 9 条安装器测试 + 3 条打包一致性测试（配置合并幂等、dry-run 不写、备份、原子失败回滚、技能
  junction/冲突、引用同步、stdio 冒烟、冲突先于写配置）。
- 回归 **137/137** 通过（`python -m unittest analysis.test_editor_agent`）。

### 游戏内三档难度（2026-12-21 续）

- `gameplay.difficulty`：`easy/normal/hard`；映射：
  easy = base_hp-5 / scale 1 / 700 起始矿；normal = base / base / 500；
  hard = base_hp+10 / base_scale+1 / 350。
- 中央 `DialogCreate` 三按钮（Easy/Normal/Hard）；`TD_DIFF_AUTO_TICK=min(4, wave_seconds-1)`，到点未选就按计划里的 difficulty 自动选择并隐藏。起始矿在难度选定后才发放，
  第一波默认第 6 秒。
- Bank 新键 `difficulty/hpGrowth/enemyScale/startMinerals/diffPicked`；验收若计划带
  `expected_*` 就精确匹配；HUD 增加第 6 行 Difficulty。
- 证据 `build/ab/vibe_td_diff_easy.SC2Map`：两次已进图，passed=true；
  `difficulty=1, hpGrowth=5, enemyScale=1, startMinerals=700, diffPicked=1,
  kills=10, typeMask=7, minerals=950, status=1`。
- 截图 `analysis/gui/probe_vibe_td_diff_easy_9s.png`：标题 “Choose Difficulty” 与
  Easy/Normal/Hard 三按钮完整可见；按钮下移到 70/110/150，对话框高 230。
- 迭代支持“难度改成简单/普通/困难”，同步 `expected_hp_growth/enemy_scale/
  start_minerals`。

### 酒馆战棋骨架 tavern（2026-12-21）

- 新增 `mode=tavern`：brief 含 `星际酒馆/酒馆/自走棋/战棋/autobattler/tavern`；
  `analysis/tavern_editor.py` 生成独立 Galaxy 模板。
  （以下为 1.8–1.12 历史；“酒馆对齐原图 P0”一节已升级为 7 AI/100 HP/18 卡/双资源。）
- 5 格商店、买/卖/刷新/升酒馆、7 格棋盘、12 张现有单位卡、单人对 3 个 AI、
  回合/生命值/胜负、Board HUD、9 按钮对话框。
- **3 个 AI 对手**：每个 AI 有独立血量/淘汰状态；玩家每轮换一个存活对手，
  `opponentChanges` 记录轮换次数；未交手的 AI 之间每轮有背景战损。
- **同卡三连**：棋盘上凑齐 3 张同名卡自动合成 1 张金色卡（占 1 格）；金色卡战斗时
  生命翻倍、HUD 卡名后标 `*`、卖出返还双倍费用。
- **开局英雄三选一**：`Choose Hero` 对话框（Raynor/Kerrigan/Artanis）；
  5 个游戏秒内未点就按 brief 默认英雄自动选；选完才进入第 1 回合商店。
- **英雄被动**：Raynor 每回合 +2 金；Kerrigan 每回合回 2 生命（上限初始值）；
  Artanis 战斗全体 +10 HP。
- **种族羁绊**：卡池分 Terran/Swarm/Protoss；2 张同族一档、4 张二档，战斗时给
  全体玩家单位加生命（T 10/20、S 5/15、P 10/25）；金色卡按 2 张计数。
  **Protoss 羁绊额外召唤 Zealot 援军**（2 张 1 个、4 张 2 个），Bank 记 `tribeSummons`。
- `auto_play=1` 时第 1 个准备秒自动买卡（优先同族）、按 `auto_upgrade_round`
  升到 2 本，到点自动开战；用于无输入注入的本地验收。
- Bank `VibeTavern` 的 `game` section：`round/gold/tier/health/board/bought/
  triples/hero/heroPicked/opponent/opponentChanges/aiDefeated/aiAliveCount/
  aiHealth0..2/tribeSummons/placement/bonds/bondBonus/wins/losses/combats/
  damageTaken/lastPlayerAlive/lastAiAlive/status/tick/phase/seed`。
- 证据 `build/ab/vibe_tavern_vibe.SC2Map`：两次已进图，passed=true；
  `round=5, board=5, bought=9, triples=2, hero=1, heroPicked=1,
  opponent=2, opponentChanges=4, aiDefeated=3, aiAliveCount=0,
  aiHealth=[0,0,0], tribeSummons=7, placement=1, bonds=2, bondBonus=35,
  combats=5, health=40, gold=3, tier=2, wins=5, losses=0, status=1`。截图
  `analysis/gui/probe_vibe_tavern_vibe.png`（终局 HUD + AI1/AI2/AI3）与
  `analysis/gui/probe_vibe_tavern_heroselect.png`（Choose Hero 三选一）。
  Artanis / Kerrigan 各一轮：`hero=3 / hero=2`、`bonds=2`、`status=1`。
- 回归 **137/137**。

**与“星际酒馆”的差距**（不冒充同等质量；2026-12-21 拆原图后校正）：
原图是 **8 槽、默认 1 真人 + 7 AI、每玩家 100 生命、7 选 1 角色、244 张 1–6 星卡、
一张卡最多 3 种单位 × 数量、晶体矿 + 瓦斯、金色 +10%/层**。
我们当前是 3 AI、40 生命、3 英雄被动 + 主动技、12 张单单位卡、金币、金色生命 ×2；
完整种族技能树、多单位卡、双资源、挂件/任务/升级池、7 AI 淘汰赛仍未做。
拆图证据见 `references/arcade-teardown.md`。当前是可运行的单人对 3 AI 玩法骨架。
（此段为 1.10 历史；1.13–1.15 已补 7 AI/100 HP/18 卡/多单位/双资源/挂件/任务/
三连合并，见后文“酒馆对齐原图 P0”与“酒馆挂件/任务/合并升级”。）

### 单一兵种作战骨架 single_unit（2026-12-21）

- 新增 `mode=single_unit`：brief 含 `单一兵种/兵种作战/single unit`；
  `analysis/single_unit_editor.py` 生成独立 Galaxy 模板。
- 开局从 6 个兵种选一个（Marine/Zergling/Zealot/Roach/Stalker/Hydralisk），
  本局不能换；第 2 秒未选按计划 `unit` 自动选。
- 玩家每 4 秒产兵、敌方每 5 秒产兵；单位优先攻击附近敌方单位，无目标打核心；
  每 15 秒花 100 矿升级，新兵最大生命 +10/级；玩家核心 800、敌方核心 500。
- **中线 3 座 Xel'Naga 哨站**：己方单位靠近且无敌方单位时占领（10 点/秒，满 100
  易主）；每座被占哨站每秒产 `1 + incomeLevel` 矿；占领后塔换所属玩家颜色。
- **收入科技**：每 20 秒自动花 150 矿升级 `incomeLevel`（1→3），提高每座哨站产矿。
- HUD 11 行（含 Towers/Income/Tech）；对话框 8 个按钮（6 兵种 + Upgrade + Income Tech）。
- Bank `VibeSingleUnit` 的 `game` section：`choice/chosen/spawns/kills/minerals/
  upgrades/captures/incomeLevel/towerIncome/towersPlayer/towersEnemy/
  towerProgress0..2/playerCoreHp/enemyCoreHp/status/tick`。
- 证据 `build/ab/vibe_single_unit_vibe.SC2Map`：两次已进图，passed=true；
  `choice=1, chosen=1, spawns=13, upgrades=3, captures=1, incomeLevel=2,
  towersPlayer=1, towersEnemy=1, playerCoreHp=410, enemyCoreHp=0, status=1`。
  截图 `analysis/gui/probe_vibe_single_unit_vibe.png`（6 兵种选择 + Upgrade - 100 +
  Income Tech - 150 + 左上 HUD 的 Towers/Income/Tech）。
- 回归 **137/137**。

**与“单一兵种作战”的差距**（2026-12-21 拆原图后校正）：
原图是 **10 人 5v5**，每队 **4 座防御塔**保护**神器**（拆完塔才解除无敌），
经济是**高能瓦斯队伍奖金池**，瞭望塔收入随时间成长，45 分钟后按 **10000 胜利点**
判胜，中立 Boss 每 150 秒轮换。我们当前是 **5v5（10 槽，1 真人 + 9 AI）、
每队 4 座防御塔 + 核心、三路 6 座团队哨站、中立 Boss（150 秒）、
晶体矿+瓦斯、胜利点**（v1.17.0）；
真正 Battle.net 10 人匹配、观战仍未做（v1.22.0 已补 5 模式 + BanPick，
v1.23.0 已补神器能量三技能）。
拆图证据见 `references/arcade-teardown.md`。

### 原图拆解与假设校正（2026-12-21）

- 从本机 Battle.net Arcade 缓存解包《星际酒馆正式版》《单一兵种作战》，
  记录缓存 SHA-256、脚本行数、GameStrings/TriggerStrings 与解码后的变量/卡表。
- 报告：`references/arcade-teardown.md`（只做机制/数值对齐，不分发原图脚本或资产）。
- 校正两处旧判断：酒馆不是“缺真正多人 PvP”，而是 8 槽全 AI 的淘汰赛；
  单一兵种不是 3 哨站小图，而是 5v5 + 4 防御塔 + 神器 + 45 分钟/10000 胜利点。
- 下一步按“先结构、后数值”：酒馆 7 AI/100 HP/7 角色/1–6 星池 → 多单位卡 + 双资源
  → 单一兵种 5v5/奖金池/4 塔 + 神器/胜利点；挂件、任务、升级池、Boss 随后。

### 酒馆对齐原图 P0（2026-12-21，v1.13.0）

按 `references/arcade-teardown.md` 把酒馆从“3 AI/40 血/12 张单单位卡”推进到原图结构：

- **7 个 AI**：每个独立 100 生命/淘汰，玩家每轮换存活对手；HUD 从 3 行扩到 7 行
  （Board 2x28，新增 Gas 行）；Bank `aiHealth0..6`。
- **100 生命**：玩家与 AI 默认 100；AI 背景战损改为 `4+回合`，10 回合内会出现淘汰。
- **7 选 1 英雄**：Raynor/Kerrigan/Artanis/Swann/Zagara/Vorazun/Alarak，
  每商店一次主动技；Swann 升酒馆省 1 金、Zagara 每战免费 Zergling、
  Vorazun 全体 +5 HP、Alarak 胜利伤害 +3。
- **18 张 1–6 星卡**：每星 3 张，从 Marine 到 Mothership/Ravager/Cyclone；
  商店按酒馆等级随机抽星。
- **多单位卡**：`gv_cardNumA/B/C` + `gv_cardUnitB/C`，一张卡最多 3 种单位 × 数量
  （Marine×4、Battlecruiser+Viking×2、Ravager×2+Zergling×3 等）；
  Bank `boardUnits`。
- **金色 10% 叠加**：金色卡单位生命 = 基础 ×(100 + 10×金卡数)/100，
  Bank `goldenPct`；卖出仍双倍返还。
- **晶体矿 + 瓦斯**：`gold` 买卡/刷新/升级，`gas` 每商店 +1、升酒馆消耗 1；
  Swann 每商店额外 +1；Bank `gas/gasSpent`。
- 两轮验收 `build/ab/vibe_tavern_p02_verify.json`：两次已进图，passed=true；
  `round=10, board=7, boardUnits=23, bought=13, triples=3, goldenPct=30,
  hero=1, heroPicked=1, opponentChanges=9, aiDefeated=7, aiAliveCount=0,
  aiHealth=[0,0,0,0,0,0,0], tribeSummons=18, placement=1, bonds=2,
  combats=10, health=100, gold=19, gas=9, gasSpent=1, tier=2, wins=10,
  losses=0, status=1`。
- Zagara 分支两轮验收 `build/ab/vibe_tavern_zagara_verify2.json`：hero=5,
  boardUnits=26, swarmSummons=35, goldenPct=20, aiDefeated=6, status=1。
- 全量回归 **137/137**；版本升 **1.13.0**。

### 单一兵种 2v2 团队（2026-12-21，v1.14.0；v1.16.0 已扩 5v5，见后文）

按拆图报告把 single_unit 从 1v1 推进到 2v2 团队结构：

- **队伍**：玩家（P1）+ AI 队友（P2）vs AI1（P3）+ AI2（P4）；
  P1/P2 盟友，P3/P4 盟友，两队互为敌人；AI 队友每 4 秒产兵，两个敌人轮流产兵。
- **团队占塔**：中线 3 座 Xel'Naga 哨站按队伍占领（10/秒，满 100 易主），
  占塔同时给水晶矿与瓦斯收入。
- **防御塔 + 核心**：每队 2 座 PhotonCannon（400 团队耐久）保护核心；
  玩家团队单位靠近敌方基地会拆塔，拆完前核心有护盾（HUD 显示 800/500，不承伤），
  拆完后核心 500/800 HP 才可被打掉；敌方同理。
- **瓦斯池**：每 15 秒 +`5 + 占塔数×3` 瓦斯；升级生命 100 矿 +5 瓦斯、
  收入科技 150 矿 +5 瓦斯（1→3）；Bank 记 `gas/gasIncome/gasEarned`。
- **胜利点**：击杀 +1、占塔 +10；`win_seconds`（默认 2700）后每座己方哨站
  +2/秒，达到 `win_points`（默认 10000）判胜；计划可覆盖。
- HUD 16 行（双核心/矿/气/胜利点/产兵/击杀/时间/防御塔/哨站/收入/科技/气收入）。
- 两轮验收 `build/ab/vibe_single_unit_2v2_final_verify.json`：两次已进图，
  passed=true；`choice=1, spawns=17, allySpawns=17, enemySpawns=14, kills=6,
  gas=19, gasEarned=44, winPoints=16, upgrades=4, captures=1, incomeLevel=2,
  defTowersA=2, defTowersB=0, towersLostB=2, towersPlayer=1, towersEnemy=1,
  playerCoreHp=800, enemyCoreHp=0, status=1`。
- 版本升 **1.14.0**；全量回归 **137/137**。

### 酒馆挂件/任务/合并升级（2026-12-22，v1.15.0）

- **挂件**：主对话框新增 `Attach - 3g`，给最后一张卡随机装
  Reactor（+1 个 UnitA）/ TechLab（全体 +15 HP）/ TechReactor（+1 个 +10 HP）；
  HUD 卡名后标 `[R]/[L]/[X]`；Bank `attachments`。
- **任务**：买 3 张卡奖励 +3 金，卖 3 张卡奖励 +3 瓦斯；HUD
  `Bx/3 Sx/3 Dx`；Bank `buyTask/sellTask/tasksDone`。
- **卡牌合并升级**：三连时给该卡类型永久 +10 HP，战斗生成时叠加；
  Bank `cardUpgrades`。
- 修了一个旧 bug：卖金色卡后未清 `gv_boardGolden`，会把下一张卡误标金色。
- 两轮验收 `build/ab/vibe_tavern_p1_verify.json`：两次已进图，passed=true；
  `round=10, board=7, boardUnits=23, bought=15, triples=4, goldenPct=40,
  attachments=2, cardUpgrades=4, tasksDone=5, aiDefeated=7, health=100,
  gas=9, gasSpent=1, placement=1, status=1`。
- 版本升 **1.15.0**；全量回归 **137/137**。

### 单一兵种 5v5 + 每队 4 塔（2026-12-22，v1.16.0）

- MapInfo 写到 **10 个玩家槽**：P1 玩家 + P2/P5/P6/P7 四个 AI 队友 vs
  P3/P4/P8/P9/P10 五个 AI 敌人；`players=10`，本地仍是 1 真人 + 9 AI 脚本。
- 每个 AI 队友每 10 秒产 1 兵，每个 AI 敌人每 12 秒产 1 兵；
  玩家仍每 4 秒产 1 兵；队伍阵营用 `gv_teamAOwners/gv_teamBOwners` 双重循环设置。
- 每队防御塔从 2 座扩到 **4 座 PhotonCannon**（800 团队耐久），
  位置覆盖基地上下两路；拆完 4 塔前核心护盾不承伤，拆完才打 800/500 核心。
- HUD 标 `Team A Artifact / Team B Artifact`，Def Towers 直接显示 4。
- 两轮验收 `build/ab/vibe_single_unit_5v5_verify.json`：两次已进图，passed=true；
  `choice=1, spawns=17, allySpawns=28, enemySpawns=25, kills=12,
  gas=37, gasEarned=62, winPoints=42, upgrades=4, captures=3,
  defTowersA=4, defTowersB=0, towersLostB=4, towersPlayer=3, towersEnemy=0,
  playerCoreHp=800, enemyCoreHp=0, status=1`。
- 版本升 **1.16.0**；全量回归 **137/137**。

### 单一兵种三路 6 哨站 + 中立 Boss（2026-12-22，v1.17.0）

- 哨站从 3 座扩到 **6 座三路**（44/84 × 40/64/88），仍按团队靠近占领，
  收入与胜利点按占塔数计算。
- 新增 **中立 Boss**：`SU_BOSS_SECONDS`（默认 150）/`SU_BOSS_HP`（默认 1200），
  在 (64,64) 刷 1 个 Ultralisk；双方单位优先攻击，击杀 +10 瓦斯/+10 胜利点。
- HUD 加第 16 行 Boss（存活显示 HP，死亡显示下次倒计时/击杀数）；
  Bank 加 `bossesSpawned/bossKills/bossHp`；验收加 `min_bosses_spawned`。
- brief 支持 `每 60 秒刷 Boss` → `boss_seconds`；`iterate` 同样识别。
- 两轮验收 `build/ab/vibe_single_unit_boss_verify.json`：两次已进图，passed=true；
  `choice=1, spawns=17, allySpawns=28, enemySpawns=25, kills=12, gas=31,
  gasEarned=56, winPoints=22, upgrades=4, captures=1, incomeLevel=2,
  defTowersA=4, defTowersB=0, towersLostB=4, bossesSpawned=1,
  bossKills=0, bossHp=1200, playerCoreHp=800, enemyCoreHp=0, status=1`。
- 版本升 **1.17.0**；全量回归 **137/137**。

### 酒馆三选一升级池 + MPQ BET 加宽（2026-12-22，v1.18.0）

- 每商店从 5 种升级随机出 3 个：`HP +10`（全体永久 +10 HP）、`Gold +1`
  （每商店多 1 金）、`Gas +2`、`Heal +5`、`Gold +3`；主对话框底部 3 个按钮，
  `auto_play=1` 自动选第一个；HUD 第 31 行显示 `picked / 次数 (+HP +金)`。
- Bank 加 `upgradeOffers/upgradePicks/upgradeLast/bonusHp/bonusGold`；
  验收加 `min_upgrade_offers/min_upgrade_picks`；`gold` 结算叠加 `bonusGold`，
  战斗生成时 `tvBuffPlayerUnits` 叠加 `bonusHp`。
- **MPQ BET 加宽**：酒馆脚本变大后 t3Terrain 偏移越过 32KB，原 BET 15 位偏移
  字段装不下。`inplace_patch._sync_bet` 现在会按实际值加宽位域、把 7B/文件的
  BET 哈希整体后移，只改 BET 表不改块偏移；`validate_tables` 通过，游戏运行时正常。
- 两轮验收 `build/ab/vibe_tavern_upg_verify.json`：两次已进图，passed=true；
  `round=9, board=7, boardUnits=25, bought=9, triples=1, goldenPct=10,
  attachments=1, cardUpgrades=1, upgradeOffers=3, upgradePicks=9,
  upgradeLast=5, bonusHp=10, bonusGold=1, tasksDone=3, hero=1,
  heroPicked=1, opponentChanges=8, aiDefeated=7, aiAliveCount=0,
  tribeSummons=16, placement=1, bonds=3, combats=9, health=100, gold=20,
  gas=18, gasSpent=1, tier=2, wins=9, losses=0, status=1`。
- 版本升 **1.18.0**；全量回归 **137/137**。

### Boss 奇偶轮 + 界面提示词映射（2026-12-22，v1.19.0）

- Boss 改轮换：`gv_bossWave` 每轮 +1；奇数轮中路 1 个（第一轮低级 +10，
  之后 1.5x HP 高级 +20），偶数轮上下路 (64,52)/(64,76) 2 个低级（各 +10）；
  `gv_boss/gv_boss2` 双槽 + `gv_bossUnits` 组，死亡后第二个自动顶上来。
- HUD 第 16 行显示 `W<wave> HP` 或下次倒计时/击杀数；Bank 加 `bossWave`；
  验收加 `min_boss_waves`。
- **击杀/战报飘字**：单兵 `suDeath` 里 `TextTagCreate`（普通 `+2 gas`、
  Boss `BOSS +10/+20`）；酒馆 `tvResolveCombat` 里 `WIN +d` / `LOSS -d`；
  两边 Bank 都加 `textTags`，验收加 `min_text_tags`。
- **界面提示词映射**：新增 `analysis/prompt_map.py`（23 条 `UI_FEATURES`：
  HUD/Dialog/阶段计时/选英雄/三选一/挂件/任务/三连/羁绊/商店/选兵种/占塔/
  Boss 条/击杀飘字/塔防波次/建造/难度/镜头；以及酒馆/塔防飘字、独立排行榜、
  投降、BanPick、观战等未实现项）。`sc2_vibe_capabilities` 返回整表，
  `plan_from_brief` 写 `plan.ui_features`，`iterate_plan` 合并新命中。
- 新增 `references/ui-patterns.md`：Board/Dialog 配方、按钮高度 ≥30、
  Board 行数、auto 必须自己选、Bank 才是验收通道等踩坑。
- 两轮验收 `build/ab/vibe_single_unit_rotation_verify.json`：两次已进图，passed=true；
  `tick=71, spawns=17, allySpawns=28, enemySpawns=25, kills=6, gas=49,
  gasEarned=74, winPoints=46, upgrades=4, captures=1, towersLostB=4,
  bossesSpawned=4, bossKills=3, bossHp=221, bossWave=3, textTags=9,
  playerCoreHp=95, enemyCoreHp=0, status=1`。
- 酒馆同一轮验收 `build/ab/vibe_tavern_upg_verify.json` 仍 passed=true：
  `round=9, upgradePicks=9, textTags=9, aiDefeated=7, status=1`。
- 版本升 **1.19.0**；全量回归 **143/143**（新增 6 个 PromptMap 测试）。

### 酒馆 244 卡池（2026-12-22，v1.20.0）

- `TAVERN_CARDS` 改为生成式 244 条：21/31/42/46/41/43 + 20 张特殊/6 星，
  全部由 base5 现有单位组合；第一张固定 Marine×4。
- `TAVERN_UNIT_POOLS` 按三族 × 6 星给单位池；同单位同星属性一致，便于同名三连。
- 商店抽卡改按星级区间：`gv_tierStart/gv_tierCount`，不再假设每星 3 张。
- 三连判定改为 **同名同星**（原图就是“同名卡”），不再要求同一卡索引。
- `auto_play` 第 2–4 轮把 0 号商店位固定成棋盘第一张卡，棋盘满时先卖最后一张，
  保证 244 池下演示局也能出三连。
- 两轮验收 `build/ab/vibe_tavern_244_verify.json`：两次已进图，passed=true；
  `round=9, board=7, boardUnits=28, bought=11, triples=1, goldenPct=10,
  attachments=3, cardUpgrades=1, upgradeOffers=3, upgradePicks=9,
  upgradeLast=1, bonusHp=30, bonusGold=0, textTags=9, tasksDone=3,
  hero=1, heroPicked=1, opponentChanges=8, aiDefeated=7, aiAliveCount=0,
  tribeSummons=17, placement=1, bonds=2, combats=9, health=100, gold=16,
  gas=16, gasSpent=1, tier=2, wins=9, losses=0, status=1`。
- 版本升 **1.20.0**；全量回归 **143/143**。

### 酒馆排行榜 + 塔防飘字（2026-12-22，v1.21.0）

- 酒馆新增第二个 Board（2x8，右上角 `c_anchorTopRight`）：按 存活 > 血量
  排序 7 个 AI，末行显示玩家；Bank 加 `leaderboardRows/leaderboardTop`；
  验收加 `min_leaderboard_rows`。
- 塔防 `tdKill` 显示 `+bounty` 飘字、`tdEnd` 显示 `LEAK -1`；Bank 加 `textTags`，
  验收加 `min_text_tags`。
- 两轮验收 `build/ab/vibe_tavern_244_verify.json`：passed=true，
  `leaderboardRows=7, leaderboardTop=1, triples=1, textTags=9, aiDefeated=7`；
  截图 `analysis/gui/probe_vibe_tavern_244.png`（右上排行榜）。
- 两轮验收 `build/ab/vibe_td_texttags_verify.json`：passed=true，
  `textTags=7, resolved=7, towers=4`；截图 `probe_vibe_td_texttags.png`。
- 版本升 **1.21.0**；全量回归 **143/143**。

### 单一兵种 5 模式 + BanPick（2026-12-22，v1.22.0）

- 开局先弹 **5 模式**对话框：标准/闪击/经济/攻城/Boss 狂潮；第 2 个游戏秒未选
  自动按 `plan.gameplay.mode_id` 选；Bank 加 `mode/modePicked`。
- 模式效果：闪击把玩家/队友/敌方出兵间隔减半（最小 2 秒）；经济 +300 起始矿、
  每 15 秒额外 +2 瓦斯；攻城把团队防御塔 HP 置 500；Boss 狂潮把 Boss 间隔改 30 秒
  且 Boss HP ×1.5。Boss 血量支持 brief 里“Boss 血量 150”解析，范围 100..10000。
- 模式确定后按模式固定 **Ban 3 个兵种**，被禁按钮文本改 `BANNED`，点击无效；
  Bank 加 `bans/banned0..5`；验收加 `min_mode/mode_picked/min_bans`。
- 选兵种延后到第 4 个游戏秒自动选第一个未 Ban 兵种，保证无鼠标注入也能推进。
- 模式选择写一条 `MODE <name>` TextTag，作为开局交互的可见反馈，同时保证
  `textTags` 验收在无击杀时也有值。
- `prompt_map` 从 23 条扩到 **27 条**：新增 `mode_select`，`banpick` 改为
  `single_unit` 已实现，`unit_select` 的 how 更新为“先模式/Ban 再选兵种”。
- 两轮验收 `build/ab/vibe_single_unit_modes_verify.json`：passed=true，
  `mode=3, modePicked=1, bans=3, banned2/4/5=1, choice=1, chosen=1,
  spawns=16, allySpawns=28, enemySpawns=25, kills=6, bossesSpawned=4,
  bossKills=3, bossWave=3, textTags=10, playerCoreHp=101/115, enemyCoreHp=0, status=1`；
  截图 `analysis/gui/probe_vibe_single_unit_modes.png`（胜利界面右侧仍可见
  `BANNED` 按钮，HUD 显示 Marine (5v5)/A30/B0）。
- 版本升 **1.22.0**；全量回归 **144/144**。

### 单一兵种神器能量 + 三技能（2026-12-22，v1.23.0）

- Boss 击杀除瓦斯/胜利点外，再给 `+gv_bossReward` 神器能量（低级 +10、高级 +20，
  上限 100）；Bank 加 `artifactEnergy/artifactCasts/artifactHeals/
  artifactBoosts/artifactBolts/artifactLast`。
- HUD 从 16 行扩到 **17 行**，第 17 行 `Artifact` 显示 `E<能量> C<施放次数>`。
- 主对话框底部 3 个 104 宽按钮，各消耗 30 能量：
  `Heal 120`（护盾解除后修核心 120）、`Boost +1`（+1 产兵升级，等同 100 矿升级）、
  `Bolt 150`（敌塔未拆完时打团队塔 150，拆完后打敌核心 150）。
- `suArtifactAuto()` 在自动验收/无人操作时按战况施放：核心低于 300 先 Heal，
  敌塔已拆完 Bolt，否则 Boost；每 5 秒最多一次。
- 计划加 `gameplay.artifact_cost`（默认 30，范围 5..100）；验收加
  `min_artifact_casts`（Boss 能在局内刷新时为 1）。
- 两轮验收 `build/ab/vibe_single_unit_artifact_verify.json`：passed=true，
  `mode=3, bans=3, bossKills=3, artifactCasts=1, artifactBoosts=1/1,
  artifactBolts=0/0, artifactLast=2, artifactEnergy=0, textTags=11/13,
  playerCoreHp=76/288, enemyCoreHp=0, status=1`；
  截图 `analysis/gui/probe_vibe_single_unit_artifact.png`（HUD 第 17 行 E0 C1）。
- `prompt_map` 扩到 **28 条**：新增 `artifact_energy`。
- 版本升 **1.23.0**；全量回归 **144/144**。

### 投降按钮（酒馆/单兵，2026-12-22，v1.24.0）

- 单一兵种主对话框 `Upgrade - 100` 右侧、酒馆 `Attach` 右侧各加一个 104 宽
  `Give Up` 按钮；点击 `suSurrender()`/`tvSurrender()`：写 `surrendered=1`、
  `status=2`，酒馆还写 `placement`，发 `SURRENDER` TextTag，`GameOver defeat`。
- 计划加 `gameplay.surrender_after`（0..300，默认 0）；brief 里“8 秒后自动投降”
  会解析成 8，并给 acceptance 加 `surrender_only/expect_surrendered`。
- 验收加 `surrender_only` 分支：只检查 `tick>0/surrendered==1/status==2`，
  不要求正常局的中期指标，专门用于验证投降路径。
- 两轮验收：
  - `build/ab/vibe_single_unit_surrender_verify.json` passed=true，
    `tick=8, surrendered=1, status=2`；截图 `probe_vibe_single_unit_surrender.png`
    （Upgrade 右侧 `Give Up`，HUD A800/B500）。
  - `build/ab/vibe_tavern_surrender_verify.json` passed=true，
    `tick=8, surrendered=1, status=2`；截图 `probe_vibe_tavern_surrender.png`
    （Attach 右侧 `Give Up`）。
- `prompt_map` 的 `surrender` 改为酒馆/单兵已实现；总数仍 28 条。
- 版本升 **1.24.0**；全量回归 **146/146**（新增 2 条投降测试）。

### 单一兵种击杀排行榜（2026-12-22，v1.25.0）

- 第二个 Board（2x11，右上角 `c_anchorTopRight`）：表头 `Player/Kills`，
  10 行按每玩家击杀降序；标签 A1..A5/B1..B5。
- 死亡事件用 `EventUnitDamageSourcePlayer()` 取击杀归属，写
  `gv_killsByOwner[1..10]`；Boss 击杀也计入（因此 leaderboard 总击杀可高于
  HUD 的普通击杀数）。
- `suSortLeaderboard()` 选择排序，`suUpdateLeaderboard()` 在每次 `suSave` 刷新；
  Bank 加 `leaderboardRows/leaderboardTop`；验收加
  `min_leaderboard_rows=10`，`leaderboardTop` 必须在 1..10。
- 两轮验收 `build/ab/vibe_single_unit_leaderboard_verify.json`：passed=true，
  `leaderboardRows=10, leaderboardTop=1, kills=6, textTags=11,
  playerCoreHp=139/100, enemyCoreHp=0, status=1`；
  截图 `analysis/gui/probe_vibe_single_unit_leaderboard.png`（A1=9 居首，A2..B5 全列）。
- `prompt_map.leaderboard` 改为 `implemented: true`；总数仍 28 条。
- 版本升 **1.25.0**；全量回归 **146/146**。

### 投降确认框（2026-12-22，v1.26.0）

- `Give Up` 不再立刻结束：先弹 320x180 的 `Surrender?` 对话框，两个 120 宽
  `Yes/No`；Yes 调用 `suSurrender/tvSurrender`，No 只隐藏确认框。
- 自动验收路径 `surrender_after=N` 仍直接调用结束函数（跳过确认框），
  两轮验收结果不变：单兵/酒馆均 `tick=8, surrendered=1, status=2`。
- 确认框在主对话框之上居中；主对话框保持可见，避免“点错就结束”。
- 版本升 **1.26.0**；全量回归 **146/146**。

### 基础事件音效（2026-12-22，v1.27.0）

- 单兵：模式选择 `UI_Pickup_Equipment`、Boss 击杀 `UI_Pickup_Equipment`、
  神器施放 `Alert_TerranCalldownLaunch`、投降 `UI_BnetError`。
- 酒馆：英雄选择 `UI_Pickup_Equipment`、战斗胜利 `UI_Pickup_Equipment`、
  失败/投降 `UI_BnetError`。
- 用 native `SoundPlayForPlayer(SoundLink(id,0), player, group, volume, 0.0)`；
  参考图里的 `SoundPlay` 是包装函数，本工程不能直接调用。
- 音效无法用 Bank 验收；证据是脚本编译通过 + 两轮实机运行：
  单兵 `vibe_single_unit_leaderboard_verify.json`、酒馆
  `vibe_tavern_sound_verify.json` 均 passed=true（`status=1`）。
- `prompt_map` 新增 `sfx`，总数 **29 条**。
- 版本升 **1.27.0**；全量回归 **146/146**。

### Boss 成长 + 占塔偏向刷新（2026-12-22，v1.28.0）

- Boss 基础 HP 每轮 +10%（`SU_BOSS_HP / 10` 累加），再叠奇偶轮/ Boss 狂潮倍率。
- 刷新 x 比较两队 `suTowerCount`：A 落后时 52（偏 A）、B 落后时 76（偏 B）、
  均势 64；偶数轮两个 Boss 同 x、y=52/76，奇数轮 y=64。
- Bank 加 `bossSpawnX/bossSpawnY`；验收检查 x 在 44..84、y 属于 52/64/76。
- 两轮验收 `build/ab/vibe_single_unit_leaderboard_verify.json` 重跑 passed：
  `bossSpawnX=64, bossSpawnY=64/52, bossKills=3, leaderboardRows=10, status=1`。
- `prompt_map.boss_hud` 更新 how/acceptance；总数仍 29 条。
- 版本升 **1.28.0**；全量回归 **146/146**。

### 塔防事件音效（2026-12-22，v1.29.0）

- 塔防击杀 `tdKill` 播 `UI_Pickup_Equipment`（音量 60），漏怪 `tdEnd` 播
  `UI_BnetError`（70）；与 TextTag 同点触发。
- 两轮验收 `build/ab/vibe_td_sound_verify.json`：passed=true，
  `wave=4, kills=10, textTags=10, status=1`。
- `prompt_map.sfx` 的 modes 加上 `tower_defense`，how 补塔防击杀/漏怪；
  总数仍 29 条。
- 版本升 **1.29.0**；全量回归 **146/146**。

### 自定义 UnitData 管线（2026-12-22，v1.30.0）

- 计划新增 `plan.gamedata.operations`，走 `AgentMapEditor.apply_plan` 的
  `xml_set/xml_remove/add/replace`；白名单只允许
  `Base.SC2Data\GameData\UnitData.xml`、`AbilData.xml`、`Base.SC2Data\GameData.xml`。
- `apply` 在 atmosphere 之后追加 `gamedata:N` 阶段，保持 MPQ 块偏移；
  输出 `validation.unit_data=ok`、`validation.gamedata_operations=N`。
- brief 显式含 `UnitData`/`单位数据` + `生命/血量 N` 时自动生成：
  `CUnit <unit>` 的 `LifeMax/LifeStart=N` + GameData.xml 清单。
- demo `build/ab/vibe_single_unit_unitdata.SC2Map`：
  `operations=[new:base5,mapscript:single_unit,atmosphere:char-detail,gamedata:4]`，
  `unit_data=ok`；结构读回 `UnitData Marine LifeMax/LifeStart=120`。
- 运行时两轮 `build/ab/vibe_single_unit_unitdata_verify.json` passed：
  地图能进、MPQ 完整；`status=1, kills=6, bossKills=3, leaderboardRows=10`。
  **但本地 -run 不合并地图 GameData，120 生命未被运行时证明**；实际生效需
  Arcade/Battle.net 加载。**2026-12-22 v1.32 已补齐**：`-testmod` + `.SC2Components`
  可运行时证明；地图内 GameData 在 `-run` 下仍不合并。
- 版本升 **1.30.0**；全量回归 **147/147**（新增 UnitData 计划/apply 测试）。

### UnitData 显式参数（2026-12-22，v1.31.0）

- `plan_from_brief(..., gamedata=...)` 支持显式传入 `plan.gamedata`，显式值覆盖 brief 自动生成。
- MCP `sc2_vibe_plan` / `sc2_vibe_run` 的 inputSchema 加可选 `gamedata` object；
  handler 直接透传，便于 agent 对任意模式注入 UnitData/AbilData/GameData.xml 操作。
- 全量回归 **147/147**（UnitData 测试加显式参数断言）。
- 版本升 **1.31.0**。

### GameData 运行时 mod 目录（2026-12-22，v1.32.0）

- `-run` 仍不合并地图内 GameData；但客户端 `-testmod` 指向**未打包的
  `.SC2Components` 目录**时会真正加载 mod 数据链：
  - 最小探针：Marine `LifeMax` 45→777；mod 新增 `AgentVibeUnit`（888 HP）
    `exists=1, life=888`；
  - `.SC2Mod` 归档、`file:` 依赖注入、地图内 GameData 仍然读回 45。
- `apply_plan` 遇到 `gamedata.operations` 时改为**双写**：
  1. 地图内 `gamedata:N`（Arcade/Battle.net 发布用，保持原行为）；
  2. `gamedata_mod:N`：以 `mod/runtime_mod/AgentVibeBase.SC2Mod` 为模板应用同一组
     操作，解包到 `I:\StarCraft II\Mods\AgentVibe_<map>.SC2Components`。
- `verify_plan` 自动识别同名目录并设置 `SC2_TEST_MOD`；`ab_probe.run` 把
  `-testmod` 加进 SC2Switcher 命令行。单兵 UnitData demo 两轮验收
  `build/ab/vibe_unitdata_runtime_verify4.json`：
  `passed=true, unitBaseLife=120, artifactCasts=1`。
- 工具链修正：`list_members()` 只返回哈希表里仍可按名查到的成员，删除后的
  `members` 不再被 `(listfile)` 旧名污染，clean mod 可以继续原位写入。
- 音效修正：`UI_ResourcePickup` 在 base 依赖集下不存在（每次击杀都报
  “声音文件ID未知”）；全部替换为探测有效的 `UI_Pickup_Equipment`，
  单兵 / 酒馆 / 塔防回归后不再产生新的 ScriptError。
- 单兵神器初始能量改为 `SU_ARTIFACT_COST`（30），避免 60 秒内无法施放导致
  `artifactCasts` 验收抖动。
- 全量回归 **147/147**；版本升 **1.32.0**。

### 自定义单位/技能 custom_unit（2026-12-23，v1.33.0 → v1.36.0 复合模型）

- 新增 `custom_unit` 模式：自然语言“设计一个自定义单位：雷兽身上挂载虚空舰，
  生命 1500，技能是 Prism Beam，造成 80 伤害……”→ spec
  `{id,parent,model,life,speed,attach_model,ability{...},sound{...}}`。
- 生成六份 catalog：UnitData（CUnit parent/HP/Speed/AbilArray）、
  AbilData（CAbilEffectTarget）、EffectData（CEffectSet+CEffectDamage）、
  ButtonData、ActorData（CActorUnit parent=GenericUnitStandard + Model）、
  SoundData（CSound + AssetArray）。
- 演示脚本 `analysis/custom_unit_editor.py`：创建单位与 20000 HP 靶子，
  每 5 秒自动施放，Board 显示 Unit/Ability/Casts/Target HP/Unit HP/Tick/
  Mount/Sound，TextTag + 音效；Bank `VibeCustomUnit`。
- v1.33 运行时两轮 `build/ab/vibe_custom_unit_verify.json` passed：
  `spawned=1, casts=9, targetHp 20000→19303, unitLife=1500`。
- 模型：主模型替换已验证（雷兽模型可见）；早期 `CActorModel parent=ModelAddition`
  在 `Create ... ::Host/::Creator` 下报 `Content ModelLink(...) Failure to initialize`，
  当时不做第二层模型；v1.36 用正确 Host/HostSiteOps 写法解决（见下）。
- **v1.34 rider 挂载**：`attach_model` 改为生成一个 rider 单位，与主单位同位置
  出生、每 tick `UnitSetPosition` 跟随；Board 第 8 行与 Bank `mount` 记录。
  两轮 `build/ab/vibe_custom_unit_verify2.json` passed：
  `spawned=1, casts=9, targetHp 20000→18472, unitLife=1500, mount=1`；
  截图 `analysis/gui/probe_vibe_custom_unit.png` 可见雷兽上方悬停虚空舰。
  这是视觉近似，不是 ActorData 骨骼挂点；真正挂载仍待语法确认。
- **v1.35 自定义音频**：brief 含“音效/声音/音频”时生成
  `CSound(AgentVoidBeastCast)` + 合成 0.35s 双音 WAV（22.05kHz PCM），
  `SoundLink` 播放在施放触发里；Board 第 9 行与 Bank `soundCalls` 记录。
  两轮 `build/ab/vibe_custom_audio_verify.json` passed：
  `soundCalls=9, mount=1, targetHp 20000→18472`，无 ScriptError；
  截图 `analysis/gui/probe_vibe_custom_audio.png` 的 Sound 行可见自定义 ID。
  未知声音 ID 会红字报错，所以通过即证明 `-testmod` 加载了自定义 SoundData。
- 音频资源只进 `Mods/AgentVibe_<map>.SC2Components/Assets/Sounds/`，不进地图
  MPQ：base5 小模板 BET 文件偏移仅 15 位，WAV 会把文件推过 32KB 并触发
  `BET 字段超宽`。当前实现把 SoundData.xml 与 WAV 从地图侧过滤掉，
  Arcade 发布需配套 mod 依赖，暂不作为默认路径。
- **v1.35 命令卡/冷却**：CUnit 增加 `CardLayouts index=0`，首页放通用
  Move/Stop/Attack/Hold/Patrol + 自定义 `CButton`（`AbilCmd=...,Execute`）；
  开局 `UnitSelect(gv_hero, CU_PLAYER, true)` 选中，截图可见雷兽头像与
  命令卡按钮。CAbil 增加 `CooldownArray Link=...CD` 与
  `<Cost><Cooldown Link=...CD TimeUse=5/>`，1 秒周期采样
  `UnitAbilityGetCooldown`，Bank `abilityCooldownMax=4`；两轮
  `build/ab/vibe_custom_ui_verify8.json` passed（casts=10, soundCalls=10）。
  图标 `btn-ability-protoss-prismaticbeam-color.dds` 是 base 依赖里真实存在的，
  旧 `btn-ability-protoss-voidrayprismaticbeam.dds` 不存在会让按钮显示黑块。
  注意：`gamedata` 文本在 plan 阶段固化，改 XML 生成器后必须重新 `plan`，
  不能只重跑 apply。
- **v1.36 真 ActorData 复合挂载**：`CActorModel parent=ModelAddition` +
  `<Host Subject="_Unit"/>` + `<HostSiteOps Ops="SOpAttachOverhead"/>` +
  `<On Terms="UnitBirth.<unit>" Send="Create"/>`；`Model value=attach_model`。
  两轮 `build/ab/vibe_actor_mount_verify2.json` passed，截图
  `analysis/gui/probe_vibe_actor_mount.png` 与
  `probe_vibe_custom_final.png` 可见虚空舰真正叠在雷兽身上（不是悬停 rider）。
  默认 `mount_mode="actor"`；`rider` 保留为显式回退。
- 最终合并验收：`build/ab/vibe_custom_final_verify3.json` 两轮 passed：
  `spawned=1, casts=9, targetHp 20000→19303, unitLife=1500, soundCalls=9,
  abilityCooldownMax=4`；英雄加 `Invulnerable` behavior，避免靶子反杀导致
  `unitLife=0` 的假失败。
- 技能当前只支持 damage；`CEffectCreateUnit` 召唤路径未通过运行时验收，
  normalize 明确拒绝 summon，避免发半成品。
- 版本升 **1.36.0**；全量回归 **150/150**（ActorData/音频/CardLayouts/冷却/rider 回退）。

### 合作任务/指挥官 coop_commander（2026-12-23，v1.37.0 → v1.38.0 原生顶栏 → v1.39.0 种族模板 → v1.40.0 四槽+充能 → v1.41.0 全屏选择+分指挥官技能组）

- 新增 `coop_commander` 模式：brief“做一个合作任务，湮灭快车，Mengsk，
  普通难度” → `plan.gameplay` 带 commander/mission/difficulty/train_seconds/
  max_seconds 等；`analysis/coop_commander_editor.py` 生成任务脚本。
- 任务结构（湮灭快车）：选指挥官（3 秒自动 Mengsk）→ 选难度（自动 Normal）
  → 任务简报（主目标/奖励/Deploy，10 秒自动）→ 第 1 阶段拦截 2 辆火车
  （2 辆逃脱失败）→ 第 2 阶段 Amon 核心暴露（HP 5000）并刷推进队 →
  核心归零胜利。奖励快车逃脱只标 Bonus FAILED，不触发主失败。
- 界面：Board 2x17 目标 HUD（任务/指挥官/难度/主目标/阶段/奖励/资源/
  核心/calldown 冷却/状态）；底部 `TRANSMISSION` 传讯 Dialog + label，
  `ccNarrate` 显示 8 秒后自动隐藏。
- **原生 CoopUI 顶栏（v1.38.0）**：从 CASC 拆出 StarCoop/libcoui 真实实现——
  顶栏不是 Dialog，而是隐藏施法者单位的 CardLayouts Row 0 被
  `DialogControlHookupStandard(..., "UIContainer/FullscreenUpperContainer")`
  挂进原生命令面板。地图依赖先移除 Liberty，再加
  `bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod`；
  `ccOpenNativeTopBar` 依次建 holder → `Coop_GlobalCastingTemplates/
  TerranCasterPanelTemplate` → `TerranCommandCutscene` →
  `TerranGlobalCommandPanelTemplate`；对 cutscene 调
  `libNtve_gf_SetDialogItemCutscene(cut, "Cutscenes\\UI_TerranCastingPanel
  .SC2Cutscene", PlayerGroupAll())` 加载官方过场，再 `FourButtons` 过滤 +
  `CutsceneSetTime(0)/Play/GoToBookmark("LoopStart")` 固定四按钮帧；
  `AbilityArrow01..04` 用 `DialogControlSetPositionRelative(arrow, player,
  c_anchorTop, btn, c_anchorBottom, 0, 15)` 贴到按钮下方；最后
  `libNtve_gf_SetDialogItemUnitGroup(cmd, caster, player)`。
- 模板按种族：Terran 用 TerranCasterPanelTemplate/TerranGlobalCommandPanelTemplate，
  Zerg 用 ZergCasterPanelTemplate/ZergGlobalCommandPanelTemplate；星灵合作
  直接用 `ProtossCasterPanelTemplate`（继承 LotV SoA 面板），hook
  `"SoAButtonHolder"`。真实 Mengsk 四槽：Col0 Bunker 投放、Col1 4 级
  Artillery、Col2 Zerg Calldown（1–4 级 Requirements 锁定按钮）、
  Col3 10 级 Nuclear；Calldown 用 `Cost.Charge` 共享充能 +
  `Cooldown Location="Unit" TimeUse="180"`。
- 代码已按指挥官种族分支：`ccOpenNativeTopBar` 用
  `gv_commander == 2` 选 Zerg 模板与 `UI_ZergCastingPanel` 过场，
  Mengsk/Tychus 仍 Terran；同时修了自动选人写死 `ccPickCommander(1)`
  的问题，现在用 `@@DEFAULT_COMMANDER@@`/`@@DEFAULT_DIFFICULTY@@`
  从 plan 注入。Mengsk 与 Stetmann 分支都已两轮真机 passed：
  `build/ab/coop_native_verify_final2.out`、
  `build/ab/coop_zerg_verify2.out`（commander 2、strikeCasts 10、
  summonCasts 1、status 1）；截图 `analysis/gui/probe_coop_zerg.png`。
- 数据：`AgentCoopCaster parent="CoopGlobalCaster"`（+`Sight 1000`，否则
  技能打不到人）；`AbilArray 5/6/7/8` =
  `AgentCoopStrike/Summon/Nuke/Bunker`（CAbilEffectTarget + 命名冷却
  10/20/45/30 + `Cost.Charge` 2 格，TimeUse 30/60/120/45）；`CardLayouts`
  Row0 Col0/1/2/3 对应 Q/W/E/R；`ButtonData` 四个按钮；`EffectData` 里
  Summon 用 5 个 `CEffectCreateUnit`（`WhichLocation TargetPoint`/
  `SpawnUnit Marine`/`SpawnRange 4`），Bunker 用 1 个
  `CEffectCreateUnit`（`SpawnUnit Bunker`）。地图内 6 个 ops 给 Arcade，
  运行时 mod 15 个成员给 `-testmod`。
- 两轮真机 `build/ab/coop_native_verify_final2.out` passed（挂官方过场后
  复验）：tick 152、caster 1、trains 2/2、0 逃脱、phase 2、narrativeStep 7、
  strikeCasts 9、summonCasts 2、nukeCasts 0、enemyCoreHp 0、status 1；截图
  `analysis/gui/probe_coop_native.png` 可见官方过场顶栏与胜利画面。
  4 槽+充能版本 `build/ab/coop_charges_verify.out` 两轮 passed：
  strikeCasts 7、nukeCasts 1、bunkerCasts 1、status 1，截图
  `analysis/gui/probe_coop_charges.png` 可见四按钮与右下角 1/2/2/2 充能。
  旧 Dialog 顶栏版本证据保留：`build/ab/verify_mission_final3.out` /
  `analysis/gui/probe_coop_mission.png`。
- **BET 修复**：MapScript 增大后 `_build_bet` 仍用旧 15 位 `cnt_pos` 写表，
  在 block 39 / offset 32928 报 `BET 字段超宽`。v1.37 在写表前按 blocks
  计算 `off_bits/size_bits/cmp_bits`，同步 `entry_bits`、`0x10..0x1C`、
  `0x24..0x30`、`0x20`，再用新位宽写表；`_sync_bet` 后续不会再原地扩容
  覆盖经典哈希表。
- 新增测试 `SingleUnitTests.test_coop_mission_plan_and_apply`：plan 字段、
  script 的 TRANSMISSION/ccCheckTrains/ccOpenNativeTopBar/模板名/
  UI_TerranCastingPanel.SC2Cutscene/SetPositionRelative、
  UnitData 的 `CoopGlobalCaster`、AbilData 的 `AgentCoopSummon`、
  `dependency:coop_ui`、`gamedata:6`、StarCoop 依赖存在且 Liberty 已移除、
  BET validation 与是否存在 >32767 的块偏移；新增 `coop_topbar` 提示词
  行与 `test_coop_topbar_ui_cue`；全量回归 **152/152**。
- 已知遗留：StarCoop 数据合并后有橙色 catalog 告警（如
  `USER: 对于 'Pylon', CAbilAttack技能过多`），不影响进图/按钮/结算但截图可见；
  按钮左上角是热键对（`Q/Z`、`W/X`、`E/C`、`R/V`，`GameButtonChargeSmall`
  只是小字号样式），充能数在右下角（`Cost.Charge` 2 格）；
  自动验收只覆盖脚本施放，手动点击按钮未纳入。
- 版本升 **1.38.0**；`ui-patterns.md` 增加 2.11 合作任务配方与 BET 坑、
  2.12 原生 CoopUI 顶栏配方。
- v1.39.0：顶栏按指挥官种族选 Terran/Zerg 模板；自动选人/难度改为
  plan 注入（修 `ccPickCommander(1)` 写死）；Stetmann 两轮真机 passed
  （`build/ab/coop_zerg_verify2.out`）。
- v1.40.0：顶栏 4 槽（Strike/Summon/Nuke/Bunker，Q/W/E/R）+
  `Cost.Charge` 2 格共享充能；Bunker 用 `CEffectCreateUnit` 投放；
  plan 输出 `topbar_slots/topbar_charges/topbar_template`；
  `sc2_vibe_capabilities` 返回 `coop_topbar` 能力块；两轮真机
  `build/ab/coop_charges_verify.out`。

- v1.41.0：**全屏指挥官选择 + 按指挥官区分的技能组/数据**。
  - 新增 `AgentCoopCasterMengsk/Stetmann/Tychus` 三套 caster（parent
    `CoopGlobalCaster`），每套 4 个技能，共 12 个
    CAbilEffectTarget/EffectData/CButton；技能 id 带指挥官前缀
    （如 `AgentCoopTychusNuke`），费用/冷却/充能/伤害/召唤单位由
    `COMMANDERS` 数据表生成。
  - `ccOpenSelectScreen` 用 `DialogSetFullscreen` + 全屏背景图建选择界面：
    3 个 tile（头像/名称/按钮）+ 详情/技能组标签 + 内嵌难度
    （Casual/Normal/Brutal）+ DEPLOY + 自动提示；选中态 `> X <`。
    10 秒无操作自动选人/难度并进简报，简报 8 秒自动 Deploy。
  - 选择结果驱动：`ccSpawnCaster()` 按指挥官生成 caster，
    `ccOpenNativeTopBar` 用 Terran/Zerg 模板绑定它；资源名/上限/回复
    来自 kit 表（Mandate 50/100/2、Egonergy 40/100/2、Gear 40/100/3）。
  - 第 4 槽按指挥官投 Bunker / Mecha Bunker / MissileTurret；Boss 在
    phase 2 转换时立即生成（不再等 25 秒周期边界）。
  - Bank 新增 `resourceMax/resourceRegen/selectScreen/selectDismissed/
    kitSlots/kitProbe`；verify 增加 selectScreen/selectDismissed/kitSlots
    三项检查。
  - 真机两轮：Mengsk `build/ab/coop_kits_verify3.out`（tick 80、2/2 火车、
    phase 2、bossSpawned 1、strikeCasts 5、mandateSpent 125、全检查通过）；
    Stetmann `build/ab/coop_kits_zerg_verify.out`（commander 2）；
    Tychus `build/ab/coop_kits_tychus_verify.out`（commander 3）。
    截图 `analysis/gui/probe_coop_kits.png`（Mengsk 选择界面）、
    `probe_coop_kits_zerg_select.png`（Stetmann 选择界面）、
    `probe_coop_kits_tychus.png`（Tychus 实机顶栏）。
  - 实测坑：`libNtve_gf_CreateDialogItemButton` 参数是
    `(dialog,w,h,anchor,x,y,tooltip,buttonText,hoverImage)`，tooltip 在前；
    写反时按钮显示 tooltip 文本。全局数组赋值写在 `InitGlobals` 里本图
    运行时不生效（`kitProbe=0`），挪到 `InitMap` 开头后 `kitProbe=25`。
  - 任务节奏调优：火车 10 秒一辆、火车 HP 700+wave*60、开局 5+4、
    phase 2 增援 6+4、Boss 周期 25 秒并在 phase 切换时立即生成。
  - 全量回归 **152/152**；MCP `coop_topbar` 增加
    `selection_screen/per_commander_kits/commanders/select_ui`；
    prompt_map 的 `coop_commander`/`coop_topbar` 增加
    selectScreen/selectDismissed/kitSlots 验收键；版本 **1.41.0**。

- v1.42.0：**custom_unit 多技能 + 四类效果，本地真机全通**。
  - spec 新增 `skills: [1..4]`（旧 `ability` 仍兼容为第一个技能）；
    每项 `type=damage|aoe|summon|heal`，含 name/damage/radius/summon_unit/
    spawn_count/heal/range/cooldown。
  - XML：UnitData `AbilArray 4..7` + CardLayouts Row1 Col1/2/3 + Row2 Col0；
    AbilData 按类型生成 `CAbilEffectTarget`（damage/aoe/summon）或
    `CAbilEffectInstant`（heal）；EffectData 生成
    `CEffectDamage` / `CEffectEnumArea` / `CEffectCreateUnit`（1..N 个）/
    `CEffectModifyUnit`（VitalArray Life Change，ImpactUnit=Source）；
    ButtonData Q/W/E/R + 类型图标。
  - 脚本：`gv_skillAbil/Name/Type/Casts/Cd/CdSet[4]`，`cuTryCast(i)` 按
    技能类型下单（heal 用 `Order(AbilityCommand)`，其余 `OrderTargetingUnit`），
    各自冷却倒计时；召唤数用 `TriggerAddEventUnitCreated` +
    `EventUnitCreatedUnit()` 统计；英雄若有 heal 技能则以 60% 生命开局。
    Bank 新增 `totalCasts/skillCount/skill0Casts..3/skill0CdMax..3/
    summoned/healGain/heroLifeStart`，旧键全部保留。
  - 关键坑：点目标技能（`OrderTargetingPoint`）在本工程被静默拒绝
    （技能不进冷却、cdMax=0）；AoE/召唤改成单位目标
    （`ImpactLocation/WhichLocation=TargetUnit`）后立即生效。
  - 四技能示例（雷兽 + 虚空舰 + Prism Beam/Void Nova/Void Drop/Nano Mend）
    两轮 `build/ab/custom_kit_verify2.out` passed：casts 54、
    skill0..3Casts 18/13/8/15、summoned 8、healGain 720、targetHp 14557、
    skillCount 4、cooldownAfterCast 4；截图
    `analysis/gui/probe_custom_kit.png` 可见 Board 技能组、召唤出的虚空舰、
    命令卡四按钮。旧单技能/音效/挂载路径结构测试与 152 项回归均通过。
  - 新增测试 `test_custom_unit_multi_skill_kit`（4 技能 XML/按钮/热键/
    EnumArea/CreateUnit/ModifyUnit 断言）；全量回归 **153/153**；
    MCP `custom_unit_skills` 能力块；prompt_map 更新 custom_unit_design；
    版本 **1.42.0**。

- v1.43.0：**custom_unit 新增 slow/stun（Behavior 类效果），六类全通**。
  - 技能类型扩到 damage/aoe/summon/heal/slow/stun。slow/stun 生成
    `BehaviorData.xml`：`CBehaviorBuff`（slow 用
    `Modification MoveSpeedMultiplier="0.5"`；stun 用
    `StateFlags index="Stun"`）+ `CEffectApplyBehavior`，由
    `CAbilEffectTarget` 以单位目标施加。
  - 脚本新增 `gv_skillBuff[4]`（slow/stun 的 Behavior id）、`gv_slowed/
    gv_stunned`（sticky：采样到一次即置 1），1 秒用
    `UnitBehaviorCount(target, buff)` 采样；Board 2x13 增加 Control 行；
    Bank 增加 `slowed/stunned`。
  - gamedata 操作数变为 7（多一个 BehaviorData.xml），`validate_plan`
    白名单与 include 表同步加 BehaviorData。
  - 控制单位（damage/slow/stun/heal）两轮
    `build/ab/custom_ctrl_verify.out` passed：casts 56、
    skill0..3Casts 18/13/10/15、slowed 1、stunned 1、healGain 720、
    targetHp 19251、skillCount 4；截图
    `analysis/gui/probe_custom_ctrl.png` 可见 Board 的
    Gravity Snare/Void Stun 与 Control 1/1。
  - 新增测试 `test_custom_unit_control_skills`（BehaviorData
    MoveSpeedMultiplier/StateFlags Stun、ApplyBehavior、Alignment、
    gamedata:7、min_slow/min_stun）；全量回归 **154/154**；
    MCP `custom_unit_skills` 类型与 verified_bank 增加 slow/stun/
    slowed/stunned；prompt_map 更新；版本 **1.43.0**。

- v1.44.0：**custom_unit 技能升级（CUpgrade + TechTreeUpgradeAddLevel）**。
  - spec 新增可选 `upgrade`（id/name/damage_bonus/at_seconds）；brief 含
    “升级/精通/觉醒/upgrade”时自动识别，默认加成为 damage/aoe 最大伤害，
    默认 20 秒触发。
  - 新增 `UpgradeData.xml`：`CUpgrade` 为每个 damage/aoe 技能写
    `EffectArray Reference="Effect,<aid>Damage,Amount"`；有 upgrade 时
    gamedata +1，`validate_plan` 白名单与 include 表同步。
  - 脚本 `cuApplyUpgrade()`：到 `at_seconds` 调
    `TechTreeUpgradeAddLevel(CU_PLAYER, id, 1)`，锁存 `gv_upgraded`；
    中央 `SYSTEM UPGRADE` 弹窗（520x64 无标题、6 秒）+
    `UPGRADE ONLINE` TextTag + 音效；Board 2x14 加 Upgrade 行
    `1 +<升级后累计伤害>`；Bank 增加
    `upgraded/upgradeTick/hpAtUpgrade/postUpgradeDamage`。
  - 真机：目标 20000 HP、单次 100 伤害、20 秒 +900，两轮
    `build/ab/custom_upgrade_verify.out` passed：tick 85、casts 43、
    upgraded 1、postUpgradeDamage 31092、targetHp 8006；截图
    `analysis/gui/probe_custom_upgrade.png` 可见弹窗与 Board Upgrade 行。
  - Galaxy 坑：dialog 句柄必须声明为 `int`（写 `dialog gv_x;` 会
    MainScript.galaxy 语法错误，进图直接红字）；弹窗想放文字就别设标题，
    否则标题栏与 label 重叠。
  - 新增测试 `test_custom_unit_upgrade`（brief 识别、UpgradeData
    EffectArray、gamedata:8、脚本 token、验收键）；全量回归 **155/155**；
    MCP `custom_unit_skills.upgrade` 与 verified_bank、
    acceptance.bank_custom、prompt_map 更新；版本 **1.44.0**。

- v1.45.0：**custom_unit 新增 shield/haste/lifesteal 三类自身增益，九类全通**。
  - `shield`：`CBehaviorBuff` 的 `VitalMaxArray index="Shields"` +
    `VitalMaxIncreaseAffectsCurrentArray=1`，字段 `shield`（默认 200）。
  - `haste`：`Modification AttackSpeedMultiplier`，字段 `multiplier`
    （默认 1.5）。
  - `lifesteal`：`VitalDamageLeechArray index="Life"`，Spell 30% 转生命；
    英雄以 60% 生命开局，用 `healGain` 证明真实吸血。
  - 三者都走 `CAbilEffectInstant + CEffectApplyBehavior(WhichUnit=Caster)`；
    脚本 1 秒采样英雄护盾属性/`UnitBehaviorCount`，Board 2x15 第 15 行
    `Buffs` 显示 `shielded/hasted/leeched`；Bank 增加
    `shielded/hasted/leeched/shields/shieldsMax`。
  - 真机两轮 `build/ab/custom_buff_verify.out` passed：casts 52、
    shielded 1、hasted 1、leeched 1、healGain 536、unitLife 1616
    （起始 1080）、shields 300；截图
    `analysis/gui/probe_custom_buff.png` 可见 Board Buffs 1/1/1 与
    300/300 护盾条。
  - 新增测试 `test_custom_unit_buff_skills`（BehaviorData 三个字段、
    ApplyBehavior WhichUnit、gamedata:7、九类验收键）；全量回归
    **156/156**；MCP types/verified_bank/bank_custom、prompt_map 更新；
    版本 **1.45.0**。

- v1.46.0：**技能升级扩到冷却/生命/护甲，四项全通（护甲仅结构）**。
  - upgrade 新字段：`cooldown_delta`（0..60 秒）、`life_bonus`、
    `armor_bonus`；upgrade 不再强制要求 damage/aoe 技能。
  - UpgradeData 生成四条 EffectArray：伤害 `Effect,<aid>Damage,Amount`；
    冷却 `Operation="Subtract" Abil,<aid>,Cost[0].Cooldown.TimeUse`；
    生命 `Unit,<unit>,LifeMax`；护甲 `Unit,<unit>,LifeArmorLevel`。
  - 脚本升级时快照 `lifeMaxBefore`，升级后每 tick 取最大
    `c_unitPropLifeMax`；冷却用 `UnitAbilityGetCooldown` 在 0 技能施放后
    1 tick 内采样 `cooldownAfter`，升级前取最大值 `cooldownBefore`。
    Board 2x16 第 16 行 `UpgStats <lifeMaxAfter>/<cooldownAfter>`；
    Bank 增加 `lifeMaxBefore/lifeMaxAfter/cooldownBefore/cooldownAfter`。
  - 真机两轮 `build/ab/custom_stats_verify.out` passed：lifeMax
    1800→2300、cooldown 4→1、postUpgradeDamage 2396、unitLife 2300；
    截图 `analysis/gui/probe_custom_stats.png` 可见弹窗
    `War Frame +100 DMG -3s CD +500 HP +2 ARM` 与 UpgStats。
  - 护甲没有运行时属性可读（无 `c_unitPropArmor`），只做 UpgradeData
    结构断言，报告里明确标注。
  - 新增测试 `test_custom_unit_upgrade_stats`（四条 EffectArray、
    Subtract、brief 识别、脚本 token）；全量回归 **157/157**；
    MCP upgrade 字段/verified_bank/bank_custom、prompt_map 更新；
    版本 **1.46.0**。

- v1.47.0：**custom_unit brief 自动设计（最多 4 技能）+ 挂载描述泛化**。
  - `spec_from_brief` 不再只取一个类型：按技能意图在描述中出现的顺序
    去重，最多 4 个，排 Q/W/E/R；“范围伤害/溅射伤害”不会再额外触发
    damage；含“升级/精通/觉醒”的句子不参与技能扫描。
  - 挂载从只认“虚空舰”扩到 `挂载/背着/驮着/驼着/头顶/身上 X`，X 走
    MODELS 别名；非虚空舰挂载的单位 id 用 `AgentMountBeast`。
  - 触发词放宽：`设计一个…单位` 也会进 custom_unit（之前必须是
    “设计一个单位”连写）。
  - 修复多技能同冷却的关键 bug：所有技能初始 `gv_skillCd=0`，同一 tick
    连续下单时 `c_orderQueueReplace` 会让后一个顶掉前一个，实测只有最后
    一个技能真正执行（targetHp 20000、slowed 0）。现在
    `gv_skillCd[i] = i` 秒错开，四技能均生效。
  - 真机纯 brief 两轮 `build/ab/custom_design_verify.out` passed：
    damage/aoe/slow/stun、casts 59、targetHp 17623、slowed 1、stunned 1、
    skillCount 4；截图 `analysis/gui/probe_custom_design.png` 可见四技能
    命令卡与 Control 1/1。
  - 新增测试 `test_custom_unit_brief_designs_kit`（纯 brief 四技能、
    大和挂载、AgentMountBeast）；全量回归 **158/158**；
    MCP `brief_design` 与描述、prompt_map 更新；版本 **1.47.0**。

- v1.48.0：**custom_unit 新增 dot（持续伤害）+ 每技能独立自定义音效**。
  - `dot`：`CAbilEffectTarget` 的 EffectSet → `CEffectApplyBehavior`，
    BehaviorData 用 `CBehaviorBuff` 的 `<Period value="1.000"/>` +
    `<PeriodicEffect value="<aid>Tick"/>`，`Tick` 是 `CEffectDamage`；
    `duration` 控制总时长。脚本 `UnitBehaviorCount(target, buff)` 采样，
    Bank `dotted/dotTicks`。
  - 每技能音效：skill 级 `sound`（`true` 或 `{id,file}`）生成多个
    `CSound` 与多个 WAV（运行时 mod），脚本 `gv_skillSound[4]` 按技能
    `SoundLink`，`gv_skillSoundCalls[4]` 计数，Bank `skill0..3Sound`；
    brief 含“每个技能有自己的音效”会自动给每个技能生成音效。
  - 关键 bug：`cuTryCast` 原来用 `gv_skillType[i] >= 6` 判断自身增益，
    dot 的 type=9 被误判，下了无目标命令，技能永远不进冷却
    （`skill0CdMax=0`）。改为显式 `6..8` 后 dot 正常（cdMax 9）。
  - 真机两轮 `build/ab/custom_dot_verify.out` passed：casts 18、
    dotted 1、dotTicks 69、targetHp 17303、skill0Sound 8、
    skill1Sound 10、shielded 1；截图
    `analysis/gui/probe_custom_dot.png` 可见 Board Control 0/0/1 与
    300/300 护盾。
  - 新增测试 `test_custom_unit_dot_and_skill_audio`（BehaviorData
    Period/PeriodicEffect、Tick 伤害、多 CSound、多 WAV、brief 识别、
    Bank 键）；全量回归 **159/159**；MCP types/skill_audio/
    verified_bank/bank_custom、prompt_map 更新；版本 **1.48.0**。

- v1.49.0：**custom_unit 首个可见弹道（visual=missile）**。
  - skill 级 `visual`（none/missile）；damage/aoe/dot 的 EffectSet 改为
    `CEffectLaunchMissile`，`AmmoUnit=CycloneMissile`、
    `Movers=CycloneMissileLeft`、`LaunchLocation=CasterUnit`，
    `ImpactEffect` 分别接 `Damage` / `Search` / `Apply`。
  - 脚本 `cuCreatedFunc` 把 `CycloneMissile` 单独计入 `gv_missiles`，
    不再污染 `gv_summoned`；Board Summoned 行显示 `summoned/missiles`；
    Bank 增加 `missiles`。
  - brief 含“导弹/飞弹/弹道/投射物/missile”会给 damage/aoe/dot 自动加。
  - 真机两轮 `build/ab/custom_missile_verify.out` passed：casts 15、
    missiles 15、targetHp 18522、skill0CdMax 4；截图
    `analysis/gui/probe_custom_missile.png` 的 `Summoned 0/3` 即弹体计数
    （截图瞬间弹体已命中，没捕到飞行帧）。
  - 新增测试 `test_custom_unit_missile_visual`（LaunchMissile/Ammo/Movers/
    ImpactEffect、brief 识别、gv_missiles）；全量回归 **160/160**；
    MCP `skill_visual`/verified_bank、prompt_map 更新；版本 **1.49.0**。

- v1.50.0：**custom_unit 自然语言 brief 全覆盖（具名单位 + 自然升级句）**。
  - `is_unit_brief` 抽成 `spec_from_brief` 与 `_mode` 共用：写明“单位”仍按
    创建动词判定；没写“单位”时只认“创建动词 + 具体单位名”相邻
    （`来一个雷兽`/`给我设计一个不朽者`/`来个飞蛇`），不抢
    “做一个单一兵种，机枪”/塔防 brief。
  - 升级触发从“升级/精通/觉醒”扩到自然句：`20 秒后伤害增加 200`、
    `冷却减少 2 秒`、`生命增加 500`、`护甲提升 2` 都生成 CUpgrade；
    `at_seconds` 识别 `N 秒后 + 伤害/生命/冷却/护甲`。
  - 技能意图改为按逗号/分号切从句，升级从句不参与识别；避免
    “伤害增加 200”被当成一个 damage 技能意图。
  - 扩别名：挂载动词加“上面/趴着”，PARENTS/MODELS 补不朽者/狂热者/
    收割者/死神/飞蛇，dot 词补放毒/下毒/剧毒。
  - 富 brief 真机两轮 `build/ab/custom_rich_verify.json` passed：
    `AgentVoidBeast` + VoidRay 挂载、damage/aoe(missile)/slow 三技能、
    20 秒 +200 伤害、三技能独立音效；Bank `skillCount 3、missiles 30、
    slowed 1、skill0..2Sound 15、upgraded 1、postUpgradeDamage 6513`；
    截图 `analysis/gui/probe_custom_rich.png`。
  - 新增测试 `test_custom_unit_brief_natural_phrasing`（16 条 brief 审计 +
    富 brief 结构/生成/升级/音效断言）；全量回归 **161/161**；
    MCP `brief_design` 增补 named_unit/natural_upgrade/clause_scan；
    版本 **1.50.0**。

- v1.51.0：**coop_commander 指挥官成长数据化（CMRE 蓝图第一刀）**。
  - 只做成长层，不重做整个合作任务：brief 含“等级/成长/精通/威望/天赋/
    progression”时生成 `UserData.xml` 四个 CUser（AgentCommanders/
    AgentCommanderPerks/AgentCommanderMasteries/AgentCommanderPrestiges）
    + `UpgradeData.xml` 33 个 CUpgrade；旧 brief 保持 `enabled=0`、
    gamedata 仍是 6 条，旧行为不漂移。
  - 等级 1–15：脚本每秒检查，到点 `TechTreeUpgradeAddLevel(LevelUpgrade,1)`；
    Perk 在 3/6/9/12/15（伤害 +50、冷却 -1、伤害 +75、资源 +25、伤害 +100）。
  - 精通三条（伤害/冷却/资源，默认各 3 点，最多 30）：按点数叠加 CUpgrade；
    冷却同时减脚本技能计时，资源加 `gv_resourceMax`。
  - 威望三选一：1=+200 伤害，2=-3 秒冷却，3=+50 资源上限；启动时应用。
  - 脚本完全按 UserType 遍历，按 Commander/Level/Index/Track 匹配；
    新增 Board 18–20 行（Level/Perks/Mastery/Prestige）。
  - 验收不只读脚本计数，还用 `TechTreeUpgradeCount` 回读真实升级等级：
    两轮 `build/ab/coop_progression_verify.json` passed（commanderLevel 15、
    levelUpgradeActual 15、perksApplied 5、masteryPoints 9、
    masteryDamageActual 3、prestigeActive 2）；截图
    `analysis/gui/probe_coop_progression.png` 可见 `Level 15/15 / Perks 5 /
    Mastery/Prestige 9 pts / P2` 与 Imperial Mandate `12/140`。
  - 新增测试 `test_coop_commander_progression_data`（CUser 数量、CUpgrade
    33 条、MaxLevel/Subtract/+200、GameData Includes、脚本遍历与回读）；
    全量回归 **162/162**；MCP `coop_progression`、prompt_map 更新；
    版本 **1.51.0**。
  - 边界：只做“成长数据 + 通用应用循环”；完整指挥官选择/科技树 UI、
    威望禁用技能/单位、精通 6 项×3 类仍未做（CMRE 的完整 schema 已在
    `references/cmre-architecture.md` 记录，后续按需切片）。

### 技能效果研究（2026-12-24）

- 已验证可用的 Effect 家族：直接 `CEffectDamage`；`CEffectEnumArea`
  范围搜索；`CEffectApplyBehavior`（目标/自身/EnumArea 内 `TargetOuter`）；
  `CEffectCreateUnit`；`CEffectModifyUnit`；`CEffectCreatePersistent`
  可生成但尚未用于技能（参考 PsiStorm 的 `InitialEffect` +
  `PeriodicEffectArray`）。
- 视觉层：目前技能只有 TextTag + 音效，没有光束/爆炸模型。要加视觉需要
  `CActorAction`（光束/弹道）或 `CActorModel` + `On Terms="Effect.<id>.Start"
  Send="Create"`。CMRE 完整源码已解包，EMP/大和折跃等条目给出了可直接照抄结构的
  `CActorAction parent=GenericAttack` + `CActorMissile parent=GenericAttackMissile`
  + `CActorModel parent=ModelAnimationStyleOneShot` 三条链；详见
  `references/cmre-architecture.md` 6.2/6.3，下一步做 actor 小样。
- 引擎坑：点目标技能（`OrderTargetingPoint`）在本工程被静默拒绝；
  `CEffectApplyBehavior` 在 `CEffectEnumArea` 里必须写
  `<WhichUnit Value="TargetOuter"/>`，否则拿不到被搜索到的单位。

### CMRE 真实实现拆解（2026-12-23）

- 从战网缓存 `C:\ProgramData\Blizzard Entertainment\Battle.net\Cache\`
  提取到真实地图 `[CMRE] Dead of Night - Terran`（1.57 MB）及完整依赖链；
  副本在 `build/refs/bnet_maps/cmre_dead_of_night.s2ma`，核心库在
  `build/refs/cmre/`（`CM_Core_Triggers`、`CM_Core_Commander_Mengsk/Stetmann`、
  `CM_Core_Base`），LibCOUI/LibCOOC/LibCOMI 与 UI 布局已单独抽出。
- 地图 `MapScript.galaxy` 352 KB，只 include 四个库；顶栏/选择界面由库的
  初始化触发器自动接管，地图脚本只写任务逻辑。这与我们当前“脚本自己建
  顶栏”的结构不同，说明成熟做法是“库层 + 地图层”分离。
- `LibCOUI_gf_CU_GPInit` 只 hook
  `UIContainer/FullscreenUpperContainer/GlobalCastingPanel`；每指挥官用
  `*_GlobalPower_UI` 建面板（Terran/Zerg/Protoss 模板、SoA 专用
  `ProtossButtonHolder`/能量条）；`GPSetUnit` 用
  `libNtve_gf_SetDialogItemUnitGroup` 绑隐藏 caster；
  `GPVisibilitySet` 用 `libCOOC_gf_CC_PlayerGlobalPowerIS2D` 区分 2D/3D。
- 指挥官选择是全屏 `CM_ScreenNavigationSC2` + `ScreenCoopCampaign` +
  `CommanderSelectionPanel`，含磁贴/详情/单位/升级/精通/威望/难度/地图/
  突变因子；选择存 `libCOTF_gv_SELECTED_Commander`，用
  `UserDataInstance("PlayerCommanders")` 与 profile Bank 的
  `ActiveCommander` 持久化；默认 P1 Raynor、P2 Mengsk。
- 轻量方案 `CM_StormCommanderAbilityPanel`：独立 4 槽面板，hook
  `UIContainer/ConsoleUIContainer/StormCommanderAbilityPanel`，含
  Icon/CooldownMask/ChargeLabel/tooltip，0.25 秒刷新充能与冷却，不依赖
  命令卡；可作为自制指挥官“额外技能栏”的模板。
- Mengsk 数据仍是 4 槽 CardLayouts + Requirements 锁定 Passive +
  `Cost.Charge` 共享充能 + `Location=Unit` 180 秒冷却；与 StarCoop 一致。
- 结论：我们的原生 CoopUI 顶栏路线正确；下一阶段应把“指挥官选择结果”
  变成数据源，再按种族/指挥官选模板和按钮组，并补 4 槽/充能/选择面板。
- 配方已写入 `references/ui-patterns.md` 2.13。

### CMRE OpenSource 全量源码（2026-12-24）

- 用户提供 `F:\CMRE_OpenSource-main.zip`（167.5 MB，SHA-256
  `5f635291…9fb7a2`），解包到 `.ref\CMRE_OpenSource-main-2026-12-24`；
  932 MiB、4,717 条、165 MiB Mods、759 MiB Maps（16 任务 × 3 种族）、
  7 个触发器库约 980 万字符。只做静态阅读，未安装/未起局。
- 包装：地图只依赖空壳 `CMRE_IntegrationPack_Standard`（14 KiB，
  GameData 为空 `<Catalog/>`），换内容只换整合层；地图是组件文件夹，
  `SC2Switcher` 直接吃整个 `.SC2Map` 目录。三份种族图只有 `MapInfo`
  差 2 字节，`MapScript/Triggers/GameData` 完全相同。
- 真相源：`Triggers` 里只有 7 个 `CustomScript`，逻辑全在 ScriptCode；
  `Lib*.galaxy` 是生成物，手改会被编辑器保存静默覆盖；跨库靠
  `CMHeaders/CMInterface_*.galaxy` 只含声明。
- 指挥官：`PlayerCommanders/PlayerLevels/CoopCampaignPerk/MasteryUpgrades/
  PlayerPrestige` + 通用 `TechTreeAbilityAllow`/`SetUpgradeLevelForPlayer`
  应用循环；25 指挥官、360 级、270 个每级 Perk、6×3×30 精通、3 威望。
  这是 `coop_commander` 数据化的直接蓝图。
- 技能：EMP 给出 `CActorAction/CActorMissile/CActorModel` 三件套；
  大和折跃给出 `CreateUnit Precursor + TeleportOut/Teleport` 行为链；
  老兵给出 `CBehaviorVeterancy` + Requirement 门控。遥测用
  `TriggerAddEventUnitDamaged` + 分块 Bank，可把验收从“脚本自数”升级为
  “真实伤害/击杀归因”。
- 许可：Blizzard EULA/Custom Game Policy 优先，GPL-3.0 只覆盖可分离原创
  部分，素材仍属原权利人；只学结构不复制代码/素材。
- 全文与证据索引：`references/cmre-architecture.md`。

### 还没做

- 每玩家 `gs_PlayerData[17]` / 每玩家 Bank（当前单玩家）。
- tavern：真正多人 PvP、动画/音效、自定义 UnitData。
- 单一兵种：真正 Battle.net 10 人匹配、瞭望塔视野、观战。
  观战复核：原图 OB 位只是 MapInfo 里额外的人类槽（Player09..12 与 Player01..08
  同为 control_type=1，无 observer 标志），真正观战需大厅/Arcade 配置，本地 `-run` 无法验证。
- 动画资产；tavern 自定义卡牌 UnitData 管线已通，但卡牌 UI/美术仍用现有单位。
- 按塔型独立的伤害/射程升级表；当前升级统一替换成 PlanetaryFortress。
- MapInfo v25、Attributes 写入、LoadingScreen/HowToPlay。

### 同类项目调查（2026-12-24）

- 公开同类已出现，方向集中在 **MCP + 文件级地图编辑**：
  `erivgout/sc2-map-editor-mcp`（暂存/快照/地形/触发器图/本地化，StormLib）、
  `VoVanRusLvSC2/SC2EditorMCP` + `SC2EditorToolkit`（原版编辑器当后端，原生编译/Data 审计）、
  `erivgout/strata-sc2-editor`（Rust/WASM 交互编辑器 + MCP）、
  `pigdoug/dsh-galaxy`（DSH 插件，GUI 桥接 + 原位 MPQ 写入）。
- 知识/工具型近邻：`KimPlaybit/Starcraft-2-Editor-Skills`（纯提示词）、
  `NstzJC/GalaxyScriptCompiler`（独立 Galaxy 类型检查，2,874 natives，Apache-2.0）、
  `SuperQuail/SC2Diff`（MPQ v4 语义 diff + git 式版本控制，MIT）。
- 合作运行时：CMRE 仍是完整度最高的开源参照；其余多为 overlay/成品 mod。
- 没有项目同时具备我们的四件事：自写 MPQ v4 扩容写入、未打包 `-testmod` 运行时、
  两轮进图 + Bank 断言、brief 驱动的单位/技能/合作成长生成。我们的短板是地形/
  触发器图编辑、独立 Galaxy 编译预检、暂存回滚与语义 diff。
- 全文与后续清单：`references/related-projects.md`；原始 README/搜索 JSON 在
  `build/research/`（临时取证）。

### 同类项目逐个拆解（2026-12-24）

- 已下载 10 个项目到 `.ref/peers/`（sc2-map-editor-mcp、SC2EditorMCP、
  SC2EditorToolkit、strata、dsh-galaxy、GalaxyScriptCompiler、SC2Diff、
  KimPlaybit 技能包、Comet、AIE patcher），只做静态阅读，没有编译/运行外部代码。
- 每项拆解与横向对照：`references/peer-reviews/README.md` + 01–10 分册。
- 最高价值发现：
  1. SC2Diff 证明 HET/BET 可逐字节重生成：HET 只存名字哈希高 8 位，
     必须用 BET 的 64 位哈希复核并继续探测；BET flags 小端、unknown08 保留。
     这能替掉我们“HET 一律不动、新增成员只进经典哈希表”的临时方案。
  2. GalaxyScriptCompiler 可做独立 Galaxy 编译预检（2,874 natives、105 错误码、
     132 份样本对照），补我们最弱的静态真值；Apache-2.0 代码可外部调用，
     但随附暴雪库不可再分发。
  3. sc2-map-editor-mcp 的 staging/snapshot/dry_run/revision 事务模型，
     可直接补我们 apply 只有备份的短板。
  4. Strata 的 UnitRecipe（model/portrait/icon/scale/sounds）+
     render_map/check_path 感知接口，补我们自定义单位资产与“看地图”能力。
  5. SC2EditorToolkit 的 `validationPassed=null` 三态证据口径，
     应影响我们 verify 的 passed/failed/unknown 表达。
- 许可：MITNC（sc2-map-editor-mcp/strata）、自定义署名（SC2EditorMCP/Toolkit）、
  Apache-2.0+Blizzard 数据除外（GalaxyScriptCompiler）、部分仓库无 LICENSE；
  只学设计，不抄代码/文本/素材。

### v1.52.0（2026-12-25）：HET/BET 精确重建 + P0-P1 工程化

- MPQ 容器：按 SC2Diff 实测语义新增 `het_name_hash`（lookup3 + 高位置 1）；
  HET 空槽是 0x00，BET 用低 56 位复核，不匹配继续探测。`MPQInPlace` 新增
  `_build_het_exact/_build_bet_exact/_build_classic_hash/rebuild_tables_exact/
  het_lookup_exact`；add/delete 都走整表重建，**所有既有块 offset 仍不动**。
  - 干净 v4 图（AgentEditorFinal/base5/Base/AgentProbe）HET 与 BET 重建结果
    与原表**逐字节相同**（新增测试 `test_het_bet_exact_rebuild_matches_clean_map`）。
  - add 39 块 + delete 36 块两轮真机进图 passed：
    `build/ab/het_rebuild_verify.json`（add sha `d934f519…`、delete sha
    `258040b9…`）；旧“HET 一律不动”仅保留给 v1 无 HET 图/回退。
- Galaxy 预检：新增 `analysis/galaxy_preflight.py` + `sc2_editor galaxy-preflight`
  + `plan.galaxy_preflight`（off/warn/strict）。外部 GalaxyScriptCompiler
  v0.7.0 对 `mod/coop_melee_exp.SC2Map` 真跑通过：`verified=true`、
  `error_count=0`（`build/ab/gsc_preflight_cli.json`；完整 576 KB 报告在
  `build/research/gsc_run/gsc_report.json`）。暴雪库不随我们分发。
- apply 事务化：`dry_run` 完整生成/校验但不写最终图；覆盖前 `.bak-<token>`
  备份；`restore_backup`/CLI `rollback` 恢复。测试
  `test_apply_plan_dry_run_does_not_write` /
  `test_apply_plan_backup_and_rollback` 通过。
- custom_unit 资产 recipe：`model_path/portrait/icon/scale` -> ModelData 的
  `CModel` + Actor 的 `Model/PortraitModel/UnitIcon` + `ScaleMin/Max`；
  结构测试 `test_custom_unit_asset_recipe`。
- map-preview：`atmosphere.render_map_png` + `sc2_editor map-preview`，
  输出地形 hillshade + 单位/装饰物/点 PNG；证据
  `build/ab/map_preview_test.png`。
- 全量回归 **171/171**（`build/ab/full_tests_152.out`）；版本 **1.52.0**。
- 边界：HET 重建仍要求 v4（有 HET/BET）且 `base_off=0`；带 user data header
  的地图仍拒绝写；自定义 `.m3/.dds` 文件本身仍需 `import-asset` 单独导入；
  Galaxy 预检是外部可选依赖，不是默认闸门。

### v1.53.0（2026-12-25）：custom_unit 运行时模板修复 + 字段级语义 diff

- `base5` 根因：模板没有 `Base.SC2Data/GameData.xml`；补上后游戏读旧 catalog 报
  `e_fileCorrupt: GameData/AbilData.xml`（读 sector table 失败，Read=0）。
  custom_unit 计划默认模板改为 `runtime`（`mod/coop_melee_exp.SC2Map`）。
- 实测：单技能 `BenchRuntime`、双技能 `BenchSlow`（范围伤害+减速）均 `verify --tries 2`
  两次“已进图”，Bank `spawned=1 / status=1 / slowed=1`；
  证据 `build/ab/peer_bench_2026-12-25/out/bench_final_verify.json`、
  `bench_slow_verify.json`。
- `replace` 修复：放不下不再退回紧凑重排；只在块区末尾 `grow_tail`，不复用本事务释放的旧块区域。
- `diff --semantic`：对象身份键 -> 字段比较；对 `baseline -> sc2diff_edit` 精确报出
  `CUnit[id=RoboticsFacility]/CommandCard/CardButtonArray[index=11]/@Button` 一项变化。
- `verify` 对“窗口不在前台”重试；两次进图不再被采集失败打断。
- 全量回归 **176/176**（`build/ab/peer_bench_2026-12-25/logs/full_tests_175_final.out`）；版本 **1.53.0**。

### v1.53.0 补记：互操作 + 触发器搜索 + Bank 新鲜度
- 读端支持 StormLib 加密 `(listfile)`：FILE_KEY/KEY_V2，扇区表 key-1、各扇区 key+i；
  `mapeditor_add.SC2Map` 现可被 inspect/validate 读取（36 成员）。
- `validate --allow-header-md5-mismatch`：外部重打包器不重算 SC2 头部 MD5 时记 `mismatch`；
  无 attributes/HET/BET 时记 `not-present`，不再误判为损坏。
- 新增 `trigger-search`（字面量/正则，Triggers/TriggerStrings/MapScript）。
- `verify` 新增 `bank_fresh_each_load`：每次进图 Bank mtime 必须晚于本轮开始。

### v1.54.0（2026-12-25）：触发器图节点增删 + 两次进图/Bank 验收

- `apply_trigger_plan` 的 Condition/Action 增删已端到端验证；`add_call` 允许省略 `library`
  引用本图 `FunctionDef`，不存在的本地函数直接拒绝。
- 加节点地图：给 `Melee Initialization` 加本地 bool 条件 `AgentProbeCond`、写 Bank 的
  `AgentProbeRecord(20261225)`、保留动作 `AgentProbeMark()`；`vibe verify` 的 `trigger_graph`
  模式 `add_vibe_verify.json` `passed=true`、两次“已进图”、`bank_fresh_each_load=[true,true]`，
  `triggerAction=1 / triggerToken=20261225 / triggerMarker=1`。
- 删节点地图：删条件与写 Bank 动作（含 `FunctionCall`/`FunctionDef`），保留 `AgentProbeMark()`；
  `delete_vibe_verify.json` `passed=true`、两次“已进图”、`bank_fresh_each_load=[true,true]`，
  `triggerMarker=1` 且 `triggerAction` 为空（`triggerActionRemoved=true`）。
- Bank 脚本在 `InitLibs` 先清空动作键，因此“键存在”证明动作在本轮真执行，“键不存在”证明
  动作已删；两次 mtime 都晚于本轮开始。
- GalaxyScriptCompiler 0.7.0：`--compile-mode saved --expected-source saved --verify-compile`
  对加/删两图均 `compile_verified=true, error_count=0`。GUI 模式因第三方编译器不解析自定义
  触发器库 `Agent` 报 `trigger_generation_unavailable`，不是脚本错误。
- 证据：`build/ab/trigger_nodes_2026-12-25/`（`add_nodes.SC2Map`、`delete_nodes.SC2Map`、
  `add_vibe_verify.json`、`delete_vibe_verify.json`、`*_gsc_saved.json`）；全量回归 **179/179**
  （`build/ab/trigger_nodes_2026-12-25/full_tests_179.out`）；版本 **1.54.0**。

### v1.55.0（2026-12-25）：地形二进制编辑 + 真机 terrain 验收

- 新增 `analysis/terrain_editor.py`：解析并校验 `t3Terrain.xml`、HMAP 101/SMAP 102、
  LFCT 101/102、MASK 102、RTXT ≤101、CLIF；支持顶点高度、区域抬升、cell flags、
  8 层纹理权重/同步纹理索引、纹理名、悬崖格、`patch-raw`（VertCol/Water/HardTile/
  FluffDoodad 同长度有界补丁）；同一次 `_replace_many` 原子写入。
- CLI：`terrain-info` / `terrain-vertex` / `terrain-cell` / `terrain-plan`；
  `vibe verify` 新增 `terrain` 模式（`min_ground/max_ground/expect_cliff/
  expect_texture/expect_path_cliff`）。
- 真机：编辑图 `ground=2240`（8.75×256，原 8.0）、`texture=CharDirt`、
  `CliffLevel=2`；两次进图、`passed=true`、Bank 逐次新鲜。去掉悬崖编辑的同图
  `CliffLevel=1`，证明悬崖格生效。证据 `build/ab/terrain_2026-12-25/`
  （`terrain_probe4.SC2Map`、`terrain_vibe_verify.json`、
  `terrain_vibe_verify_nocliff.json`、`terrain_info.json`、`terrain_cells.jsonl`）。
- `patch-raw` 的 `t3VertCol` 补丁图 `terrain_probe5.SC2Map` 也两次进图通过
  （`terrain_vibe_verify_rawpatch.json`），回读 `01020304` 一致。
- `t3CellFlags` 0/1/2/3/4/8/128/255 均可精确写回，但运行时 `PathingType`/
  `PointPathingPassable` 不变；**不声称改变寻路**，寻路可能还需 painted pathing 层。
- 修复 BET 加宽覆盖经典哈希表：BET 变长时后续表区右移并同步头偏移，避免
  HET 可查而 `_find_named_block` 漏成员（AbilData 回归用例）。
- 全量回归 **185/185**（`build/ab/terrain_2026-12-25/full_tests_185_final2.out`）；
  版本 **1.55.0**。
- 模型来源边界（2026-12-25 用户确认）：只做现有模型/挂载/缩放和用户自备 `.m3`
  的接入验收；不在插件里做文本→网格、网格→`.m3`、骨骼/动画制作。用户给 `.m3`
  后用 `import-asset` + `custom_unit.model_path` 接入并两次进图+Bank 验收。

### v1.56.0（2026-12-25）：Strata 风格本地 Web 可视化编辑器

- `analysis/visual_editor.py` + `analysis/gui/visual_editor/`：
  - 会话式工作副本、全量快照 undo/redo（最多 64 步）、原图不覆盖。
  - API：open/info/preview/terrain/object/region/undo/redo/jump/save/verify/jobs。
  - 地形编辑复用 `terrain_editor`；对象/区域复用 `editor_agent`；
    预览复用 `atmosphere.render_map_png(include_objects=False)`。
- 前端：可缩放俯视地图、地形高度/纹理/flags 笔刷、单位/装饰物/出生点/区域放置、
  对象 Inspector、Triggers/History/Problems 面板、Ctrl+K 命令面板、深浅主题、另存为。
- 相对 Strata 的优化：`Verify 2×` 内嵌 `vibe_editor verify`（两轮进图+Bank）；
  保存走 HET/BET 保偏移写入；无第三方 UI 依赖，纯 stdlib + 原生 JS。
- 验收：Playwright/Edge 截图 `build/visual_editor/initial2.png`、
  `height_edit2.png`、`place_object.png`、`command_palette.png`；
  会话/HTTP/JobManager 单测通过；全量 **188/188**
  （`build/visual_editor/full_tests_188_final2.out`）；版本 **1.56.0**。
- 边界：2D 俯视，不是 Strata 的 3D 模型视口；触发器/Data/Assets 面板尚未做编辑；
  区域只支持圆形创建/删除；没有原生编辑器保存校验。

### v1.57.0（2026-12-27）：可视化编辑器中文化 + 功能补齐

- **全中文界面**：index.html/app.js/style.css 全部中文化（按钮/面板/工具/检查器/
  对话框/命令面板/历史/提示/错误）。
- **后端新增**：
  - `info()` 增加 `metadata`（DocumentHeader 名称/作者/描述）、`document` 字段、
    触发器 `eventNames/conditionNames/actionNames`；`terrain_grids` 增加 `cliffLevels`。
  - `/api/new`（新建 runtime/base5/arcade 地图）、`/api/metadata`（地图属性）、
    `/api/trigger/action`（无参动作增删并重生成 MapScript）、`/api/native/actions`。
  - `edit_terrain` 增加 `cliff` 操作；高度范围按 quantize 参数动态计算。
  - 历史标签中文化。
- **前端新增**：新建/地图属性对话框、对象列表+搜索+属性编辑、触发器搜索+
  动作增删、悬崖笔刷、路径/悬崖叠加层、纹理下拉、小地图、缩放/适应、
  区域选中/删除、常用单位 datalist、中文命令面板。
- 测试：新增 `test_metadata_cliff_and_trigger_names`、
  `test_trigger_action_add_and_remove`；全量回归 **190/190**。

### v1.58.0（2026-12-27）：可视化编辑器 AI 生成 Mod 闭环

- `/api/generate`：brief → `vibe_editor.plan_from_brief` + `apply_plan` → 新会话；
  `info` 增加 `generatedAcceptance` / `generatedPlan`。
- `/api/verify` 支持 `use_plan=true`，JobManager 优先使用生成计划 acceptance
  （Bank/section/mode/gamedata/testmod）。
- 前端新增“AI 生成”对话框；验证对话框自动填充生成计划并默认使用计划验收。
- 端到端实测（`build/visual_editor/ai_mod_api.SC2Map`）：
  brief=“设计一个雷兽，身上挂载虚空舰，技能是范围伤害和减速” → custom_unit
  6.5 秒生成 40 成员地图 → `use_plan` 两轮进图 + Bank `passed=true`
  （spawned=1/casts=11/slowed=1/unitLife=1200/tick=31）。
- 版本 **1.58.0**；全量回归仍 190/190。

### v1.59.0（2026-12-27）：完整游戏类型 + 示例预设

- `vibe_editor.plan_from_brief(..., mode=...)` 支持显式游戏类型；AI 对话框新增
  塔防/酒馆/单一兵种/合作/自定义单位/波次防守选择和示例 brief。
- 完整游戏实测：`星海塔防`（tower_defense）7.1 秒生成，`use_plan` 验证
  `passed=true`（spawned=36/resolved=9/lives=20/leaks=0/towers=3/minerals=680）。
- 新增 `test_plan_from_brief_explicit_mode`；全量 191/191。

### v1.60.0（2026-12-28）：游戏内 UI 设计器 + 触发器图

- `analysis/ui_designer.py`：Dialog/Label/Button/Image/Board/TextTag spec 归一化、
  SVG 静态预览、Galaxy 库生成（`uiBuild` + Bank 探针）、探针 MapScript。
- 可视化编辑器新增“UI 设计”对话框（JSON 编辑/实时预览/生成探针地图）；
  `/api/ui`、`/api/ui/preview`、`/api/ui/build`。
- `vibe_editor.verify_plan` 新增 `ui` 模式，校验 `uiDialog/controls/buttons/labels/
  boardRows/textTags`。
- 触发器：`/api/native/search`、带 `kind` 与参数数组的动作/条件增删；
  前端节点图 SVG（Trigger→Event/Condition/Action→参数）；编译预检 `/api/compile`。
- 实测 UI 探针 `build/visual_editor/ui_probe_test.SC2Map`：Galaxy 预检 0 错误，
  两轮进图+Bank `passed=true`（controls=5/buttons=2/labels=2/boardRows=3/textTags=2）。
- 证据：`build/visual_editor/ui_probe_test.SC2Map`、`ui_probe_gsc.json`、`ui_probe_verify.json`、`cn_v7_ui_designer.png`。
- 新增 3 个测试；全量回归 **194/194**；版本 **1.60.0**。

### v1.61.0（2026-12-28）：原创合作任务指挥官 Vesper

- `coop_commander_editor` 泛化：脚本用 `gv_cmdName/gv_resName/gv_casterName/
  gv_cmdBlurb/gv_cmdPortrait/gv_cmdUnits/gv_unitT0..2` 数组，支持第 4 名自定义指挥官；
  选择界面 4 tile；`custom_commander` 默认 `runtime` 模板（避免 base5 大 AbilData
  `e_fileCorrupt`）。
- `vibe_editor.plan_from_brief(..., custom_commander=...)`；MCP `sc2_vibe_plan`/
  `sc2_vibe_run` 增加 `custom_commander`。
- 原创指挥官：Vesper — 星海余烬（Aether；Aether Lance / Wraith Cadre / Starfall /
  Aegis Bastion；Zealot→Stalker→Immortal；等级 15、三精通各 3、威望 1）。
- 实测 `build/visual_editor/coop_vesper_rt.SC2Map`：编译 0 错误；两轮进图+Bank
  `passed=true`（commander=4、kitSlots=4、trains 2/2、calldowns=4、level 15、
  perksApplied=10、masteryPoints=9、masteryUpgradeActual=6、prestigeActive=1）。
- 新增 `test_coop_custom_commander_plan_and_script`；全量 195/195；版本 1.61.0。

### v1.62.0（2026-12-28）：逻辑图 + 原生编辑器实时画面

- 新增 `analysis/logic_graph.py` 与 `GET /api/logic`：从地图 GameData Catalog
  解析单位→技能→效果→Behavior→Actor→Button/Upgrade/UserData 引用图，编辑器新增
  逻辑图对话框（搜索/字段/点击节点）。
- 新增 `analysis/native_editor.py` 与 `/api/native/{open,status,close,png}`：
  启动真实 `SC2Editor_x64.exe` 打开工作副本快照，PrintWindow + GfxViewClass
  BitBlt 合成 3D 视口，不抢焦点、最小化可恢复、自动取消 Downloading Data。
- 全量回归 197/197；版本 1.62.0。

### v1.63.0（2026-12-29）：MCP→网页实时同步

- MCP `sc2_vibe_apply`/`sc2_vibe_run` 写图成功后 POST 编辑器 `/api/mcp/notify`
  （`SC2_VIBE_EDITOR_URL`）；可视化编辑器新增源地图文件监听（1s）与
  `GET /api/sync`、`POST /api/reload`：干净自动重载、有本地编辑时提示
  「重载外部版本/忽略」、新地图提示打开；顶栏「实时同步」。
- 新增 4 项同步单测；全量回归 201/201；版本 1.63.0。

### v1.64.0（2026-12-29）：触发器图增强

- 触发器面板新建（默认 MapInit 事件）/检查器改名/删除；「变量/函数」弹窗管理
  全局/局部变量与自定义 FunctionDef（Action/Function 自动 Return）；节点参数支持
  字面量/变量/触发器引用、自定义函数节点；增强节点图显示参数解析、函数/变量区、
  搜索与点击定位。
- `trigger_list()` 暴露变量作用域/所属、参数表达式、本地函数调用名；
  `apply_trigger_plan` 支持本地 FunctionDef 参数解析；Session 编辑入口加锁修复
  `/api/info` 并发导致 Windows `os.replace` `WinError 5`。
- 新增 2 项触发器单测；全量回归 203/203；版本 1.64.0。

### v1.65.0（2026-12-29）：Data/Assets 编辑面板

- 新增 `analysis/data_editor.py` 与 `/api/data*`、`/api/asset*`：
  Catalog 记录浏览/搜索、叶子字段编辑、加/删字段、克隆/删除/新建记录、
  整份 Catalog XML 替换；Assets 列表+Catalog/Preload 引用分析、文件/base64 导入、
  图片预览（DDS/PNG 等 Pillow 转 PNG）、音频播放、重命名/删除、生成提示音 WAV。
- 编辑器顶栏新增「数据/资产」按钮与双标签对话框；新增 2 项单测；
  全量回归 205/205；版本 1.65.0。

### v1.66.0（2026-12-29）：P0 加固（自定义 MapScript 模式 + 资产引用保护 + 真机验收）

- `info.mapScriptCustom` 检测自定义 MapScript；触发器支持
  `mapScriptMode: regenerate/xml-only/overwrite`，自定义图默认 `xml-only` 并提示，
  默认 `regenerate` 明确拒绝，`overwrite` 显式允许覆盖重生成（历史可撤销、原图不变）。
- `delete_asset` 对仍被 Catalog/Preload 引用的资产拒绝（需 `force=true`，前端确认框
  列出引用）；`rename_asset` 默认 `updateRefs=true` 同步改写 Catalog/Preload 引用
  （前端开关默认勾选）。
- 真机两轮验收：Vesper 副本上同时做 Catalog 加字段（Tooltip）、导入 WAV、
  自定义 MapScript 下 `xml-only` 加变量；`verify --bank VibeCoopCommander --tries 2`
  实测 `passed=True/two_loads=True`，两次均“已进图”，Bank 两次均找到且新鲜。
- 证据：`build/visual_editor/p0_trigger_ui_result.json`、`p0_assets_ui_result.json`、
  `p0_verify_prepare.json`、`p0_two_load_verify_result.json`、
  `p0_two_load_verify_screen.png`；全量回归 206/206；版本 1.66.0。

### v1.67.0（2026-12-29）：新建 Catalog + Preload 自动登记 + DDS/M3 回归

- `data_editor.apply_catalog_edit` 新增 `add_catalog`：11 种标准 Catalog 模板，
  自动创建/维护 `Base.SC2Data\GameData.xml` Includes；面板新增新建 Catalog 控件。
- 资产导入/生成 WAV 支持 `addPreload=true` 自动登记 `Preload.xml`
  `<Asset path Type=Texture|Sound|Model>`；资产详情支持 `preload_add/preload_remove`；
  列表显示 `Preload`；引用分析与重命名同步覆盖 Preload.xml。
- 字段编辑支持 `AssetArray File` 等自定义属性（详情/保存/删除）。
- 回归：合成真实可解码 DDS 预览（4×4）、合成 M3 模型降级提示与原始字节读取、
  `SoundData.xml` + `CSound:AgentTone` + WAV 引用 + `Preload.xml` 校验 ok。
- 证据：`build/visual_editor/p1_ui_result.json`、`p1_data_assets_ui.png`；
  全量回归 207/207；版本 1.67.0。

### v1.68.0（2026-12-29）：单位深度定制 + 模型/图标导入

- `custom_unit` 扩展属性：armor/shields/shield_regen/shield_regen_delay/life_regen/
  energy/energy_regen/radius/sight/food/cost_minerals/cost_vespene/scale_x|y|z；
  UnitData/ModelData 对应字段写入；brief 可识别常用属性短语。
- `custom_unit.assets` 内嵌 `.m3/.dds`（data_base64/source_path，单项≤32MB/总≤64MB），
  随 `plan.gamedata` 打包进地图与运行时 mod；`validate_plan` 允许对应资产操作。
- 可视化编辑器新增「单位定制」对话框（属性表单 + 模型/肖像/图标导入 + 技能/升级 JSON +
  `/api/unit/preview` + `/api/unit/build`）；证据 `build/visual_editor/unit_ui_result.json`、
  `unit_designer_preview.png`、`unit_ui_deep.SC2Map`；真机两轮验收
  `unit_deep_verify_result.json` / `unit_deep_verify_screen.png`
  （passed=True/two_loads=True，Bank VibeCustomUnit）；全量回归 208/208；版本 1.68.0。

### v1.69.0（2026-12-29）：原生回写/自动同步 + brief 回填 + 嵌套表达式 GUI

- 原生编辑器：`NativeEditorSession` 保存 base/副本 SHA；`merge_native_copy` 成员级三方合并
  （auto 冲突报错/prefer_native/prefer_web）；`POST /api/native/writeback` + 前端回写按钮/策略；
  `STORE.sync_native()` 自动重载（网页改动）与自动回写（原生保存且网页未变），冲突提示。
- 单位定制：`POST /api/unit/parse` + 对话框「解析并填充」自然语言回填表单。
- 触发器：嵌套函数表达式 `call_expression` 递归创建嵌套 FunctionCall，前端「函数表达式」模式。
- 真机闭环（2026-12-29）：真实 `SC2Editor_x64.exe` 打开测试副本，经 `Map Properties`
  改名并执行保存（菜单 id=15），验证两条链路：
  ①生产 watcher 自动回写（`v169_real_auto_result.json`：历史「原生编辑器自动回写（7 项）」，
  `DocInfo/Name` 与网页 metadata 同步，`copyChanged=false`）；
  ②UI 点击「回写改动」按钮（`v169_native_ui_result.json`：边缘 headless 点击，
  toast「原生编辑器改动已回写网页」、提示「已回写 7 个成员（策略 auto）」、
  历史「原生编辑器回写（7 项）」、0 console error，截图 `v169_native_ui_after_writeback.png`）。
  修复回写成功提示被状态轮询立即清空的 UI 问题；按钮测试为确定性关闭该测试实例的自动
  `sync_native`（自动链路由 ① 单独覆盖）。
- 证据：`build/visual_editor/v169_ui_result.json`、`unit_brief_parse.png`、
  `trigger_nested_expr.png`；新增 3 项单测；全量回归 211/211；版本 1.69.0。
