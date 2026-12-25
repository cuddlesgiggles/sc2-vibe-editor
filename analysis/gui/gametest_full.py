import ctypes, time, sys
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

# 1. 触发 Test Document（Terrain 窗口）
terr = []
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cb(h, lp):
    buf = ctypes.create_unicode_buffer(150)
    u32.GetWindowTextW(h, buf, 150)
    if u32.IsWindowVisible(h) and 'Terrain' in buf.value:
        terr.append(h)
    return True
u32.EnumWindows(cb, 0)
tw = terr[0]
u32.SetForegroundWindow(tw); time.sleep(0.5)
u32.PostMessageW(tw, 0x0111, 0x1d, 0)  # Test Document
print('Test Document 已触发')
