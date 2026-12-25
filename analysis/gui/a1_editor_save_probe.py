# -*- coding: utf-8 -*-
"""让编辑器打开 pc3 的副本并按 Ctrl+S 保存，看看编辑器会不会补出数据空间元数据
（Base.SC2Data\\GameData.xml 或 DocumentHeader/GameData.version 变化）。"""
import ctypes
import hashlib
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
SRC = os.path.join(P.OUT, "pc3.SC2Map")
DST = os.path.join(P.TEST, "pc3_edit.SC2Map")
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
        cls = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(h, cls, 64)
        if t.value and (needle is None or needle.lower() in t.value.lower()):
            out.append((h, t.value, cls.value))
        return True

    u32.EnumWindows(cb, 0)
    return out


def close_tips(hwnd):
    u32.PostMessageW(hwnd, 0x0010, 0, 0)
    time.sleep(0.6)
    if u32.IsWindow(hwnd):
        u32.PostMessageW(hwnd, 0x0111, 11, 0)
        time.sleep(0.4)


def activate(hwnd):
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.15)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.4)
    return u32.GetForegroundWindow() == hwnd


def send_ctrl(key):
    u32.keybd_event(0x11, 0, 0, 0)
    u32.keybd_event(key, 0, 0, 0)
    time.sleep(0.1)
    u32.keybd_event(key, 0, 2, 0)
    u32.keybd_event(0x11, 0, 2, 0)


def member_view(path):
    from mpyq import MPQArchive
    a = MPQArchive(path)
    return {f.decode("utf8", "replace"): a.read_file(f) for f in a.files}


def main():
    kill_all()
    shutil.copyfile(SRC, DST)
    before = member_view(DST)
    proc = subprocess.Popen([EDITOR, DST, "-uid", "s2_cn"], cwd=SUPPORT)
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
    log("激活:", activate(terrain))
    send_ctrl(0x53)   # Ctrl+S
    log("已发送 Ctrl+S")
    time.sleep(6)
    dialogs = [(h, t, c) for h, t, c in wins_of(proc.pid) if c == "#32770" and "Terrain" not in t]
    log("保存后对话框:", dialogs)
    for h, t, c in dialogs:
        log("  关闭对话框:", t)
        u32.PostMessageW(h, 0x0010, 0, 0)
        time.sleep(0.4)
        if u32.IsWindow(h):
            u32.PostMessageW(h, 0x0111, 7, 0)   # IDNO（不保存）
    # 关编辑器
    u32.PostMessageW(terrain, 0x0010, 0, 0)
    t0 = time.time()
    while time.time() - t0 < 30:
        if proc.poll() is not None:
            break
        dlg = [(h, t, c) for h, t, c in wins_of(proc.pid) if c == "#32770" and "Terrain" not in t]
        if dlg:
            log("退出对话框:", dlg)
            for h, t, c in dlg:
                u32.PostMessageW(h, 0x0111, 7, 0)
        time.sleep(1)
    log("编辑器退出 rc=", proc.poll())
    if proc.poll() is None:
        subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    after = member_view(DST)
    log("保存后 sha:", hashlib.sha256(open(DST, "rb").read()).hexdigest()[:16],
        "size:", os.path.getsize(DST))
    log("成员数 before=%d after=%d" % (len(before), len(after)))
    log("新增成员:", sorted(set(after) - set(before)))
    log("消失成员:", sorted(set(before) - set(after)))
    for name in sorted(set(before) & set(after)):
        if before[name] != after[name]:
            log("内容变化:", name, len(before[name]), "->", len(after[name]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
