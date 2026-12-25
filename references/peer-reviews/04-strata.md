# 04 · strata-sc2-editor

快照：`053bc6d`（v0.3.0，2026-12-20），MIT + NO CLAUDE（MITNC-1.0）。
规模：165 files / 3.6 MB；122 个 Rust 文件 / 68,973 行；3 篇 md。
仓库：<https://github.com/erivgout/strata-sc2-editor>

## 1. 结构

```text
crates/strata-mpq/     纯 Rust MPQ 读写，可编译到 wasm32（无 C、无线程、无 fs）
crates/strata-format/  SC2 组件格式：DocumentInfo/MapInfo/Objects/Regions/
                       Triggers/terrain/strings/catalog…
crates/strata-core/    MapDocument、catalog、terrain、triggers、history、ops
crates/strata-casc/    读本机 CASC 基础数据
crates/strata-m3/      模型
crates/strata-dds/     贴图
crates/strata-mcp/     MCP server + HTTP + token
crates/strata-app/     egui 桌面/浏览器 UI
```

同一套代码跑浏览器（WASM）、PWA、Windows/macOS/Linux 原生。

## 2. MPQ 层

`strata-mpq` 是自写实现，不依赖 StormLib：

- 读：format v1–v4 header（可带 `MPQ\x1B` user data）、经典 hash/block table
  （加密，v4 可压缩）、hi-block、HET/BET、single-unit、sectored、加密（含 FIX_KEY）、
  zlib/bzip2/LZMA/sparse/PKWARE implode；
- 写：`ArchiveBuilder` 生成 **v4 头（208 字节）+ 经典 hash/block table**，
  不写 HET/BET；16 KiB 扇区；文件按大小写不敏感名字排序，输出确定；
  自动生成 `(listfile)` 和 `(attributes)`（CRC32 + MD5）；
- 保存后 `verify_sc2map` 会重新打开产物，逐成员读回比对，并确认没有多余文件；
  失败就不覆盖原图；
- 打开时如果 `(listfile)` 缺失成员，直接拒绝保存（“保存会静默丢文件”）。

关键事实：**新建的 v4 归档不带 HET/BET，也能在游戏 build 98310 里加载**
（README 说从零建图、原图原样保存、编辑后的真实图都进游戏验证过）。
这和我们的“HET 不能动”经验不矛盾：我们是在**已有 HET/BET 的图上原位扩容**，
它是**重建一个新归档**。两条路线都成立，但适用场景不同。

## 3. 编辑能力

MCP 工具约 60 个，按域：

- 地图：`map_new / map_open / map_save / map_summary / set_map_info / set_player`；
- 地形：`terrain_brush / terrain_stats / sample_height / add_texture_layer /
  check_path / make_ramp`；
- 对象：`place_object / place_objects / scatter_objects / move_object /
  set_object_property / delete_objects / list_objects / mirror_map`；
- 区域/相机：`create_region / update_region / delete_region / list_regions /
  create_camera / delete_camera`；
- 触发器：`create_trigger / update_trigger / delete_trigger / list_triggers /
  get_trigger / set_trigger_enabled / extend_trigger / search_trigger_functions /
  create_variable / delete_variable / set_custom_script / get_galaxy_script`；
- 数据：`list_data / set_data_field / delete_data / delete_data_field /
  list_base_units / search_base_data / get_base_data`；
- 文本：`get_strings / set_string / delete_string`；
- 批次/历史：`preview_edits / apply_edits / undo / redo / history`；
- 感知/测试：`render_map / validate_map / test_in_game`。

`preview_edits` 在私有副本上模拟 1–32 步，返回每步结果、地形高度范围、
对象计数和 validation，不写历史；`apply_edits` 再提交同一组 steps。
`render_map` 返回俯视 PNG（地形按纹理着色、悬崖加深、单位按 owner 着色、
矿/气/装饰物/出生点/区域/网格），`check_path` 用 terrain/cliff/pathing
回答“地面单位能不能从 A 走到 B”。这两个是给模型看的“眼睛”。

## 4. 自定义单位 recipe

`crates/strata-core/src/map_files.rs` 的 `UnitRecipe`：

```rust
id, name, base,
model: Option<String>, portrait: Option<String>, icon: Option<String>,
scale: Option<f32>, sounds: Vec<(slot, sound_id)>
```

生成：

- `CUnit id=... parent=<base>`；
- 有自定义模型时：`CModel`（`Model` 指向 `.m3` 路径，可选 `ScaleMin/Max`）；
- `CActorUnit parent=GenericUnitStandard unitName=<id>`，挂 `PortraitModel`、
  `SoundArray` / `GroupSoundArray`、`Icon`；
- `CButton` + `Unit/Name/<id>` 文本。

没有自定义模型时只生成 `CUnit + CActorUnit`，继承 base 的外观。
它支持把 `.m3/.dds/.wav/.ogg` 拖进地图，贴图按模型期望路径落位，
并检查“数据引用的文件是否存在”。**这是我们的自定义单位最缺的一块：
我们只换 catalog 里已有的模型，没有自定义资产/肖像/图标管线。**

## 5. 历史/事务

`history.rs` 的 `Edit` 枚举覆盖 Terrain/TextureLayers/Water/Object/Regions/
Cameras/Triggers/Data/Strings/Info/File/Batch；UI、命令面板、MCP 共用同一份
undo/redo。每个编辑是 before/after 快照，不是反向操作重放。

## 6. 强项

- 纯 Rust、跨平台、可 WASM；同一份核心既能做 GUI 又能做 MCP。
- 地形/视觉/路径/俯视图感知强，适合“让模型看地图”。
- 自写 MPQ 读写，读 HET/BET、写经典 v4；保存后逐成员回读校验。
- 自定义资产/单位 recipe 完整，支持真实 `.m3/.dds` 资产。
- undo/redo 统一，AI 编辑可撤销。

## 7. 短板 / 边界

- 写归档不带 HET/BET；对已有 HET/BET 的复杂图，是否等价于原布局未证明。
- 没有运行时 Bank 断言；`test_in_game` 只启动游戏，不做局内键值证明。
- 没有技能/效果/Behavior/升级链生成；自定义单位只有 stats + actor + button。
- 没有合作指挥官/UserData/CUpgrade。
- 对缺 `(listfile)` 的图直接拒绝保存；对 `(attributes)` 之外的完整性元数据
  可能不保留。
- MITNC 许可，不是普通 MIT。

## 8. 可借鉴到我们这边

| 借鉴点 | 说明 |
|---|---|
| `UnitRecipe` 资产字段 | 给 `custom_unit_editor` 加 model/portrait/icon/scale/sounds 资产管线，而不只是换已有模型 |
| `render_map` | 给 brief→apply 之间加一张俯视图，让模型/用户先看布局 |
| `check_path` | 塔防/单兵图生成后，先验证出生点到目标的可达性 |
| `preview_edits` | 我们的 apply 也可以先 dry-run，返回每步结果再提交 |
| 保存后逐成员回读 | 我们已有 `validate`，可再加“解包后成员 hash 全等” |
| 纯 Rust MPQ 读 HET/BET | 可作为第二实现对照我们的 Python 解析 |

## 9. 结论

Strata 是“交互式编辑器 + AI 接口”这条线的代表。
它证明了两件事：自写 MPQ 可以跨平台；模型需要“看地图”的接口。
我们的差异化仍然是运行时证明和技能/合作生成，但**资产 recipe 和俯视图感知**
应该尽快补。
