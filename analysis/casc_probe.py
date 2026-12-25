"""用 PyCASC 读取本机 SC2 的 CASC 存储，验证能否列出地图路径。

PyCASC 的 DirCASCReader 硬编码 `Data/data` 与 `Data/config`，
而 SC2 的存储目录叫 `SC2Data`。这里在临时目录里建一个
`Data` 目录联接（junction）指向真实 `SC2Data`，并复制 `.build.info`，
从而在不改动游戏安装目录的前提下复用该读取器。
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile

GAME_ROOT = r"I:\StarCraft II"
STORAGE_NAME = "SC2Data"


def make_shim() -> str:
    """构造一个带 .build.info 与 Data 联接的临时根目录。"""
    shim = os.path.join(tempfile.gettempdir(), "sc2_casc_shim")
    if os.path.isdir(shim):
        shutil.rmtree(shim, ignore_errors=True)
    os.makedirs(shim, exist_ok=True)

    build_info = os.path.join(GAME_ROOT, ".build.info")
    if not os.path.exists(build_info):
        raise SystemExit("找不到 .build.info: %s" % build_info)
    shutil.copy2(build_info, os.path.join(shim, ".build.info"))

    link = os.path.join(shim, "Data")
    target = os.path.join(GAME_ROOT, STORAGE_NAME)
    if not os.path.isdir(target):
        raise SystemExit("找不到存储目录: %s" % target)

    r = subprocess.run(["cmd", "/c", "mklink", "/J", link, target],
                       capture_output=True, text=True)
    if r.returncode != 0 or not os.path.isdir(link):
        raise SystemExit("建立目录联接失败: %s %s" % (r.stdout, r.stderr))
    return shim


def main() -> int:
    shim = make_shim()
    print("[shim] %s" % shim)

    from PyCASC import DirCASCReader

    print("[open] 正在解析 idx / encoding / root ...")
    cr = DirCASCReader(shim)
    print("[uid] %s" % cr.uid)

    names = cr.list_files()
    print("[files] 命名文件总数 = %d" % len(names))

    maps = [n for n in names if n.lower().endswith((".sc2map", ".sc2mod"))]
    print("[maps] .SC2Map/.SC2Mod = %d" % len(maps))
    for n in sorted(maps)[:20]:
        print("   ", n)

    return 0


if __name__ == "__main__":
    sys.exit(main())
