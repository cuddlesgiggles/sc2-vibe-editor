# -*- coding: utf-8 -*-
"""前台激活方法对比：同一个编辑器实例上依次尝试几种 Win32 激活手法，找出能真正拿到前台的一种。"""
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
SUPPORT = r"I:\StarCraft II\Support64"
MAP = r"I:\StarCraft II\Maps\Test\pc3.SC2Map"
u32 = ctypes.windll.user32
k32 = ctypes.windll.kernel32
u32.SetProcessDPIAware()


def log(*a):
    print(*a, flush=True)


def who(hwnd):
    if not hwnd:
        return None
    t = ctypes.create_unicode_buffer(256)
    u32.GetWindowTextW(hwnd, t, 256)
    cls = ctypes.create_unicode_buffer(128)
    u32.GetClassNameW(hwnd, cls, 128)
    pid = wintypes.DWORD()
    tid = u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return "hwnd=%#x pid=%d tid=%d class=%s title=%r" % (hwnd, pid.value, tid, cls.value, t.value)


def wins_of(pid, needle):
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
        if t.value and needle.lower() in t.value.lower():
            out.append((h, t.value))
        return True

    u32.EnumWindows(cb, 0)
    return out


def try_alt_then_sfw(hwnd):
    u32.keybd_event(0x12, 0, 0, 0)      # ALT down
    u32.keybd_event(0x12, 0, 2, 0)      # ALT up
    time.sleep(0.2)
    u32.SetForegroundWindow(hwnd)


def try_attach(hwnd):
    fg = u32.GetForegroundWindow()
    tid_fg = u32.GetWindowThreadProcessId(fg, None)
    tid_self = k32.GetCurrentThreadId()
    ok = False
    if tid_fg and tid_fg != tid_self:
        ok = bool(u32.AttachThreadInput(tid_self, tid_fg, True))
    u32.ShowWindow(hwnd, 9)
    u32.SetForegroundWindow(hwnd)
    u32.SetFocus(hwnd)
    if ok:
        u32.AttachThreadInput(tid_self, tid_fg, False)
    return ok


def try_switch(hwnd):
    fn = getattr(u32, "SwitchToThisWindow", None)
    if fn:
        fn(hwnd, True)


def close_dialog(hwnd):
    """关掉模态对话框：优先 WM_CLOSE，不行就点它的默认按钮 / 发 IDOK、IDCANCEL。"""
    children = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        cls = ctypes.create_unicode_buffer(64)
        u32.GetClassNameW(h, cls, 64)
        t = ctypes.create_unicode_buffer(128)
        u32.GetWindowTextW(h, t, 128)
        cid = u32.GetDlgCtrlID(h)
        children.append((h, cls.value, t.value, cid))
        return True

    u32.EnumChildWindows(hwnd, cb, 0)
    log("对话框子控件:", children)
    u32.PostMessageW(hwnd, 0x0010, 0, 0)          # WM_CLOSE
    time.sleep(0.5)
    if u32.IsWindow(hwnd):
        u32.PostMessageW(hwnd, 0x0111, 1, 0)      # IDOK
        time.sleep(0.5)
    if u32.IsWindow(hwnd):
        u32.PostMessageW(hwnd, 0x0111, 2, 0)      # IDCANCEL
        time.sleep(0.5)
    if u32.IsWindow(hwnd):
        for h, cls, text, cid in children:
            if cls == "Button":
                u32.PostMessageW(h, 0x00F5, 0, 0)  # BM_CLICK
                time.sleep(0.3)


def main():
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(2)
    proc = subprocess.Popen([EDITOR, MAP, "-uid", "s2_cn"], cwd=SUPPORT)
    log("pid", proc.pid)
    terrain = None
    t0 = time.time()
    while time.time() - t0 < 300:
        w = wins_of(proc.pid, "Terrain")
        if w:
            terrain = w[0][0]
            break
        time.sleep(2)
    if not terrain:
        log("no terrain")
        return 2
    time.sleep(4)
    log("target:", who(terrain))
    log("foreground now:", who(u32.GetForegroundWindow()))
    tips = wins_of(proc.pid, "Editor Tips")
    if tips:
        log("发现 Editor Tips 模态框:", hex(tips[0][0]))
        close_dialog(tips[0][0])
        time.sleep(0.8)
        log("Tips 仍在:", bool(u32.IsWindow(tips[0][0])), "foreground:", who(u32.GetForegroundWindow()))

    methods = [
        ("alt_then_sfw", lambda: try_alt_then_sfw(terrain)),
        ("attach", lambda: try_attach(terrain)),
        ("switch", lambda: try_switch(terrain)),
        ("topmost+sfw", lambda: (u32.SetWindowPos(terrain, -1, 0, 0, 0, 0, 3),
                                 u32.SetForegroundWindow(terrain))),
    ]
    for name, fn in methods:
        try:
            fn()
        except Exception as exc:
            log(name, "EXC", exc)
        time.sleep(0.8)
        fg = u32.GetForegroundWindow()
        log("%-14s -> %s  target=%s" % (name, who(fg), fg == terrain))
        if fg == terrain:
            log("激活成功:", name)
            break
    # 查 Test Document（命令 ID 23）的菜单状态：MF_GRAYED=1 / MF_DISABLED=2
    menu = u32.GetMenu(terrain)
    if menu:
        state = u32.GetMenuState(menu, 23, 0x0000)  # MF_BYCOMMAND
        log("TestDoc(id=23) state=%#x grayed=%s disabled=%s" %
            (state, bool(state & 1), bool(state & 2)))

    # 保持编辑器开着，交给调用方决定后续；这里不杀进程。
    log("编辑器保持运行 pid=%d" % proc.pid)

    # 观察：WM_ACTIVATE 后 WM_COMMAND 23 是否真的能拉起游戏
    u32.SendMessageW(terrain, 0x0006, 1, 0)   # WM_ACTIVATE WA_ACTIVE
    u32.PostMessageW(terrain, 0x0111, 23, 0)
    log("已发 WM_ACTIVATE + WM_COMMAND 23，观察 45s")
    started = False
    t0 = time.time()
    while time.time() - t0 < 45:
        time.sleep(3)
        r = subprocess.run(["tasklist"], capture_output=True)
        text = (r.stdout or b"").decode("mbcs", "replace")
        if "SC2_x64.exe" in text:
            log("游戏进程已出现 @%ds" % int(time.time() - t0))
            started = True
            break
    else:
        log("45s 内没有游戏进程")
    if started:
        time.sleep(15)
        bank = r"C:\Users\cuddl\Documents\StarCraft II\Banks\AutobattlerProbe.SC2Bank"
        if os.path.exists(bank):
            log("Bank:", open(bank, "rb").read().decode("utf-8", "replace")[:400])
        subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
