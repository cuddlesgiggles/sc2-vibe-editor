import ctypes, time
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
GAME = 0x330f40
def ac(x, y, t=0.25):
    u32.SetCursorPos(x, y); time.sleep(0.08)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.06); u32.mouse_event(0x0004,0,0,0,0); time.sleep(t)
u32.SetForegroundWindow(GAME); time.sleep(1)
# 相机跳基地
ac(197, 1270); time.sleep(1.5)
im = ImageGrab.grab(); im.save('cam_base.png'); im.thumbnail((1300,750)); im.save('cam_base_t.png')
print('相机已跳')
