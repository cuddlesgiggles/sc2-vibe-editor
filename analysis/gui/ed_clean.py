# 编辑器打开地图 → 连点掉所有模态框 → 截图（用于肉眼/视觉读 Errors 面板原文）
# 用法: python analysis/gui/ed_clean.py <map.SC2Map> [输出名]
import ctypes, glob, os, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
OUT = os.path.dirname(os.path.abspath(__file__))
BM_CLICK = 0x00F5


def text_of(h):
    n = u32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 2)
    u32.GetWindowTextW(h, b, n + 2)
    return b.value


def cls_of(h):
    b = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(h, b, 256)
    return b.value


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


def kids(h):
    out = []

    def cb(ch, _):
        out.append(ch)
        return True

    u32.EnumChildWindows(h, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return out


def click(h, btn):
    u32.PostMessageW(btn, BM_CLICK, 0, 0)


def dump_text(h):
    """把窗口里所有可见文字抓出来（先读再点）"""
    lines = []
    for ch in kids(h):
        t = text_of(ch)
        if t.strip():
            lines.append("[%s] %s" % (cls_of(ch), t.strip()[:400]))
    return lines


def pump(seconds=20.0, main_title="StarCraft II Editor"):
    """反复点掉非主窗口里含 是/Yes/OK 的按钮；点之前先把文字读出来"""
    t0, done = time.time(), 0
    while time.time() - t0 < seconds:
        time.sleep(1.2)
        for h, c, t, w, hh in tops():
            if main_title in t and w > 800:
                continue
            if c not in ("#32770", "Button", "Static"):
                continue
            for ch in kids(h):
                if cls_of(ch) != "Button":
                    continue
                bt = text_of(ch)
                if any(k in bt for k in ("是", "Yes", "&Y", "OK", "确定")):
                    txt = dump_text(h)
                    body = [x for x in txt if "[Button]" not in x]
                    print("  >>> 窗口 %r 内容:" % t.strip())
                    for ln in txt:
                        print("       ", ln)
                    if "Errors" in t and not body:
                        print("  >>> 自绘错误列表，截图后停止")
                        p = shot("ed_errors_dialog.png")
                        print("截图:", p)
                        return -1
                    click(h, ch)
                    done += 1
                    print("  点掉 %r" % bt.strip())
                    time.sleep(1.5)
                    break
    return done


def shot(tag):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    full = os.path.join(OUT, "_edclean_full.png")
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
    tag = sys.argv[2] if len(sys.argv) > 2 else "ed_clean.png"
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(1.5)
    print("打开:", os.path.basename(src))
    subprocess.Popen([EDITOR, src, "-uid", "s2_cn"], cwd=os.path.dirname(EDITOR))
    print("点掉对话框数:", pump(45))
    time.sleep(8)
    print("点掉对话框数(第二遍):", pump(15))
    time.sleep(3)
    for h, c, t, w, hh in sorted(tops(), key=lambda x: -(x[3] * x[4]))[:6]:
        if "Editor" in t or "SC2" in c:
            print("  窗口: class=%s %dx%d %r" % (c, w, hh, t))
    print("截图:", shot(tag))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
