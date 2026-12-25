# 最终复刻实验：完全复制ddx_verify成功时序(14s缓冲点击197/2046) + 加载后两个秘籍 + 点Y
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

def ac(x, y, dwell=0.3):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.3)

def key(vk, dur=0.06):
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
            time.sleep(0.02)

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

def hud_loaded():
    ddx('_hud.png', 28, 1080, 340, 1440)
    im = Image.open('_hud.png').convert('L')
    return sum(im.histogram()[50:]) > 4000

# 0) 杀旧游戏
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

# 3) 复刻ddx_verify时序：等14秒→前置→缓冲点击(原坐标)
time.sleep(13)  # 加轮询≈14s
ensure_fg(game)
clear_transparent(game, '[点击前]')
ac(197, 1270)   # 相机（ddx_verify原坐标）
ac(2046, 738)   # 选机械台（ddx_verify原坐标）
P('缓冲点击已发(14s)')

# 4) 等HUD
t1 = time.time()
while time.time() - t1 < 150:
    time.sleep(2.5)
    if hud_loaded():
        break
P('HUD出现 (%.0fs)' % (time.time() - t1))

# 5) 前置 + 秘籍×2（unicode防IME）
ensure_fg(game); time.sleep(0.5)
clear_transparent(game, '[加载后]')
key(0x0D); time.sleep(0.5)
send_unicode('TerribleTerribleDamage')
time.sleep(0.35)
key(0x0D); time.sleep(0.8)
key(0x0D); time.sleep(0.4)
send_unicode('MoreDotsMoreDots')
time.sleep(0.35)
key(0x0D); time.sleep(1.0)
ddx('r1_res.png', 2000, 10, 2300, 100)
P('两秘籍已发 r1')

# 6) 点Y×2
ac(2471, 1270); time.sleep(0.9)
ac(2471, 1270); time.sleep(0.8)
P('Y已双击')

# 7) 验收截图
ensure_fg(game); time.sleep(0.3)
ddx('r2_card.png', 1700, 950, 2560, 1440)
ensure_fg(game); time.sleep(0.3)
ddx('r3_full.png')
P('验收帧 r2/r3')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
