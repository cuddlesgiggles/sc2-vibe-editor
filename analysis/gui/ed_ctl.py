# 编辑器 GUI 辅助：启动 / 发键 / 截图
# 用法:
#   python analysis/gui/ed_ctl.py start            启动编辑器（不打开地图）
#   python analysis/gui/ed_ctl.py key ctrl n       发组合键
#   python analysis/gui/ed_ctl.py key enter
#   python analysis/gui/ed_ctl.py type <text>
#   python analysis/gui/ed_ctl.py shot <name.png>
#   python analysis/gui/ed_ctl.py wins
import ctypes, glob, os, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
OUT = os.path.dirname(os.path.abspath(__file__))
VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "esc": 0x1B,
      "tab": 0x09, "space": 0x20, "del": 0x2E, "back": 0x08}
for i in range(1, 13):
    VK["f%d" % i] = 0x6F + i


def wins():
    found = []

    def cb(h, _):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if u32.IsWindowVisible(h):
            t = ctypes.create_unicode_buffer(256)
            u32.GetWindowTextW(h, t, 256)
            c = ctypes.create_unicode_buffer(128)
            u32.GetClassNameW(h, c, 128)
            if t.value:
                r = wintypes.RECT()
                u32.GetWindowRect(h, ctypes.byref(r))
                found.append((h, p.value, c.value, t.value, (r.left, r.top, r.right, r.bottom)))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return found


def editor_pid():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SC2Editor_x64.exe"], capture_output=True)
    txt = (r.stdout or b"").decode("mbcs", "replace")
    for line in txt.splitlines():
        parts = line.split()
        if parts and parts[0].lower() == "sc2editor_x64.exe":
            return int(parts[1])
    return None


def focus_editor():
    pid = editor_pid()
    if not pid:
        return None
    best = None
    for w in wins():
        if w[1] == pid and "StarCraft II Editor" in w[3]:
            area = (w[4][2] - w[4][0]) * (w[4][3] - w[4][1])
            if best is None or area > best[4]:
                best = (w[0], w[1], w[2], w[3], area)
    if best:
        u32.ShowWindow(best[0], 9)
        u32.SetForegroundWindow(best[0])
        time.sleep(0.3)
    return best


def press(*names):
    codes = []
    for n in names:
        low = n.lower()
        if low in VK:
            codes.append(VK[low])
        elif low.startswith("0x"):
            codes.append(int(low, 16))
        elif len(n) == 1:
            codes.append(ord(n.upper()))
        else:
            raise SystemExit("未知按键 %r" % n)
    for c in codes:
        u32.keybd_event(c, 0, 0, 0)
    for c in reversed(codes):
        u32.keybd_event(c, 0, 2, 0)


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
    cmd = sys.argv[1] if len(sys.argv) > 1 else "wins"
    if cmd == "start":
        subprocess.Popen([EDITOR, "-uid", "s2_cn"], cwd=os.path.dirname(EDITOR))
        print("已启动编辑器")
        time.sleep(float(sys.argv[2]) if len(sys.argv) > 2 else 20)
        print("pid", editor_pid())
    elif cmd == "key":
        w = focus_editor()
        print("焦点:", w[3] if w else "未找到编辑器")
        press(*sys.argv[2:])
        print("已发送", sys.argv[2:])
    elif cmd == "type":
        w = focus_editor()
        print("焦点:", w[3] if w else "未找到编辑器")
        for ch in " ".join(sys.argv[2:]):
            code = u32.VkKeyScanW(ord(ch)) & 0xFF
            shift = (u32.VkKeyScanW(ord(ch)) >> 8) & 0xFF
            if shift & 1:
                u32.keybd_event(0x10, 0, 0, 0)
            u32.keybd_event(code, 0, 0, 0)
            u32.keybd_event(code, 0, 2, 0)
            if shift & 1:
                u32.keybd_event(0x10, 0, 2, 0)
            time.sleep(0.03)
        print("已输入")
    elif cmd == "shot":
        print("截图:", shot(sys.argv[2] if len(sys.argv) > 2 else "ed.png"))
    elif cmd == "wins":
        pid = editor_pid()
        print("pid", pid)
        for w in wins():
            if pid and w[1] == pid:
                print("  ", w[2], "|", w[3])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
