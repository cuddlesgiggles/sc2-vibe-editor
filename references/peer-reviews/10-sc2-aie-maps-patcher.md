# 10 · sc2-aie-maps-patcher

快照：`edc82a2`（2026-06-25），MIT。
规模：5 files / 22 KB；`patch_aie_map.py` 222 行。
仓库：<https://github.com/Vers-AI/sc2-aie-maps-patcher>

## 1. 是什么

给 AI Arena / bot 比赛用的无头地图补丁器：SC2 Linux 二进制冻结在 4.10.0，
平衡补丁（5.0.x）进不去，于是把补丁数据写进地图的 GameData，让地图覆盖
二进制默认数据。

流程：

```text
打开原图（StormLib）
  → 解包
  → 用 patch_dir 里的 109 个 GameData XML / 本地化文本 / 新资产替换
  → 用 StormLib SFileCreateArchive2 新建归档
  → 16 MB 扇区、dwRawChunkSize=0、ZLIB
  → 输出 .SC2Map
```

## 2. 关键事实

- `SFILE_CREATE_MPQ` 里 `dwMpqVersion=0`、`dwSectorSize=16777216`、
  `dwRawChunkSize=0`、`dwFileFlags1/2/3=0x80000200`；
- README 明确：16 MB 扇区是为了压缩率接近编辑器（~5x）；64 KB 扇区几乎不压缩，
  因为 StormLib 是按扇区压缩，不是按文件；
- 地图内 GameData 会覆盖二进制默认数据——这是“地图级数据注入”的直接证据；
- 依赖 `sc2reader/mpyq` 读、StormLib 写；没有 HET/BET 保留逻辑，
  新建归档交给 StormLib；
- 验证只到“和已知 good 参考图逐字节比较 UnitData.xml”，不启动编辑器/游戏。

## 3. 强项

- 极小、可读、无 GUI；Linux 也能跑；
- 16 MB 扇区 + `dwRawChunkSize=0` 的参数组合，对我们做“重打包压缩率”有参考价值；
- 证明地图内 GameData 可以覆盖基础数据，不需要改 CASC；
- 批量脚本简单，适合 CI。

## 4. 局限

- 只做“替换文件”，不做语义校验、不做依赖解析、不做运行时验收；
- 新建归档不保留原 HET/BET/attributes（StormLib 重建）；
- 需要 StormLib 共享库和 patch 数据目录；
- 不处理地图触发器/脚本/组件清单，只针对 GameData/本地化/资产；
- 不能证明补丁在游戏里真的生效（bot 环境另有验证）。

## 5. 对我们有什么用

| 借鉴点 | 说明 |
|---|---|
| 16 MB 扇区 | 我们如果要做“地图重打包”而不是原位扩容，可测试这个参数 |
| `dwRawChunkSize=0` | 与我们/SC2Diff 的结论一致，可作为第三方佐证 |
| 地图级 GameData 覆盖 | 我们的 `gamedata` 同时写地图与运行时 mod，这条是外部证据 |
| 极简无头流程 | 可以作为“最小可用补丁器”的对照，提醒我们不要过度设计 |

## 6. 结论

它不是竞品，是一个“只做一件事”的工具。价值在于参数和覆盖机制的旁证；
不解决容器保真、编辑器/游戏验收、领域生成。
