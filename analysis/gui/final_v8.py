# 完整恢复+终局验收：最小化干扰 → 加载rich → 测试 → 缓冲点击 → 点Y → 验收
import ctypes, time, sys, subprocess, glob
from ctypes import wintypes
from PIL import Image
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

def ensure_fg(h):
    for i in range(6):
        if u32.GetForegroundWindow() == h:
            return True
        u32.ShowWindow(h, 9); time.sleep(0.3)
        u32.SetForegroundWindow(h); time.sleep(0.5)
        if u32.GetForegroundWindow() == h:
            return True
        u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.15)
    return False

def clear_transparent(h):
    ex = u32.GetWindowLongW(h, -20)
    if ex & 0x20:
        u32.SetWindowLongW(h, -20, ex & ~0x20)

def dismiss_errors_and_tips(pid):
    # Errors 模态点是(Y)；Tips 窗口关闭
    n = 0
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        nonlocal n
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(60)
            u32.GetWindowTextW(h, b, 60)
            if b.value == 'Errors':
                btns = []
                @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
                def cb2(hh, lp):
                    cls = ctypes.create_unicode_buffer(60)
                    u32.GetClassNameW(hh, cls, 60)
                    bt = ctypes.create_unicode_buffer(80)
                    u32.GetWindowTextW(hh, bt, 80)
                    rct = wintypes.RECT()
                    u32.GetWindowRect(hh, ctypes.byref(rct))
                    if cls.value == 'Button':
                        btns.append((int(hh), bt.value, rct.left, rct.top))
                    return True
                u32.EnumChildWindows(h, cb2, 0)
                for hh, t2, x, y in btns:
                    if '是' in t2:
                        u32.SetCursorPos(x + 10, y + 10); time.sleep(0.2)
                        u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.05)
                        u32.mouse_event(0x0004, 0, 0, 0, 0)
                        n += 1
                        break
                else:
                    u32.PostMessageW(h, 0x0010, 0, 0)
                    n += 1
            elif b.value == 'Editor Tips':
                u32.PostMessageW(h, 0x0010, 0, 0)
        return True
    u32.EnumWindows(cb, 0)
    return n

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

# 0) 清场 + 最小化 WorkBuddy（前台干扰源）
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2Editor_x64.exe'], capture_output=True)
for name in ['WorkBuddy AI', 'WorkBuddy']:
    r = subprocess.run(['powershell', '-c',
        "Get-Process | Where-Object {$_.MainWindowTitle -like '*%s*'} | ForEach-Object { $_.MainWindowHandle }" % name],
        capture_output=True, text=True)
    for line in r.stdout.strip().splitlines():
        try:
            hw = int(line.strip())
            u32.ShowWindow(hw, 6)
        except ValueError:
            pass
time.sleep(4)

# 1) 启动编辑器加载 rich 图
p = subprocess.Popen([r'I:\StarCraft II\StarCraft II Editor_x64.exe',
                      r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_rich.SC2Map'],
                     cwd=r'I:\StarCraft II\Support64')
pid = p.pid
P('编辑器 PID=', pid)
terr = None
t0 = time.time()
while time.time() - t0 < 360:
    time.sleep(3)
    if dismiss_errors_and_tips(pid):
        time.sleep(1)
    found = None
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        global found
        b = ctypes.create_unicode_buffer(200)
        u32.GetWindowTextW(h, b, 200)
        if 'Terrain' in b.value and 'rich' in b.value and u32.IsWindowVisible(h):
            found = h
        return True
    u32.EnumWindows(cb, 0)
    if found:
        terr = found
        break
if not terr:
    P('6分钟地图未加载'); sys.exit(1)
P('rich图已加载:', hex(terr), '(%.0fs)' % (time.time() - t0))
time.sleep(3)
dismiss_errors_and_tips(pid)

# 2) 激活 Terrain（标题栏点击轮换）→ File → Test Document
fg_ok = False
for attempt in range(4):
    u32.SetCursorPos(300, 112); time.sleep(0.3)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.5)
    if u32.GetForegroundWindow() == terr:
        fg_ok = True
        break
P('Terrain前台:', fg_ok)
if not fg_ok:
    sys.exit(3)
u32.SetCursorPos(100, 162); time.sleep(0.25)
u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
u32.mouse_event(0x0004, 0, 0, 0, 0)
time.sleep(1.0)
u32.SetCursorPos(177, 703); time.sleep(0.3)
u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
u32.mouse_event(0x0004, 0, 0, 0, 0)
P('已点 Test Document')

# 3) 等游戏窗口
game = None
t1 = time.time()
while time.time() - t1 < 80:
    time.sleep(1.5)
    found = None
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb2(h, lp):
        global found
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        rect = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(rect))
        if cls.value == 'D3DProxyWindow' and (rect.right - rect.left) > 2000 and u32.IsWindowVisible(h):
            found = h
        return True
    u32.EnumWindows(cb2, 0)
    if found:
        game = found
        break
if not game:
    P('游戏窗口未出现'); sys.exit(1)
P('游戏窗口:', hex(game), '(%.0fs)' % (time.time() - t1))
clear_transparent(game, '[创建]')

# 4) 缓冲点击（14秒）
time.sleep(12)
ensure_fg(game)
clear_transparent(game, '[点击前]')
ac(197, 1270)
ac(2046, 738)
P('缓冲点击已发(14s)')

# 5) 等加载（绿点，最长8分钟）
t2 = time.time()
loaded = False
while time.time() - t2 < 480:
    time.sleep(4)
    if world_loaded():
        loaded = True
        break
P('世界加载完成:', loaded, '(%.0fs)' % (time.time() - t2))
if not loaded:
    ddx('hang6.png'); sys.exit(2)

# 6) 抓资源+卡片（判据：资源=50000）
ensure_fg(game); time.sleep(0.4)
clear_transparent(game, '[加载后]')
ddx('w1_res.png', 2000, 10, 2300, 100)
ddx('w1_card.png', 1700, 950, 2560, 1440)
P('初始帧 w1')

# 7) 补选 + 点Y×2
ac(2046, 738); time.sleep(0.8)
ac(2471, 1270); time.sleep(0.8)
ac(2471, 1270); time.sleep(0.7)
P('Y已双击')

# 8) 验收截图
ensure_fg(game); time.sleep(0.2)
ddx('w2_queue.png', 1700, 950, 2560, 1440)
ensure_fg(game); time.sleep(0.2)
ddx('w3_full.png')
ensure_fg(game); time.sleep(0.2)
ddx('w4_res.png', 2000, 10, 2300, 100)
P('验收截图完成')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
