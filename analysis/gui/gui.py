# SC2Editor GUI 控制助手（DPI 感知，坐标相对编辑器窗口客户区）
# 用法:
#   python gui.py shot [输出名]                  截图编辑器窗口
#   python gui.py click <x> <y>                 单击
#   python gui.py dclick <x> <y>                双击
#   python gui.py rclick <x> <y>                右键
#   python gui.py type "文本"                    输入文本（需先点中输入框）
#   python gui.py key <KEYNAME> [次数]           按键 (enter/esc/tab/ctrl_s 等)
#   python gui.py menu <路径式坐标序列>           依次点击，如 "37,59 120,300"
import ctypes, os, subprocess, sys, time
from ctypes import wintypes

u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)))

def editor_rect():
    # 选编辑器主文档窗口（排除 Messages 等小窗），取面积最大的可见顶层窗口
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Add-Type -TypeDefinition 'using System;using System.Text;using System.Runtime.InteropServices;public class WE{[DllImport(\"user32.dll\")]public static extern bool EnumWindows(Func<IntPtr,IntPtr,bool> f,IntPtr l);}' 2>$Null; "
         "Get-Process SC2Editor_x64 | ForEach-Object { $_.Id }"],
        capture_output=True, text=True)
    pids = [int(x) for x in ps.stdout.split() if x.strip().isdigit()]
    import ctypes as _c
    from ctypes import wintypes as _w
    u = _c.windll.user32
    best = None
    @_c.WINFUNCTYPE(_w.BOOL, _w.HWND, _w.LPARAM)
    def cb(hwnd, lp):
        nonlocal best
        pid = _w.DWORD()
        u.GetWindowThreadProcessId(hwnd, _c.byref(pid))
        if pid.value in pids and u.IsWindowVisible(hwnd):
            buf = _c.create_unicode_buffer(256)
            u.GetWindowTextW(hwnd, buf, 256)
            r = _c.wintypes.RECT()
            u.GetWindowRect(hwnd, _c.byref(r))
            area = (r.right - r.left) * (r.bottom - r.top)
            if 'Editor' in buf.value and (best is None or area > best[0]):
                best = (area, hwnd, r)
        return True
    u.EnumWindows(cb, 0)
    if best is None:
        raise SystemExit('找不到编辑器主窗口')
    class Box: pass
    box = Box()
    box.L, box.T, box.R, box.B = best[2].left, best[2].top, best[2].right, best[2].bottom
    u.SetForegroundWindow(best[1]) if u.GetForegroundWindow() != best[1] else None
    time.sleep(0.35)
    return best[1], box

def shot(name='shot'):
    _, r = editor_rect()
    ps = ("Add-Type -AssemblyName System.Drawing;"
          "$b=New-Object System.Drawing.Bitmap({0},{1});"
          "$g=[System.Drawing.Graphics]::FromImage($b);"
          "$g.CopyFromScreen({2},{3},0,0,$b.Size);"
          "$b.Save('{4}\\{5}.png')").format(
        r.R-r.L, r.B-r.T, r.L, r.T, OUT.replace('\\', '\\\\'), name)
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)
    print('saved %s.png (%dx%d)' % (name, r.R-r.L, r.B-r.T))

def _click(x, y, flags_down, flags_up, times=1):
    hwnd, r = editor_rect()
    ax, ay = r.L + x, r.T + y
    u32.SetCursorPos(ax, ay)
    time.sleep(0.08)
    for _ in range(times):
        u32.mouse_event(flags_down, 0, 0, 0, 0)
        u32.mouse_event(flags_up, 0, 0, 0, 0)
        time.sleep(0.08)

def click(x, y): _click(x, y, 0x0002, 0x0004)
def dclick(x, y): _click(x, y, 0x0002, 0x0004, 2)
def rclick(x, y): _click(x, y, 0x0008, 0x0010)

VK = {'enter': 0x0D, 'esc': 0x1B, 'tab': 0x09, 'back': 0x08, 'del': 0x2E,
      'down': 0x28, 'up': 0x26, 'left': 0x25, 'right': 0x27, 'space': 0x20,
      'f1': 0x70, 'f2': 0x71, 'f3': 0x72, 'f4': 0x73, 'f5': 0x74, 'f6': 0x75,
      'f7': 0x76, 'f8': 0x77, 'f9': 0x78, 'f10': 0x79, 'f11': 0x7A, 'f12': 0x7B}

def key(name, times=1):
    if name.startswith('ctrl_'):
        tail = name[5:]
        mod, k = 0x11, VK.get(tail, ord(tail.upper()))
        for _ in range(times):
            u32.keybd_event(mod, 0, 0, 0); u32.keybd_event(k, 0, 0, 0)
            u32.keybd_event(k, 0, 2, 0); u32.keybd_event(mod, 0, 2, 0)
            time.sleep(0.1)
    else:
        k = VK[name]
        for _ in range(times):
            u32.keybd_event(k, 0, 0, 0); u32.keybd_event(k, 0, 2, 0)
            time.sleep(0.08)

def type_text(text):
    # 不抢焦点，键入到当前焦点控件
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "Set-Clipboard -Value '%s'" % text.replace("'", "''")], check=True)
    u32.keybd_event(0x11, 0, 0, 0); u32.keybd_event(0x56, 0, 0, 0)
    u32.keybd_event(0x56, 0, 2, 0); u32.keybd_event(0x11, 0, 2, 0)
    time.sleep(0.15)

def wheel(x, y, delta=-400):
    hwnd, r = editor_rect()
    u32.SetCursorPos(r.L + x, r.T + y)
    time.sleep(0.1)
    u32.mouse_event(0x0800, 0, 0, delta, 0)
    time.sleep(0.3)

def drag(x1, y1, x2, y2, steps=12):
    hwnd, r = editor_rect()
    u32.SetCursorPos(r.L + x1, r.T + y1)
    time.sleep(0.1)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.08)
    for i in range(1, steps + 1):
        nx = r.L + x1 + (x2 - x1) * i // steps
        ny = r.T + y1 + (y2 - y1) * i // steps
        u32.SetCursorPos(nx, ny)
        time.sleep(0.03)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.1)

def wheel_abs(ax, ay, delta=-400):
    u32.SetCursorPos(ax, ay)
    time.sleep(0.1)
    u32.mouse_event(0x0800, 0, 0, delta, 0)
    time.sleep(0.3)

def main():
    cmd = sys.argv[1]
    if cmd == 'shot':
        shot(sys.argv[2] if len(sys.argv) > 2 else 'shot')
    elif cmd == 'wheel':
        wheel(int(sys.argv[2]), int(sys.argv[3]),
              int(sys.argv[4]) if len(sys.argv) > 4 else -400)
    elif cmd == 'drag':
        drag(int(sys.argv[2]), int(sys.argv[3]),
             int(sys.argv[4]), int(sys.argv[5]))
    elif cmd == 'wheelabs':
        wheel_abs(int(sys.argv[2]), int(sys.argv[3]),
                  int(sys.argv[4]) if len(sys.argv) > 4 else -400)
    elif cmd == 'click':
        click(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == 'dclick':
        dclick(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == 'rclick':
        rclick(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == 'type':
        type_text(sys.argv[2])
    elif cmd == 'key':
        key(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1)
    elif cmd == 'menu':
        for pair in sys.argv[2].split():
            x, y = pair.split(',')
            click(int(x), int(y))
            time.sleep(0.5)

if __name__ == '__main__':
    main()
