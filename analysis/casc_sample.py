"""抽样验证 CASC 条目读取是否可用，并估算按魔数扫描地图的成本。

不依赖 root（路径表），只用 idx 给出的 ekey/offset/压缩长度，
读取每个条目的首块，检查 BLTE 容器魔数与内层 MPQ 魔数。
"""
from __future__ import annotations

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyCASC import r_cascfile, r_idx

DATA = r"I:\StarCraft II\SC2Data\data"
SAMPLE = 200


def main() -> int:
    entries = []
    for name in sorted(os.listdir(DATA)):
        if name.endswith(".idx"):
            entries.extend(r_idx(os.path.join(DATA, name)))
    print("[total] %d 条目" % len(entries))

    step = max(1, len(entries) // SAMPLE)
    sample = entries[::step][:SAMPLE]

    ok = fail = blte = mpq = 0
    t0 = time.time()
    samples = []
    for ent in sample:
        try:
            head = r_cascfile(DATA + os.sep, ent.data_file, ent.offset, max_size=64)
        except Exception as exc:
            fail += 1
            if fail <= 3:
                print("  [err] file=%d off=%d : %s" % (ent.data_file, ent.offset, exc))
            continue
        ok += 1
        if head[:4] == b"BLTE":
            blte += 1
        if head[:4] == b"MPQ\x1a":
            mpq += 1
            samples.append(head[:8])
    dt = time.time() - t0
    print("[read] ok=%d fail=%d  BLTE=%d  MPQ=%d" % (ok, fail, blte, mpq))
    print("[speed] %.1f ms/条 -> 全量约 %.1f 分钟"
          % (dt / max(ok, 1) * 1000, dt / max(ok, 1) * len(entries) / 60))
    return 0


if __name__ == "__main__":
    sys.exit(main())
