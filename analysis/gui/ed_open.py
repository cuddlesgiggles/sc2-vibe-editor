# 用编辑器打开地图：自动点掉所有模态对话框，读出 Errors 面板/列表里的编译错误原文
# 用法: python analysis/gui/ed_open.py <map.SC2Map> [总等待秒] [输出名]
import ctypes, glob, os, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
OUT = os.path.dirname(os.path.abspath(__file__))
BM_CLICK = 0x00F5
LB_GETCOUNT, LB_GETTEXT, LB_GETTEXTLEN = 0x018B, 0x0189, 0x018A


def text_of(h):
    n = u32.GetWindowTextLengthW(h)
    b = ctypes.create_unicode_buffer(n + 2)
    u32.GetWindowTextW(h, b, n + 2)
    return b.value


def cls_of(h):
    b = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(h, b, 256)
    return b.value


def enum_all():
    rows = []

    def cb(h, _):
        if u32.IsWindowVisible(h):
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            rows.append((h, cls_of(h), text_of(h), r.right - r.left, r.bottom - r.top))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return rows


def descendants(h):
    out = []

    def cb(ch, _):
        out.append(ch)
        return True

    u32.EnumChildWindows(h, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return out


def listbox_items(h):
    n = u32.SendMessageW(h, LB_GETCOUNT, 0, 0)
    items = []
    for i in range(max(0, min(n, 200))):
        ln = u32.SendMessageW(h, LB_GETTEXTLEN, i, 0)
        if ln <= 0:
            continue
        buf = ctypes.create_unicode_buffer(ln + 2)
        u32.SendMessageW(h, LB_GETTEXT, i, ctypes.byref(buf))
        items.append(buf.value)
    return items


def dump(h, depth=0, limit=200):
    lines = []
    for ch in descendants(h)[:limit]:
        c = cls_of(ch)
        t = text_of(ch)
        if c in ("ListBox", "SysListView32"):
            for it in listbox_items(ch):
                lines.append("  " * depth + "[%s] %s" % (c, it.strip()[:300]))
        elif t.strip():
            lines.append("  " * depth + "[%s] %s" % (c, t.strip()[:300]))
    return lines


def click_yes(dlg):
    """点掉对话框里含 是/Yes 的按钮"""
    for ch in descendants(dlg):
        if cls_of(ch) == "Button":
            t = text_of(ch)
            if "是" in t or "Yes" in t or t.strip().startswith("&Y"):
                u32.SendMessageW(ch, BM_CLICK, 0, 0)
                return t
    return None


def shot(tag):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    full = os.path.join(OUT, "_edopen_full.png")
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
    total = float(sys.argv[2]) if len(sys.argv) > 2 else 90.0
    tag = sys.argv[3] if len(sys.argv) > 3 else "ed_open.png"
    subprocess.run(["taskkill", "/IM", "SC2Editor_x64.exe", "/F"], capture_output=True)
    time.sleep(1.5)
    print("打开:", os.path.basename(src))
    proc = subprocess.Popen([EDITOR, src, "-uid", "s2_cn"], cwd=os.path.dirname(EDITOR))

    t0, clicked = time.time(), 0
    while time.time() - t0 < total:
        time.sleep(1.5)
        for h, c, t, w, hh in enum_all():
            if c == "#32770" and ("Dependency" in " ".join(dump(h)) or "StarCraft II" in t or "Errors" in t):
                b = click_yes(h)
                if b:
                    clicked += 1
                    print("  点掉对话框[%s] 按钮=%r" % (t, b))
                    time.sleep(2.0)
        # 编辑器主窗口出现且宽度足够即认为已加载
        if any("StarCraft II Editor" in t and w > 800 for h, c, t, w, hh in enum_all()):
            break
    print("已点掉 %d 个对话框，pid=%s alive=%s" % (clicked, proc.pid, proc.poll() is None))
    time.sleep(6)

    for h, c, t, w, hh in sorted(enum_all(), key=lambda x: -(x[3] * x[4]))[:15]:
        if not ("SC2" in c or "StarCraft" in t or "Editor" in t or "Errors" in t or c == "#32770"):
            continue
        lines = dump(h)
        print("\nhwnd=%s class=%s %dx%d title=%r  子项=%d" % (h, c, w, hh, t, len(lines)))
        for ln in lines:
            if any(k in ln for k in ("rror", "cript", "galaxy", "line", "无法", "失败", "行", ".galaxy")):
                print("   *", ln)
        for ln in lines[:25]:
            print("   ", ln)
    print("\n截图:", shot(tag))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
