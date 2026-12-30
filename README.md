# SC2 Vibe — 星际争霸 II 地图/单位生成 + 运行时编辑器

用自然语言 brief 生成可玩的 SC2 地图/单位/技能，并以「两次进图 + Bank 断言」
作为运行时验收；同时提供 MCP 插件和 Strata 风格的本地交互式可视化编辑器。

- **自然语言 → 地图**：塔防、酒馆战棋、单一兵种、合作指挥官、自定义单位/技能。
- **运行时优先**：不是只看 XML，必须真机连续两次进图并通过 Bank 断言。
- **可视化编辑器**：`python analysis/sc2_editor.py visual-editor`，浏览器里改地形/放单位/撤销/验收。
- **MPQ 安全写入**：保留既有块偏移、HET/BET、块后 MD5；原图不被覆盖。

> 项目仍在快速迭代；Windows + StarCraft II 本地安装是运行时验收的前提。
> 第三方同类项目的拆解只作为设计参考，未复制其代码或资产。

## 开箱即用（ZCode 插件）

在项目根执行一条命令：

```bash
python install.py --apply
```

安装器会冒烟两个 MCP server、写入用户级 `~/.zcode/cli/config.json`（写前备份、
临时文件回读后原子替换）、把 `sc2-vibe-editor` / `sc2-atmosphere-editor` 两个技能
junction 到 `~/.zcode/skills/`。重启 ZCode 后即可用 `sc2_vibe_*` 与
`sc2_atmosphere_*` 工具。先预览不写文件用 `python install.py`，
只做冒烟用 `python install.py --check`。

完整前置、第一次对话、验收口径、卸载与排错见 [QUICKSTART.md](QUICKSTART.md)。
可视化编辑器启动方式和功能见 [references/visual-editor-v1-2026-12-25.md](references/visual-editor-v1-2026-12-25.md)。

---

## 一、先看这个：三条硬规则（踩过的坑，别重犯）

1. **块偏移绝对不能移动。**
   自研 MPQ 写入器只要重排块布局，游戏就拒绝加载（"无法打开地图"/崩溃）。
   即使 36 个块内容逐一相同、flags / attributes / HET / hash table / 块后 MD5
   全部校验通过，**原样重建也崩**。
   可用路径只有：原位写入 → 块区末尾扩容（`MPQInPlace.grow_tail`）→ 表区整体后移。

2. **块后 16B MD5 的判据不是只有 `flags & 0x01000000 & 0x200`。**
   正确做法：看块后 16B 是否等于 `md5(压缩块字节)`，或下一块是否恰好从 `块尾+16` 开始。
   本机 `t3Terrain.xml`（flags `0x84000200`，SECTOR_CRC 非 SINGLE_UNIT）就带这个 MD5，
   **游戏流式读它时会校验**；漏更新会报 `e_fileCorrupt / HandleMD5BlockError`。
   另外 `0x04000000` 的块扇区表必须是 `n+2` 项、最后两项相等（空 CRC 扇区槽），
   少了这个槽游戏同样拒绝加载。

3. **判据必须用游戏运行时，不能用编辑器开图或静态校验。**
   用 `analysis/gui/ab_probe.py`：只认 class `StarCraft II` 的**客户区**，
   无窗口判崩溃；必须 `kill_game()` 等进程真退出 + `probe(tries=2)` 复测，
   否则会出假阴性/假阳性（历史上"1 KB 代码墙"就是这么误判出来的）。

---

## 二、环境要求

| 项 | 说明 |
|---|---|
| 系统 | Windows（依赖 Win32 API 做窗口探测/截图） |
| 游戏 | `I:\StarCraft II`（当前版本 B98370 / 5.0.15） |
| 编辑器 | `I:\StarCraft II\Support64\SC2Editor_x64.exe`，国服必须加 `-uid s2_cn` |
| Python | 3.13（本机 `C:\Users\cuddl\AppData\Local\Programs\Python\Python313`） |
| 依赖 | `Pillow`、`mpyq`（`pip install pillow mpyq`）；`PyCASC` 可选，在 `.venv-casc` 里 |

### 路径要先改（重要）

代码里硬编码了本机路径（游戏目录、项目目录、用户目录、ffmpeg），换电脑后跑一次：

```bash
# 在解压后的项目根目录执行
python fix_paths.py --game "D:\StarCraft II" --proj "D:\projects\sc2"
# 用户目录默认取当前用户；要指定就加 --user "C:\Users\you"
```

它会自动改 `analysis/*.py` 与 `analysis/gui/*.py` 里所有硬编码路径。
改完还需手动检查 `analysis/gui/inplace_patch.py` 第 9 行：若仍有
`Python312\Lib\site-packages` 的 `sys.path.insert`，直接删掉
（用 `pip install pillow mpyq` 装好即可）。

另外 `analysis/gui/ab_probe.py` 需要 ffmpeg 截屏，路径是
`C:/Users/<你>/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/...`，
没装 ffmpeg 就 `winget install Gyan.FFmpeg`，或改 `ffmpeg()` 函数里的 glob 路径。

---

## 三、目录导览

```
PROJECT_STATE.md          ★ 状态载体，按日期追加章节，先读最后几节
QUICKSTART.md             一键安装 / 第一次对话 / 验收 / 卸载
install.py                ★ 一键安装器（默认 dry-run；--apply 写入）
analysis/
  editor_agent.py         ★ 主工具：MPQ 读写 + CLI（46 个子命令）
  sc2_editor.py           ★ agent 统一入口（new/terrain-set/verify/...）
  atmosphere.py           ★ 视觉氛围核心（地形外观/大厅缩略图/元数据）
  vibe_editor.py          ★ 氛围编程主编排（brief -> plan -> apply -> verify -> iterate）
  tavern_editor.py        ★ 酒馆战棋模板（商店/棋盘/自动战斗/Bank）
  single_unit_editor.py   ★ 单一兵种模板（选兵种/产兵/核心对抗）
  galaxy_lint.py          ★ Galaxy 脚本静态检查（含原生 API 白名单）
  mapscript_generator.py  脚本生成
  data/
    ntve_native_api.json  2089 个原生函数签名（权威表）
    ntve_preset_api.json  2994 个预设值
    galaxy_natives.txt    2512 个可调用符号（从官方样本提取，防版本漂移误报）
  gewiki_corpus/          文档语料
  recipe_cards/           配方卡
  stormlib/               StormLib 尝试（已放弃该路线，仅留档）
  gui/
    ab_probe.py           ★ 游戏判据工具（进图/崩溃/无法打开地图）
    inplace_patch.py      ★ MPQInPlace：原位写入 + grow_tail + relocate_block
    ...其他 120 个一次性实验脚本（可当参考，不必全跑）
plugins/sc2-vibe/         ★ 氛围编程主插件（MCP server + skill）
  server.py               plan/apply/verify/iterate/run
plugins/sc2-atmosphere/   视觉氛围子插件（MCP server + presets + skill）
  server.py               info/apply/minimap/verify/capabilities
  presets.json            char-wide / char-detail / rust / clean / wreck / rocky
.zcode/skills/sc2-vibe-editor/       ★ 氛围编程主技能（项目级加载）
.zcode/skills/sc2-atmosphere-editor/ 视觉氛围技能
build/ab/
  *.galaxy                骨架源与历史实验脚本
  base5.SC2Map            基线图（暴雪原生 36 块容器）
  atmo_demo.SC2Map        氛围插件验收图（uv 24 + 缩略图 + 元数据）
  vibe_wave.SC2Map        氛围编程验收图（波次防守骨架 + Bank 推进）
mod/runtime_acceptance/
  AutobattlerSkeleton.SC2Map  ★ 当前最终交付（战棋骨架，11,701 B 脚本）
  AgentEditorFinal.SC2Map     主线 A 的旧交付
  ...（共 95 张验收图，全打包）
.workbuddy-ai/
  skills/sc2-autobattler/ 战棋模板 skill（核心知识 + 骨架脚本）
  memory/                 项目长期记忆 + 每日工作日志
```

---

## 四、现状（截至 2026-12-07 深夜）

### 已完成

- **「1 KB 代码墙」证伪**：历史判定全是假阴性，真正原因是块偏移被移动。
- **修复 `replace`**：`MPQInPlace.grow_tail(needed)` 在 HET 表前插入空间、
  表区整体后移，保住所有既有块偏移。
- **战棋骨架进图**：`AutobattlerSkeleton.SC2Map`（脚本 11,701 B）两次独立进图，
  运行时 Bank 回写 `round=1 gold=6 tier=1 cards=1` —— 事件总线、回合循环、
  商店经济、卡牌池初始化全部真正执行。
- 回归测试 137/137 通过（`python -m unittest analysis.test_editor_agent`）。

### 遗留 / 下一步

1. ~~增删文件仍不可用~~ **2026-12-17 已走通**：`add-file` 改为"新块追加到块区末尾 +
   表内插入"，`delete-file` 改为哈希表打删除标记；既有块偏移一律不动。
   游戏实测均能进图。关键约束：**HET 必须原样保留**（改写会让游戏"无法打开地图"），
   新名字只进经典哈希表。详见 `PROJECT_STATE.md` 最后一节。
2. `(attributes)` 里的 MD5 与 `md5(解压内容)` 36/36 全不符（SC2 用别的算法），
   游戏不校验，暂不处理；`_sync_attributes` 会改写其中几个。
3. `replace` 对 6.7 MB 成员报 `BET 字段超宽`。
4. 主线 B：本地自定义 GameData **2026-12-22 已走通**（v1.32）：
   `-run` 不合并地图内 GameData，但 `-testmod` 指向未打包的
   `Mods/AgentVibe_<map>.SC2Components` 时，UnitData/AbilData 会真正进入数据链；
   已在单兵地图两轮验收 `unitBaseLife=120`。大厅的本地未发布图入口仍被
   2023+ 客户端关闭；多人/大厅发布只剩 Arcade 这一外部路径。
5. Battle.net 实际发布（唯一外部依赖）。
6. 回归测试当前是 **171/171**（2026-12-25：在 v1.51 基础上新增 MPQ HET/BET 精确重建、
   Galaxy 静态编译预检、apply dry-run/备份/回滚、custom_unit 自定义资产 recipe、
   map-preview；另含 custom_unit missile 弹道 + 持续伤害 + 每技能独立音效、brief 自动设计四技能、全属性升级、增益类 Behavior、多技能九类效果、
   自然语言具名单位/自然升级句、合作指挥官 UserData 数据驱动成长、全屏指挥官选择、`-testmod` 目录加载、`unitBaseLife` 与自定义技能断言；
   含 t3Terrain 多扇区 CRC/块后 MD5、terrain-set no-op/拒绝 dim、氛围插件 8 条）。
7. **写入语义（2026-12-20 用户确认采用 B）**：`add-file`/`delete-file` 是容器层能力
   （偏移不动、两次已进图、脚本/Bank 执行）；游戏可见的“新内容”只能走
   `replace`（同索引换内容），纯新名字不保证游戏读取。
8. **地形写入（2026-12-20）**：`sc2_editor terrain-set` 支持 `tileSet`、纹理/纹理集名字、
   `uvtiling`，输出只改目标行（no-op 时逐字节相同），两次进图已验收；
   `dim/offset/scale` 与高度图/纹理掩码等二进制仍只读（未做重采样）。

---

## 五、快速验证（3 步）

```bash
cd <项目根目录>

# 1) 静态检查
python -m analysis.editor_agent --help

# 2) 用基线图 + 骨架脚本重建一张图（应走 grow_tail，且只有 blk[23] 偏移变化）
python -m analysis.editor_agent replace build/ab/base5.SC2Map MapScript.galaxy \
    build/ab/flat2.galaxy build/ab/check.SC2Map

# 3) 进游戏判定（会启动 SC2、等待、截图、自动判"已进图/无法打开地图/崩溃"）
python -c "import sys; sys.argv=['x']; from analysis.gui.ab_probe import run, metrics; \
im,p = run('build/ab/check.SC2Map', 35); print('OK' if im else 'CRASH', metrics(im) if im else '')"
```

看到 `已进图` 且 Bank 文件 `C:\Users\<你>\Documents\StarCraft II\Banks\AutobattlerSmoke.SC2Bank`
里有 `round/gold/tier/cards` 就说明环境完全通了。

---

## 六、常用命令速查

```bash
# 列出地图成员
python -m analysis.editor_agent list build/ab/base5.SC2Map

# 读出成员
python -m analysis.editor_agent read build/ab/base5.SC2Map MapScript.galaxy

# 替换成员（自动选：原位 → 末尾扩容）
python -m analysis.editor_agent replace <in.SC2Map> <成员> <新内容文件> <out.SC2Map>

# 检查结构
python -m analysis.editor_agent inspect <map.SC2Map>

# Galaxy 脚本 lint（含原生函数白名单）
python -m analysis.galaxy_lint build/ab/flat2.galaxy

# 诊断：强制走重建分支（已知会崩，仅用于复现问题）
SC2_FORCE_REBUILD=1 python -m analysis.editor_agent replace ...
```

### 运行时验收（agent 统一入口）

```bash
python -m analysis.sc2_editor capabilities
python -m analysis.sc2_editor bank   AutobattlerProbe
python -m analysis.sc2_editor run    <map> --bank AutobattlerProbe
python -m analysis.sc2_editor probe  <map> <new.galaxy> --bank AutobattlerSmoke
python -m analysis.sc2_editor verify <map> --script <loop.galaxy> --tries 2 --bank AutobattlerSmoke

# 建图 / 地形概况 / 地形写入 / 资源入库
python -m analysis.sc2_editor new --template base5 --out <new.SC2Map> \
  --name "My Map" --author Agent --players 2
python -m analysis.sc2_editor terrain-info <map>
python -m analysis.sc2_editor terrain-set <map> <out> \
  [--tile-set Char] [--texture 0=CharDirtLight] [--uv-tiling "12 12 0 0"]
python -m analysis.sc2_editor import-asset <map> <file> <out> --preload Terrain:x
```

判据：`verify` 连跑 N 次，每次都 `verdict="已进图"`（不是 black/colors 二选一；
失败条件是 black>0.85 **且** colors<80），Bank 的 mtime 更新。
Battle.net 在线时 `--wait` 用默认 45s（先起客户端壳）。
PrintWindow 返回纯黑时会自动 Alt 解锁前台 + 桌面裁剪（见 `capabilities` 的 capture 说明）。

### 氛围编程主插件（MCP）

`plugins/sc2-vibe/` 是主入口：用户用自然语言描述想要的一张大厅/街机图，agent 生成计划、
安全写入、两次进图 + Bank 验收，再按自然语言反馈迭代。

```text
brief -> sc2_vibe_plan -> sc2_vibe_apply -> sc2_vibe_verify -> sc2_vibe_iterate
```

已验收的真实塔防 demo（`build/ab/vibe_td.SC2Map`，2026-12-21）：

```text
brief:  单人星际塔防 / Char / 4 波 / 3 座防御塔 / 20 点生命 / 每 6 秒一波 / 敌人小狗
apply:  new:base5 + mapscript:tower_defense + atmosphere:char-detail
verify: 两次已进图，passed=true
bank:   VibeTowerDefense：wave=4, kills=10, spawned=10, resolved=10,
        lives=20, leaks=0, status=1（胜利）
```

带成长/经济/建造的塔防 demo（`build/ab/vibe_td_build.SC2Map`）：

```text
brief:  4 波 / 3 塔 / 20 生命 / 每 6 秒一波 / hp成长 5 / 击杀奖励 25 / 第 3 波自动补塔
verify: 两次已进图，passed=true
bank:   VibeTowerDefense：wave=4, kills=10, towers=4, nextPad=4,
        ehp=50, minerals=650, lives=20, leaks=0, status=1（胜利）
        650 = 500 起始 + 10*25 击杀奖励 - 100 建塔
```

击杀/漏怪飘字（`build/ab/vibe_td_texttags.SC2Map`）：两次已进图，
Bank `textTags=7`（击杀 +25 飘字），截图 `probe_vibe_td_texttags.png`。

三塔型 + HUD + 升级/卖塔 demo（2026-12-21）：

```text
build/ab/vibe_td_types.SC2Map
brief:  4 波 / 3 塔 / 三种塔（PhotonCannon + SpineCrawler + PlanetaryFortress）
verify: 两次已进图，passed=true
bank:   typeMask=7, kills=10, spawned=10, resolved=10, towers=3, levels=3,
        lives=20, leaks=0, status=1（胜利）
截图:   analysis/gui/probe_vibe_td_types_12s.png
        左上 Board HUD（Wave/Lives/Minerals/Kills/Towers），
        右上对话框 5 个按钮：3 种建造 + Upgrade Last + Sell Last

build/ab/vibe_td_upgrade.SC2Map
brief:  4 波 / 3 塔 / 第 2 波自动升级 / 第 3 波自动卖塔
verify: 两次已进图，passed=true
bank:   upgrades=1, sold=1, towers=2, levels=2, minerals=675,
        lives=18, leaks=2, status=1（胜利）

build/ab/vibe_td_diff_easy.SC2Map（游戏内三档难度）
brief:  4 波 / 3 塔 / 三种塔 / 简单难度 / hp成长 10
verify: 两次已进图，passed=true
bank:   difficulty=1, hpGrowth=5, enemyScale=1, startMinerals=700,
        diffPicked=1, kills=10, typeMask=7, minerals=950, status=1
截图:   analysis/gui/probe_vibe_td_diff_easy_9s.png（Easy/Normal/Hard 对话框）
```

计数骨架 demo（`build/ab/vibe_wave.SC2Map`）：

```text
brief:  2 人合作防守 / Char / 10 波 / 每波 100 矿 / 夜晚 / 标题 Vibe Wave Defense
apply:  new:base5 + mapscript:wave_defense + atmosphere:char-detail
verify: 两次已进图（black 0.2317/0.2372, colors 267/253）
bank:   VibeWaveDefense：wave=7, kills=28, enemies=28, minerals=700, tick=37
MCP:    sc2_vibe_verify 再跑两次同样通过（0.2373/261 + 第二次已进图）
```

酒馆战棋 demo（`build/ab/vibe_tavern_244.SC2Map`，2026-12-22，v1.20.0）：

```text
brief:  星际酒馆 / 10 回合 / 100 点生命 / 自动玩 / 标题 Vibe Tavern 244
apply:  new:base5 + mapscript:tavern + atmosphere:char-detail
verify: 两次已进图，passed=true
bank:   VibeTavern：round=9, board=7, boardUnits=28, bought=11, triples=1,
        goldenPct=10, attachments=3, cardUpgrades=1,
        upgradeOffers=3, upgradePicks=9, upgradeLast=1, bonusHp=30, bonusGold=0,
        textTags=9, leaderboardRows=7, leaderboardTop=1, tasksDone=3,
        hero=1, heroPicked=1, opponentChanges=8,
        aiDefeated=7, aiAliveCount=0, aiHealth=[0,0,0,0,0,0,0],
        tribeSummons=17, placement=1, bonds=2, combats=9,
        health=100, gold=16, gas=16, gasSpent=1, tier=2, wins=9, losses=0,
        status=1（最后存活）
截图:   analysis/gui/probe_vibe_tavern_244.png（7 个 AI 血量 + 7 格棋盘 +
        HUD 第 31 行 Upgrade + 244 卡池下的三连/战报）
```

这是**单人对 7 个 AI 的酒馆战棋骨架**：商店、买/卖/刷新、升酒馆、7 格棋盘、
**244 个卡池条目**（原图星级分布 21/31/42/46/41/43 + 20 特殊；
一张卡最多 3 种单位 × 数量）、自动战斗、100 生命、
同卡三连（同名同星；金色 +10% 生命/每张金卡叠加、卖出双倍返还）、
开局七选一英雄（Raynor/Kerrigan/Artanis/Swann/Zagara/Vorazun/Alarak）
与 Terran/Swarm/Protoss 三族 2/4 人口羁绊；晶体矿 + 瓦斯（升酒馆消耗 1 瓦斯）；
**挂件**（Reactor/TechLab/TechReactor）、**买 3/卖 3 任务**、
**三连给该卡永久 +10 HP（卡牌合并升级）**、
**每回合三选一升级池**（+10 HP / 每商店 +1 金 / +2 气 / +5 生命 / +3 金，
自动模式自动选）、**战报飘字**；
7 个 AI 有独立 100 血量/淘汰，玩家每轮换一个存活对手，AI 之间也有背景战损。
拆原图校正后的细节见 `references/arcade-teardown.md`。
还没有真正多人 PvP、动画/自定义音频资产；只有基础事件音效。
这些是继续对标“星际酒馆”的下一阶段。

单一兵种作战 5v5 + Boss 轮换 demo（`build/ab/vibe_single_unit_rotation.SC2Map`，2026-12-22，v1.19.0）：

```text
brief:  单一兵种作战 5v5 / 机枪 / 150 秒内 / 每 4 秒出兵 / 每 15 秒刷 Boss
apply:  new:base5 + mapscript:single_unit + atmosphere:char-detail
verify: 两次已进图，passed=true
bank:   VibeSingleUnit：choice=1, spawns=17, allySpawns=28, enemySpawns=25,
        kills=6, gas=49, gasEarned=74, winPoints=46, upgrades=4,
        captures=1, incomeLevel=2, defTowersA=0, defTowersB=0,
        towersLostB=4, towersPlayer=1, towersEnemy=0,
        bossesSpawned=4, bossKills=3, bossHp=221, bossWave=3, textTags=9,
        playerCoreHp=95, enemyCoreHp=0, status=1（胜利）
截图:   analysis/gui/probe_vibe_single_unit_rotation.png
```

这是**5v5 团队兵种对抗骨架**：MapInfo 10 个玩家槽，P1 玩家 + P2/P5/P6/P7 四个
AI 队友 vs P3/P4/P8/P9/P10 五个 AI 敌人；开局先选 5 模式之一并 Ban 3 个兵种，
再从剩余兵种选一个（本局不能换）、自动产兵、每 15 秒升级生命；三路 6 座团队占塔（矿/瓦斯收入）；
每队 4 座 PhotonCannon 防御塔保护核心（HUD 标 Artifact），
拆完防御塔才解除核心护盾；中立 Boss 每 `boss_seconds`（默认 150，测试用 15）刷一轮：
奇数轮中路 1 个（第一轮低级 +10，之后 1.5x HP 高级 +20），
偶数轮上下路 2 个低级（各 +10）；击杀 TextTag 飘字（+2/BOSS）；
晶体矿 + 瓦斯团队经济、击杀/占塔记胜利点，
45 分钟后按 10000 胜利点判胜（计划可覆盖秒数/点数）。
还没有真正 Battle.net 10 人匹配、观战。

单一兵种 5 模式 + BanPick demo（`build/ab/vibe_single_unit_modes.SC2Map`，2026-12-22，v1.22.0）：

```text
brief:  单一兵种作战 5v5 / 机枪 / 经济模式 / 150 秒内 / 每 4 秒出兵 /
        每 15 秒刷 Boss / Boss 血量 150
apply:  new:base5 + mapscript:single_unit + atmosphere:char-detail
verify: 两次已进图，passed=true
bank:   VibeSingleUnit：mode=3, modePicked=1, bans=3,
        banned2=1, banned4=1, banned5=1, choice=1, chosen=1,
        spawns=16, allySpawns=28, enemySpawns=25, kills=6,
        bossesSpawned=4, bossKills=3, bossWave=3, textTags=10,
        playerCoreHp=101/115, enemyCoreHp=0, status=1（胜利）
截图:   analysis/gui/probe_vibe_single_unit_modes.png
```

5 模式：标准（均衡）、闪击（玩家/队友/敌方出兵间隔减半）、经济（+300 起始矿，
每 15 秒额外 +2 瓦斯）、攻城（防御塔 500 HP）、Boss 狂潮（30 秒一轮、Boss HP 1.5x）。
模式选定后固定 Ban 3 个兵种，被禁按钮显示 `BANNED`；第 2/4 个游戏秒未操作会自动
按计划选模式和第一个未 Ban 兵种，所以运行时验收无需注入鼠标。

单一兵种神器能量 demo（`build/ab/vibe_single_unit_artifact.SC2Map`，2026-12-22，v1.23.0）：

```text
brief:  单一兵种作战 5v5 / 机枪 / 经济模式 / 150 秒内 / Boss 血量 150
verify: 两次已进图，passed=true
bank:   VibeSingleUnit：mode=3, modePicked=1, bans=3, choice=1,
        bossKills=3, artifactCasts=1, artifactBoosts=1/1, artifactBolts=0/0,
        artifactEnergy=0, artifactLast=2, textTags=11/13,
        playerCoreHp=76/288, enemyCoreHp=0, status=1（胜利）
截图:   analysis/gui/probe_vibe_single_unit_artifact.png（HUD 第 17 行 Artifact E0 C1）
```

Boss 击杀 +10/+20 神器能量（上限 100），HUD 第 17 行显示 `E<能量> C<施放次数>`；
主对话框底部 3 个 104 宽按钮各消耗 30：`Heal`（护盾解除后修核心 120）、
`Boost`（+1 产兵升级）、`Bolt`（打敌核心或防御塔 150）。
自动验收模式会在能量足够且战况合适时自动施放。

投降按钮（`build/ab/vibe_single_unit_surrender.SC2Map` /
`build/ab/vibe_tavern_surrender.SC2Map`，2026-12-22，v1.24.0）：

```text
brief:  单一兵种 / 酒馆，8 秒后自动投降
verify: 两次已进图，passed=true（surrender_only 分支）
bank:   VibeSingleUnit / VibeTavern：tick=8, surrendered=1, status=2
截图:   analysis/gui/probe_vibe_single_unit_surrender.png
        analysis/gui/probe_vibe_tavern_surrender.png
```

单一兵种在 `Upgrade - 100` 右侧、酒馆在 `Attach` 右侧各一个 104 宽 `Give Up` 按钮；
点击先弹 `Surrender?` 的 `Yes/No` 确认框，确认后才写 `surrendered=1/status=2`
并 `GameOver defeat`。计划里 `surrender_after=N` 会在第 N 秒直接自动投降
（跳过确认框），专供两轮运行时验收，普通计划默认 0。

单一兵种击杀排行榜（`build/ab/vibe_single_unit_leaderboard.SC2Map`，2026-12-22，v1.25.0）：

```text
brief:  单一兵种 5v5 / 经济模式 / 150 秒内 / Boss 血量 150
verify: 两次已进图，passed=true
bank:   VibeSingleUnit：leaderboardRows=10, leaderboardTop=1, kills=6/7,
        bossSpawnX=64, bossSpawnY=64/52, bossKills=3,
        textTags=11/12, playerCoreHp=115/454, enemyCoreHp=0, status=1（胜利）
截图:   analysis/gui/probe_vibe_single_unit_leaderboard.png
```

Boss HP 每轮 +10%，刷新 x 在 52/64/76 之间按占塔差偏移（52=偏 A、76=偏 B、64=均势）；
这两项写进 Bank `bossSpawnX/bossSpawnY`，HUD 第 16 行仍显示 W/HP 或倒计时。

右上角第二个 Board（2x11）表头 `Player/Kills`，10 行按每玩家击杀降序；
击杀归属用 `EventUnitDamageSourcePlayer()` 记到 `gv_killsByOwner[1..10]`，
Boss 击杀也计入；A1..A5/B1..B5 是队伍标签，Bank 记 `leaderboardRows/leaderboardTop`。

基础事件音效（2026-12-22，v1.27.0）：

```text
single: build/ab/vibe_single_unit_leaderboard.SC2Map 两次已进图，passed=true
tavern: build/ab/vibe_tavern_sound.SC2Map 两次已进图，passed=true
tower:  build/ab/vibe_td_sound.SC2Map 两次已进图，passed=true
sound:  UI_Pickup_Equipment（模式/英雄）、UI_Pickup_Equipment（Boss/胜利/塔防击杀）、
        UI_BnetError（失败/投降/漏怪）、Alert_TerranCalldownLaunch（神器施放）
```

用 `SoundPlayForPlayer` + 现成 `SoundLink`，不引入自定义音频资产；
音效无法用 Bank 证明，只验证脚本编译通过、两轮实机运行不报错。

自定义 UnitData 管线（`build/ab/vibe_single_unit_unitdata_runtime.SC2Map`，2026-12-22，v1.32.0，
本地运行时已证明 `unitBaseLife=120`）：

```text
brief:  单一兵种 5v5 / 机枪 / UnitData 生命改成 120 / 经济模式 / 120 秒内
apply:  new:base5 + mapscript:single_unit + atmosphere:char-detail
        + gamedata:4 + gamedata_mod:13
struct: UnitData.xml 的 CUnit Marine LifeMax/LifeStart=120；
        Base.SC2Data\GameData.xml 登记 GameData/UnitData.xml；
        validation.unit_data=ok, gamedata_operations=4；
        Mods/AgentVibe_<map>.SC2Components 同内容
verify: 两次已进图，passed=true；unitBaseLife=120, artifactCasts=1,
        leaderboardRows=10
```

实现方式：`plan.gamedata.operations` 走 `AgentMapEditor.apply_plan` 的
`xml_set/add`，在 atmosphere 之后追加 `gamedata` 阶段，块偏移保持不变；
随后用 `mod/runtime_mod/AgentVibeBase.SC2Mod` 生成一份运行时 mod，把成员
解包到 `Mods/AgentVibe_<map>.SC2Components`。本地 `-run` 仍不合并地图内
GameData，但 `verify_plan` 会自动设置 `SC2_TEST_MOD`，由客户端 `-testmod`
加载该目录，所以 120 生命现在是**运行时证明**，不再是结构验收。
Arcade/Battle.net 发布继续使用地图内 GameData；两条产物内容一致。
brief 里显式出现 `UnitData`/`单位数据` 时，`sc2_vibe_plan` 才会生成该覆盖；
MCP `sc2_vibe_plan`/`sc2_vibe_run` 也接受可选 `gamedata` 对象直接注入。

自定义单位/技能（`custom_unit`，2026-12-24，v1.50.0 十类技能 + 弹道视觉 + 每技能音效 + 全属性升级 + 自然语言 brief 全覆盖）：

```text
brief:  设计一个自定义单位：雷兽身上挂载虚空舰，生命 1500，
        技能是 Prism Beam，造成 80 伤害，射程 9，冷却 5 秒，
        施放时播放自定义音效
apply:  mapscript:custom_unit + gamedata:6 + gamedata_mod:15
data:   AgentVoidBeast(parent=Ultralisk, LifeMax=1500)
        AgentVoidBeastPrismBeam(CAbilEffectTarget) + EffectSet/Damage 80
        CActorUnit(Model=Ultralisk) + CButton
        AgentVoidBeastMount(CActorModel parent=ModelAddition, Model=VoidRay)
        AgentVoidBeastCast(CSound) + Assets\Sounds\AgentVoidBeastCast.wav
mount:  真 ActorData 第二层模型：Host Subject=_Unit +
        HostSiteOps SOpAttachOverhead + UnitBirth.AgentVoidBeast
ui:     UnitSelect 选中雷兽；CardLayouts 首页含技能按钮（Q/W/E/R）
        + 通用 Move/Stop/Attack/Hold/Patrol；Board 2x12 显示单位/技能组/
        施放数/目标 HP/自疗/召唤数/冷却
verify: 两次已进图，passed=true（spawned=1, casts=9,
        targetHp 20000→19303, unitLife=1500, soundCalls=9）
        `build/ab/vibe_custom_final_verify3.json`
```

**多技能十类效果**（v1.48.0）：spec 可用 `skills: [...]` 一次给 1–4 个技能：

| type | 生成的 Effect | 真机验证方式 |
|---|---|---|
| damage | `CEffectSet + CEffectDamage`（单体） | targetHp 下降 |
| aoe | `CEffectEnumArea(ImpactLocation=TargetUnit) + CEffectDamage` | 目标掉血 + 半径 3 内多单位 |
| summon | `CEffectCreateUnit(WhichLocation=TargetUnit, SpawnUnit, SpawnRange)` | Bank `summoned` 增长（单位创建事件） |
| heal | `CEffectModifyUnit(VitalArray Life Change, ImpactUnit=Source)` | 英雄 60% 开局，Bank `healGain` 增长 |
| slow | `BehaviorData: CBehaviorBuff(MoveSpeedMultiplier=0.5)` + `CEffectApplyBehavior` | Bank `slowed=1`（`UnitBehaviorCount` 采样） |
| stun | `BehaviorData: CBehaviorBuff(StateFlags Stun)` + `CEffectApplyBehavior` | Bank `stunned=1`（`UnitBehaviorCount` 采样） |
| shield | `CBehaviorBuff(VitalMaxArray Shields + AffectCurrent)`，`WhichUnit=Caster` | Bank `shielded=1` + `shields/shieldsMax` |
| haste | `CBehaviorBuff(AttackSpeedMultiplier=1.5)`，`WhichUnit=Caster` | Bank `hasted=1`（`UnitBehaviorCount` 采样） |
| lifesteal | `CBehaviorBuff(VitalDamageLeechArray Life, Spell 0.3)` | Bank `leeched=1` + 英雄 60% 开局后 `healGain` 增长 |
| dot | `CBehaviorBuff(Period=1 + PeriodicEffect)` → `CEffectDamage` | Bank `dotted=1`、`dotTicks` 增长，目标 HP 每秒下降 |

示例（四技能雷兽 + 虚空舰挂载）：

```json
{"id": "AgentKitBeast", "parent": "Ultralisk", "model": "Ultralisk",
 "life": 1800, "attach_model": "VoidRay", "mount_mode": "actor",
 "skills": [
   {"id": "AgentKitBeam", "name": "Prism Beam", "type": "damage", "damage": 80, "cooldown": 4},
   {"id": "AgentKitNova", "name": "Void Nova", "type": "aoe", "damage": 60, "radius": 3, "cooldown": 6},
   {"id": "AgentKitDrop", "name": "Void Drop", "type": "summon",
    "summon_unit": "VoidRay", "spawn_count": 2, "cooldown": 8},
   {"id": "AgentKitMend", "name": "Nano Mend", "type": "heal", "heal": 300, "cooldown": 5}
 ]}
```

两轮真机 `build/ab/custom_kit_verify2.out` passed：casts 54、skill0..3Casts
18/13/8/15、summoned 8、healGain 720、targetHp 14557、skillCount 4；
截图 `analysis/gui/probe_custom_kit.png` 可见 Board 技能组、召唤出的虚空舰
和命令卡四按钮。控制单位（damage/slow/stun/heal）两轮
`build/ab/custom_ctrl_verify.out` passed：casts 56、slowed 1、stunned 1、
healGain 720、targetHp 19251；截图
`analysis/gui/probe_custom_ctrl.png` 可见 Board 的 Gravity Snare/Void Stun
与 Control 1/1。升级单位（damage + `upgrade`）两轮
`build/ab/custom_upgrade_verify.out` passed：upgraded 1、postUpgradeDamage
31092、targetHp 8006；截图 `analysis/gui/probe_custom_upgrade.png` 可见
中央 `SYSTEM UPGRADE - Overcharge Matrix +900 DMG` 与 Board `Upgrade 1 +1099`。

**技能升级**（v1.46.0）：spec 可加 `upgrade`（`id/name/damage_bonus/cooldown_delta/life_bonus/armor_bonus/at_seconds`）：

```json
{"id": "AgentUpgradeBeast", "parent": "Ultralisk", "model": "Ultralisk",
 "skills": [{"id": "AgentUpgradeBeam", "name": "Prism Beam",
             "type": "damage", "damage": 100, "cooldown": 1}],
 "upgrade": {"id": "AgentUpgradeBeastUpgrade", "name": "Overcharge Matrix",
             "damage_bonus": 900, "at_seconds": 20}}
```

生成 `UpgradeData.xml` 的 `CUpgrade`：每个 damage/aoe 技能写
`<EffectArray Reference="Effect,<skill>Damage,Amount" Value="900"/>`；`cooldown_delta`
写 `<EffectArray Operation="Subtract" Reference="Abil,<skill>,Cost[0].Cooldown.TimeUse"
Value="N"/>`；`life_bonus` 写 `Unit,<unit>,LifeMax`；`armor_bonus` 写
`Unit,<unit>,LifeArmorLevel`。脚本到 `at_seconds` 调
`TechTreeUpgradeAddLevel(player, upgrade, 1)`，伤害 100→1000、冷却 5→2 秒、
生命上限 1800→2300 均已验（护甲只做结构断言，Bank 没有护甲属性可读）。
UI 是 6 秒中央弹窗 + `UPGRADE ONLINE` TextTag + Board 第 14 行
`Upgrade 1 +<升级后累计伤害>`、第 16 行 `UpgStats <生命上限>/<升级后冷却>`；
Bank 增加 `upgraded/upgradeTick/hpAtUpgrade/postUpgradeDamage/
lifeMaxBefore/lifeMaxAfter/cooldownBefore/cooldownAfter`。有 upgrade 时
gamedata 操作数 +1（与 slow/stun 同用时 8 份 XML）。全属性升级两轮
`build/ab/custom_stats_verify.out` passed：lifeMax 1800→2300、cooldown 4→1、
postUpgradeDamage 2396；截图 `analysis/gui/probe_custom_stats.png` 可见
`SYSTEM UPGRADE - War Frame +100 DMG -3s CD +500 HP +2 ARM` 与
`UpgStats 2300/…`。

**增益类技能**（v1.45.0）：`shield`（护盾，`shield` 字段，默认 200）、
`haste`（攻速，`multiplier` 默认 1.5）、`lifesteal`（吸血，Spell 伤害
30% 转生命）。三者都是自身增益：`CAbilEffectInstant` +
`CEffectApplyBehavior(WhichUnit=Caster)`，BehaviorData 分别用
`VitalMaxArray Shields`、`AttackSpeedMultiplier`、`VitalDamageLeechArray
Life`；脚本 1 秒采样英雄护盾/`UnitBehaviorCount`，Board 2x16 第 15 行
`Buffs` 显示 `shielded/hasted/leeched`、第 16 行 `UpgStats` 显示升级后
生命上限/冷却。吸血会把英雄压到 60% 生命开局，
以 `healGain` 证明真的把伤害转成了生命。两轮
`build/ab/custom_buff_verify.out` passed：shielded 1、hasted 1、leeched 1、
healGain 536、unitLife 1616（起始 1080）、shields 300；截图
`analysis/gui/probe_custom_buff.png` 可见 Board Buffs 1/1/1 与
300/300 护盾条。

**持续伤害 + 每技能独立音效**（v1.48.0）：`dot` 走 `CBehaviorBuff` 的
`Period=1` + `PeriodicEffect`，每秒结算一次 `CEffectDamage`，`duration` 控制
总时长；脚本用 `UnitBehaviorCount(target, buff)` 采样，Bank `dotted/dotTicks`
增长，目标 HP 每秒下降。每个技能可带自己的 `sound`（`sound: true` 或
`{"id","file"}`）：`SoundData.xml` 里会生成多个 `CSound`，每个 WAV 写进
运行时 mod，脚本用 `gv_skillSound[4]` 按技能播放，Bank
`skill0..3Sound` 分别计数。两轮 `build/ab/custom_dot_verify.out` passed：
dotted 1、dotTicks 69、targetHp 17303、skill0Sound 8、skill1Sound 10；
截图 `analysis/gui/probe_custom_dot.png` 可见 Board Control 0/0/1 与
300/300 护盾。**坑**：脚本原先用 `gv_skillType[i] >= 6` 判断自身增益，
dot 的 type=9 被误当成自身技能，下了无目标命令导致技能永不进冷却；
改成 `6..8` 显式范围后才正常。

**弹道视觉**（v1.49.0）：skill 加 `visual: "missile"` 后，damage/aoe/dot
的 Effect 改为 `CEffectLaunchMissile`（`AmmoUnit=CycloneMissile`、
`Movers=CycloneMissileLeft`），`ImpactEffect` 分别接伤害/范围搜索/DoT
施加；脚本把 Ammo 单位单独计入 Bank `missiles`，不再污染 `summoned`。
brief 里写“导弹/飞弹/弹道/投射物”会自动给伤害类技能加。两轮
`build/ab/custom_missile_verify.out` passed：missiles 15、casts 15、
targetHp 18522；截图 `analysis/gui/probe_custom_missile.png` 的
`Summoned 0/3` 即弹体计数（截图时刻弹体已命中，未捕到飞行帧）。

**自然语言覆盖**（v1.50.0）：修了两类“用户会这么说、但解析不到”的句子。
一是具名单位——brief 没写“单位”二字时，`来一个雷兽`、`给我设计一个不朽者`、
`来个飞蛇` 也直接生成单位；判定要求“创建动词 + 具体单位名”相邻，避免把
“做一个单一兵种，机枪”或塔防 brief 抢成 custom_unit。二是自然升级句——
`20 秒后伤害增加 200`、`冷却减少 2 秒`、`生命增加 500` 不需要写“升级/精通”
也会生成 CUpgrade；技能意图按逗号/分号切从句，升级从句不再污染技能识别。
富 brief 两轮 `build/ab/custom_rich_verify.json` passed：雷兽挂虚空舰、
导弹 damage+aoe、减速、20 秒 +200 伤害、三个技能各自音效，Bank
`skillCount 3 / missiles 30 / slowed 1 / skill0..2Sound 15 / upgraded 1 /
postUpgradeDamage 6513`；截图 `analysis/gui/probe_custom_rich.png` 可见
三技能命令卡、Mount VoidRay、SYSTEM UPGRADE 与逐技能音效计数。

**brief 自动设计**（v1.47.0）：不传 `custom_unit` 对象时，直接从描述里按出现顺序
识别最多 4 个技能意图（damage/aoe/summon/heal/slow/stun/shield/haste/lifesteal），
排成 Q/W/E/R；`挂载/背着/驮着/驼着/头顶/身上 X` 会自动选 X 作为挂载模型。
例：“设计一个单位，雷兽，发射光束造成伤害，命中后爆炸，并减速敌人，还能眩晕”
→ damage/aoe/slow/stun 四技能。**坑**：多个技能冷却相同时，若都在同一 tick
自动施放，`c_orderQueueReplace` 会让后一个顶掉前一个；脚本现在把初始冷却设为
`gv_skillCd[i] = i` 秒错开。两轮 `build/ab/custom_design_verify.out` passed：
casts 59、targetHp 17623、slowed 1、stunned 1、skillCount 4；截图
`analysis/gui/probe_custom_design.png` 可见四技能命令卡与 Board Control 1/1。

自然语言会归一化成 `custom_unit` spec（id/parent/model/life/speed/attach_model/
mount_mode/skills/sound），再生成 UnitData、AbilData、EffectData、ButtonData、
ActorData（有音效再加 SoundData；有 slow/stun 再加 BehaviorData；有 upgrade 再加 UpgradeData）最多八份 XML；`施放时播放自定义音效` 会合成一段
WAV 并写进运行时 mod 的 `Assets\Sounds\`，脚本用 `SoundLink("AgentVoidBeastCast")`
播放。`custom_unit` 演示脚本按技能各自冷却自动施放、Board 显示 Casts/技能组/
Target HP/Unit HP/Healed/Summoned/Mount/Sound/Cooldowns/Control，Bank `VibeCustomUnit`
是验收通道；`soundCalls>=1` 且两轮无 ScriptError 说明自定义 SoundData 已被
`-testmod` 加载（未知声音 ID 会红字报错）。英雄开局 `UnitSelect` 选中，
`CardLayouts` 首页放自定义 `CButton`，技能带命名冷却
（`<skill>CD`）；1 秒采样 `UnitAbilityGetCooldown` 写入
`skill0CdMax..3`/`abilityCooldownMax`，证明命令卡执行与冷却都在真实运行时生效。
模型支持主模型替换；“雷兽身上再挂虚空舰”默认用 **真 ActorData 挂载**：
`CActorModel parent=ModelAddition` + `Host Subject="_Unit"` +
`HostSiteOps Ops="SOpAttachOverhead"` + `On Terms="UnitBirth.<unit>" Send="Create"`，
截图 `analysis/gui/probe_vibe_actor_mount.png` 与最终图都可见虚空舰叠在雷兽身上。
`mount_mode="rider"` 保留为回退（同位置生成并每 tick 跟随），不再作为默认。

实测坑：**点目标技能在本工程里会被静默拒绝**（`OrderTargetingPoint` 下令后
技能不进冷却、Bank cdMax=0）。AoE/召唤统一改成 **单位目标**
（`ImpactLocation/WhichLocation=TargetUnit` + `OrderTargetingUnit`）后立即生效；
自定义技能的参数顺序与目标类型是两套东西，别只改 XML 不改 Order。

合作任务/指挥官（`coop_commander`，2026-12-24，v1.51.0 数据驱动成长）：

```text
brief:  做一个合作任务，湮灭快车，Mengsk，普通难度
apply:  new:base5 + mapscript:coop_commander + dependency:coop_ui
        + atmosphere:char-detail + gamedata:6 + gamedata_mod:15
data:   3 套 caster：AgentCoopCasterMengsk / AgentCoopCasterStetmann /
        AgentCoopCasterTychus（parent=CoopGlobalCaster，Sight 1000）
        + 每套 4 个技能，共 12 个 CAbilEffectTarget / EffectData / CButton
        + Cost.Charge 2 充能 + 命名冷却（按技能 8..45s）
        + CardLayouts Row0 Col0/1/2/3（Q/W/E/R，每个指挥官一套）
flow:   全屏指挥官选择（3 tiles + 详情 + 内嵌难度 + DEPLOY，10 秒自动）
        -> 任务简报（主目标/奖励/Deploy，8 秒自动）
        -> 第 1 阶段拦截 2 辆 Moebius 火车（2 辆逃脱即失败）
        -> 第 2 阶段 Amon 核心暴露（HP 5000）+ 玩家/盟友推进队 + Hybrid Boss
        -> 核心归零胜利
ui:     全屏选择界面：DialogSetFullscreen + 全屏背景图 + 3 个 commander tile
        （头像/名称/按钮，选中态 "> X <"）+ 详情/技能组标签
        + 难度三按钮（Casual/Normal/Brutal）+ DEPLOY + 自动提示
        选择结果决定 caster 变体、顶栏技能组与宏观资源名/上限/回复
        原生 CoopUI 顶栏：UIContainer/FullscreenUpperContainer
        + Terran 模板（Mengsk/Tychus）或 Zerg 模板（Stetmann）
        + libNtve_gf_SetDialogItemCutscene + FourButtons + GoToBookmark LoopStart
        + libNtve_gf_SetDialogItemUnitGroup 绑定隐藏施法者
        + 按钮右下角充能数 + Board 2x20 + 底部 TRANSMISSION
kits:   Mengsk  — Q Artillery Strike(25/300) / W Zerg Calldown(50/Marine×5) /
                   E Nuclear Annihilation(80/1200) / R Bunker Drop(30/Bunker)
        Stetmann — Q Gary Orb(20/240) / W Mecha Drop(40/Zergling×5) /
                   E Gary Overcharge(70/900) / R Mecha Bunker(30/Bunker)
        Tychus  — Q Shredder Grenade(20/180) / W Outlaw Rally(40/Reaper×5) /
                   E Orbital Barrage(70/1000) / R Turret Drop(30/MissileTurret)
verify: Mengsk 两轮 `build/ab/coop_kits_verify3.out`：tick 80、2/2 火车、
        phase 2、bossSpawned 1、strikeCasts 5、mandateSpent 125、
        selectScreen/selectDismissed/kitSlots 全过，status 0（仍在进行）
        Stetmann 两轮 `build/ab/coop_kits_zerg_verify.out`（commander 2）
        Tychus 两轮 `build/ab/coop_kits_tychus_verify.out`（commander 3）
        截图：选择界面 `analysis/gui/probe_coop_kits.png`、
        `analysis/gui/probe_coop_kits_zerg_select.png`；
        实机顶栏 `analysis/gui/probe_coop_kits_tychus.png`
```

合作任务不是无尽波次：目标、阶段、简报、传讯和胜负条件都在脚本里，
不是只刷怪。默认三指挥官（Mengsk/Stetmann/Tychus）复用 base 单位，
但每个指挥官有独立的隐藏 caster、4 个技能（id/名称/图标/费用/冷却/充能/
伤害或召唤单位）和宏观资源（Imperial Mandate/Egonergy/Gear 的上限与回复）。
顶栏不再是自绘 Dialog，而是 **真实 CoopUI 命令面板**：地图依赖改为
`bnet:Co-op Mission/0.0/999,file:Mods/StarCoop/StarCoop.SC2Mod`
（先移除 Liberty 依赖，否则 StarCoop 数据合并会崩）；隐藏施法者
`AgentCoopCaster*` 必须继承 `CoopGlobalCaster`，否则会混进 Row1 标准按钮；
`FullscreenUpperContainer` 在 base5 可用（`GlobalCastingPanel` 不存在）。
顶栏模板按指挥官种族分支：Mengsk/Tychus 用 Terran 三件套，Stetmann 用
`ZergCasterPanelTemplate`/`ZergGlobalCommandPanelTemplate` +
`UI_ZergCastingPanel` 过场；三个指挥官分支都已两轮真机通过。
顶栏固定 **4 个 Row0 槽位**，每个技能带 `Cost.Charge` 2 格 + 命名冷却，
按钮右下角显示剩余充能；第 4 槽按指挥官投 Bunker/Mecha Bunker/MissileTurret
（`CEffectCreateUnit`）。选择界面、caster、顶栏、资源全部由选择结果驱动；
Bank 里 `selectScreen/selectDismissed/kitSlots/kitProbe` 用来证明全屏选择
确实建立、关闭并初始化了技能组。

**数据驱动成长**（v1.51.0）：brief 出现“等级/成长/精通/威望/天赋”时，
额外生成 `UserData.xml` 的 4 个 CUser（`AgentCommanders` /
`AgentCommanderPerks` / `AgentCommanderMasteries` / `AgentCommanderPrestiges`）
和 `UpgradeData.xml` 的 33 个 CUpgrade；脚本不再写死“3 级加什么”，
而是遍历 UserType，按 `Commander/Level/Index/Track` 匹配后
`TechTreeUpgradeAddLevel`。等级 15 级、Perk 在 3/6/9/12/15、精通三条
（伤害/冷却/资源，各 3 点）、威望三选一（+200 伤害 / -3 秒冷却 / +50 资源上限）。
验收除了脚本计数，还用 `TechTreeUpgradeCount` 回读真实升级等级：
两轮 `build/ab/coop_progression_verify.json` passed（commanderLevel 15、
levelUpgradeActual 15、perksApplied 5、masteryPoints 9、masteryDamageActual 3、
prestigeActive 2）；截图 `analysis/gui/probe_coop_progression.png` 可见
Board `Level 15/15 / Perks 5 / Mastery/Prestige 9 pts / P2` 与
Imperial Mandate `12/140`。没提成长词的旧 brief 保持 `progression.enabled=0`，
gamedata 仍是 6 条，旧行为不漂移。

两个实测坑（改的时候别踩）：
1. `libNtve_gf_CreateDialogItemButton` 的参数顺序是
   `(dialog,w,h,anchor,x,y,tooltip,buttonText,hoverImage)` —— tooltip 在前。
   写反时按钮上显示的是 tooltip 文本（“Lock in commande...”），不是按钮名。
2. 本图实测把全局数组赋值写在 `InitGlobals` 里运行时不生效
   （Bank `kitProbe` 读到 0），挪到 `InitMap` 开头即生效（`kitProbe` 25）。
   所以 12 个技能的字符串/费用/冷却表固定在 `InitMap` 里初始化。

已知遗留：StarCoop 合并后会出现橙色 catalog 告警（如
`USER: 对于 'Pylon', CAbilAttack技能过多`），不影响进图/按钮/结算，
但验收截图里可见；按钮左上角是热键对（`Q/Z`、`W/X`、`E/C`、`R/V`，
`GameButtonChargeSmall` 只是小字号样式），**充能数在右下角**；
自动验收只覆盖脚本施放，手动点击按钮尚未纳入。奖励快车逃脱
只把 Bonus 标 FAILED，不触发主失败。第一次把 MapScript 推到 32KB 以上时，
`_build_bet` 会在写表前同步加宽 offset 位宽（v1.37 修复）。

**MPQ HET/BET 精确重建 + 工程化补齐（v1.52.0，2026-12-25）**：
新增/删除成员不再只写经典哈希表。按 SC2Diff 实测的 64 位名字哈希重建
HET/BET/经典哈希/块表：HET 只存高 8 位（0x00 是空槽），BET 用低 56 位复核，
不匹配继续探测；BET flags 小端、`unknown08` 保留。对干净 v4 图，重建出的
HET/BET 与原表**逐字节相同**；add/delete 后两轮进图均通过
（`build/ab/het_rebuild_verify.json`，add sha `d934f519…`、delete sha
`258040b9…`）。所有既有块 offset 仍然不动。
同时补齐四件工程能力：
1. `apply` 支持 `dry_run`（完整生成/校验不落最终图）、覆盖前 `.bak-<token>`
   备份、`rollback` 复制备份回来；
2. 可选 Galaxy 静态预检（`analysis/galaxy_preflight.py`，`SC2_GALAXY_COMPILER`
   指向外部 GalaxyScriptCompiler；`--offline --verify-compile --json`，
   真实 map 预检 `build/ab/gsc_preflight_cli.json` passed，2,874 natives）；
3. `custom_unit` 新增 `model_path/portrait/icon/scale` 资产 recipe：
   `Assets\Models\*.m3` -> `CModel` + `CActorUnit` 的
   `Model/PortraitModel/UnitIcon`，`ScaleMin/Max`；
4. `sc2_editor map-preview <map> <out.png>` 俯视 PNG（地形 hillshade +
   单位/装饰物/点），用于生成后先看布局。
全量回归 **171/171**；版本 **1.52.0**。

**界面提示词映射**：`analysis/prompt_map.py` 把“HUD/对话框/选英雄/三选一/
占塔/Boss 血条/5 模式/BanPick/神器能量/顶栏/calldown”等提示词映射到能力、
实现状态与 Bank 验收键；
`sc2_vibe_capabilities` 返回整张表，`sc2_vibe_plan` 把命中项写进
`plan.ui_features`，配方与坑见 `references/ui-patterns.md`。

```bash
python -m analysis.vibe_editor plan "<brief>" --out build/ab/vibe_plan.json
python -m analysis.vibe_editor apply build/ab/vibe_plan.json build/ab/vibe_td.SC2Map --force
python -m analysis.vibe_editor verify build/ab/vibe_td.SC2Map --plan build/ab/vibe_plan.json
python -m analysis.vibe_editor iterate build/ab/vibe_plan.json "再加两座塔，生命改成 30，血量成长 15"
```

技能：`.zcode/skills/sc2-vibe-editor/SKILL.md`。当前四个骨架：`tower_defense`
（真实战斗，单玩家、固定塔位/路径；三种现有单位塔、升级/卖塔、三档难度、
Board HUD、建造对话框）、`tavern`（酒馆战棋，单人对 7 个 AI；商店/买/卖/刷新/升酒馆/
7 格棋盘/244 个 1–6 星卡池条目/自动战斗/同卡三连/挂件/买 3 卖 3 任务/
合并升级/七选一英雄/三族羁绊/晶体矿+瓦斯）、`single_unit`（单一兵种，5v5 团队；
选兵种/自动产兵/三路 6 座哨站/每队 4 防御塔+核心/中立 Boss/晶体矿+瓦斯/胜利点）
与 `wave_defense`（计数骨架，敌人只用于画面）。“对战/1v1”
仍退回 `wave_defense` 并给 warning。没有光照/雾资产；`夜晚` 只是更细的地表纹理。

### 视觉氛围子插件（MCP）

`plugins/sc2-atmosphere/` 是 vibe 主插件的视觉层，也可单独用：读地图氛围信息、按预设或
显式改地形纹理/uvtiling、改大厅地图名/描述、按 `t3HeightMap` 重渲染 `Minimap.tga`。
已在 `.zcode/config.json` 的 `mcp.servers` 注册（两个服务器都需重启 ZCode 后加载）。

```bash
python -m analysis.atmosphere info <map>
python -m analysis.atmosphere presets --tileset Char
python -m analysis.atmosphere apply <map> <out> --preset char-detail --dry-run
python -m analysis.atmosphere apply <map> <out> --preset char-detail \
  --name "Night Ops" --minimap heightmap --force
```

预设：`char-wide` / `char-detail`（Char）、`rust` / `clean` / `wreck` / `rocky`
（BraxisAlpha）。技能：`.zcode/skills/sc2-atmosphere-editor/SKILL.md`。
**边界**：游戏内小地图是运行时按地形重绘的，`Minimap.tga` 是大厅/选图缩略图；
2023+ 客户端关闭本地未发布图入口，所以只能证明替换后两次进图，不能本地截图大厅观感。

设计基础与完整边界见技能 `.zcode/skills/sc2-galaxy-editor/`
（`SKILL.md` + `references/design-foundations.md`）。

**运行时模板修复 + 语义 diff（v1.53.0，2026-12-25）**：

- **新图进图失败根因**：`base5` 模板没有 `Base.SC2Data/GameData.xml`；补上后游戏会去读它那些旧 catalog 块，
  报 `e_fileCorrupt: GameData/AbilData.xml`。custom_unit 计划现在默认使用 `runtime` 模板
  （`mod/coop_melee_exp.SC2Map`，自带可用内部 GameData），单技能与“范围伤害+减速”双技能均连续两次进图并通过 Bank。
- **replace 安全回退**：替换成员放不下时不再退回紧凑重排（会移动块偏移），只在块区末尾 `grow_tail`，
  且不复用本事务刚释放的旧块区域。
- **字段级 diff**：`editor_agent.py diff --semantic` 按对象身份键比较 XML/文本，能直接报
  `CUnit[id=...]/CommandCard/.../@Button: old -> new`；二进制成员回落哈希。
- **验收重试**：`verify` 遇到“窗口不在前台”的判据失效会自动重试，不再把采集失败算成地图失败。
- **互操作**：读端支持 StormLib 产物的加密 `(listfile)`（FILE_KEY/KEY_V2，扇区表 key-1、
  各扇区 key+i）；`validate --allow-header-md5-mismatch` 可把外部重打包器的头部 MD5
  记为 `mismatch` 而不是直接判损坏。
- **触发器搜索**：`trigger-search` 支持字面量/正则，横跨 Triggers、TriggerStrings、
  MapScript。
- **Bank 新鲜度**：`verify` 增加 `bank_fresh_each_load`，每次进图后的 Bank mtime 必须晚于
  本轮开始，避免拿上一局 Bank 冒充。
- 全量回归 **176/176**；版本 **1.53.0**。

**触发器图节点增删（v1.54.0，2026-12-25）**：

- `trigger-plan` 现在支持给触发器增删 **Condition / Action** 节点，并在同一次原子写入里重生成
  `MapScript.galaxy`。`add_call` 可引用本图 TriggerData 里的本地 `FunctionDef`（无条件地写
  `Library` 属性会被拒绝，避免生成悬空调用）；自定义触发器库（如 `Agent`）通过
  `--function-map` / `--library-map` 映射到 include 与 init。
- 真机验收（`build/ab/trigger_nodes_2026-12-25/`，`vibe verify` 的 `trigger_graph` 模式）：
  - 加节点：新增 1 个 bool 条件（本地函数 `AgentProbeCond` 返回 true）+ 1 个写 Bank 的动作
    `AgentProbeRecord(20261225)` + 1 个保留动作 `AgentProbeMark()`；`add_vibe_verify.json`
    `passed=true`、两次“已进图”、`bank_fresh_each_load=[true,true]`，
    `triggerAction=1, triggerToken=20261225, triggerMarker=1`。
  - 删节点：移除条件与写 Bank 的动作、同时删掉对应 `FunctionCall`/`FunctionDef`，保留
    `AgentProbeMark()`；`delete_vibe_verify.json` `passed=true`、两次“已进图”、
    `bank_fresh_each_load=[true,true]`，`triggerMarker=1` 且 `triggerAction` 为空
    （`triggerActionRemoved=true`），证明动作确实不再执行。
  - GalaxyScriptCompiler 0.7.0 以 `--compile-mode saved --expected-source saved
    --verify-compile` 预检 `compile_verified=true, error_count=0`（GUI 模式会因第三方编译器
    不认识自定义触发器库 `Agent` 报 `trigger_generation_unavailable`，不是脚本错误）。
- 全量回归 **179/179**；版本 **1.54.0**。

**地形二进制编辑（v1.55.0，2026-12-25）**：

- 新增 `analysis/terrain_editor.py`，直接解析/校验 `t3Terrain.xml` 与
  `t3HeightMap`（HMAP 101）、`t3SyncHeightMap`（SMAP 102）、`t3CellFlags`
  （LFCT 101/102）、`t3TextureMasks`（MASK 102）、`t3SyncTextureInfo`（RTXT ≤101）、
  `t3SyncCliffLevel`（CLIF）。所有坐标/版本/长度/魔数先验证。
- `terrain-plan` 支持 `set-height` / `raise-area` / `set-flags` / `set-flags-area` /
  `set-texture-name` / `set-texture` / `set-cliff` / `patch-raw`（`t3VertCol` /
  `t3Water` / `t3HardTile` / `t3FluffDoodad` 同长度有界补丁，默认拒绝改头），
  多种二进制成员同一次原子写入；`terrain-info`、`terrain-vertex`、`terrain-cell` 可回读。
- 真机验收（`build/ab/terrain_2026-12-25/`，`vibe verify` 的 `terrain` 模式）：
  - 编辑图：`ground=2240`（8.75×256，原 8.0）、`texture=CharDirt`、`CliffLevel=2`；
    两次“已进图”、`passed=true`、`bank_fresh_each_load=[true,true]`。
  - 同图去掉悬崖编辑：`ground/texture` 相同、`CliffLevel=1`，同样两次进图通过，
    证明悬崖格编辑确实改变了运行时读数。
  - 再加 `t3VertCol` 原始补丁（offset 32 = `01020304`）后仍两次进图通过，
    `terrain_vibe_verify_rawpatch.json` `passed=true`，回读字节一致。
- `t3CellFlags` 原始字节可写可回读（0/1/2/3/4/8/128/255 均精确），但本机
  `PathingType/PointPathingPassable` 对这些值都不变化，因此**不声称改变寻路**；
  寻路层可能还需 painted pathing 数据，后续再补。
- 修复 BET 加宽覆盖经典哈希表：多成员替换时 BET 变长会把后面的哈希表槽位写坏，
  表现为 HET 能查到、`_find_named_block` 漏成员（曾漏 AbilData）；现在 BET 加宽时
  把后续表区整体右移并同步头偏移。
- 全量回归 **185/185**；版本 **1.55.0**。

**交互式可视化编辑器（v1.56.0，2026-12-25）**：

- 新增本地 Web 编辑器：`python analysis/sc2_editor.py visual-editor --map <图> --port 8765`
  （或 `python analysis/visual_editor.py`）。
- 参考 Strata 的交互模型：可缩放俯视地图、地形高度/纹理/flags 笔刷、
  单位/装饰物/出生点/区域放置、对象 Inspector、统一 undo/redo、
  Triggers/History/Problems 面板、Ctrl+K 命令面板、深浅主题、另存为。
- 在其基础上增加运行时优先能力：`Verify 2×` 直接调用两轮进图 + Bank 验收；
  工作副本 + 全量快照历史，原图不被覆盖；保存走 HET/BET 保偏移的原位写入；
  预览由 `atmosphere.render_map_png` 生成，前端叠加可交互对象/区域标记。
- 全量回归 **188/188**；版本 **1.56.0**。
- 设计与 Strata 对照见 `references/visual-editor-v1-2026-12-25.md`。

**可视化编辑器中文化与功能补齐（v1.57.0，2026-12-27）**：

- **全中文界面**：标题、工具栏、面板、工具、检查器、对话框、命令面板、历史/提示/错误全部中文化；历史记录也改为中文。
- **新增功能**：
  - 新建地图（runtime/base5/arcade 模板、名称/作者/玩家槽位/输出路径）
  - 地图属性编辑（DocumentHeader 名称/作者/描述，可撤销）
  - 对象列表 + 搜索 + 属性编辑（X/Y/Z/朝向/缩放/玩家），支持定位与删除
  - 触发器搜索、事件/条件/动作名称显示，以及**无参动作增删**（重生成 MapScript）
  - 悬崖等级笔刷、路径标记/悬崖等级叠加层、纹理下拉选择
  - 小地图、缩放/适应按钮、区域选中/删除、常用单位下拉
- 全量回归 **190/190**；版本 **1.57.0**。

**可视化编辑器 AI 生成 Mod（v1.58.0，2026-12-27）**：

- 编辑器顶部新增 **AI 生成**：输入自然语言 brief，可选择名称/模板/玩家数/输出路径；
  后端调用 `vibe_editor.plan_from_brief` + `apply_plan` 生成地图与运行时 mod，
  生成后自动切换会话并显示生成计划（mode/template/Bank/输出）。
- `验证 2×` 会自动采用生成计划的 acceptance（Bank/section/mode/gamedata/testmod），
  一键完成「描述 → 生成 → 两次进图 + Bank 验收」。
- 实测：`设计一个雷兽，身上挂载虚空舰，技能是范围伤害和减速`
  → `custom_unit` 6.5 秒生成 `ai_mod_api.SC2Map`（40 成员）→ `use_plan` 验证
  `passed=true`（两次已进图，Bank 新鲜，spawned=1/casts=11/slowed=1/unitLife=1200）。
- 版本 **1.58.0**。

**完整游戏类型选择 + 示例（v1.59.0，2026-12-27）**：

- `AI 生成` 对话框新增**游戏类型**（自动/塔防/酒馆战棋/单一兵种/合作指挥官/自定义单位/波次防守）
  和**示例预设**，一键填入完整游戏 brief；后端 `plan_from_brief(..., mode=...)` 支持显式模式。
- 实测完整塔防游戏：`星海塔防` 7.1 秒生成（`tower_defense`，base5，12 对象，36 成员），
  `use_plan` 两轮进图 + Bank `passed=true`（spawned=36/resolved=9/lives=20/leaks=0/towers=3/minerals=680）。
- 全量回归 **191/191**；版本 **1.59.0**。

**游戏内 UI 设计器 + 触发器图（v1.60.0，2026-12-28）**：

- 新增 **UI 设计**（`ui_designer.py` + 编辑器 `UI 设计` 对话框）：
  - JSON spec 描述 Dialog / Label / Button / Image / Board / TextTag；
  - 实时 SVG 静态预览 + 控件计数；
  - 生成 Galaxy 库（`DialogCreate` / `libNtve_gf_CreateDialogItem*` / `BoardCreate` /
    `TextTagCreate`）与 UI 探针地图；
  - 真机 `ui` 验收模式：两轮进图 + Bank 断言
    （`uiDialog=1/controls=5/buttons=2/labels=2/boardRows=3/textTags=2`）。
- 触发器增强：
  - 新增原生函数搜索（动作/条件）、**带字面量参数的 Action/Condition 节点增删**；
  - 触发器节点图 SVG 视图（Trigger → Event/Condition/Action → 参数）；
  - GalaxyScriptCompiler saved 模式编译预检按钮（需环境提供编译器）。
- 新增测试：`test_ui_designer_spec_preview_and_build`、
  `test_verify_plan_ui_mode`、`test_trigger_action_with_parameters_and_condition`；
  全量回归 **194/194**；版本 **1.60.0**。

**原创合作指挥官（v1.61.0，2026-12-28）**：

- `coop_commander_editor` 支持 `custom_commander`：第 4 名原创指挥官的
  name/resource/units/abilities(4)/portrait/color/blurb；选择界面 4 tile、
  CUnit/Abil/Effect/Button/UserData 全部生成，MCP `sc2_vibe_plan` 可传 `custom_commander`。
- 实测原创指挥官 **Vesper — 星海余烬**：2 轮进图+Bank `passed=true`
  （commander=4、kitSlots=4、2/2 火车、level 15、perks 10、mastery 9、prestige 1）。
- 自定义指挥官默认用 `runtime` 模板，避开 base5 大 AbilData 的 `e_fileCorrupt`。
- 设计、spec 与证据见 `references/coop-commander-vesper.md`；全量回归 **195/195**；
  版本 **1.61.0**。
- UI/触发器五竞品对照见 `references/ui-trigger-benchmark-2026-12-28.md`。

**原生编辑器实时画面 + 单位/游戏逻辑图（v1.62.0，2026-12-28）**：

- 新增 `analysis/logic_graph.py` 与 `GET /api/logic`：解析地图
  `Base.SC2Data\GameData\*.xml` 的 Catalog，输出
  `单位 → 技能 → 效果 → Behavior → Actor → Button/Upgrade/UserData` 分层图
  （节点字段、引用边、外链缺失统计）；编辑器新增 **逻辑图** 对话框（搜索高亮、
  点击节点看字段、SVG 布局）。实测 Vesper 合作地图 135 节点 / 167 条引用。
- 新增 `analysis/native_editor.py` 与 `/api/native/{open,status,close,png}`：
  **原生编辑器** 对话框启动真实 `SC2Editor_x64.exe` 打开当前工作副本快照
  （复制到 `Maps/Test/VibeNative_*` 以复用本地 CASC 依赖），
  `PrintWindow` 抓编辑器界面 + 对子窗口 `GfxViewClass` 做窗口 DC `BitBlt`
  合成真实 3D 视口，不抢占焦点、被遮挡也能抓；支持关闭/重载快照/定时刷新。
  若编辑器弹出 `Downloading Data`（缺少依赖需大体积下载）会自动取消并提示。
- 原生编辑器打开的是**快照副本**，编辑器里的改动不自动回写；重载按钮可重新
  加载当前地图。逻辑图在每次打开时从当前工作副本重新提取。
- 证据：`build/visual_editor/cn_v9_logic_graph.png`、
  `build/visual_editor/cn_v9_native_editor.png`、
  `build/visual_editor/native_composite.png`；新增逻辑图/原生会话单测；
  版本 **1.62.0**；全量回归 **197/197**（`build/visual_editor/full_tests_197.out`）。

**MCP→网页编辑器实时同步（v1.63.0，2026-12-29）**：

- MCP 插件 `sc2_vibe_apply` / `sc2_vibe_run` 写图成功后主动 POST
  `/api/mcp/notify` 通知正在运行的本地可视化编辑器（`SC2_VIBE_EDITOR_URL`，
  默认 `http://127.0.0.1:8765`；dry-run 不通知；编辑器未运行静默跳过，结果写
  `editorSync`）。
- 可视化编辑器新增 `GET /api/sync`、`POST /api/reload`、`POST /api/mcp/notify`
  与源地图文件监听线程（1s）：当前打开的就是被改的地图且网页无本地未保存编辑时
  **自动重载**并 toast；网页有本地编辑时弹出横幅「重载外部版本 / 忽略」（强制重载
  可撤销找回）；MCP 生成另一张新图时提示「打开新地图」；顶栏显示「实时同步」状态。
- 证据：`build/visual_editor/sync_e2e_result.json`（文件监听自动重载、MCP 推送
  `notified=true`、脏冲突 pending→force reload、新地图 available）；
  `build/visual_editor/sync_ui_result.json` + `sync_ui_auto.png` / `sync_ui_pending.png`
  / `sync_ui_reloaded.png`（Edge headless 真实页面，0 console error）；
  新增 4 项单测；版本 **1.63.0**。

**触发器图增强（v1.64.0，2026-12-29）**：

- 触发器面板新增新建（可选无参初始事件，默认 MapInit）、检查器内改名/删除；
  新增「变量/函数」弹窗管理全局/局部变量与自定义 FunctionDef（Action/Function，
  Function 自动生成 Return；可勾选函数体调用）。
- 节点参数支持字面量 / 变量引用 / 触发器引用；节点来源支持原生函数与自定义函数。
  `editor_agent.trigger_list()` 暴露变量作用域/所属、参数表达式与本地 FunctionDef
  调用名；`apply_trigger_plan` 新增本地 FunctionDef 参数解析。
- 增强节点图：显示参数解析（如 `AgentHeal(变量:Counter)`）、自定义函数与变量区，
  支持搜索高亮与点击任意触发器/节点定位到检查器。
- 修复：Session 编辑入口（trigger/object/region/metadata/save）加会话锁，避免
  `/api/info` 并发读取时 Windows `os.replace` 的 `WinError 5`；前端轮询在编辑期间
  跳过重复刷新避免打断输入。
- 证据：`build/visual_editor/trigger_ui_result.json`（Edge headless 全流程 0 error，
  mapscript ok）、`trigger_graph_enhanced.png`、`trigger_lib_dialog.png`；
  新增 2 项触发器单测；版本 **1.64.0**。

**数据/资产编辑面板（v1.65.0，2026-12-29）**：

- 新增 `analysis/data_editor.py` 与 `GET /api/data`、`GET /api/data/record`、
  `GET /api/data/raw`、`POST /api/data/edit`：浏览地图 `GameData\*.xml` Catalog
  记录；查看/编辑叶子字段 `value` 或文本、加字段（Tag/Index/属性/父路径）、删字段、
  克隆/删除/新建记录、整份 Catalog XML 替换（写回沿用 `apply_plan` 校验与 MPQ 事务）。
- 新增 `GET /api/assets`、`/api/asset/raw`、`/api/asset/preview`、
  `POST /api/asset/action`：列出 `Assets\` 资产，扫描 Catalog/Preload 引用；
  导入本地文件或 base64（限 Models/Portraits/Textures/Sounds，64MB 上限，拒绝路径穿越）、
  图片预览（DDS/PNG/JPG/WEBP 经 Pillow 转 PNG）、音频 `<audio>` 播放、
  重命名/删除、一键生成提示音 WAV（复用 `custom_unit_editor._beep_wav`）。
- 顶部新增「数据/资产」按钮与对话框：Catalog 与 Assets 双标签页；命令面板可直达。
- 证据：`build/visual_editor/data_ui_result.json`（Edge headless 全流程 0 error，
  ButtonData ok，13 步历史含字段/记录/XML/资产操作）、`data_panel_catalog.png`、
  `data_panel_assets.png`；新增 2 项数据/资产单测；版本 **1.65.0**。

**P0 加固：自定义 MapScript 模式 + 资产引用保护 + 真机两轮验收（v1.66.0，2026-12-29）**：

- **自定义 MapScript 提示/选项**：`info()` 新增 `mapScriptCustom`；触发器面板新增
  `MapScript 模式`（`regenerate` 自动重生成 / `xml-only` 仅改触发器 XML /
  `overwrite` 覆盖并重生成）。自定义脚本地图默认切到 `xml-only` 并给出说明；
  默认 `regenerate` 会返回明确中文错误；`overwrite` 需显式选择并把
  `allow_custom_mapscript` 传入 `apply_trigger_plan`/`_render_mapscript`
  （历史可撤销，原图不变）。
- **资产引用联动保护**：`delete_asset` 发现 Catalog/Preload 引用时拒绝（报错列出引用），
  前端二次确认后传 `force=true` 强制删除；`rename_asset` 默认 `updateRefs=true`
  同步改写 Catalog/Preload 中的旧路径引用（前端提供开关，默认勾选），历史标签显示
  「同步引用 N 处」。
- **真机两轮验收**：在 Vesper 副本上同时做 Catalog 加字段（`AgentCoopMengskStrikeButton.Tooltip`）、
  导入 WAV 资产 `Assets\Sounds\p0_verify_tone.wav`、自定义 MapScript 下 `xml-only`
  加变量 `P0VerifyFlag`，然后 `vibe_editor.py verify --bank VibeCoopCommander --tries 2`
  实测 **passed=True / two_loads=True / 两次均“已进图” / Bank 两次均找到且新鲜**。
- 证据：`build/visual_editor/p0_trigger_ui_result.json`、
  `p0_assets_ui_result.json`、`p0_custom_mapscript_ui.png`、
  `p0_verify_prepare.json`、`p0_two_load_verify_result.json`、
  `p0_two_load_verify_screen.png`；新增 1 项自定义 MapScript 单测；版本 **1.66.0**。

**Data/Assets 收尾：新建 Catalog + Preload 自动登记 + DDS/M3 回归（v1.67.0，2026-12-29）**：

- `apply_catalog_edit` 新增 `add_catalog`：按 11 种标准 Catalog 模板从零新建文件，
  同时维护 `Base.SC2Data\GameData.xml` Includes（缺失时自动创建并纳入既有 Catalog）；
  面板新增「新建 Catalog」下拉与按钮。
- 资产导入/生成 WAV 可带 `addPreload=true` 自动写入 `Preload.xml`
  `<Asset path="..." Type="Texture|Sound|Model"/>`；资产详情新增「加入/移出 Preload.xml」
  切换（`preload_add`/`preload_remove`），资产列表标记 `Preload`，引用分析区分
  Catalog/Preload 引用；重命名同步更新引用也覆盖 Preload.xml。
- 字段编辑支持非 `value` 自定义属性（如 `AssetArray File="..."`），详情/保存均可读写。
- 回归：合成真实可解码 4×4 DDS 导入后预览（Pillow 转 PNG）`naturalWidth=4`；
  合成 M3 导入为 `model`、正确提示不支持网页预览且原始字节可读；新建
  `SoundData.xml` + `CSound:AgentTone` + 引用 WAV，`Preload.xml` 校验 `ok`。
- 证据：`build/visual_editor/p1_ui_result.json`、`p1_data_assets_ui.png`、
  `full_tests_207.out`；新增 1 项单测；版本 **1.67.0**。

**单位深度定制 + 模型/图标导入（v1.68.0，2026-12-29）**：

- `custom_unit_editor.normalize_spec` 新增属性：`armor`、`shields`、`shield_regen`、
  `shield_regen_delay`、`life_regen`、`energy`、`energy_regen`、`radius`、`sight`、
  `food`、`cost_minerals`、`cost_vespene`、`scale_x/scale_y/scale_z`（未填不写，避免覆盖父级）。
  UnitData 写入 `LifeArmor/LifeArmorLevel/ShieldsStart/ShieldsMax/ShieldRegenDelay/
  ShieldRegenRate/LifeRegenRate/EnergyStart/EnergyMax/EnergyRegenRate/Radius/Sight/Food/
  CostResource`；ModelData 支持三轴 ScaleMin/Max；自然语言 brief 可识别护甲/护盾值/能量/
  视野/人口/花费/速度等。
- **模型导入**：`custom_unit.assets=[{member, data_base64|source_path}]` 校验
  `Assets\Models|Portraits\*.m3`、`Assets\Textures\*.dds`，单项≤32MB/总≤64MB；
  字节随 `plan.gamedata` 打包进地图与 `Mods/AgentVibe_<map>.SC2Components` 运行时 mod，
  并允许 `vibe_editor.validate_plan` 接收这些资产操作。
- 可视化编辑器新增 **单位定制** 对话框：完整属性表单、模型/肖像/图标文件选择与目标路径、
  技能/升级 JSON、`/api/unit/preview` 预览 Catalog 片段、`/api/unit/build` 一键生成并打开。
- 证据：`build/visual_editor/unit_ui_result.json`（Edge headless 0 error，UnitData ok，
  深度属性+68B M3+192B DDS 已进地图）、`unit_designer_preview.png`、
  `unit_ui_deep.SC2Map`；新增 1 项单测；全量回归 **208/208**。
- 真机两轮验收：深度属性（护甲/护盾/能量/视野/人口/花费/三轴缩放）+ 导入 DDS 图标
  （`Assets\Textures\deep_verify_icon.dds`）+ 双技能 + 升级，`verify --bank VibeCustomUnit --tries 2`
  实测 **passed=True / two_loads=True / 两次“已进图”**；证据
  `build/visual_editor/unit_deep_verify_prepare.json`、`unit_deep_verify_result.json`、
  `unit_deep_verify_screen.png`。版本 **1.68.0**。

**工作流收尾：原生回写/自动同步 + 单位 brief 回填 + 嵌套表达式 GUI（v1.69.0，2026-12-29）**：

- **原生编辑器回写/合并**：`NativeEditorSession` 保存 base 快照与副本 SHA；新增
  `merge_native_copy` 成员级三方合并（base=打开时快照 / native 另存副本 / web 工作副本），
  支持 `auto`（冲突报错列出成员）/`prefer_native`/`prefer_web`；`POST /api/native/writeback`
  回写为历史快照（可撤销）；原生面板新增「回写改动」按钮与冲突策略选择、未回写提示。
- **自动同步重载**：`STORE.sync_native()`（watcher + `/api/sync` 驱动）：
  网页 revision 变化且原生副本干净时自动重载原生编辑器；原生副本保存且网页未变时自动回写
  并推送事件；双方都有改动时提示选择策略；`/api/native/status` 增加
  `copyChanged/copySha/sessionId/sessionRevision/syncNotice`。
- **单位定制 brief 回填**：`POST /api/unit/parse` + 对话框自然语言输入与「解析并填充」，
  自动填入深度属性/模型路径/技能/升级 JSON。
- **触发器嵌套表达式 GUI**：后端参数表达式新增 `call_expression`（递归创建嵌套
  FunctionCall 与参数）；前端参数模式新增「函数表达式」，可选原生/自定义返回值函数并嵌套
  字面量/变量/触发器参数；节点图显示 `表达式:IntToString(变量:Counter)`。
- **真机闭环**：真实 SC2Editor 打开副本 → Map Properties 改名 → 保存；实测生产 watcher
  自动回写（`v169_real_auto_result.json`）与 Edge headless 点击「回写改动」按钮
  （`v169_native_ui_result.json`，7 个成员回写、toast/提示/历史/网页地图名均更新，0 console
  error，截图 `v169_native_ui_after_writeback.png`）；并修复回写成功提示被轮询清空的问题。
- 证据：`build/visual_editor/v169_ui_result.json`（Edge headless 0 error，嵌套调用
  `AgentLog(IntToString(gv_Counter));` 已写入且 mapscript ok）、`unit_brief_parse.png`、
  `trigger_nested_expr.png`；新增 3 项单测；版本 **1.69.0**。
