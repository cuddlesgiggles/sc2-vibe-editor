# 诊断：前台窗口、光标位置、鼠标落点窗口，并尝试三种点击方式
import ctypes, sys, time
from ctypes import wintypes

u32 = ctypes.windll.user32
u32.SetProcessDPIAware()


def wtitle(hwnd):
    buf = ctypes.create_unicode_buffer(512)
    u32.GetWindowTextW(hwnd, buf, 512)
    return buf.value


def report(tag):
    fg = u32.GetForegroundWindow()
    pt = wintypes.POINT()
    u32.GetCursorPos(ctypes.byref(pt))
    under = u32.WindowFromPoint(wintypes.POINT(pt.x, pt.y))
    print(f"[{tag}] fg=0x{fg:x} {wtitle(fg)[:60]!r}")
    print(f"[{tag}] cursor=({pt.x},{pt.y}) under=0x{under:x} {wtitle(under)[:60]!r}")
    # 祖先链
    h = under
    chain = []
    for _ in range(4):
        if not h:
            break
        chain.append(f"0x{h:x}:{wtitle(h)[:40]!r}")
        h = u32.GetParent(h)
    print(f"[{tag}] parents={' <- '.join(chain)}")


def find_editor():
    pids = set()
    hwnds = []

    def cb(hwnd, lp):
        pid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if u32.IsWindowVisible(hwnd) and "Editor" in wtitle(hwnd):
            r = wintypes.RECT()
            u32.GetWindowRect(hwnd, ctypes.byref(r))
            hwnds.append((hwnd, pid.value, r, (r.right - r.left) * (r.bottom - r.top)))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    hwnds.sort(key=lambda x: -x[3])
    return hwnds


if __name__ == "__main__":
    for hwnd, pid, r, area in find_editor()[:5]:
        print(f"hwnd=0x{hwnd:x} pid={pid} rect=({r.left},{r.top},{r.right},{r.bottom}) "
              f"title={wtitle(hwnd)[:70]!r}")
    report("before")
    if len(sys.argv) > 2:
        x, y = int(sys.argv[1]), int(sys.argv[2])
        hwnd = find_editor()[0][0]
        r = find_editor()[0][2]
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.3)
        u32.SetCursorPos(r.left + x, r.top + y)
        time.sleep(0.2)
        report("after-move")
        # 方式A: mouse_event
        u32.mouse_event(0x0002, 0, 0, 0, 0)
        time.sleep(0.05)
        u32.mouse_event(0x0004, 0, 0, 0, 0)
        time.sleep(0.6)
        report("after-mouseevent")
