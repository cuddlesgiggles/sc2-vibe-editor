# 给 SC2 编辑器发送输入：优先直接投递窗口消息（不受注入过滤影响）
# 用法:
#   python analysis/gui/ui_input.py wmclick <x> <y>    # 坐标相对编辑器窗口左上角
#   python analysis/gui/ui_input.py alt <letter>       # Alt+字母
#   python analysis/gui/ui_input.py vk <hexcode> [n]   # 直接发虚拟键
import ctypes, sys, time
from ctypes import wintypes

u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
WM_LBUTTONDOWN, WM_LBUTTONUP = 0x0201, 0x0202
WM_MOUSEMOVE = 0x0200
MK_LBUTTON = 0x0001


def wtitle(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def find_editor():
    best = []

    def cb(hwnd, lp):
        if u32.IsWindowVisible(hwnd) and "Editor" in wtitle(hwnd):
            r = wintypes.RECT()
            u32.GetWindowRect(hwnd, ctypes.byref(r))
            best.append((hwnd, r, (r.right - r.left) * (r.bottom - r.top)))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    best.sort(key=lambda x: -x[2])
    if not best:
        raise SystemExit("找不到编辑器窗口")
    return best[0]


def wmclick(x, y):
    hwnd, r, _ = find_editor()
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.2)
    pt = wintypes.POINT(r.left + x, r.top + y)
    u32.ScreenToClient(hwnd, ctypes.byref(pt))
    lp = (pt.y << 16) | (pt.x & 0xFFFF)
    u32.PostMessageW(hwnd, WM_MOUSEMOVE, 0, lp)
    time.sleep(0.05)
    u32.PostMessageW(hwnd, WM_LBUTTONDOWN, MK_LBUTTON, lp)
    time.sleep(0.08)
    u32.PostMessageW(hwnd, WM_LBUTTONUP, 0, lp)
    print("wmclick client=(%d,%d) hwnd=0x%x" % (pt.x, pt.y, hwnd))


def alt(letter):
    hwnd, _, _ = find_editor()
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.2)
    vk = ord(letter.upper())
    u32.keybd_event(0x12, 0, 0, 0)
    u32.keybd_event(vk, 0, 0, 0)
    time.sleep(0.06)
    u32.keybd_event(vk, 0, 2, 0)
    u32.keybd_event(0x12, 0, 2, 0)
    print("alt+%s sent" % letter)


def vk(code, n=1):
    hwnd, _, _ = find_editor()
    u32.SetForegroundWindow(hwnd)
    time.sleep(0.2)
    for _ in range(n):
        u32.keybd_event(code, 0, 0, 0)
        u32.keybd_event(code, 0, 2, 0)
        time.sleep(0.1)
    print("vk 0x%02x x%d" % (code, n))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "wmclick":
        wmclick(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "alt":
        alt(sys.argv[2])
    elif cmd == "vk":
        vk(int(sys.argv[2], 16), int(sys.argv[3]) if len(sys.argv) > 3 else 1)
    else:
        raise SystemExit("unknown")
