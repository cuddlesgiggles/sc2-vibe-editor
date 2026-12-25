# -*- coding: utf-8 -*-
"""A1-编辑器路径：不开焦点，用 WM_COMMAND 触发编辑器 Test Document，观察：
1) 编辑器实际传给游戏的命令行（ExecuteInfo.txt / 进程命令行）；
2) 游戏里 Marine LifeMax 是否变成 4242（Bank 判据）；
3) Test Document 导出的地图副本（Maps\\Test\\EditorTest*.SC2Map）是否与源图内容一致。
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import ab_probe as P

EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
SUPPORT = r"I:\StarCraft II\Support64"
MAP_SRC = os.path.join(P.OUT, "pc3.SC2Map")
MAP_DST = os.path.join(P.TEST, "pc3.SC2Map")
BANK = r"C:\Users\cuddl\Documents\StarCraft II\Banks\AutobattlerProbe.SC2Bank"
EXECINFO = r"C:\Users\cuddl\Documents\StarCraft II\ExecuteInfo.txt"
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()


def P_(*args):
    print(*args, flush=True)


def kill_all():
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(2.0)


def window_titles(pid=None, needle=None):
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        if pid is not None:
            v = wintypes.DWORD()
            u32.GetWindowThreadProcessId(hwnd, ctypes.byref(v))
            if v.value != pid:
                return True
        title = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, title, 512)
        if title.value and (needle is None or needle.lower() in title.value.lower()):
            out.append((hwnd, title.value))
        return True

    u32.EnumWindows(cb, 0)
    return out


def read_bank():
    if not os.path.exists(BANK):
        return None
    import xml.etree.ElementTree as ET
    root = ET.parse(BANK).getroot()
    out = {}
    for sec in root.findall("Section"):
        for key in sec.findall("Key"):
            val = key.find("Value")
            out["%s/%s" % (sec.get("name"), key.get("name"))] = \
                val.get("int") if val is not None else None
    return out


def main():
    kill_all()
    os.makedirs(P.TEST, exist_ok=True)
    shutil.copyfile(MAP_SRC, MAP_DST)
    try:
        os.remove(BANK)
    except FileNotFoundError:
        pass
    before_exec = open(EXECINFO, "rb").read() if os.path.exists(EXECINFO) else b""
    open(os.path.join(P.OUT, "execinfo_before.txt"), "wb").write(before_exec)

    proc = subprocess.Popen([EDITOR, MAP_DST, "-uid", "s2_cn"], cwd=SUPPORT)
    P_("编辑器 pid=%d，等待地图加载..." % proc.pid)

    terrain = None
    t0 = time.time()
    while time.time() - t0 < 360:
        if proc.poll() is not None:
            P_("编辑器提前退出 rc=", proc.returncode)
            return 2
        wins = window_titles(pid=proc.pid, needle="Terrain")
        if wins:
            terrain = wins[0][0]
            P_("Terrain 窗口:", hex(terrain), wins[0][1])
            break
        time.sleep(2.0)
    if not terrain:
        P_("360s 内没等到 Terrain 窗口")
        kill_all()
        return 2

    ok = u32.PostMessageW(terrain, 0x0111, 0x1E, 0)
    P_("PostMessage Test Document:", bool(ok))

    game = None
    t0 = time.time()
    while time.time() - t0 < 180:
        wins = window_titles(needle=None)
        cand = [w for w in wins if w[1] == "StarCraft II"]
        if cand:
            game = cand[0][0]
            break
        if proc.poll() is not None:
            P_("编辑器在启动游戏前退出 rc=", proc.returncode)
            break
        time.sleep(1.0)
    P_("游戏窗口:", hex(game) if game else None)

    if game:
        time.sleep(20)
        try:
            im, p = P.grab("a1_editor_testdoc.png")
            if im is not None:
                blk, cols = P.metrics(im)
                P_("black=%.3f colors=%d shot=%s" % (blk, cols, os.path.basename(p)))
        except P.NotForeground:
            P_("截图不可用（不影响 Bank 判据）")
        P.kill_game()

    bank = read_bank()
    P_("Bank:", bank)

    time.sleep(2.0)
    exec_after = open(EXECINFO, "rb").read() if os.path.exists(EXECINFO) else b""
    open(os.path.join(P.OUT, "execinfo_after.txt"), "wb").write(exec_after)
    P_("ExecuteInfo before:", before_exec.decode("mbcs", "replace").strip())
    P_("ExecuteInfo after :", exec_after.decode("mbcs", "replace").strip())

    # 编辑器导出的测试图副本
    for name in sorted(os.listdir(P.TEST)):
        if name.lower().startswith("editortest"):
            fp = os.path.join(P.TEST, name)
            P_("导出副本:", name, os.path.getsize(fp), time.strftime("%H:%M:%S", time.localtime(os.path.getmtime(fp))))

    kill_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
