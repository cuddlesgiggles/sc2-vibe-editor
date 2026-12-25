# 临门一脚：等加载条消失→自动确认选中→秘籍→点Y→全套验收截图
import ctypes, time, sys, subprocess, glob
from ctypes import wintypes
from PIL import Image, ImageChops
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
FF = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')[0]

def P(*a):
    sys.stdout.buffer.write((' '.join(str(x) for x in a) + '\n').encode('utf-8'))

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

def ensure_fg(game):
    for i in range(6):
        if u32.GetForegroundWindow() == game:
            return True
        u32.ShowWindow(game, 9); time.sleep(0.3)
        u32.SetForegroundWindow(game); time.sleep(0.5)
        if u32.GetForegroundWindow() == game:
            return True
        u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.15)
    return False

def clear_transparent(game):
    ex = u32.GetWindowLongW(game, -20)
    if ex & 0x20:
        u32.SetWindowLongW(game, -20, ex & ~0x20)

def loading():
    """检测加载蓝条（y≈1270-1290的长蓝条）"""
    ddx('_ld.png', 500, 1255, 2000, 1300)
    im = Image.open('_ld.png').convert('RGB')
    w, h = im.size
    px = im.load()
    blue = 0
    for xx in range(0, w, 2):
        for yy in range(0, h, 2):
            r, g, b = px[xx, yy]
            if b > 140 and b > r + 60 and g < b:
                blue += 1
    return blue > 800

def card_populated():
    """检测卡片按钮存在（第一行按钮区域亮度）"""
    ddx('_card.png', 2200, 1120, 2520, 1225)
    im = Image.open('_card.png').convert('L')
    return sum(im.histogram()[90:]) > 3000

GAME = int(open('game_hwnd.txt').read().strip())
P('游戏窗口:', hex(GAME))

# 1) 等加载完成（蓝条消失）
t0 = time.time()
while time.time() - t0 < 240:
    time.sleep(2.5)
    if not loading():
        break
P('加载完成 (%.0fs)' % (time.time() - t0))

# 2) 前置
ensure_fg(GAME); time.sleep(0.4)
clear_transparent(GAME)

# 3) 确认/补选中
if not card_populated():
    P('卡片空，补点机械台')
    ac(2046, 738); time.sleep(0.7)
if not card_populated():
    P('仍空，再试一次')
    ac(2046, 738); time.sleep(0.7)

# 4) 秘籍（免费建造）
ensure_fg(GAME)
key(0x0D); time.sleep(0.45)
send_unicode('MoreDotsMoreDots')
time.sleep(0.3)
key(0x0D); time.sleep(0.8)
P('秘籍已发')

# 5) 点Y×2
ac(2471, 1270); time.sleep(0.7)
ac(2471, 1270); time.sleep(0.6)
P('Y已双击')

# 6) 验收截图（每张前唤醒）
ensure_fg(GAME); time.sleep(0.2)
ddx('final_card.png', 1700, 950, 2560, 1440)
ensure_fg(GAME); time.sleep(0.2)
ddx('final_full.png')
ensure_fg(GAME); time.sleep(0.2)
ddx('final_res.png', 2000, 10, 2300, 100)
P('验收截图完成 final_card/full/res')
