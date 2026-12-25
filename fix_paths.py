# -*- coding: utf-8 -*-
"""把代码里的硬编码路径替换成新机器上的路径。

用法:
    python fix_paths.py --game "D:\\StarCraft II" --proj "D:\\projects\\sc2"
    python fix_paths.py --game "D:\\StarCraft II" --proj "D:\\projects\\sc2" --user "C:\\Users\\you"

不传的参数保持原值（--user 默认取当前用户目录）。
只改 analysis/ 下的 .py，不动数据文件。
"""
import argparse
import os
from pathlib import Path

OLD = {
    "game": r"F:\StarCraft II",
    "proj": r"F:\projects\starcarft逆向",
    "user": r"C:\Users\hp",
}
OLD_SLASH = {
    "game": "F:/StarCraft II",
    "proj": "F:/projects/starcarft逆向",
    "user": "C:/Users/hp",
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--game", default=None, help=r"游戏安装目录，如 D:\StarCraft II")
    ap.add_argument("--proj", default=None, help="项目根目录")
    ap.add_argument("--user", default=None, help="用户目录（默认当前用户）")
    args = ap.parse_args()

    new = {}
    if args.game:
        new["game"] = args.game.rstrip("\\/")
    if args.proj:
        new["proj"] = args.proj.rstrip("\\/")
    new["user"] = (args.user or os.path.expanduser("~")).rstrip("\\/")

    root = Path(__file__).resolve().parent
    targets = list((root / "analysis").glob("*.py"))
    targets += list((root / "analysis" / "gui").glob("*.py"))

    changed = 0
    for p in targets:
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        orig = text
        for key, value in new.items():
            text = text.replace(OLD[key], value)
            text = text.replace(OLD_SLASH[key], value.replace("\\", "/"))
        if text != orig:
            p.write_text(text, encoding="utf-8")
            changed += 1
            print("  改:", p.relative_to(root))

    print("完成，共修改 %d 个文件" % changed)
    print("  游戏 -> %s" % new.get("game", OLD["game"] + "（未改）"))
    print("  项目 -> %s" % new.get("proj", OLD["proj"] + "（未改）"))
    print("  用户 -> %s" % new["user"])
    print()
    print("还需手动确认: analysis/gui/inplace_patch.py 顶部若仍残留 Python312 的")
    print("sys.path.insert 行，直接删掉（pip 装好 mpyq 即可）。")


if __name__ == "__main__":
    main()
