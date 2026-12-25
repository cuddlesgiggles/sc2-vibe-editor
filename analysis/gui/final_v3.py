# 最终v3：缓冲点击(13秒后) → 等加载 → 等模拟真正开始(时钟走动) → 秘籍 → 点Y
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

def ac(x, y, dwell=0.25):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.25)

def key(vk, dur=0.06):
    u32.keybd_event(vk, 0, 0, 0); time.sleep(dur); u32.keybd_event(vk, 0, 2, 0)

def ensure_fg(game):
    for i in range(6):
        if u32.GetForegroundWindow() == game:
            return True
        u32.ShowWindow(game, 9); time.sleep(0.4)
        u32.SetForegroundWindow(game); time.sleep(0.6)
        if u32.GetForegroundWindow() == game:
            return True
        u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.2)
    return False

def clear_transparent(game, tag=''):
    ex = u32.GetWindowLongW(game, -20)
    if ex & 0x20:
        u32.SetWindowLongW(game, -20, ex & ~0x20)
        P('清穿透%s: 0x%08X' % (tag, ex & 0xFFFFFFFF))
    return ex & 0x20 != 0

def hud_loaded():
    ddx('_hud.png', 28, 1080, 340, 1440)
    im = Image.open('_hud.png').convert('L')
    return sum(im.histogram()[50:]) > 4000

def sim_started():
    ddx('_c1.png', 330, 1020, 440, 1070)
    time.sleep(1.6)
    ddx('_c2.png', 330, 1020, 440, 1070)
    a = Image.open('_c1.png').convert('RGB')
    b = Image.open('_c2.png').convert('RGB')
    return ImageChops.difference(a, b).getbbox() is not None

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
clear_transparent(game, '[创建时]')

# 3) 延迟缓冲点击（13秒，输入管线就绪且仍在加载）
time.sleep(11)  # 加上前面1.5+1.5轮询 ≈ 14s
clear_transparent(game, '[点击前]')
ac(240, 1312)   # 相机→基地
ac(2046, 738)   # 选机械台
ac(2471, 1270)  # 点Y
P('缓冲点击已发(~14s)')

# 4) 等HUD
t1 = time.time()
while time.time() - t1 < 150:
    time.sleep(2.5)
    if hud_loaded():
        break
P('HUD出现 (%.0fs)' % (time.time() - t1))

# 5) 等模拟真正开始（时钟走动）
t2 = time.time()
started = False
while time.time() - t2 < 120:
    ensure_fg(game)
    if sim_started():
        started = True
        break
P('模拟开始:', started, '(%.0fs)' % (time.time() - t2))
if not started:
    sys.exit(3)

# 6) 前置+清穿透
ensure_fg(game); time.sleep(0.5)
clear_transparent(game, '[模拟开始后]')

# 7) 秘籍（剪贴板粘贴）
subprocess.run(['powershell', '-c', "Set-Clipboard -Value 'MoreDotsMoreDots'"], capture_output=True)
key(0x0D); time.sleep(0.5)
u32.keybd_event(0x11, 0, 0, 0); time.sleep(0.04)
key(0x56)
u32.keybd_event(0x11, 0, 2, 0); time.sleep(0.35)
key(0x0D); time.sleep(1.0)
ddx('w2_res.png', 2000, 10, 2300, 100)
ddx('w2_chat.png', 0, 0, 1400, 400)
P('秘籍已发')

# 8) 补选机械台（若缓冲选人没生效）+ 点Y×2
ac(2046, 738); time.sleep(0.9)
ddx('w3_sel.png', 1800, 950, 2560, 1440)
ac(2471, 1270); time.sleep(1.0)
ac(2471, 1270); time.sleep(1.0)
ddx('w4_queue.png', 1700, 1050, 2560, 1440)
ddx('w4_full.png')
P('验证帧完成')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
