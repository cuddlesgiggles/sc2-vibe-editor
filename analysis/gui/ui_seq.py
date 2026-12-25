# -*- coding: utf-8 -*-
"""按顺序点击多个客户端坐标并截屏。
用法: ui_seq.py "x1,y1,0.8" "x2,y2,1.0" ... tag.png
"""
import ctypes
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


def main():
    hwnd = find_game()
    if not hwnd:
        print("no window")
        return 2
    if u32.GetForegroundWindow() != hwnd:
        u32.keybd_event(0x12, 0, 0, 0)
        u32.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.15)
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.5)
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    steps = [a for a in sys.argv[1:] if "," in a or a.startswith("shot:")]
    tag = sys.argv[-1] if sys.argv[-1].endswith(".png") else "ui_seq.png"

    def grab(name):
        subprocess.run([FF, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=1",
                        "-vf", "hwdownload,format=bgra", "-frames:v", "1",
                        OUT + r"\_desk.png"], capture_output=True)
        from PIL import Image
        im = Image.open(OUT + r"\_desk.png").convert("RGB")
        cr = wintypes.RECT()
        u32.GetClientRect(hwnd, ctypes.byref(cr))
        im.crop((pt.x, pt.y, pt.x + cr.right, pt.y + cr.bottom)).save(OUT + "\\" + name)
        print("shot", name)

    for step in steps:
        if step.startswith("shot:"):
            grab(step[5:])
            continue
        parts = step.split(",")
        x, y, delay = int(parts[0]), int(parts[1]), float(parts[2]) if len(parts) > 2 else 0.6
        u32.SetCursorPos(pt.x + x, pt.y + y)
        time.sleep(0.08)
        u32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        u32.mouse_event(0x0004, 0, 0, 0, 0)
        print("click", x, y)
        time.sleep(delay)
    grab(tag)
    print("saved", tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
