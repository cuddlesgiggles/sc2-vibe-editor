# -*- coding: utf-8 -*-
"""抓整个桌面（ddagrab），用于看客户端窗口真正显示的内容（PrintWindow 全黑时兜底）。"""
import ctypes
import os
import subprocess
import time
from ctypes import wintypes

OUT = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui\ui_desktop.png"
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
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.15)
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.8)


def rect(hwnd):
    cr = wintypes.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(cr))
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    return (pt.x, pt.y, pt.x + cr.right, pt.y + cr.bottom, cr.right, cr.bottom)


def main():
    hwnd = find_game()
    print("hwnd", hex(hwnd) if hwnd else None)
    if not hwnd:
        return 2
    force_fg(hwnd)
    print("rect", rect(hwnd), "fg", u32.GetForegroundWindow() == hwnd)
    r = rect(hwnd)
    subprocess.run([FF, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=1",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1", OUT],
                   capture_output=True)
    from PIL import Image
    im = Image.open(OUT).convert("RGB")
    print("desktop", im.size, "->", OUT)
    crop = im.crop((max(0, r[0]), max(0, r[1]), min(im.width, r[2]), min(im.height, r[3])))
    crop.save(OUT.replace(".png", "_crop.png"))
    print("crop", crop.size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
