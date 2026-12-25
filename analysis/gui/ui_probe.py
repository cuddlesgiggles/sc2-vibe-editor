# -*- coding: utf-8 -*-
"""启动 SC2 客户端 UI 并抓窗口截图，供后续坐标点击。"""
import ctypes
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

ROOT = r"I:\StarCraft II"
GAME = os.path.join(ROOT, "Versions", "Base98370", "SC2_x64.exe")
SWITCH = os.path.join(ROOT, "Support64", "SC2Switcher_x64.exe")
MAP_SRC = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\build\ab\pc3.SC2Map"
USER_MAPS = r"C:\Users\cuddl\Documents\StarCraft II\Maps"
BANK = r"C:\Users\cuddl\Documents\StarCraft II\Banks\AutobattlerProbe.SC2Bank"
OUT = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui"
u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
u32.SetProcessDPIAware()


def log(*a):
    print(*a, flush=True)


def kill_all():
    for exe in ("SC2_x64.exe", "SC2Editor_x64.exe"):
        subprocess.run(["taskkill", "/IM", exe, "/F"], capture_output=True)
    time.sleep(2.0)


def find_game_window():
    best = [None]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        cls = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(h, cls, 128)
        if cls.value != "StarCraft II":
            return True
        cr = wintypes.RECT()
        u32.GetClientRect(h, ctypes.byref(cr))
        area = cr.right * cr.bottom
        if area > 0 and (best[0] is None or area > best[0][0]):
            best[0] = (area, h, cr.right, cr.bottom)
        return True

    u32.EnumWindows(cb, 0)
    return best[0]


def shot(hwnd, path):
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
    kill_all()
    os.makedirs(USER_MAPS, exist_ok=True)
    shutil.copyfile(MAP_SRC, os.path.join(USER_MAPS, "AgentProbe.SC2Map"))
    try:
        os.remove(BANK)
    except FileNotFoundError:
        pass
    args = [SWITCH, "-uid", "s2_cn", "-displaymode", "0"]
    log("启动:", " ".join(args))
    proc = subprocess.Popen(args, cwd=os.path.join(ROOT, "Support64"))
    t0 = time.time()
    win = None
    while time.time() - t0 < 180:
        win = find_game_window()
        if win:
            break
        time.sleep(2)
    if not win:
        log("180s 未出现游戏窗口")
        return 2
    log("窗口:", hex(win[1]), "client=%dx%d" % (win[2], win[3]))
    time.sleep(6)
    p = os.path.join(OUT, "ui_main.png")
    log("截图:", shot(win[1], p), p)
    log("pid:", proc.pid)
    return 0


if __name__ == "__main__":
    sys.exit(main())
