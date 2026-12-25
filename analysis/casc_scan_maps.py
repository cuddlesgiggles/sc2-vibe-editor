"""全量扫描 SC2 的 CASC 存储，按 MPQ 魔数定位地图与模组文件。

不依赖 root 路径表：SC2 的 MNDX root 只存 ID->CKey 且上游解析器未完成，
因此改为按内容魔数枚举。命中结果写入 analysis/casc_maps.json。
"""
from __future__ import annotations

import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyCASC import r_cascfile, r_idx

DATA = r"I:\StarCraft II\SC2Data\data"
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "casc_maps.json")
MAGICS = {b"MPQ\x1a": "MPQ1A", b"MPQ\x1b": "MPQ1B"}


def main() -> int:
    entries = []
    for name in sorted(os.listdir(DATA)):
        if name.endswith(".idx"):
            entries.extend(r_idx(os.path.join(DATA, name)))
    print("[total] %d 条目" % len(entries), flush=True)

    hits = []
    fail = 0
    t0 = time.time()
    for i, ent in enumerate(entries, 1):
        try:
            head = r_cascfile(DATA + os.sep, ent.data_file, ent.offset, max_size=8)
        except Exception:
            fail += 1
            continue
        kind = MAGICS.get(head[:4])
        if kind:
            hits.append({
                "ekey": "%032x" % ent.ekey,
                "data_file": ent.data_file,
                "offset": ent.offset,
                "size": ent.compressed_size,
                "magic": kind,
            })
        if i % 20000 == 0:
            print("  [%d/%d] 命中 %d 失败 %d  %.0fs"
                  % (i, len(entries), len(hits), fail, time.time() - t0), flush=True)

    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump({"scanned": len(entries), "failed": fail, "hits": hits},
                  fh, ensure_ascii=False, indent=1)
    print("[done] 命中 %d 个 MPQ 容器, 失败 %d, 用时 %.0fs"
          % (len(hits), fail, time.time() - t0))
    print("[out] %s" % OUT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
