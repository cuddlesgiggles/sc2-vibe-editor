---
name: sc2-atmosphere-editor
description: 用 agent 插件给星际争霸2 街机/大厅地图做「氛围编辑」：读地形 tileset/纹理/uvtiling，应用氛围预设或显式改纹理/uv，改大厅地图名/描述，按 t3HeightMap 重渲染 128x128 大厅缩略图，并用游戏运行时连跑两次「已进图」验收。含 MCP 工具与安全写入边界。
---

# SC2 Atmosphere Editor（agent 插件）

面向「把一张 SC2 大厅/街机图改出某种氛围」的任务：不碰 GUI，直接改 `.SC2Map`，
每条写入都走已验证的偏移不动路径，最后用游戏运行时验收。

插件位置：`plugins/sc2-atmosphere/`（MCP server + presets + 本技能）。
项目根：`G:\bigAgentTeamWork\VibeTeam\STARCARFT`。

## 0. 先判断任务属于哪一层

| 需求 | 用什么 |
|---|---|
| 「地面换成锈蚀/废土/裸岩」「纹理更细/更远」 | `sc2_atmosphere_apply` 的 preset / textures / uv_tiling |
| 「大厅缩略图换成地形图」 | `minimap: "heightmap"` 或 `sc2_minimap_render` |
| 「大厅标题/作者/描述」 | `name` / `author` / `description` |
| 「改高度、悬崖、水体、光照资产」 | **不做**，明确告诉用户超出当前能力 |

## 1. 三个硬边界

1. **只写 `t3Terrain.xml` 的 `tileSet`/纹理名/`uvtiling`。**
   `dim/offset/scale` 与 `t3HeightMap`/`t3TextureMasks` 强耦合，单独改 XML 会让游戏
   读到不一致地形；插件会显式拒绝。
2. **纹理名必须是当前 tileset 的真实名字。** 预设只用本机实测名字：
   Char 只有 `CharDirtLight`；BraxisAlpha 有 8 个 `BraxisAlpha*`。
   不要编造 `CharGrass` 之类未验证的名字。
3. **验收只认游戏运行时。** `sc2_verify` 连跑 N 次、每次都「已进图」才算过；
   静态 validate / 编辑器开图 / 缩略图好看都不能顶替。

## 2. 两个入口

### MCP（推荐）

已注册 `sc2-atmosphere` 服务器后：

```json
{"name":"sc2_atmosphere_info","arguments":{"map":"build/ab/new_base.SC2Map"}}
{"name":"sc2_atmosphere_apply","arguments":{
  "map":"build/ab/new_base.SC2Map","out":"build/ab/atmo.SC2Map",
  "preset":"char-detail","name":"Night Ops","description":"氛围演示",
  "minimap":"heightmap","force":true}}
{"name":"sc2_verify","arguments":{"map":"build/ab/atmo.SC2Map","tries":2,"wait":45}}
```

### 本地 Python / CLI

```bash
python -m analysis.atmosphere info <map>
python -m analysis.atmosphere presets --tileset Char
python -m analysis.atmosphere apply <map> <out> --preset char-detail --dry-run
python -m analysis.atmosphere apply <map> <out> --preset char-detail \
  --name "Night Ops" --minimap heightmap --force
python -m analysis.atmosphere minimap <map> <out> --palette rust
```

`--dry-run` 只返回计划（operations/纹理/uv/缩略图参数），不写任何文件；
确认后再去掉它执行。底层仍可单步调用：

```bash
python -m analysis.sc2_editor terrain-set <map> <out> --texture 0=CharDirtLight --uv-tiling "24 24 0 0"
python -m analysis.sc2_editor verify <map> --tries 2 --wait 45
```

## 3. 预设

`plugins/sc2-atmosphere/presets.json`：

| 预设 | tileset | 操作 |
|---|---|---|
| `char-wide` | Char | `uvtiling 6 6 0 0` |
| `char-detail` | Char | `uvtiling 24 24 0 0` |
| `rust` | BraxisAlpha | 8 个纹理重排（锈/废板/暗金属优先）+ `uv 8` |
| `clean` | BraxisAlpha | 金属板/网格优先 + `uv 12` |
| `wreck` | BraxisAlpha | 残骸/暗板优先 + `uv 10` |
| `rocky` | BraxisAlpha | 裸岩/网格优先 + `uv 8` |

`sc2_atmosphere_apply` 会先检查地图 tileset；不匹配直接报错，不静默套用。
显式 `textures` / `uv_tiling` / `tile_set` 会覆盖预设对应项。

## 4. 缩略图

`minimap="heightmap"` 时，从 `t3HeightMap` 读 `int16` 高度（32B 头 + 每顶点 6B），
按 2%/98% 分位归一化，叠简单 hillshade，缩放到 128x128，写成 24-bit 无压缩 TGA
（含 TGA 2.0 footer，49196B），替换 `Minimap.tga`。

- 平坦地图会得到均匀底色（没有地形起伏可画）；这是预期行为。
- 调色板：`auto`（跟预设）、`char`、`rust`、`clean`、`wreck`、`rocky`、`mono`。
- 只换缩略图：`sc2_minimap_render`，不动地形。
- **边界**：游戏内左下角小地图是运行时按地形重绘的，不读 `Minimap.tga`；这个资产是
  大厅/选图界面的缩略图。2023+ 客户端关闭了本地未发布图的大厅入口，所以本地只能
  证明「替换后地图仍两次进图」，不能截图证明大厅里的观感。

## 5. 验收协议

1. `sc2_verify`（或 `python -m analysis.sc2_editor verify`）`tries=2`；
2. 两次都 `verdict="已进图"`（失败条件是 `black>0.85 且 colors<80`）；
3. 记录 `black`/`colors` 与截图路径；
4. 需要证明「改动生效」时，比对改前/改后的 `atmosphere_info`（uvtiling、纹理槽、
   Minimap sha256）与地面截图均值；不要只看「能进图」。

## 6. 常见问题

- **游戏弹「文件已损坏」**：先看
  `Documents\StarCraft II\GameLogs\<时间> ... Error\*.txt` 的 `File:`/
  `HandleMD5BlockError`。`t3Terrain.xml`、`Minimap.tga` 都是 `0x84000200`，
  块后 16B MD5 必须重算，SECTOR_CRC 扇区表要有空 CRC 槽；现写入器已处理。
- **PrintWindow 全黑**：`sc2_verify` 会自动 Alt 解锁前台/桌面裁剪；若仍
  `NotForeground`，看诊断行的 `fore/ex/fg`。
- **预设拒绝**：说明地图 tileset 不在预设的 `tilesets` 里；用
  `sc2_atmosphere_info` 查当前 tileset，再显式给纹理名或只用 `uv_tiling`。
- **改了 uv 但看不出变化**：截图对比地面区域均值；光照/单位动画会干扰整体 diff，
  不要用整图平均。

## 7. 代码地图

| 文件 | 职责 |
|---|---|
| `plugins/sc2-atmosphere/server.py` | MCP stdio 服务器（6 个工具） |
| `analysis/atmosphere.py` | 氛围信息、预设合并、缩略图渲染、分阶段写入 |
| `analysis/sc2_editor.py` | `terrain-set`、`verify`、`run` |
| `analysis/gui/inplace_patch.py` | MPQ 安全写入、块后 MD5、SECTOR_CRC |
| `plugins/sc2-atmosphere/presets.json` | 预设定义 |

更深的 MPQ/地形格式见技能 `sc2-galaxy-editor` 与
`.zcode/skills/sc2-galaxy-editor/references/design-foundations.md`。
