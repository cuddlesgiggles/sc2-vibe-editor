import ctypes, time, sys
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

GAME_HWND = 0x202114

def ac(x, y):
    u32.SetCursorPos(x, y); time.sleep(0.08)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.06); u32.mouse_event(0x0004,0,0,0,0); time.sleep(0.25)

def key(vk):
    u32.keybd_event(vk, 0, 0, 0); u32.keybd_event(vk, 0, 2, 0); time.sleep(0.12)

# 1. 恢复游戏窗口
u32.ShowWindow(GAME_HWND, 9)  # SW_RESTORE
time.sleep(1)
u32.SetForegroundWindow(GAME_HWND); time.sleep(1.5)

# 2. 小地图点基地 → 相机跳转
ac(197, 1270)
time.sleep(1.5)

# 3. 点枢纽(大金色建筑 左上) → E 造探机 → 取消僵局计时
ac(1683, 433)
time.sleep(0.5)
key(0x45)  # E = 训练探机
time.sleep(0.5)
im = ImageGrab.grab(); im.save('step_probe.png')
im.thumbnail((1300, 750)); im.save('step_probe_t.png')
print('探机训练已发出')
