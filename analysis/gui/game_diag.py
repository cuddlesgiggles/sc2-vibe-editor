# 启动地图 → 抓所有窗口/子控件文字（拿到"无法打开地图"弹窗的真实文本）→ 截图
# 用法: python analysis/gui/game_diag.py <map.SC2Map> [等待秒数] [输出名]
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


def text_of(h):
    n = u32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 2)
    u32.GetWindowTextW(h, b, n + 2)
    return b.value


def cls_of(h):
    b = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(h, b, 256)
    return b.value


def children(h, depth=0, out=None):
    """递归收集子控件文字"""
    if out is None:
        out = []
    kids = []

    def cb(ch, _):
        kids.append(ch)
        return True

    u32.EnumChildWindows(h, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    for ch in kids:
        t = text_of(ch)
        if t.strip():
            out.append("  " * depth + "[%s] %s" % (cls_of(ch), t.strip()))
    return out


def dump():
    rows = []

    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        t = text_of(h)
        c = cls_of(h)
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        w, hh = r.right - r.left, r.bottom - r.top
        rows.append((h, c, t, w, hh))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return rows


def shot(tag):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    full = os.path.join(OUT, "_diag_full.png")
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
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else 25.0
    tag = sys.argv[3] if len(sys.argv) > 3 else "game_diag.png"
    name = os.path.basename(src)
    os.makedirs(TEST, exist_ok=True)
    shutil.copyfile(src, os.path.join(TEST, name))
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    time.sleep(1)
    print("启动:", name)
    subprocess.run([SWITCH, "-run", "Test\\" + name, "-displaymode", "0", "-windowed",
                    "-preload", "1", "-NoUserCheats", "-reloadcheck", "-meleeMod", "Void",
                    "-difficulty", "2", "-speed", "2"], cwd=MAPS, capture_output=True)
    print("等待 %ds…" % wait)
    time.sleep(wait)

    rows = dump()
    game = [r for r in rows if r[1].startswith("SC2") or "StarCraft" in r[2] or "星际" in r[2]]
    others = [r for r in rows if r not in game]
    print("\n=== 游戏相关窗口 %d 个 ===" % len(game))
    for h, c, t, w, hh in sorted(game, key=lambda x: -(x[3] * x[4])):
        print("hwnd=%s class=%s %dx%d title=%r" % (h, c, w, hh, t))
        for line in children(h):
            print("   ", line)
    print("\n=== 其它可见窗口（可能遮挡截图）===")
    for h, c, t, w, hh in sorted(others, key=lambda x: -(x[3] * x[4]))[:8]:
        print("  class=%s %dx%d title=%r" % (c, w, hh, t))

    p = shot(tag)
    print("\n截图:", p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
