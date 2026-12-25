# -*- coding: utf-8 -*-
"""编辑器 Test Document 定论实验：
- 关掉 Editor Tips 模态框后，用 WM_COMMAND 23 触发 Test Document；
- 启动前删除 Bank，确保读到的是本次运行写出的值；
- 记录游戏进程命令行（wmic，读不到就跳过）、ExecuteInfo、Test 目录新增文件；
- 若编辑器导出 EditorTest*.SC2Map，检查它是否保留 UnitData(LifeMax=4242)。
"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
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
SHOTS = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui"
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()


def log(*a):
    print(*a, flush=True)


def kill_all():
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(2.0)


def wins_of(pid, needle=None):
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        v = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(v))
        if v.value != pid:
            return True
        t = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(h, t, 512)
        if t.value and (needle is None or needle.lower() in t.value.lower()):
            out.append((h, t.value))
        return True

    u32.EnumWindows(cb, 0)
    return out


def close_tips(hwnd):
    u32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(0.6)
    if u32.IsWindow(hwnd):
        u32.PostMessageW(hwnd, 0x0111, 11, 0)   # IDOK
        time.sleep(0.4)


def activate(hwnd):
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.15)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    return u32.GetForegroundWindow() == hwnd


def read_bank():
    if not os.path.exists(BANK):
        return None
    root = ET.parse(BANK).getroot()
    out = {}
    for sec in root.findall("Section"):
        for key in sec.findall("Key"):
            val = key.find("Value")
            out["%s/%s" % (sec.get("name"), key.get("name"))] = \
                val.get("int") if val is not None else None
    return out


def game_cmdline():
    for cmd in (["wmic", "process", "where", "name='SC2_x64.exe'", "get", "CommandLine", "/format:list"],
                ["powershell", "-NoProfile", "-Command",
                 "Get-CimInstance Win32_Process -Filter \"Name='SC2_x64.exe'\" | Select-Object -ExpandProperty CommandLine"]):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
            txt = (r.stdout or "").strip()
            if "SC2" in txt or "-run" in txt:
                return txt
        except Exception as exc:
            log("cmdline via", cmd[0], "失败:", exc)
    return None


def inspect_map(path, tag):
    try:
        from mpyq import MPQArchive
        a = MPQArchive(path)
        names = [f.decode("utf8", "replace") for f in a.files]
        log("%s 成员数=%d" % (tag, len(names)))
        log("%s SC2Data: %s" % (tag, [n for n in names if "SC2Data" in n][:8]))
        ud = [n for n in names if n.lower().endswith("unitdata.xml")]
        if ud:
            data = a.read_file(ud[0])
            log("%s UnitData 4242=%s len=%d" % (tag, b"4242" in data, len(data)))
        ms = [n for n in names if n.lower().endswith("mapscript.galaxy")]
        if ms:
            script = a.read_file(ms[0])
            log("%s MapScript 含 Marine LifeMax 读取=%s" % (tag, b'c_unitPropLifeMax' in script or b'"LifeMax"' in script))
    except Exception as exc:
        log("%s 检查失败: %s" % (tag, exc))


def main():
    kill_all()
    shutil.copyfile(MAP_SRC, MAP_DST)
    try:
        os.remove(BANK)
    except FileNotFoundError:
        pass
    before_files = set(os.listdir(P.TEST))
    before_exec = open(EXECINFO, "rb").read() if os.path.exists(EXECINFO) else b""

    proc = subprocess.Popen([EDITOR, MAP_DST, "-uid", "s2_cn"], cwd=SUPPORT)
    log("编辑器 pid=%d" % proc.pid)
    terrain = None
    t0 = time.time()
    while time.time() - t0 < 300:
        w = wins_of(proc.pid, "Terrain")
        if w:
            terrain = w[0][0]
            break
        time.sleep(2)
    if not terrain:
        log("Terrain 未出现")
        kill_all()
        return 2
    time.sleep(3)
    tips = wins_of(proc.pid, "Editor Tips")
    if tips:
        close_tips(tips[0][0])
    log("激活 Terrain:", activate(terrain))
    log("发送 WM_COMMAND 23")
    u32.PostMessageW(terrain, 0x0111, 23, 0)

    started = False
    t0 = time.time()
    while time.time() - t0 < 90:
        r = subprocess.run(["tasklist"], capture_output=True)
        if b"SC2_x64.exe" in (r.stdout or b""):
            started = True
            log("游戏进程出现 @%ds" % int(time.time() - t0))
            break
        time.sleep(2)
    if started:
        cl = game_cmdline()
        log("游戏命令行:", cl)
        time.sleep(20)
        try:
            im, p = P.grab("a1_editor_testdoc_final.png")
            if im is not None:
                blk, cols = P.metrics(im)
                log("black=%.3f colors=%d" % (blk, cols))
        except P.NotForeground:
            log("游戏截图不可用")
        log("Bank:", read_bank())
        P.kill_game()
    else:
        log("未看到游戏进程")

    time.sleep(2)
    log("ExecuteInfo before:", before_exec.decode("mbcs", "replace").strip()[:200])
    if os.path.exists(EXECINFO):
        log("ExecuteInfo after :", open(EXECINFO, "rb").read().decode("mbcs", "replace").strip()[:600])
    new_files = sorted(set(os.listdir(P.TEST)) - before_files)
    log("Test 目录新增:", new_files)
    for name in new_files:
        if name.lower().endswith(".sc2map"):
            inspect_map(os.path.join(P.TEST, name), "导出图")
            if os.path.getsize(os.path.join(P.TEST, name)) < 2_000_000:
                shutil.copyfile(os.path.join(P.TEST, name),
                                os.path.join(P.OUT, "editortest_export.SC2Map"))
    kill_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
