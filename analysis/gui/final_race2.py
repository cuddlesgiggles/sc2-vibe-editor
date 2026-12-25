# 弹性版：所有步骤按标题实时重找窗口
import ctypes, time, sys, subprocess, glob, os
from ctypes import wintypes
from PIL import Image
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
FF = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')[0]
EXPORT = r'I:\StarCraft II\Maps\Test\EditorTest.SC2Map'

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

def find_terr():
    """按标题找 rich 图 Terrain 窗口"""
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(200)
        u32.GetWindowTextW(h, b, 200)
        if 'Terrain' in b.value and 'rich' in b.value and u32.IsWindowVisible(h):
            res.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return res[0] if res else None

def find_game():
    res = None
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        global res
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        if cls.value == 'D3DProxyWindow' and (r.right - r.left) > 2000 and u32.IsWindowVisible(h):
            res = h
        return True
    u32.EnumWindows(cb, 0)
    return res

def find_errors():
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(60)
        u32.GetWindowTextW(h, b, 60)
        if b.value == 'Errors' and u32.IsWindowVisible(h):
            res.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return res

def dismiss_all():
    n = 0
    for h in find_errors():
        btns = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb2(hh, lp):
            cls = ctypes.create_unicode_buffer(60)
            u32.GetClassNameW(hh, cls, 60)
            b = ctypes.create_unicode_buffer(80)
            u32.GetWindowTextW(hh, b, 80)
            rct = wintypes.RECT()
            u32.GetWindowRect(hh, ctypes.byref(rct))
            if cls.value == 'Button':
                btns.append((int(hh), b.value, rct.left, rct.top))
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
    tips = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb3(h, lp):
        b = ctypes.create_unicode_buffer(80)
        u32.GetWindowTextW(h, b, 80)
        if b.value == 'Editor Tips':
            tips.append(h)
        return True
    u32.EnumWindows(cb3, 0)
    for h in tips:
        u32.PostMessageW(h, 0x0010, 0, 0)
        n += 1
    # 最小化所有ZCode窗
    zwin = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb4(h, lp):
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        b = ctypes.create_unicode_buffer(80)
        u32.GetWindowTextW(h, b, 80)
        if cls.value == 'Chrome_WidgetWin_1' and 'ZCode' in b.value:
            zwin.append(h)
        return True
    u32.EnumWindows(cb4, 0)
    for h in zwin:
        u32.ShowWindow(h, 6)
        n += 1
    return n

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

# 0) 清场
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
if os.path.exists(EXPORT):
    os.remove(EXPORT)
    P('已删旧导出')
time.sleep(2)

# 1) 编辑器前台激活
terr = find_terr()
P('Terrain:', hex(terr) if terr else None)
if not terr:
    sys.exit(1)
for i in range(6):
    dismiss_all()
    time.sleep(0.5)
    if ensure_fg(terr):
        break
if u32.GetForegroundWindow() != terr:
    P('激活失败'); sys.exit(2)
P('编辑器前台 ✓')
r = wintypes.RECT(); u32.GetWindowRect(terr, ctypes.byref(r))
fx, fy = r.left, r.top

# 2) File → Test Document
ac(fx + 40, fy + 62); time.sleep(1.0)
ac(fx + 117, fy + 603)
P('已点 Test Document')

# 3) 文件守望 + 竞速补丁
t0 = time.time()
patched = False
export_seen = False
base_size = 0
while time.time() - t0 < 120:
    time.sleep(0.15)
    dismiss_all()
    if os.path.exists(EXPORT):
        sz = os.path.getsize(EXPORT)
        if sz > 5000:
            if not export_seen:
                export_seen = True
                base_size = sz
                P('导出出现 %dB' % sz)
            elif sz == base_size:
                time.sleep(0.25)
                if os.path.getsize(EXPORT) == sz:
                    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                    from export_patch import patch_export_script
                    patched = patch_export_script(EXPORT)
                    break
        else:
            export_seen = False
P('守望: seen=%s patched=%s (%.1fs)' % (export_seen, patched, time.time() - t0))

# 4) 等游戏窗口
game = None
t1 = time.time()
while time.time() - t1 < 90:
    time.sleep(1.5)
    dismiss_all()
    game = find_game()
    if game:
        break
if not game:
    P('游戏窗口未出现'); sys.exit(1)
P('游戏窗口:', hex(game), '(%.0fs)' % (time.time() - t1))
clear_transparent(game)

# 5) 等世界加载
t2 = time.time()
loaded = False
while time.time() - t2 < 300:
    time.sleep(4)
    dismiss_all()
    if world_loaded():
        loaded = True
        break
P('世界加载:', loaded, '(%.0fs)' % (time.time() - t2))

# 6) 相机+选人+资源帧
ensure_fg(game); clear_transparent(game)
ac(197, 1270); time.sleep(1.2)
ac(2046, 738); time.sleep(0.9)
ensure_fg(game); time.sleep(0.3)
ddx('f1_res.png', 2000, 10, 2300, 100)
ddx('f1_card.png', 1700, 950, 2560, 1440)
P('资源帧 f1')

# 7) 点Y×2
ac(2471, 1270); time.sleep(0.8)
ac(2471, 1270); time.sleep(0.7)
P('Y已双击')

# 8) 验收截图
ensure_fg(game); time.sleep(0.2)
ddx('f2_queue.png', 1700, 950, 2560, 1440)
ensure_fg(game); time.sleep(0.2)
ddx('f3_full.png')
P('验收截图完成')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
