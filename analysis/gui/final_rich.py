# 最终验收（rich版）：编辑器测试 → 缓冲点击 → 等加载 → 点Y → 抓队列
# 资源已由脚本注入(50000/5000)，无需秘籍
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
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.25)

def key(vk, dur=0.05):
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

def world_loaded():
    """正向: 小地图绿点群"""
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

TW = int(open('rich_terr.txt').read().strip()) if open('rich_terr.txt').read().strip() != 'None' else 0x6804fa
P('编辑器Terrain:', hex(TW))

# 0) 无残留SC2
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
time.sleep(3)

# 1) 编辑器前台 + 菜单 File→Test Document
u32.ShowWindow(TW, 9); time.sleep(0.8)
u32.SetForegroundWindow(TW); time.sleep(0.7)
if u32.GetForegroundWindow() != TW:
    key(0x12); u32.SetForegroundWindow(TW); time.sleep(0.6)
r = wintypes.RECT(); u32.GetWindowRect(TW, ctypes.byref(r))
P('Terrain rect:', r.left, r.top)
ac(r.left + 35, r.top + 60)   # File
time.sleep(0.9)
ac(r.left + 68, r.top + 603)  # Test Document（按之前实测偏移）
P('已点 Test Document')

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

# 3) 缓冲点击（14秒）
time.sleep(12)
ensure_fg(game)
clear_transparent(game, '[点击前]')
ac(197, 1270)   # 相机→基地
ac(2046, 738)   # 选机械台
P('缓冲点击已发(14s)')

# 4) 等加载（绿点检测，最长8分钟）
t1 = time.time()
loaded = False
while time.time() - t1 < 480:
    time.sleep(4)
    if world_loaded():
        loaded = True
        break
P('加载完成:', loaded, '(%.0fs)' % (time.time() - t1))
if not loaded:
    ddx('hang3.png'); sys.exit(2)

# 5) 前置 + 抓初始（确认选中+资源）
ensure_fg(game); time.sleep(0.4)
clear_transparent(game, '[加载后]')
ddx('q1_card.png', 1700, 950, 2560, 1440)
ddx('q1_res.png', 2000, 10, 2300, 100)
P('初始帧 q1')

# 6) 若卡片空则补选
ac(2046, 738); time.sleep(0.8)

# 7) 点Y×2
ac(2471, 1270); time.sleep(0.8)
ac(2471, 1270); time.sleep(0.7)
P('Y已双击')

# 8) 验收截图
ensure_fg(game); time.sleep(0.2)
ddx('q2_queue.png', 1700, 950, 2560, 1440)
ensure_fg(game); time.sleep(0.2)
ddx('q3_full.png')
ensure_fg(game); time.sleep(0.2)
ddx('q4_res.png', 2000, 10, 2300, 100)
P('验收截图完成 q2/q3/q4')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
