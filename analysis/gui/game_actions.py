import ctypes, time, sys
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

def find_game():
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lp):
        buf = ctypes.create_unicode_buffer(100)
        u32.GetWindowTextW(hwnd, buf, 100)
        r = wintypes.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        if u32.IsWindowVisible(hwnd) and ('星际争霸' in buf.value or 'D3DProxy' in buf.value):
            if (r.right-r.left) > 2000:
                res.append((hwnd, r.left, r.top, r.right-r.left, r.bottom-r.top))
        return True
    u32.EnumWindows(cb, 0)
    return res[0] if res else None

def ac(x, y):
    u32.SetCursorPos(x, y); time.sleep(0.08)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.06); u32.mouse_event(0x0004,0,0,0,0); time.sleep(0.25)

def drag(x1, y1, x2, y2):
    u32.SetCursorPos(x1, y1); time.sleep(0.1)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.1)
    u32.SetCursorPos(x2, y2); time.sleep(0.15)
    u32.mouse_event(0x0004,0,0,0,0); time.sleep(0.3)

def key(vk):
    u32.keybd_event(vk, 0, 0, 0); u32.keybd_event(vk, 0, 2, 0); time.sleep(0.12)

g = find_game()
print('游戏窗口:', g)
if not g:
    sys.exit(1)
hwnd = g[0]
u32.SetForegroundWindow(hwnd); time.sleep(1)

# 1. 相机跳基地: 按 F1 选主基地?? 或点击小地图
ac(197, 1270)   # 小地图基地
time.sleep(1.5)
# 2. 框选整个基地区域 (全选可见建筑)
drag(1150, 250, 2560, 1150)
time.sleep(0.8)
im = ImageGrab.grab(); im.save('box_select.png')
im.thumbnail((1300, 750)); im.save('box_select_t.png')
print('框选完成')
