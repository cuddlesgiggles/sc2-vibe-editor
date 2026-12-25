import ctypes, time, sys
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

# 找游戏窗口（中文标题）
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
if not game:
    # 游戏可能全屏最小化了, 恢复
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb2(h, lp):
        global game
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        if cls.value == 'D3DProxyWindow':
            game = h
            u32.ShowWindow(h, 9)
        return True
    u32.EnumWindows(cb2, 0)
    print('恢复后:', hex(game) if game else None)
    if not game: sys.exit(1)

def ac(x, y, t=0.25):
    u32.SetCursorPos(x, y); time.sleep(0.08)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.06); u32.mouse_event(0x0004,0,0,0,0); time.sleep(t)

u32.SetForegroundWindow(game); time.sleep(1.5)
# 相机跳基地
ac(197, 1270); time.sleep(1.5)
# 选 P1 robo（上次验证过的可控位置）
ac(2046, 738); time.sleep(0.6)
im = ImageGrab.grab(); im.save('g_card.png'); im.thumbnail((1300,750)); im.save('g_card_t.png')
# 悬停 6 个卡位
spots = [('I', 2092, 1170), ('C', 2200, 1170), ('B', 2308, 1170), ('V', 2416, 1170),
         ('D', 2467, 1262), ('G', 2092, 1342)]
for name, x, y in spots:
    u32.SetCursorPos(x, y); time.sleep(2.2)
    im = ImageGrab.grab(); im.save('g_%s.png' % name)
    im.thumbnail((1300,750)); im.save('g_%s_t.png' % name)
    print(name, 'done')
