# 后台守望者：等慢速加载完成（最长20分钟）→ 全自动验收
import ctypes, time, sys, subprocess, glob
from ctypes import wintypes
from PIL import Image, ImageChops
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
FF = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')[0]
GAME = int(open('game_hwnd.txt').read().strip())

def P(*a):
    sys.stdout.buffer.write((' '.join(str(x) for x in a) + '\n').encode('utf-8'), flush=True)

def ddx(out, x1=0, y1=0, x2=2560, y2=1440):
    subprocess.run([FF, '-y', '-f', 'lavfi', '-i', 'ddagrab=framerate=2',
                    '-vf', 'hwdownload,format=bgra,crop=%d:%d:%d:%d' % (x2-x1, y2-y1, x1, y1),
                    '-frames:v', '1', out], capture_output=True)

def ac(x, y, dwell=0.2):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.2)

def key(vk, dur=0.05):
    u32.keybd_event(vk, 0, 0, 0); time.sleep(dur); u32.keybd_event(vk, 0, 2, 0)

def send_unicode(s):
    class KI(ctypes.Structure):
        _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD),
                    ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
                    ('dwExtraInfo', ctypes.POINTER(ctypes.c_ulong))]
    class INPUT(ctypes.Structure):
        _fields_ = [('type', wintypes.DWORD), ('ki', KI), ('padding', ctypes.c_ubyte*8)]
    for ch in s:
        for flags in (0x0004, 0x0006):
            inp = INPUT(); inp.type = 1
            inp.ki = KI(0, ord(ch), flags, 0, None)
            u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            time.sleep(0.015)

def ensure_fg():
    for i in range(6):
        if u32.GetForegroundWindow() == GAME:
            return True
        u32.ShowWindow(GAME, 9); time.sleep(0.3)
        u32.SetForegroundWindow(GAME); time.sleep(0.5)
        if u32.GetForegroundWindow() == GAME:
            return True
        u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.15)
    return False

def clear_transparent():
    ex = u32.GetWindowLongW(GAME, -20)
    if ex & 0x20:
        u32.SetWindowLongW(GAME, -20, ex & ~0x20)

def world_loaded():
    ddx('_gr.png', 180, 1230, 320, 1390)
    im = Image.open('_gr.png').convert('RGB')
    w, h = im.size
    px = im.load()
    green = 0
    for yy in range(0, h, 2):
        for xx in range(0, w, 2):
            r, g, b = px[xx, yy]
            if g > 120 and g > r + 60 and g > b + 60:
                green += 1
    return green >= 12

# 长等待
t0 = time.time()
loaded = False
while time.time() - t0 < 1200:
    time.sleep(5)
    if not u32.IsWindow(GAME):
        P('窗口已消失(游戏退出)'); sys.exit(2)
    if world_loaded():
        loaded = True
        break
P('加载完成:', loaded, '(%.0fs)' % (time.time() - t0))
if not loaded:
    ddx('hang2.png'); sys.exit(3)

# 验收序列
ensure_fg(); time.sleep(0.3)
clear_transparent()
ensure_fg()
key(0x0D); time.sleep(0.4)
send_unicode('MoreDotsMoreDots')
time.sleep(0.3)
key(0x0D); time.sleep(0.8)
P('秘籍已发')
ac(2046, 738); time.sleep(0.5)
ac(2471, 1270); time.sleep(0.7)
ac(2471, 1270); time.sleep(0.6)
P('Y已双击')
ensure_fg(); time.sleep(0.2)
ddx('w_card.png', 1700, 950, 2560, 1440)
ensure_fg(); time.sleep(0.2)
ddx('w_full.png')
ensure_fg(); time.sleep(0.2)
ddx('w_res.png', 2000, 10, 2300, 100)
P('验收截图完成')
