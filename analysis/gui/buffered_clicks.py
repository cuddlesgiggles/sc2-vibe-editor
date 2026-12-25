# 终极方案：利用SC2加载期点击缓冲机制
# 原理：加载期窗口可命中，点击被缓冲；世界加载后按序执行
# 流程：窗口出现→立即缓冲[相机跳/选机器人/点Y]→等加载→清TRANSPARENT→验证→必要时秘籍补Y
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
        u32.ShowWindow(game, 9); time.sleep(0.4)
        u32.SetForegroundWindow(game); time.sleep(0.6)
        if u32.GetForegroundWindow() == game:
            return True
        u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.2)
    return False

def clear_transparent(game):
    ex = u32.GetWindowLongW(game, -20)
    if ex & 0x20:
        u32.SetWindowLongW(game, -20, ex & ~0x20)
        P('已清TRANSPARENT: 0x%08X->0x%08X' % (ex & 0xFFFFFFFF, u32.GetWindowLongW(game, -20) & 0xFFFFFFFF))
        return True
    return False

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

# 2) 等游戏窗口出现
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

# 3) ★加载期缓冲点击：相机跳基地→选机器人→点Y（按序执行）
time.sleep(2)  # 确保窗口消息循环就绪
ac(197, 1270)   # 相机→基地
ac(2046, 738)   # 选机械台
ac(2471, 1270)  # 点Y按钮
P('缓冲点击已发：相机/选人/Y')

# 4) 等HUD加载
t1 = time.time()
loaded = False
while time.time() - t1 < 150:
    time.sleep(2.5)
    if hud_loaded():
        loaded = True
        break
if not loaded:
    P('150秒未加载完'); sys.exit(2)
P('世界已加载 (%.0fs)' % (time.time() - t1))

# 5) 前置 + 清TRANSPARENT（加载完成时SC2会重设穿透位）
ensure_fg(game)
time.sleep(0.8)
clear_transparent(game)
ddx('b1_world.png')
P('初始帧 b1')

# 6) 若机械台未选中→再点一次；检查卡片
ddx('b2_card.png', 1800, 950, 2560, 1440)
P('卡片帧 b2')

# 7) 秘籍补资源（unicode防IME）
key(0x0D); time.sleep(0.5)
send_unicode('MoreDotsMoreDots')
time.sleep(0.4)
key(0x0D); time.sleep(1.0)
ddx('b3_res.png', 2000, 10, 2300, 100)
P('秘籍已发 b3')

# 8) 再点Y两次（此时窗口已可命中）
ac(2471, 1270); time.sleep(1.0)
ac(2471, 1270); time.sleep(1.0)
ddx('b4_queue.png', 1700, 1050, 2560, 1440)
ddx('b4_full.png')
P('验证帧 b4')
P('DONE game=', hex(game))
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
