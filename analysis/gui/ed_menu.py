# 启动编辑器 → 打开文件菜单 → 截图（一步完成，避免编辑器空跑自动退出）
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
            c = ctypes.create_unicode_buffer(128)
            u32.GetClassNameW(h, c, 128)
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            found.append((h, c.value, t.value, (r.left, r.top, r.right, r.bottom)))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return found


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


def key(vk, shift=0):
    if shift:
        u32.keybd_event(0x10, 0, 0, 0)
    u32.keybd_event(vk, 0, 0, 0)
    u32.keybd_event(vk, 0, 2, 0)
    if shift:
        u32.keybd_event(0x10, 0, 2, 0)


def main():
    tag = sys.argv[1] if len(sys.argv) > 1 else "ed_menu.png"
    proc = subprocess.Popen([EDITOR, "-uid", "s2_cn"], cwd=os.path.dirname(EDITOR))
    target = None
    for _ in range(30):
        time.sleep(1)
        ws = wins(proc.pid)
        cand = [w for w in ws if "StarCraft II Editor" in w[2]
                and (w[3][2] - w[3][0]) > 800]
        if cand:
            target = max(cand, key=lambda w: (w[3][2] - w[3][0]) * (w[3][3] - w[3][1]))
            break
    print("窗口:", [(w[2], w[3]) for w in wins(proc.pid)])
    if not target:
        print("无主窗口")
        return 1
    u32.ShowWindow(target[0], 9)
    u32.SetForegroundWindow(target[0])
    time.sleep(0.6)
    # Alt+F 打开文件菜单
    u32.keybd_event(0x12, 0, 0, 0)
    key(0x46)
    u32.keybd_event(0x12, 0, 2, 0)
    print("已发 Alt+F")
    time.sleep(1.2)
    print("截图:", shot(tag))
    print("pid", proc.pid)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
