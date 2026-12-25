"""绕过 PyCASC 的 root 解析，直接构建 EKey 索引表。

PyCASC 的 MNDX root 解析器是半成品（parse_mndx_root 直接 return []），
因此这里只做「.build.info + build config + data/*.idx」三步，
得到 ekey -> (数据文件号, 偏移, 压缩长度) 的完整映射。

用途：验证 Maps\\Cache 下 .s2ma 目录名是否就是 CASC 里的密钥，
从而跳过路径表直接定位条目。
"""
from __future__ import annotations

import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyCASC import r_idx
from PyCASC.utils.blizzutils import parse_build_config, parse_config, prefix_hash

GAME_ROOT = r"I:\StarCraft II"
STORAGE = os.path.join(GAME_ROOT, "SC2Data")
CACHE = os.path.join(os.environ["ProgramData"], "Blizzard Entertainment",
                     "StarCraft II", "Maps", "Cache")


def load_index() -> dict[int, object]:
    with open(os.path.join(GAME_ROOT, ".build.info"), "r") as fh:
        build_file = parse_config(fh.read())[0]
    cfg_path = os.path.join(STORAGE, "config", prefix_hash(build_file["Build Key"]))
    with open(cfg_path, "r") as fh:
        cfg = parse_build_config(fh.read())

    print("[uid] %s" % cfg["build-uid"])

    data_dir = os.path.join(STORAGE, "data")
    table: dict[int, object] = {}
    n_idx = 0
    for name in os.listdir(data_dir):
        if not name.endswith(".idx"):
            continue
        n_idx += 1
        for ent in r_idx(os.path.join(data_dir, name)):
            if ent.ekey not in table:
                table[ent.ekey] = ent
    print("[idx] %d 个索引文件, %d 个唯一条目" % (n_idx, len(table)))
    return table


def cache_names() -> list[str]:
    if not os.path.isdir(CACHE):
        return []
    return sorted(n for n in os.listdir(CACHE) if n.endswith(".s2ma"))


def main() -> int:
    table = load_index()
    names = cache_names()
    print("[cache] %d 个 .s2ma 条目" % len(names))

    hit_prefix = hit_suffix = 0
    for n in names:
        stem = n[: -len(".s2ma")]
        if len(stem) != 64:
            continue
        raw = bytes.fromhex(stem)
        for label, chunk in (("前16字节", raw[:16]), ("后16字节", raw[16:])):
            key = int.from_bytes(chunk, "big")
            key_le = int.from_bytes(chunk, "little")
            if key in table or key_le in table:
                if label == "前16字节":
                    hit_prefix += 1
                else:
                    hit_suffix += 1
                print("  命中 %s %s" % (label, stem[:16]))
                break
    print("[结论] 前缀命中 %d / 后缀命中 %d / 总数 %d"
          % (hit_prefix, hit_suffix, len(names)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
