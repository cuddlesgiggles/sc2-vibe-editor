# -*- coding: utf-8 -*-
"""用真实热键 Ctrl+F9 触发编辑器 Test Document（比 WM_COMMAND 更贴近编辑器内部路径）。

只在前台按一次键；之后的游戏判定仍走 Bank/截屏，不依赖焦点。
"""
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
MAP_SRC = os.path.join(P.OUT, "pc3.SC2Map")
MAP_DST = os.path.join(P.TEST, "pc3.SC2Map")
BANK = r"C:\Users\cuddl\Documents\StarCraft II\Banks\AutobattlerProbe.SC2Bank"
EXECINFO = r"C:\Users\cuddl\Documents\StarCraft II\ExecuteInfo.txt"
SHOTS = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui"
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
VK_CONTROL, VK_F9 = 0x11, 0x78


def log(*a):
    print(*a, flush=True)


def kill_all():
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(2.0)


def wins_of(pid, needle=None):
    out = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        v = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(v))
        if v.value != pid:
            return True
        title = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, title, 512)
        cls = ctypes.create_unicode_buffer(128)
        u32.GetClassNameW(hwnd, cls, 128)
        if title.value and (needle is None or needle.lower() in title.value.lower()):
            out.append((hwnd, title.value, cls.value))
        return True

    u32.EnumWindows(cb, 0)
    return out


def shot(hwnd, path):
    """PrintWindow 抓编辑器窗口，给弹窗/状态留证据。"""
    from PIL import Image
    g32 = ctypes.windll.gdi32
    cr = wintypes.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(cr))
    w, h = cr.right, cr.bottom
    if w <= 0 or h <= 0:
        return False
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
    im = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")
    im.thumbnail((1400, 1000))
    im.save(path)
    return True


def procs():
    r = subprocess.run(["tasklist"], capture_output=True)
    t = (r.stdout or b"").decode("mbcs", "replace")
    return [n for n in ("SC2_x64.exe", "SC2Switcher_x64.exe", "SC2Editor_x64.exe") if n in t]


def read_bank():
    if not os.path.exists(BANK):
        return None
    import xml.etree.ElementTree as ET
    root = ET.parse(BANK).getroot()
    out = {}
    for sec in root.findall("Section"):
        for key in sec.findall("Key"):
            val = key.find("Value")
            out["%s/%s" % (sec.get("name"), key.get("name"))] = \
                val.get("int") if val is not None else None
    return out


def force_foreground(hwnd):
    """AttachThreadInput 绕过前台锁：后台进程直接 SetForegroundWindow 会被系统忽略。"""
    kernel32 = ctypes.windll.kernel32
    fg = u32.GetForegroundWindow()
    tid_fg = u32.GetWindowThreadProcessId(fg, None)
    tid_self = kernel32.GetCurrentThreadId()
    attached = False
    if tid_fg and tid_fg != tid_self:
        attached = bool(u32.AttachThreadInput(tid_self, tid_fg, True))
    u32.ShowWindow(hwnd, 9)
    u32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)   # TOPMOST, NOSIZE|NOMOVE
    u32.BringWindowToTop(hwnd)
    u32.SetForegroundWindow(hwnd)
    u32.SetFocus(hwnd)
    if attached:
        u32.AttachThreadInput(tid_self, tid_fg, False)
    time.sleep(0.6)
    ok = u32.GetForegroundWindow() == hwnd
    u32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, 0x0001 | 0x0002)   # NOTOPMOST
    return ok


def main():
    kill_all()
    shutil.copyfile(MAP_SRC, MAP_DST)
    try:
        os.remove(BANK)
    except FileNotFoundError:
        pass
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
    log("Terrain:", hex(terrain))
    time.sleep(3)
    log("前台=编辑器:", force_foreground(terrain))
    # Ctrl+F9
    u32.keybd_event(VK_CONTROL, 0, 0, 0)
    u32.keybd_event(VK_F9, 0, 0, 0)
    time.sleep(0.1)
    u32.keybd_event(VK_F9, 0, 2, 0)
    u32.keybd_event(VK_CONTROL, 0, 2, 0)
    log("已发送 Ctrl+F9")
    time.sleep(12)
    if "SC2_x64.exe" not in procs():
        log("12s 无游戏进程，补发 WM_COMMAND 23（Test Document）")
        if force_foreground(terrain):
            u32.PostMessageW(terrain, 0x0111, 23, 0)
        else:
            u32.PostMessageW(terrain, 0x0111, 23, 0)

    game = None
    t0 = time.time()
    last = None
    while time.time() - t0 < 180:
        time.sleep(2)
        ps = procs()
        wins = wins_of(proc.pid)
        state = (tuple(ps), tuple(sorted(t for _, t, _ in wins)))
        if state != last:
            log("t=%3ds procs=%s wins=%s" % (int(time.time() - t0), ps, [t for _, t, _ in wins]))
            last = state
        if "SC2_x64.exe" in ps:
            game = game or time.time()
        if game and time.time() - game > 12:
            break
        if int(time.time() - t0) in (8, 25, 60):
            shot(terrain, os.path.join(SHOTS, "a1_editor_hotkey_%d.png" % int(time.time() - t0)))

    if "SC2_x64.exe" in procs():
        time.sleep(8)
        try:
            im, p = P.grab("a1_editor_hotkey_game.png")
            if im is not None:
                blk, cols = P.metrics(im)
                log("black=%.3f colors=%d" % (blk, cols))
        except P.NotForeground:
            log("游戏截图不可用")
        P.kill_game()
    log("Bank:", read_bank())
    if os.path.exists(EXECINFO):
        log("ExecuteInfo:", open(EXECINFO, "rb").read().decode("mbcs", "replace").strip())
    for name in sorted(os.listdir(P.TEST)):
        if name.lower().startswith("editortest"):
            log("导出:", name, os.path.getsize(os.path.join(P.TEST, name)))
    kill_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
