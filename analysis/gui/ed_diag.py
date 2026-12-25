# 用编辑器打开地图 → 等编译 → 导出所有窗口文字 → 截图（拿脚本编译错误原文）
# 用法: python analysis/gui/ed_diag.py <map.SC2Map> [等待秒] [输出名]
import ctypes, glob, os, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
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


def kids(h):
    out = []

    def cb(ch, _):
        t = text_of(ch)
        if t.strip():
            out.append((cls_of(ch), t.strip()))
        return True

    u32.EnumChildWindows(h, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return out


def tops():
    rows = []

    def cb(h, _):
        if u32.IsWindowVisible(h):
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            rows.append((h, cls_of(h), text_of(h), r.right - r.left, r.bottom - r.top))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return rows


def shot(tag):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    full = os.path.join(OUT, "_eddiag_full.png")
    subprocess.run([ff, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=2",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1", full],
                   capture_output=True, text=True)
    from PIL import Image
    im = Image.open(full)
    im.thumbnail((1500, 900))
    p = os.path.join(OUT, tag)
    im.save(p)
    return p


def main():
    src = os.path.abspath(sys.argv[1])
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else 45.0
    tag = sys.argv[3] if len(sys.argv) > 3 else "ed_diag.png"
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(1.5)
    print("打开:", os.path.basename(src))
    proc = subprocess.Popen([EDITOR, src, "-uid", "s2_cn"], cwd=os.path.dirname(EDITOR))
    time.sleep(wait)
    print("pid=%s alive=%s" % (proc.pid, proc.poll() is None))
    for h, c, t, w, hh in sorted(tops(), key=lambda x: -(x[3] * x[4]))[:12]:
        if "SC2" not in c and "StarCraft" not in t and "Editor" not in t and "Errors" not in t:
            continue
        print("\nhwnd=%s class=%s %dx%d title=%r" % (h, c, w, hh, t))
        for kc, kt in kids(h)[:40]:
            print("   [%s] %s" % (kc, kt[:200]))
    print("\n截图:", shot(tag))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
