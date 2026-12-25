# -*- coding: utf-8 -*-
"""按自定义参数启动地图并截屏（ab_probe 的变体：不带 -meleeMod）。"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ab_probe


def run_custom(mp, wait, extra_args):
    name = os.path.basename(mp)
    os.makedirs(ab_probe.TEST, exist_ok=True)
    shutil.copyfile(mp, os.path.join(ab_probe.TEST, name))
    ab_probe.kill_game()
    time.sleep(1.0)
    args = [ab_probe.SWITCH, "-run", "Test\\" + name, "-displaymode", "0", "-windowed",
            "-preload", "1", "-NoUserCheats", "-reloadcheck", "-difficulty", "2",
            "-speed", "2"] + extra_args
    subprocess.run(args, cwd=ab_probe.MAPS, capture_output=True)
    if not ab_probe.wait_window(90):
        print("    窗口未出现")
    time.sleep(wait)
    im, p = ab_probe.grab("custom_%s.png" % os.path.splitext(name)[0])
    ab_probe.kill_game()
    return im, p


if __name__ == "__main__":
    mp = sys.argv[1]
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else 20.0
    extra = sys.argv[3:]
    im, p = run_custom(mp, wait, extra)
    print("OK" if im else "CRASH", ab_probe.metrics(im) if im else "", p)
