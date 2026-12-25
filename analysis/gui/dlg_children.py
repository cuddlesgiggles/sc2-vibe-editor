# 枚举对话框子控件（真 Win32 控件时可精确定位并点击）
# 用法:
#   python analysis/gui/dlg_children.py <标题子串>
#   python analysis/gui/dlg_children.py <标题子串> click <控件文字子串>
import ctypes, sys
from ctypes import wintypes

u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
BM_CLICK = 0x00F5


def wtitle(h):
    b = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(h, b, 512)
    return b.value


def wclass(h):
    b = ctypes.create_unicode_buffer(256)
    u32.GetClassNameW(h, b, 256)
    return b.value


def find_top(sub):
    hits = []

    def cb(h, l):
        if u32.IsWindowVisible(h) and sub.lower() in wtitle(h).lower():
            r = wintypes.RECT()
            u32.GetWindowRect(h, ctypes.byref(r))
            hits.append((h, r, (r.right - r.left) * (r.bottom - r.top)))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    if not hits:
        raise SystemExit("找不到窗口 %r" % sub)
    hits.sort(key=lambda x: -x[2])
    return hits[0]


def children(hwnd):
    out = []

    def cb(h, l):
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        out.append((h, wclass(h), wtitle(h), r))
        return True

    u32.EnumChildWindows(hwnd, ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return out


if __name__ == "__main__":
    sub = sys.argv[1]
    hwnd, rect, _ = find_top(sub)
    print("top hwnd=0x%x rect=%s title=%r" % (hwnd, (rect.left, rect.top, rect.right, rect.bottom), wtitle(hwnd)))
    kids = children(hwnd)
    print("children=%d" % len(kids))
    for h, cls, txt, r in kids:
        print("  0x%08x %-24s (%4d,%4d)-(%4d,%4d) %r" %
              (h, cls, r.left, r.top, r.right, r.bottom, txt))
    if len(sys.argv) > 3 and sys.argv[2] == "click":
        want = sys.argv[3]
        for h, cls, txt, r in kids:
            if want.lower() in txt.lower():
                u32.PostMessageW(h, BM_CLICK, 0, 0)
                print("BM_CLICK -> 0x%x %r" % (h, txt))
                break
        else:
            raise SystemExit("没找到文字包含 %r 的控件" % want)
