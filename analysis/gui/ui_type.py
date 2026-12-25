# -*- coding: utf-8 -*-
"""点击客户端坐标并输入 ASCII 文本：ui_type.py <x> <y> <text> [tag]"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

OUT = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui"
FF = r"E:\JianyingPro\11.8.0.14730\ffmpeg.exe"
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004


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
    time.sleep(0.5)


def click(hwnd, x, y):
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    u32.SetCursorPos(pt.x + x, pt.y + y)
    time.sleep(0.1)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.3)


def type_text(text):
    for ch in text:
        code = ord(ch)
        u32.keybd_event(0, code, KEYEVENTF_UNICODE, 0)
        u32.keybd_event(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0)
        time.sleep(0.05)


def capture(tag):
    subprocess.run([FF, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=1",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1",
                    OUT + r"\_desk.png"], capture_output=True)
    from PIL import Image
    im = Image.open(OUT + r"\_desk.png").convert("RGB")
    hwnd = find_game()
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    cr = wintypes.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(cr))
    im.crop((pt.x, pt.y, pt.x + cr.right, pt.y + cr.bottom)).save(OUT + "\\" + tag)
    return cr.right, cr.bottom


def main():
    hwnd = find_game()
    if not hwnd:
        print("no window")
        return 2
    force_fg(hwnd)
    x, y, text = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
    click(hwnd, x, y)
    time.sleep(0.3)
    type_text(text)
    time.sleep(1.2)
    tag = sys.argv[4] if len(sys.argv) > 4 else "ui_type.png"
    print("typed", text, "capture", capture(tag))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
