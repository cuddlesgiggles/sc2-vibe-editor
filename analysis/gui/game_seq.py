import ctypes, time, sys
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

GAME = 0x4809aa

def ac(x, y):
    u32.SetCursorPos(x, y); time.sleep(0.08)
    u32.mouse_event(0x0002,0,0,0,0); time.sleep(0.06); u32.mouse_event(0x0004,0,0,0,0); time.sleep(0.25)

def key(vk):
    u32.keybd_event(vk, 0, 0, 0); u32.keybd_event(vk, 0, 2, 0); time.sleep(0.12)

u32.ShowWindow(GAME, 9)  # SW_RESTORE
time.sleep(1.2)
u32.SetForegroundWindow(GAME); time.sleep(1.5)

# 相机跳基地
ac(197, 1270)
time.sleep(1.5)
im = ImageGrab.grab(); im.save('seq1_base.png')
im.thumbnail((1300, 750)); im.save('seq1_base_t.png')
print('seq1: 相机已跳')
