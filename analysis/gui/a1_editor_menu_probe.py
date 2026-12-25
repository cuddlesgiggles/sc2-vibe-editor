# -*- coding: utf-8 -*-
"""编辑器 Test Document 触发侦察：枚举主窗口菜单项与命令 ID，命中 Test 项后发 WM_COMMAND，
并持续观察：编辑器弹窗/新进程/EditorTest 导出文件/ExecuteInfo 变化。"""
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
EXECINFO = r"C:\Users\cuddl\Documents\StarCraft II\ExecuteInfo.txt"
SHOT = os.path.join(r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui", "a1_editor_menu.png")
u32 = ctypes.windll.user32
g32 = ctypes.windll.gdi32
u32.SetProcessDPIAware()


def log(*a):
    print(*a, flush=True)


def kill_all():
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(2.0)


def win_by_pid_title(pid, needle):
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
        if title.value and (needle is None or needle.lower() in title.value.lower()):
            out.append((hwnd, title.value))
        return True

    u32.EnumWindows(cb, 0)
    return out


def dump_menu(hwnd):
    menu = u32.GetMenu(hwnd)
    log("GetMenu =", hex(menu) if menu else None)
    if not menu:
        return []
    items = []

    def walk(hm, depth):
        count = u32.GetMenuItemCount(hm)
        for i in range(count):
            buf = ctypes.create_unicode_buffer(256)
            u32.GetMenuStringW(hm, i, buf, 256, 0x400)  # MF_BYPOSITION
            mid = u32.GetMenuItemID(hm, i)
            sub = u32.GetSubMenu(hm, i)
            log("  " * depth + "[%d] id=%s text=%r sub=%s" % (i, mid, buf.value, bool(sub)))
            items.append((depth, i, mid, buf.value))
            if sub:
                walk(sub, depth + 1)

    walk(menu, 0)
    return items


def shot_window(hwnd, path):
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
    from PIL import Image
    im = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")
    im.thumbnail((1400, 1000))
    im.save(path)
    return True


def procs():
    r = subprocess.run(["tasklist"], capture_output=True)
    t = (r.stdout or b"").decode("mbcs", "replace")
    return [n for n in ("SC2_x64.exe", "SC2Switcher_x64.exe", "SC2Editor_x64.exe", "BlizzardError.exe")
            if n in t]


def main():
    kill_all()
    shutil.copyfile(MAP_SRC, MAP_DST)
    t_before = os.path.getmtime(EXECINFO) if os.path.exists(EXECINFO) else 0
    proc = subprocess.Popen([EDITOR, MAP_DST, "-uid", "s2_cn"], cwd=SUPPORT)
    log("编辑器 pid=%d" % proc.pid)
    terrain = None
    t0 = time.time()
    while time.time() - t0 < 300:
        w = win_by_pid_title(proc.pid, "Terrain")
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
    items = dump_menu(terrain)
    shot_window(terrain, SHOT)
    log("截图:", SHOT)

    target = None
    for depth, i, mid, text in items:
        low = text.lower().replace("&", "")
        if "test document" in low or "测试文档" in text or ("test" in low and "document" in low):
            target = (mid, text)
    log("Test Document 菜单项:", target)

    if target and target[0] not in (0, 0xFFFFFFFF):
        log("PostMessage WM_COMMAND id=", target[0], "(%s)" % target[1])
        u32.PostMessageW(terrain, 0x0111, target[0], 0)
    else:
        log("没找到可发送的菜单 ID，尝试 WM_COMMAND 0x1E")
        u32.PostMessageW(terrain, 0x0111, 0x1E, 0)

    t0 = time.time()
    last = None
    while time.time() - t0 < 150:
        time.sleep(3)
        elapsed = int(time.time() - t0)
        ps = procs()
        wins = win_by_pid_title(proc.pid, None)
        titles = [t for _, t in wins]
        new_exec = os.path.getmtime(EXECINFO) != t_before if os.path.exists(EXECINFO) else False
        if (ps, titles, new_exec) != last:
            log("t=%3ds procs=%s editorWins=%s execinfo_changed=%s" % (elapsed, ps, titles, new_exec))
            last = (ps, titles, new_exec)
        if "SC2_x64.exe" in ps:
            log("游戏进程已启动")
            break
    shot_window(terrain, SHOT.replace(".png", "_after.png"))
    for name in sorted(os.listdir(P.TEST)):
        if name.lower().startswith("editortest"):
            log("导出:", name, os.path.getsize(os.path.join(P.TEST, name)))
    if os.path.exists(EXECINFO):
        log("ExecuteInfo:", open(EXECINFO, "rb").read().decode("mbcs", "replace").strip())
    kill_all()
    return 0


if __name__ == "__main__":
    sys.exit(main())
