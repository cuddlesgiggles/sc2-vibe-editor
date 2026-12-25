import ctypes, time
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

GAME = 0x4809aa
def ac(x, y, t=0.25):
    u32.SetCursorPos(x, y); time.sleep(0.08)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.06); u32.mouse_event(0x0004,0,0,0,0); time.sleep(t)

# 恢复游戏
u32.ShowWindow(GAME, 9); time.sleep(1)
u32.SetForegroundWindow(GAME); time.sleep(1.5)
# 相机重置
ac(197, 1270); time.sleep(1.2)
# 选 P1 robo (已验证可控)
ac(2046, 738); time.sleep(0.6)
# 悬停各按钮
spots = [('I', 2092, 1170), ('C', 2200, 1170), ('B', 2308, 1170), ('V', 2416, 1170),
         ('D', 2467, 1262), ('G', 2092, 1342)]
for name, x, y in spots:
    u32.SetCursorPos(x, y); time.sleep(2.5)
    im = ImageGrab.grab(); im.save('hover_%s.png' % name)
    im.thumbnail((1300, 750)); im.save('hover_%s_t.png' % name)
    print(name, 'done')
