# -*- coding: utf-8 -*-
"""编辑器 Data 窗口操作：截屏 / 点击 / 输入。
用法: editor_ui.py shot <tag>
      editor_ui.py click <x> <y> [tag]
      editor_ui.py type <x> <y> <text> [tag]
      editor_ui.py key <vk> [tag]
"""
import ctypes
import subprocess
import sys
import time
from ctypes import wintypes

OUT = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui"
FF = r"E:\JianyingPro\11.8.0.14730\ffmpeg.exe"
u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
u32.SetProcessDPIAware()
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004


def find_editor():
    best = [None]

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        t = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(h, t, 512)
        if (t.value.startswith("Data - [") or t.value.startswith("Terrain - [")) \
                and "StarCraft II Editor" in t.value:
            cr = wintypes.RECT()
            u32.GetClientRect(h, ctypes.byref(cr))
            if cr.right * cr.bottom > 0 and (best[0] is None or cr.right * cr.bottom > best[0][0]):
                best[0] = (cr.right * cr.bottom, h, t.value)
        return True

    u32.EnumWindows(cb, 0)
    return best[0]


def fg(hwnd):
    if u32.GetForegroundWindow() == hwnd:
        return
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    time.sleep(0.15)
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.5)


def origin(hwnd):
    pt = wintypes.POINT(0, 0)
    u32.ClientToScreen(hwnd, ctypes.byref(pt))
    return pt.x, pt.y


def click(hwnd, x, y):
    # 编辑器 UI 不接收 SendInput 的鼠标（自定义输入循环），但接受 PostMessage 的鼠标消息
    lp = (y << 16) | (x & 0xFFFF)
    u32.PostMessageW(hwnd, 0x0200, 0, lp)   # WM_MOUSEMOVE
    time.sleep(0.05)
    u32.PostMessageW(hwnd, 0x0201, 1, lp)   # WM_LBUTTONDOWN
    time.sleep(0.08)
    u32.PostMessageW(hwnd, 0x0202, 0, lp)   # WM_LBUTTONUP
    time.sleep(0.4)


def dblclick(hwnd, x, y):
    lp = (y << 16) | (x & 0xFFFF)
    u32.PostMessageW(hwnd, 0x0200, 0, lp)
    time.sleep(0.05)
    for _ in range(2):
        u32.PostMessageW(hwnd, 0x0201, 1, lp)
        time.sleep(0.05)
        u32.PostMessageW(hwnd, 0x0202, 0, lp)
        time.sleep(0.08)
    time.sleep(0.4)


def type_text(text):
    for ch in text:
        code = ord(ch)
        u32.keybd_event(0, code, KEYEVENTF_UNICODE, 0)
        u32.keybd_event(0, code, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP, 0)
        time.sleep(0.04)


def key(vk):
    u32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.05)
    u32.keybd_event(vk, 0, 2, 0)
    time.sleep(0.25)


def shot(hwnd, tag):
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
    from PIL import Image
    im = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")
    im.save(OUT + "\\" + tag)
    return ok


def main():
    hit = find_editor()
    if not hit:
        print("no editor window")
        return 2
    _, hwnd, title = hit
    fg(hwnd)
    mode = sys.argv[1]
    if mode == "shot":
        tag = sys.argv[2] if len(sys.argv) > 2 else "editor_ui.png"
        print("shot", shot(hwnd, tag), tag)
    elif mode == "click":
        x, y = int(sys.argv[2]), int(sys.argv[3])
        click(hwnd, x, y)
        tag = sys.argv[4] if len(sys.argv) > 4 else "editor_click.png"
        print("shot", shot(hwnd, tag), tag)
    elif mode == "dblclick":
        x, y = int(sys.argv[2]), int(sys.argv[3])
        dblclick(hwnd, x, y)
        tag = sys.argv[4] if len(sys.argv) > 4 else "editor_dblclick.png"
        print("shot", shot(hwnd, tag), tag)
    elif mode == "type":
        x, y, text = int(sys.argv[2]), int(sys.argv[3]), sys.argv[4]
        click(hwnd, x, y)
        type_text(text)
        time.sleep(0.6)
        tag = sys.argv[5] if len(sys.argv) > 5 else "editor_type.png"
        print("shot", shot(hwnd, tag), tag)
    elif mode == "key":
        key(int(sys.argv[2]))
        tag = sys.argv[3] if len(sys.argv) > 3 else "editor_key.png"
        time.sleep(0.5)
        print("shot", shot(hwnd, tag), tag)
    print("title:", title)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
