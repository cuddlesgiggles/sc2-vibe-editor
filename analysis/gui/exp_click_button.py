import ctypes, time, sys
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

game = None
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cb(h, lp):
    global game
    cls = ctypes.create_unicode_buffer(60)
    u32.GetClassNameW(h, cls, 60)
    b = ctypes.create_unicode_buffer(80)
    u32.GetWindowTextW(h, b, 80)
    r = wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(r))
    if (cls.value == 'D3DProxyWindow' or '星际' in b.value) and (r.right-r.left) > 2000:
        game = h
    return True
u32.EnumWindows(cb, 0)
print('游戏窗口:', hex(game) if game else None)
if not game: sys.exit(1)

def ac(x, y, dwell=0.25):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.08); u32.mouse_event(0x0004,0,0,0,0); time.sleep(0.25)

u32.ShowWindow(game, 9); time.sleep(1)
u32.SetForegroundWindow(game); time.sleep(1.5)
# 相机跳基地
ac(197, 1270, dwell=0.3)
time.sleep(1.2)
# 选 robo
ac(2046, 738, dwell=0.3)
time.sleep(0.6)
# 直接点击新按钮 Y (row1 pos4): 缩略图(1170,595)×2 = (2340,1190)
ac(2340, 1190, dwell=0.3)
time.sleep(1.5)
im = ImageGrab.grab(); im.save('exp_clicked.png'); im.thumbnail((1300,750)); im.save('exp_clicked_t.png')
print('新按钮已点击!')
