import ctypes, time
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

# 找新游戏窗口
game = None
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cb(hwnd, lp):
    global game
    buf = ctypes.create_unicode_buffer(100)
    u32.GetWindowTextW(hwnd, buf, 100)
    cls = ctypes.create_unicode_buffer(60)
    u32.GetClassNameW(hwnd, cls, 60)
    r = wintypes.RECT()
    u32.GetWindowRect(hwnd, ctypes.byref(r))
    if u32.IsWindowVisible(hwnd) and ('星际争霸' in buf.value or 'D3DProxy' in cls.value) and (r.right-r.left) > 2000:
        game = hwnd
    return True
u32.EnumWindows(cb, 0)
print('游戏窗口:', hex(game) if game else None)
if not game:
    import sys; sys.exit(1)

def ac(x, y, t=0.25):
    u32.SetCursorPos(x, y); time.sleep(0.08)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.06); u32.mouse_event(0x0004,0,0,0,0); time.sleep(t)

u32.ShowWindow(game, 9); time.sleep(1)
u32.SetForegroundWindow(game); time.sleep(1.5)
# 全屏截图看初始状态
im = ImageGrab.grab(); im.save('fresh_game.png')
im.thumbnail((1300, 750)); im.save('fresh_game_t.png')
print('初始状态已截图')
