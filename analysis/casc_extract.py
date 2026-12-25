"""把 casc_maps.json 命中的 MPQ 容器导出为 .SC2Map，并尝试读取地图名。

导出后调用 editor_agent 的 inspect 逻辑之外更轻的方式：
直接解析 MPQ 里的 DocumentHeader 拿地图标题，避免逐个起子进程。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PyCASC import r_cascfile

DATA = r"I:\StarCraft II\SC2Data\data"
HITS = os.path.join(HERE, "casc_maps.json")
OUTDIR = os.path.join(HERE, "..", "mod", "casc_dump")


def main() -> int:
    with open(HITS, "r", encoding="utf-8") as fh:
        payload = json.load(fh)
    hits = payload["hits"]
    print("[hits] %d" % len(hits))

    os.makedirs(OUTDIR, exist_ok=True)
    ok = 0
    for h in hits:
        ekey = h["ekey"]
        dst = os.path.join(OUTDIR, ekey + ".SC2Map")
        if os.path.exists(dst):
            ok += 1
            continue
        try:
            data = r_cascfile(DATA + os.sep, h["data_file"], h["offset"])
        except Exception as exc:
            print("  [err] %s %s" % (ekey[:12], exc))
            continue
        if not data[:4].startswith(b"MPQ"):
            print("  [skip] %s 非 MPQ 头" % ekey[:12])
            continue
        with open(dst, "wb") as fh:
            fh.write(data)
        ok += 1
        print("  [dump] %s  %.1f KB" % (ekey[:12], len(data) / 1024))

    print("[done] 导出 %d 个到 %s" % (ok, os.path.abspath(OUTDIR)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
