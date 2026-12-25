# -*- coding: utf-8 -*-
"""抓指定标题窗口（默认战网）的桌面截图；可选点击窗口内坐标。"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

OUT = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui"
FF = r"E:\JianyingPro\11.8.0.14730\ffmpeg.exe"
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()


def find(title_part):
    best = [None]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        t = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(h, t, 256)
        if title_part.lower() not in t.value.lower():
            return True
        cr = wintypes.RECT()
        u32.GetClientRect(h, ctypes.byref(cr))
        if cr.right * cr.bottom > 0 and (best[0] is None or cr.right * cr.bottom > best[0][0]):
            best[0] = (cr.right * cr.bottom, h, t.value)
        return True

    u32.EnumWindows(cb, 0)
    return best[0]


def force_fg(hwnd):
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.15)
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.6)


def rect(hwnd):
    cr = wintypes.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(cr))
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y, cr.right, cr.bottom


def main():
    title = sys.argv[1] if len(sys.argv) > 1 else "战网"
    hit = find(title)
    if not hit:
        print("no window", title)
        return 2
    _, hwnd, real = hit
    force_fg(hwnd)
    x, y, w, h = rect(hwnd)
    print("window", hex(hwnd), repr(real), "client", w, h, "at", x, y)
    if len(sys.argv) >= 4:
        cx, cy = int(sys.argv[2]), int(sys.argv[3])
        u32.SetCursorPos(x + cx, y + cy)
        time.sleep(0.1)
        u32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        u32.mouse_event(0x0004, 0, 0, 0, 0)
        print("clicked", cx, cy)
        time.sleep(1.0)
    tag = sys.argv[4] if len(sys.argv) > 4 else "ui_window.png"
    subprocess.run([FF, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=1",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1",
                    OUT + r"\_desk.png"], capture_output=True)
    from PIL import Image
    im = Image.open(OUT + r"\_desk.png").convert("RGB")
    im.crop((x, y, x + w, y + h)).save(OUT + "\\" + tag)
    print("saved", tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
