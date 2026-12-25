# -*- coding: utf-8 -*-
"""客户端坐标点击 + 截屏：ui_click.py <client_x> <client_y> [tag]"""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

OUT = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui"
FF = r"E:\JianyingPro\11.8.0.14730\ffmpeg.exe"
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()


def find_game():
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
        if cr.right * cr.bottom > 0 and (best[0] is None or cr.right * cr.bottom > best[0][0]):
            best[0] = (cr.right * cr.bottom, h)
        return True

    u32.EnumWindows(cb, 0)
    return best[0][1] if best[0] else None


def force_fg(hwnd):
    if u32.GetForegroundWindow() == hwnd:
        return
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.15)
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.4)


def origin(hwnd):
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def click(hwnd, x, y):
    ox, oy = origin(hwnd)
    u32.SetCursorPos(ox + x, oy + y)
    time.sleep(0.1)
    u32.mouse_event(0x0002, 0, 0, 0, 0)   # LEFTDOWN
    time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0)   # LEFTUP
    time.sleep(0.5)


def capture(tag):
    subprocess.run([FF, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=1",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1",
                    os.path.join(OUT, "_desk.png")], capture_output=True)
    from PIL import Image
    im = Image.open(os.path.join(OUT, "_desk.png")).convert("RGB")
    hwnd = find_game()
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    cr = wintypes.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(cr))
    im.crop((pt.x, pt.y, pt.x + cr.right, pt.y + cr.bottom)).save(os.path.join(OUT, tag))
    return cr.right, cr.bottom


def main():
    hwnd = find_game()
    if not hwnd:
        print("no SC2 window")
        return 2
    force_fg(hwnd)
    if len(sys.argv) >= 3:
        x, y = int(sys.argv[1]), int(sys.argv[2])
        click(hwnd, x, y)
        print("clicked", x, y)
    tag = sys.argv[3] if len(sys.argv) > 3 else "ui_click.png"
    time.sleep(1.0)
    print("capture", capture(tag))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
