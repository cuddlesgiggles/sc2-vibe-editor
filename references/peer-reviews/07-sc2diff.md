# 07 · SC2Diff

快照：`d4c458b`（2026-10-08），MIT。
规模：72 files / 432 KB；42 个 Python 文件 / 4,966 行；10 个 Rust 文件 / 2,932 行。
仓库：<https://github.com/SuperQuail/SC2Diff>

## 1. 定位

对 `.SC2Map/.SC2Mod` 做**语义 diff + git 式版本控制**，并把结果重新封装成
编辑器能打开的归档。它是“容器层真相”最深的同类项目。

```text
tools/sc2mpq.py       Python 容器层：头/加密/HET/BET/attributes/压缩/读写
tools/sc2semantic.py  语义 diff：身份键 -> 字段模型
tools/sc2repo.py      仓库引擎：对象库/暂存区/引用/分支/检出/pack
tools/sc2diff.py      git 形状 CLI
tools/editor_accept.py 编辑器验收装置
src/mpq/*.rs          Rust 产品实现（archive/tables/compress/crypto）
src/semantic.rs       Rust 语义 diff
research/findings.md  全部实测结论
```

## 2. 容器事实（它实测出来的）

### 2.1 头

SC2 写的是 **formatVersion=3，但 headerSize=208（0xD0）**，
HET/BET 指针在 0x3C/0x34（v3 布局），
`hetTableSize64/betTableSize64` 在 0x5C/0x64（v4 偏移）。
只按 `formatVersion` 选布局的读取器会读歪。

### 2.2 HET/BET 是权威索引

编辑器二进制内含 StormLib；查找顺序是“有 HET 就走 HET，未命中才回退经典哈希表”。
把 HET/BET 指针清零或让它们与块表脱节，编辑器会报“无法加载依赖项数据”。

**HET 条目只存名字哈希的高 8 位**，是候选；StormLib 会用 BET 里的完整 64 位
名字哈希复核，不匹配**继续探测**，不是直接失败。按“命中即返回”实现会漏文件
（实测 HTXL 3 个、UmojanCT 1 个）。

### 2.3 HET 结构

12 字节明文（签名 / version=1 / dataSize）+ 加密体：

```text
8 个 u32 头：
tableSize, entryCount, totalCount, nameHashBitSize,
indexSizeTotal, indexSizeExtra, indexSize, indexTableSize
nameHashes[totalCount]
indexBits[indexTableSize]
```

实测 paiur01：

```text
tableSize=199 entryCount=67 totalCount=89 nameHashBitSize=64
indexSizeTotal=7 indexSizeExtra=0 indexSize=7 indexTableSize=78
自洽：32 + 89 + 78 = 199
     ((7*89)+7)//8 = 78
     totalCount = (entryCount*4)//3 = 89
```

### 2.4 BET 结构

12 字节明文 + 加密体：

```text
19 个 u32 头 + flags[flagCount] + fileBits + nameHash2Bits
```

实测 paiur01：

```text
tableSize=1115 entryCount=67 unknown08=7888（StormLib 写 0x10）
tableEntrySize=67 = 21+24+20+2+0
flagCount=2（0x81000200 / 0x84000200）
nameHashArraySize=469
自洽：76 + 2*4 + ((67*67)+7)//8 + 469 = 1115
```

两个坑：

- **BET flags 数组在 SC2 产物上是小端**；StormLib 源码里的 BSWAP 在 SC2 上不成立，
  照抄会得到 `0x00020081` 这种废值；
- `unknown08` 要保留原值（7888），不要按 StormLib 写成 0x10。

### 2.5 加密/属性

- MPQ 块密码只处理整 4 字节，尾部 1–3 字节原样保存；把尾部丢掉会截断 HET
  （paiur01 的 HET dataSize=199，199%4=3）；
- `(attributes)` version 100，flags=0x5（CRC32|MD5），数组按块表索引：
  `crc32[blockCount]` + `md5[blockCount]`（作用于解压后内容）；
- `(listfile)` 和 `(attributes)` 的 MD5 全零，`(attributes)` 的 CRC32 为 0；
  其余块两者都要正确；
- 压缩掩码里 bzip2 是主力；同一份内容用 bz2 level 9 与暴雪产物逐字节相等
  （Triggers 145291、Objects 63577、MapScript.galaxy 23046）；
- 大组件用 SINGLE_UNIT（Triggers 2.5 MB → 145 KB），分扇区会 +21%；
  SECTOR_CRC 的扇区偏移表是 (n+2) 个 dword，与本仓库既有结论一致。

## 3. 最强证据：HET/BET 逐字节重生成

5 个真实文档（67/66/17/184/301 个组件）：

| 项 | 结果 |
|---|---|
| 组件往返 | 全部相同 |
| HET 重生成 | 逐字节相同（211/1131 字节等） |
| BET 重生成 | 逐字节相同 |
| HET/经典查找一致 | 是 |
| 体积 | 1108308→1100877 等，略小 |

“逐字节相同”意味着模型没有信息损失。这是它最值得信任的地方，也是我们修
`rebuild_het_bet_hashtable` 的直接依据。

## 4. 与我们当前实现的对照

我们的 `analysis/gui/inplace_patch.py`：

- `grow_tail()`：在 HET 之前插入新块，表区整体后移，**不动任何已有块偏移**；
- `append_block()`：新块写到块区末尾，保留块后 16 字节 MD5；
- `rebuild_het_bet_hashtable()`：重建 BET、经典哈希表、块表，但**HET 一律不动**；
  新增成员只进经典哈希表；代码注释记录了 2026-12 的失败实验：
  只改 HET 的 `max_count/block_table_size` 并往空桶插一条，游戏就报“无法打开地图”。

SC2Diff 的解释正好对上：HET 不是“往空桶插一条”就完事，它需要：

1. 重新计算 `entryCount / totalCount / tableSize / indexTableSize`；
2. 按 64 位 Jenkins 哈希重新分布 `nameHashes`（只存高 8 位）；
3. 重建 `indexBits`（每条 `indexSizeTotal` 位，空槽全 1）；
4. 重建 BET 的 `fileBits` / `nameHash2Bits` / flags；
5. 保持 `unknown08`、flags 小端、加密尾部；
6. 同步块表、`(attributes)`、经典哈希表（fallback）。

这比“插空桶”大得多，但也正是它能逐字节重生成的原因。

## 5. 可执行的修复方案（不抄代码）

在 `MPQInPlace` 里新增 `rebuild_het()`，与现有 `_sync_bet()` 并列：

```text
输入：self.blocks（含新增块）、names（块索引→名字）、原 HET 的
      nameHashBitSize/indexSize 参数（优先保留原值）
1. 对每个存活块的名字算 64 位 Jenkins 哈希（大小写/斜杠规范化）
2. entryCount = 存活块数
   totalCount = max(entryCount, (entryCount*4)//3)  # 与原表同规律
   indexSize = ceil(log2(blockCount)) 或保留原 indexSize
   indexTableSize = ((indexSize*totalCount)+7)//8
   tableSize = 32 + totalCount + indexTableSize
3. nameHashes[i] = 哈希高 8 位；空槽 0xFF
4. 开放寻址：start = hash % totalCount，线性探测；indexBits 写块索引，
   空槽写 (1<<indexSize)-1
5. 序列化 HET：HET_SIG + version=1 + dataSize + encrypt(body, key)
6. BET：重建 fileBits/nameHash2Bits/flags，保留 unknown08；
   flags 用小端写
7. 写回表区：HET 在原位置（若变大需要 grow_tail 预留），BET 同理；
   更新头部 HET/BET 指针、size64、块表、经典哈希表、attributes
```

验证顺序（不要一步到位）：

1. **只读回环**：解析原 HET → 重新序列化 → 与原字节逐字节比较（5 个真实样本）；
2. **无新增重打包**：解包→重打包→HET/BET 与原字节相同；
3. **新增一个成员**：重建 HET/BET/经典表/attributes，编辑器打开；
4. **游戏 `-run`/`-testmod` 进图**，再 Bank 断言；
5. 失败就退回“HET 不动”的现有路径，不能把图写坏。

## 6. 其他可借鉴

- **语义 diff 的身份键**：Objects 按 Id、Triggers 按 Id、GameData 按标签+id、
  本地化按键；同级元素顺序不承载语义。我们的 `validate`/`diff` 可以照这个口径。
- **`(attributes)` 按块索引**：我们 `_sync_attributes()` 已经按块索引，
  但要确认新增块后数组长度/零值规则与它一致。
- **`save-as`/`compare`**：它支持地图目录/归档互相转换和成员级 compare，
  可做我们 iterate 的“改动前后差异报告”。
- **编辑器验收**：它用 GUI kit 启动编辑器、枚举窗口、读 EditorLogs、处理依赖缺失
  模态框；只证明“编辑器能打开”，不证明游戏能跑。我们的 Bank 验收正好补后半段。

## 7. 短板 / 边界

- 只做容器/版本控制，不做 Data/技能/运行时生成。
- 编辑器验收不是游戏验收；没有 Bank。
- Rust 产品与 Python oracle 双实现，维护成本高。
- 对带 user data header 的归档、极端压缩组合的覆盖未知。
- MIT 许可，代码可复用，但仍建议“按文档自己实现 + 注明来源”，避免整段搬运。

## 8. 结论

SC2Diff 是我们**最应该先吃透**的同类：它把 HET/BET 从“不可触碰”变成了
“可逐字节重建”。如果我们把 `rebuild_het()` 做对，就能去掉“新增成员只在经典
哈希表可见”的临时方案，真正支持 add/delete/attributes 全量更新，
同时保留现有的原位扩容安全路径。
