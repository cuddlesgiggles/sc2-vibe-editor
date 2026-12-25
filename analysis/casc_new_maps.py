"""对比 CASC 扫描基线与当前结果，导出新增的 MPQ 容器并尝试识别地图。

用法：
    ./.venv-casc/Scripts/python.exe analysis/casc_new_maps.py [基线json]

基线默认 analysis/casc_maps_baseline_20261206.json，
当前结果默认 analysis/casc_maps.json（由 casc_scan_maps.py 生成）。
"""
from __future__ import annotations

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

from PyCASC import r_cascfile

DATA = r"I:\StarCraft II\SC2Data\data"
CUR = os.path.join(HERE, "casc_maps.json")
DEFAULT_BASE = os.path.join(HERE, "casc_maps_baseline_20261206.json")
OUTDIR = os.path.join(ROOT, "mod", "casc_dump")


def load(path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def main() -> int:
    base_path = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE
    if not os.path.exists(base_path):
        print("[err] 找不到基线 %s" % base_path)
        return 2

    base = {h["ekey"] for h in load(base_path)["hits"]}
    cur_payload = load(CUR)
    cur = cur_payload["hits"]
    new = [h for h in cur if h["ekey"] not in base]

    print("[base] %d 命中    [now] %d 命中    [new] %d" % (len(base), len(cur), len(new)))
    if not new:
        print("[结论] 没有新增 MPQ 容器 —— 地图未落盘")
        return 0

    os.makedirs(OUTDIR, exist_ok=True)
    dumped = []
    for h in new:
        ekey = h["ekey"]
        dst = os.path.join(OUTDIR, ekey + ".SC2Map")
        if not os.path.exists(dst):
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
        dumped.append((ekey, dst))
        print("  [dump] %s  %.1f KB  %s" % (ekey[:12], h["size"] / 1024, h["magic"]))

    print("[识别] 尝试读取地图元数据")
    try:
        from analysis.editor_agent import AgentMapEditor
    except Exception as exc:  # pragma: no cover
        print("  [warn] 无法导入 editor_agent: %s" % exc)
        return 0

    for ekey, dst in dumped:
        try:
            ed = AgentMapEditor(dst)
            info = ed.document_info()
            name = None
            for k, v in (info.get("fields") or {}).items():
                if k.lower().endswith("name") and v:
                    name = v
                    break
            deps = [d.get("raw", "")[:52] for d in info.get("dependencies", [])][:3]
            print("  %-14s name=%s" % (ekey[:12], name or "(未取到)"))
            for d in deps:
                print("      dep: %s" % d)
        except Exception as exc:
            print("  %-14s 解析失败: %s: %s" % (ekey[:12], type(exc).__name__, str(exc)[:60]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
