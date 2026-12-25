# 启动编辑器 → 强制前台 → 打开文件菜单 → 截图（一步完成）
import ctypes, glob, os, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
OUT = os.path.dirname(os.path.abspath(__file__))


def wins(pid):
    found = []

    def cb(h, _):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            t = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(h, t, 256)
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            found.append((h, t.value, (r.left, r.top, r.right, r.bottom)))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return found


def force_front(hwnd):
    """后台进程 SetForegroundWindow 会被系统拦，用最小化+还原绕过。"""
    fg = u32.GetForegroundWindow()
    tid_fg = u32.GetWindowThreadProcessId(fg, None)
    tid_me = ctypes.windll.kernel32.GetCurrentThreadId()
    u32.AttachThreadInput(tid_me, tid_fg, True)
    u32.ShowWindow(hwnd, 6)
    time.sleep(0.2)
    u32.ShowWindow(hwnd, 9)
    u32.BringWindowToTop(hwnd)
    u32.SetForegroundWindow(hwnd)
    u32.SetFocus(hwnd)
    u32.AttachThreadInput(tid_me, tid_fg, False)
    time.sleep(0.4)
    return u32.GetForegroundWindow() == hwnd


def shot(tag):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    full = os.path.join(OUT, "_ed_full.png")
    subprocess.run([ff, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=2",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1", full],
                   capture_output=True, text=True)
    from PIL import Image
    im = Image.open(full)
    im.thumbnail((1400, 800))
    p = os.path.join(OUT, tag)
    im.save(p)
    return p


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "ed_menu4.png"
    keys = sys.argv[2:] or ["altf"]
    proc = subprocess.Popen([EDITOR, "-uid", "s2_cn"], cwd=os.path.dirname(EDITOR))
    target = None
    for _ in range(30):
        time.sleep(1)
        cand = [w for w in wins(proc.pid) if (w[2][2] - w[2][0]) > 800]
        if cand:
            target = cand[0]
            break
    if not target:
        print("无主窗口")
        return 1
    print("主窗口:", target[1], target[2])
    print("前台:", force_front(target[0]))
    time.sleep(0.5)
    for k in keys:
        if k == "altf":
            u32.keybd_event(0x12, 0, 0, 0)
            time.sleep(0.15)
            u32.keybd_event(0x46, 0, 0, 0)
            u32.keybd_event(0x46, 0, 2, 0)
            time.sleep(0.15)
            u32.keybd_event(0x12, 0, 2, 0)
        elif k == "ctrln":
            u32.keybd_event(0x11, 0, 0, 0)
            u32.keybd_event(0x4E, 0, 0, 0)
            u32.keybd_event(0x4E, 0, 2, 0)
            u32.keybd_event(0x11, 0, 2, 0)
        elif k == "esc":
            u32.keybd_event(0x1B, 0, 0, 0)
            u32.keybd_event(0x1B, 0, 2, 0)
        time.sleep(0.6)
    time.sleep(0.8)
    print("截图:", shot(tag))
    print("pid", proc.pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
