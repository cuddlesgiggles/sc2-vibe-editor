# -*- coding: utf-8 -*-
"""打开编辑器的 Data 模块并截图，看看能否走原生数据编辑路径。"""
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
SRC = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\runtime_acceptance\arcade_baseline.SC2Map"
DST = os.path.join(P.TEST, "dat_native.SC2Map")
SHOT = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui\editor_data.png"
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()


def log(*a):
    print(*a, flush=True)


def wins(pid, needle=None):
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
        c = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(h, c, 128)
        if t.value and (needle is None or needle.lower() in t.value.lower()):
            out.append((h, t.value, c.value))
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
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.5)
    return u32.GetForegroundWindow() == hwnd


def shot(hwnd, path):
    """PrintWindow 抓编辑器窗口（编辑器不是 D3D 全屏，通常可抓）。"""
    import ctypes
    g32 = ctypes.windll.gdi32
    cr = wintypes.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(cr))
    w, h = cr.right, cr.bottom
    hdc = u32.GetDC(hwnd)
    mem = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, w, h)
    old = g32.SelectObject(mem, bmp)
    ok = u32.PrintWindow(hwnd, mem, 2)

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    bi = BIH()
    bi.biSize = ctypes.sizeof(BIH)
    bi.biWidth = w
    bi.biHeight = -h
    bi.biPlanes = 1
    bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g32.SelectObject(mem, old)
    g32.DeleteObject(bmp)
    g32.DeleteDC(mem)
    u32.ReleaseDC(hwnd, hdc)
    if not ok:
        return False
    from PIL import Image
    im = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")
    im.save(path)
    return True


def main():
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(2)
    shutil.copyfile(SRC, DST)
    proc = subprocess.Popen([EDITOR, DST, "-uid", "s2_cn"], cwd=SUPPORT)
    log("pid", proc.pid)
    terrain = None
    t0 = time.time()
    while time.time() - t0 < 300:
        w = wins(proc.pid, "Terrain")
        if w:
            terrain = w[0][0]
            break
        time.sleep(2)
    if not terrain:
        log("no terrain")
        return 2
    time.sleep(3)
    tips = wins(proc.pid, "Editor Tips")
    if tips:
        close_tips(tips[0][0])
    log("activate", activate(terrain))
    u32.keybd_event(0x70, 0, 0, 0)   # F7
    u32.keybd_event(0x70, 0, 2, 0)
    log("F7 sent")
    time.sleep(4)
    for h, t, c in wins(proc.pid):
        log("win:", hex(h), repr(t), c)
    log("shot", shot(terrain, SHOT), SHOT)
    return 0


if __name__ == "__main__":
    sys.exit(main())
