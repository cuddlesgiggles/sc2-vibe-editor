"""记录 CASC 与地图缓存的状态快照，用于"下载大厅地图前后"的差量对比。

快照内容：
- SC2Data/data 下每个索引/数据文件的大小与修改时间
- 各 idx 的条目数与全局唯一条目数
- Maps\\Cache 下每个条目的实际体积（区分是否只有 hardTile.bin）
- 用户地图目录、录像目录的文件清单

用法：
    python analysis/casc_baseline.py save      # 存基线
    python analysis/casc_baseline.py diff      # 与基线对比
"""
from __future__ import annotations

import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from PyCASC import r_idx

GAME_ROOT = r"I:\StarCraft II"
DATA = os.path.join(GAME_ROOT, "SC2Data", "data")
CACHE = os.path.join(os.environ["ProgramData"], "Blizzard Entertainment",
                     "StarCraft II", "Maps", "Cache")
DOCS = os.path.join(os.path.expanduser("~"), "Documents", "StarCraft II")
SNAP = os.path.join(HERE, "casc_baseline.json")


def _dir_fingerprint(path: str) -> dict:
    if not os.path.isdir(path):
        return {}
    out = {}
    for name in sorted(os.listdir(path)):
        full = os.path.join(path, name)
        st = os.stat(full)
        out[name] = {"size": st.st_size, "mtime": int(st.st_mtime)}
    return out


def _cache_fingerprint() -> dict:
    if not os.path.isdir(CACHE):
        return {}
    out = {}
    for name in sorted(os.listdir(CACHE)):
        full = os.path.join(CACHE, name)
        total = files = 0
        for root, _dirs, names in os.walk(full):
            for fn in names:
                total += os.path.getsize(os.path.join(root, fn))
                files += 1
        out[name] = {"bytes": total, "files": files,
                     "mtime": int(os.stat(full).st_mtime)}
    return out


def snapshot() -> dict:
    counts = {}
    uniq = set()
    if os.path.isdir(DATA):
        for name in sorted(os.listdir(DATA)):
            if not name.endswith(".idx"):
                continue
            ents = r_idx(os.path.join(DATA, name))
            counts[name] = len(ents)
            for e in ents:
                uniq.add(e.ekey)
    return {
        "taken_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "data_files": _dir_fingerprint(DATA),
        "idx_entry_counts": counts,
        "unique_entries": len(uniq),
        "map_cache": _cache_fingerprint(),
        "user_maps": _dir_fingerprint(os.path.join(DOCS, "Maps")),
        "replays": sorted(os.listdir(os.path.join(DOCS, "Replays", "Multiplayer"))
                          ) if os.path.isdir(os.path.join(DOCS, "Replays", "Multiplayer")) else [],
    }


def cmd_save() -> int:
    snap = snapshot()
    with open(SNAP, "w", encoding="utf-8") as fh:
        json.dump(snap, fh, ensure_ascii=False, indent=1)
    print("[save] %s" % SNAP)
    print("[save] 唯一条目 %d，索引文件 %d，缓存条目 %d"
          % (snap["unique_entries"], len(snap["idx_entry_counts"]),
             len(snap["map_cache"])))
    return 0


def cmd_diff() -> int:
    if not os.path.exists(SNAP):
        raise SystemExit("没有基线，先运行 save")
    with open(SNAP, "r", encoding="utf-8") as fh:
        old = json.load(fh)
    new = snapshot()
    print("[baseline] %s   唯一条目 %d" % (old["taken_at"], old["unique_entries"]))
    print("[now]      %s   唯一条目 %d" % (new["taken_at"], new["unique_entries"]))
    delta = new["unique_entries"] - old["unique_entries"]
    print("[delta]    条目变化 %+d" % delta)

    print("--- 索引/数据文件变化 ---")
    for key in ("data_files",):
        for name, info in new[key].items():
            prev = old.get(key, {}).get(name)
            if prev is None:
                print("  新增 %-24s %d B" % (name, info["size"]))
            elif prev["size"] != info["size"]:
                print("  变化 %-24s %d -> %d B" % (name, prev["size"], info["size"]))

    print("--- 地图缓存变化 ---")
    for name, info in new["map_cache"].items():
        prev = old.get("map_cache", {}).get(name)
        if prev is None:
            print("  新增 %s  %.1f KB / %d files"
                  % (name[:28], info["bytes"] / 1024, info["files"]))
        elif prev["bytes"] != info["bytes"] or prev["files"] != info["files"]:
            print("  变化 %s  %.1f KB -> %.1f KB"
                  % (name[:28], prev["bytes"] / 1024, info["bytes"] / 1024))

    print("--- 用户地图目录 ---")
    for name, info in new["user_maps"].items():
        if name not in old.get("user_maps", {}):
            print("  新增 %s  %d B" % (name, info["size"]))

    print("--- 新录像 ---")
    for name in new["replays"]:
        if name not in old.get("replays", []):
            print("  新增 %s" % name)
    return 0


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "save"
    sys.exit(cmd_save() if cmd == "save" else cmd_diff())
