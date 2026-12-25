# 最终循环版：加载后自适应重试，选中机械台立即秘籍+点Y（25秒窗口内完成）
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

def key(vk, dur=0.06):
    u32.keybd_event(vk, 0, 0, 0); time.sleep(dur); u32.keybd_event(vk, 0, 2, 0)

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
    return ex & 0x20 != 0

def hud_loaded():
    ddx('_hud.png', 28, 1080, 340, 1440)
    im = Image.open('_hud.png').convert('L')
    return sum(im.histogram()[50:]) > 4000

def robo_selected():
    """选中检测：信息面板区域出现大量绿色像素（机械台绿色肖像）"""
    ddx('_sel.png', 1930, 980, 2170, 1220)
    im = Image.open('_sel.png').convert('RGB')
    w, h = im.size
    px = im.load()
    green = 0
    for yy in range(0, h, 3):
        for xx in range(0, w, 3):
            r, g, b = px[xx, yy]
            if g > 90 and g > r + 25 and g > b + 25:
                green += 1
    return green > 120, green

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

# 3) 等HUD（加载期截图无副作用）
t1 = time.time()
while time.time() - t1 < 150:
    time.sleep(2.5)
    if hud_loaded():
        break
P('HUD出现 (%.0fs)' % (time.time() - t1))

# 4) 自适应循环：唤醒→跳转→选人→检测（每轮约3秒）
selected = False
t2 = time.time()
cycle = 0
while time.time() - t2 < 120:
    cycle += 1
    ensure_fg(game)
    clear_transparent(game, '')
    ac(1200, 700)      # 真实点击唤醒/恢复
    ac(240, 1312)      # 小地图跳基地
    ac(2046, 738)      # 选机械台
    time.sleep(0.8)
    ok, green = robo_selected()
    P('轮%d: green=%d selected=%s' % (cycle, green, ok))
    if ok:
        selected = True
        break
    time.sleep(1.2)
P('选中结果:', selected)

# 5) 选中后：秘籍+点Y（一气呵成）
ensure_fg(game)
subprocess.run(['powershell', '-c', "Set-Clipboard -Value 'MoreDotsMoreDots'"], capture_output=True)
key(0x0D); time.sleep(0.45)
u32.keybd_event(0x11, 0, 0, 0); time.sleep(0.04)
key(0x56)
u32.keybd_event(0x11, 0, 2, 0); time.sleep(0.3)
key(0x0D); time.sleep(0.9)
P('秘籍已发')
ac(2471, 1270); time.sleep(0.8)
ac(2471, 1270); time.sleep(0.7)
P('Y已双击')

# 6) 截图验收（每张前唤醒）
ensure_fg(); time.sleep(0.3)
ddx('y_full.png')
ensure_fg(); time.sleep(0.3)
ddx('y_card.png', 1700, 950, 2560, 1440)
ensure_fg(); time.sleep(0.3)
ddx('y_res.png', 2000, 10, 2300, 100)
P('验收截图完成')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
