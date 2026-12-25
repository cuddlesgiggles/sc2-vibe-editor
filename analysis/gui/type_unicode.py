# Unicode 键盘输入工具 + RichCopy 保存流程
import ctypes, time, sys, os
from ctypes import wintypes
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

class KEYBDINPUT(ctypes.Structure):
    _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD),
                ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
                ('dwExtraInfo', ctypes.c_void_p)]

class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [('ki', KEYBDINPUT)]
    _fields_ = [('type', wintypes.DWORD), ('u', _U)]

def send_char(ch):
    down = INPUT(); down.type = 1
    down.u.ki.wVk = 0; down.u.ki.wScan = ord(ch); down.u.ki.dwFlags = 4
    up = INPUT(); up.type = 1
    up.u.ki.wVk = 0; up.u.ki.wScan = ord(ch); up.u.ki.dwFlags = 4 | 2
    u32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT))
    time.sleep(0.015)
    u32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT))

def type_unicode(s):
    for ch in s:
        send_char(ch)
        time.sleep(0.02)

def ac(x, y, dwell=0.3):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.4)

def key(vk, dur=0.04):
    u32.keybd_event(vk, 0, 0, 0); time.sleep(dur); u32.keybd_event(vk, 0, 2, 0)

if __name__ == '__main__':
    ac(620, 500)  # 文件名框
    u32.keybd_event(0x11, 0, 0, 0); key(0x41); u32.keybd_event(0x11, 0, 2, 0)  # Ctrl+A
    time.sleep(0.2)
    type_unicode(r'I:\StarCraft II\Maps\Test\RichCopy.SC2Map')
    time.sleep(0.5)
    ac(1026, 662)  # 保存(S)
    time.sleep(5)
    print('RichCopy 存在:', os.path.exists(r'I:\StarCraft II\Maps\Test\RichCopy.SC2Map'))
