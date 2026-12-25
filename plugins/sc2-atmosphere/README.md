# SC2 Atmosphere · 游戏大厅氛围编辑 agent 插件

> 本插件是 `sc2-vibe` 氛围编程主插件的**视觉子模块**，也可单独使用。
> 主循环（brief → plan → apply → verify → iterate）见 `plugins/sc2-vibe/`。

给 agent 用的 StarCraft II 街机/大厅地图氛围编辑插件。它把「自然语言氛围需求」落到
三条**已实测可进图**的写入路径上：

| 层 | 改什么 | 证据 |
|---|---|---|
| 地形外观 | `t3Terrain.xml` 的 `tileSet`、纹理名、`uvtiling` | uv 改动与纹理改名各连跑两次「已进图」 |
| 大厅缩略图 | `Minimap.tga`（128x128 24-bit TGA，由 `t3HeightMap` 渲染） | 与地形/元数据同图连跑两次「已进图」；游戏内小地图是运行时按地形重绘的，不读这个资产，因此本地只能证明「资产替换后地图仍能加载」，大厅列表里的观感受 2023+ 客户端本地图入口关闭限制、无法本地截图验证 |
| 大厅文案 | 地图名/作者/描述（`DocumentHeader` 本地化键值） | 同一张 `atmo_demo.SC2Map` |

容器层保证：块偏移不动、块后 MD5 重算、`0x04000000` 空 CRC 槽保留、分阶段原子写入。

## 安装

在项目根执行（推荐）：

```bash
python install.py --apply
```

安装器会冒烟本 server、写入用户级 `~/.zcode/cli/config.json` 的 `mcp.servers`、
把 `skills/sc2-atmosphere-editor/` junction 到 `~/.zcode/skills/`。重启 ZCode 后生效。
预览用 `python install.py`，只冒烟用 `python install.py --check`；
完整说明见项目根 `QUICKSTART.md`。

手工安装（不跑安装器时）：

1. 把本目录放到项目里（默认位置 `plugins/sc2-atmosphere/`），项目根需包含
   `analysis/sc2_editor.py`、`analysis/editor_agent.py`、`analysis/atmosphere.py`。
2. 注册 MCP：把 `.mcp.json` 里的 `mcpServers.sc2-atmosphere` 合并进 **用户级**
   `~/.zcode/cli/config.json` 的 `mcp.servers`。`SC2_PROJECT` 指向项目根。
   **本机 ZCode 0.18.4 实测**：项目级 `.zcode/config.json` 的同名条目不会自动并入。
3. 技能：把 `skills/sc2-atmosphere-editor/` 复制或 junction 到 `~/.zcode/skills/`。

## MCP 工具

| 工具 | 作用 |
|---|---|
| `sc2_atmosphere_info` | 读 tileset/theme/纹理槽/uvtiling/缩略图哈希/可用预设 |
| `sc2_presets` | 列出内置预设（按 tileset 限定） |
| `sc2_atmosphere_apply` | 应用预设或显式修改地形 + 缩略图 + 元数据 |
| `sc2_minimap_render` | 只重渲染大厅缩略图 |
| `sc2_verify` | 启动 SC2 连跑 N 次，每次都必须「已进图」 |
| `sc2_capabilities` | 能力、保证、边界 |

## 快速验证（不启动游戏）

```bash
python -m analysis.atmosphere info build/ab/new_base.SC2Map
python -m analysis.atmosphere apply build/ab/new_base.SC2Map build/ab/atmo.SC2Map \
  --preset char-detail --minimap heightmap --dry-run
```

MCP stdio 冒烟：

```bash
printf '%s\n' \
'{"jsonrpc":"2.0","id":1,"method":"initialize"}' \
'{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
| python plugins/sc2-atmosphere/server.py
```

## 预设

| 预设 | 适用 tileset | 效果 |
|---|---|---|
| `char-wide` | Char | `uvtiling 6 6`，地面纹理放大 |
| `char-detail` | Char | `uvtiling 24 24`，地表颗粒更细 |
| `rust` | BraxisAlpha | 锈蚀/废板/暗金属优先 |
| `clean` | BraxisAlpha | 金属板/网格优先 |
| `wreck` | BraxisAlpha | 残骸/暗板优先 |
| `rocky` | BraxisAlpha | 裸岩/网格优先 |

预设只使用本机地图里实测存在的纹理名（Char: `CharDirtLight`；BraxisAlpha: 8 个
`BraxisAlpha*`）。当前 tileset 不匹配时明确拒绝，不会瞎猜名字。

## 边界

- 不做高度图/纹理掩码/悬崖/水体二进制写入；`dim/offset/scale` 显式拒绝。
- 不替换光照资产；`MapInfo.theme` 只读展示（改成 `Dusk` 能加载，但实测地面亮度无变化）。
- 不做 DDS/TGA/M3 转换；`Minimap.tga` 之外的新贴图只入库，不保证游戏读取。
- 运行时判定只认游戏窗口像素；`sc2_verify` 会抢一次前台，耗时约 1-2 分钟/次。

## 文件

```
plugin.json          插件元数据
.mcp.json            MCP 服务器注册
server.py            stdio MCP 服务器（零第三方依赖）
presets.json         氛围预设
skills/sc2-atmosphere-editor/SKILL.md
```

核心实现：`analysis/atmosphere.py`（氛围读写/缩略图渲染）、
`analysis/sc2_editor.py`（terrain-set/verify）、`analysis/gui/inplace_patch.py`
（MPQ 安全写入）。
