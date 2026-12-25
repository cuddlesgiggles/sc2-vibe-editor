# 最终v5：文本特征检测加载态 + 缓冲点击 + 加载完成即秘籍+Y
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

def clear_transparent(game, tag=''):
    ex = u32.GetWindowLongW(game, -20)
    if ex & 0x20:
        u32.SetWindowLongW(game, -20, ex & ~0x20)
        P('清穿透%s' % tag)

def on_loading_screen():
    """False=已加载：正向检测小地图绿点群"""
    ddx('_gr.png', 180, 1230, 320, 1390)
    im = Image.open('_gr.png').convert('RGB')
    w, h = im.size
    px = im.load()
    green = 0
    for yy in range(0, h, 2):
        for xx in range(0, w, 2):
            r, g, b = px[xx, yy]
            if g > 90 and g > r + 25 and g > b + 25:
                green += 1
    return green <= 25

def card_populated():
    ddx('_card.png', 2200, 1120, 2520, 1225)
    im = Image.open('_card.png').convert('L')
    return sum(im.histogram()[90:]) > 3000

# 0) 杀 hung 游戏
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
time.sleep(4)

# 1) 编辑器菜单启动
TW = 0xff0308
u32.ShowWindow(TW, 9); time.sleep(0.8)
u32.SetForegroundWindow(TW); time.sleep(0.7)
if u32.GetForegroundWindow() != TW:
    key(0x12); u32.SetForegroundWindow(TW); time.sleep(0.6)
ac(95, 160); time.sleep(0.9)
ac(128, 703)
P('已启动Test Document')

# 2) 等游戏窗口
game = None
t0 = time.time()
while time.time() - t0 < 80:
    time.sleep(1.5)
    found = None
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        global found
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        rect = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(rect))
        if cls.value == 'D3DProxyWindow' and (rect.right - rect.left) > 2000 and u32.IsWindowVisible(h):
            found = h
        return True
    u32.EnumWindows(cb, 0)
    if found:
        game = found
        break
if not game:
    P('游戏窗口未出现'); sys.exit(1)
P('游戏窗口:', hex(game), '(%.0fs)' % (time.time() - t0))
clear_transparent(game, '[创建]')

# 3) 缓冲点击（14秒后，原成功坐标）
time.sleep(13)
ensure_fg(game)
clear_transparent(game, '[点击前]')
ac(197, 1270)   # 相机→基地
ac(2046, 738)   # 选机械台
P('缓冲点击已发(14s)')

# 4) 等加载完成（标题文字消失）
t1 = time.time()
loaded = False
while time.time() - t1 < 300:
    time.sleep(3)
    if not on_loading_screen():
        loaded = True
        break
P('加载完成:', loaded, '(%.0fs)' % (time.time() - t1))
if not loaded:
    sys.exit(2)

# 5) 前置 + 确认选中
ensure_fg(game); time.sleep(0.4)
clear_transparent(game, '[加载后]')
if not card_populated():
    P('卡片空，补点')
    ac(2046, 738); time.sleep(0.6)

# 6) 秘籍（免费）
ensure_fg(game)
key(0x0D); time.sleep(0.45)
send_unicode('MoreDotsMoreDots')
time.sleep(0.3)
key(0x0D); time.sleep(0.8)
P('秘籍已发')

# 7) 点Y×2
ac(2471, 1270); time.sleep(0.7)
ac(2471, 1270); time.sleep(0.6)
P('Y已双击')

# 8) 验收截图
ensure_fg(game); time.sleep(0.2)
ddx('v5_card.png', 1700, 950, 2560, 1440)
ensure_fg(game); time.sleep(0.2)
ddx('v5_full.png')
ensure_fg(game); time.sleep(0.2)
ddx('v5_res.png', 2000, 10, 2300, 100)
P('验收截图完成')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
