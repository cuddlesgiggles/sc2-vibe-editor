# -*- coding: utf-8 -*-
"""A1 启动路径矩阵：同一张带 Marine LifeMax=4242 覆盖的图，按不同 -run 参数组合启动。

判据不看像素：脚本在 InitMap 里把 CatalogFieldValueGet("Marine","LifeMax") 写进
Banks/AutobattlerProbe.SC2Bank。每次启动前删除该 Bank：
  文件不存在 / life=45  -> 地图 catalog 未合并
  life=4242             -> 地图 catalog 已合并（A1 成功）
"""
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ab_probe as P

MAP = os.path.join(P.OUT, os.environ.get("A1_FILE", "pc3.SC2Map"))
NAME = os.environ.get("A1_NAME", "pc3.SC2Map")
BANK = r"C:\Users\cuddl\Documents\StarCraft II\Banks\AutobattlerProbe.SC2Bank"
WAIT = float(os.environ.get("A1_WAIT", "18"))


def read_bank():
    if not os.path.exists(BANK):
        return None
    try:
        root = ET.parse(BANK).getroot()
        out = {}
        for sec in root.findall("Section"):
            for key in sec.findall("Key"):
                val = key.find("Value")
                out["%s/%s" % (sec.get("name"), key.get("name"))] = \
                    val.get("int") if val is not None else None
        return out
    except Exception as exc:
        return {"parse_error": str(exc)}


def run_case(tag, extra, melee="Void", wait=WAIT):
    dst = os.path.join(P.TEST, NAME)
    os.makedirs(P.TEST, exist_ok=True)
    P.kill_game()
    time.sleep(1.0)
    shutil.copyfile(MAP, dst)
    try:
        os.remove(BANK)
    except FileNotFoundError:
        pass
    args = [P.SWITCH, "-run", "Test\\" + NAME,
            "-displaymode", "0", "-windowed", "-preload", "1",
            "-NoUserCheats", "-reloadcheck"]
    if melee:
        args += ["-meleeMod", melee]
    args += ["-difficulty", "2", "-speed", "2"] + extra
    print("[%s] %s" % (tag, " ".join(args[1:])))
    proc = subprocess.run(args, cwd=P.ROOT, capture_output=True, text=True)
    if proc.returncode != 0:
        print("    switcher rc=%s out=%r err=%r" % (proc.returncode,
                                                    (proc.stdout or "")[:200],
                                                    (proc.stderr or "")[:200]))
    appeared = P.wait_window(90)
    print("    窗口=%s" % appeared)
    time.sleep(wait)
    try:
        im, p = P.grab("a1_%s.png" % tag)
        if im is not None:
            blk, cols = P.metrics(im)
            print("    black=%.3f colors=%d shot=%s" % (blk, cols, os.path.basename(p)))
    except P.NotForeground:
        print("    PrintWindow/前台均不可用（不影响 Bank 判据）")
    P.kill_game()
    bank = read_bank()
    print("    bank=%s" % bank)
    return bank


def main():
    cases = [
        ("r1_control", [], "Void"),
        ("r2_testmod_map", ["-testmod", os.path.join(P.TEST, NAME)], "Void"),
        ("r3_testmod_map_liberty", ["-testmod", os.path.join(P.TEST, NAME)], "Liberty"),
        ("r4_source_map", ["-source", os.path.join(P.TEST, NAME)], "Void"),
        ("r5_testmod_sc2mod", ["-testmod", r"I:\StarCraft II\Mods\AgentProbe.SC2Mod"], "Void"),
        ("r6_arc_testmod", ["-testmod", r"I:\StarCraft II\Mods\AgentProbe.SC2Mod"], None),
        ("r7_arc_plain", [], None),
        ("r8_testmod_doc", ["-testmod", r"I:\StarCraft II\Mods\AgentDoc.SC2Mod"], "Void"),
    ]
    results = {}
    for tag, extra, melee in cases:
        if os.environ.get("A1_ONLY") and tag not in os.environ["A1_ONLY"].split(","):
            continue
        results[tag] = run_case(tag, extra, melee)
    print("\n=== 汇总 ===")
    for tag, bank in results.items():
        life = (bank or {}).get("probe/life")
        print("%-22s life=%s bank=%s" % (tag, life, bank))


if __name__ == "__main__":
    main()
