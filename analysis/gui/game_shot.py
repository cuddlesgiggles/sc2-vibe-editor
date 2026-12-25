# 启动地图 → 等加载 → 把游戏窗口提到前台 → 截图 → 关闭
# 用法: python analysis/gui/game_shot.py <map.SC2Map> [等待秒数] [输出名]
import ctypes, glob, os, shutil, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
ROOT = r"I:\StarCraft II"
SWITCH = os.path.join(ROOT, "Support64", "SC2Switcher_x64.exe")
MAPS = os.path.join(ROOT, "Maps")
TEST = os.path.join(MAPS, "Test")
OUT = os.path.dirname(os.path.abspath(__file__))


def find_win():
    hits = []

    def cb(h, _):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        b = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(h, b, 256)
        t = ctypes.create_unicode_buffer(256)
        u32.GetWindowTextW(h, t, 256)
        if u32.IsWindowVisible(h) and ("SC2" in b.value or "StarCraft" in t.value or "星际" in t.value):
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            hits.append((h, b.value, t.value, (r.right - r.left) * (r.bottom - r.top)))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    hits.sort(key=lambda x: -x[3])
    return hits[0] if hits else None


def shot(tag):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    full = os.path.join(OUT, "_shot_full.png")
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
    src = os.path.abspath(sys.argv[1])
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
    tag = sys.argv[3] if len(sys.argv) > 3 else "game_shot.png"
    name = os.path.basename(src)
    os.makedirs(TEST, exist_ok=True)
    shutil.copyfile(src, os.path.join(TEST, name))
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    time.sleep(1)
    subprocess.run([SWITCH, "-run", "Test\\" + name, "-displaymode", "0", "-windowed",
                    "-preload", "1", "-NoUserCheats", "-reloadcheck", "-meleeMod", "Void",
                    "-difficulty", "2", "-speed", "2"], cwd=MAPS, capture_output=True)
    print("等待 %ds 加载…" % wait)
    time.sleep(wait)
    w = find_win()
    if not w:
        print("没找到游戏窗口")
        return 1
    print("窗口:", w[1], "|", w[2])
    u32.ShowWindow(w[0], 9)          # SW_RESTORE
    u32.SetForegroundWindow(w[0])
    time.sleep(2.5)
    print("截图:", shot(tag))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
