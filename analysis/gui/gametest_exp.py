import ctypes, time, sys
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

# 找游戏窗口
game = None
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cb(h, lp):
    global game
    buf = ctypes.create_unicode_buffer(100)
    u32.GetWindowTextW(h, buf, 100)
    cls = ctypes.create_unicode_buffer(60)
    u32.GetClassNameW(h, cls, 60)
    r = wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    if u32.IsWindowVisible(h) and ('星际争霸' in buf.value or 'D3DProxy' in cls.value) and (r.right-r.left) > 2000:
        game = h
    return True
u32.EnumWindows(cb, 0)
print('游戏窗口:', hex(game) if game else None)
if not game: sys.exit(1)

def ac(x, y, dwell=0.3):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.08); u32.mouse_event(0x0004,0,0,0,0); time.sleep(0.3)

u32.SetForegroundWindow(game); time.sleep(1.5)
# 相机跳基地
ac(197, 1270, dwell=0.5)
time.sleep(1.5)
im = ImageGrab.grab(); im.save('exp_base.png'); im.thumbnail((1300,750)); im.save('exp_base_t.png')
print('相机已跳')
