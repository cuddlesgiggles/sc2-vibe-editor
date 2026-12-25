# 完整重启测试链：杀SC2 → 编辑器Ctrl+F9 → 等新游戏窗口 → 相机跳 → 选机器人 → 截指挥卡
import ctypes, time, sys, subprocess
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

def P(*a):
    sys.stdout.buffer.write((' '.join(str(x) for x in a) + '\n').encode('utf-8'))

def ac(x, y, dwell=0.4):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.08)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.35)

# 1) 杀掉僵死游戏
r = subprocess.run(['taskkill', '/F', '/IM', 'SC2_x64.exe'], capture_output=True, text=True)
P('taskkill:', (r.stdout + r.stderr).strip())
time.sleep(4)

# 2) 找编辑器地形窗口（标题含地图名 / 类含 Galaxy / 宽>800）
terr = None
cands = []
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cb(h, lp):
    global terr
    b = ctypes.create_unicode_buffer(200)
    u32.GetWindowTextW(h, b, 200)
    cls = ctypes.create_unicode_buffer(80)
    u32.GetClassNameW(h, cls, 80)
    rect = wintypes.RECT()
    u32.GetWindowRect(h, ctypes.byref(rect))
    w = rect.right - rect.left
    t = b.value
    if t.strip() and ('Galaxy' in cls.value or 'StarCr' in t or '#32770' == cls.value or w > 800 or u32.IsIconic(h)):
        if u32.IsWindowVisible(h):
            cands.append((hex(h), cls.value, t[:60], w))
        if ('coop_melee_exp' in t or 'coop_melee' in t) and 'SC2Map' in t:
            terr = h
    return True
u32.EnumWindows(cb, 0)
P('编辑器窗口:', hex(terr) if terr else None)
for c in cands[:12]:
    P('  候选:', c)
if not terr:
    sys.exit(2)

# 3) 恢复+前置+Ctrl+F9 测试文档
u32.ShowWindow(terr, 9); time.sleep(1.0)
u32.SetForegroundWindow(terr); time.sleep(1.0)
fg = u32.GetForegroundWindow()
P('前台=', hex(fg), '==terr', fg == terr)
u32.keybd_event(0x11, 0, 0, 0); time.sleep(0.1)
u32.keybd_event(0x78, 0, 0, 0); time.sleep(0.08)  # F9=0x78 (Test Document)
u32.keybd_event(0x78, 0, 2, 0); time.sleep(0.1)
u32.keybd_event(0x11, 0, 2, 0)
P('Ctrl+F9 已发，等游戏窗口...')

# 4) 轮询新游戏窗口（D3DProxyWindow，宽>2000）
game = None
t0 = time.time()
while time.time() - t0 < 90:
    time.sleep(2)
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
        P('游戏窗口出现: %s (耗时%.0fs)' % (hex(game), time.time() - t0))
        break
if not game:
    P('90秒内游戏窗口未出现'); sys.exit(3)

# 5) 等世界加载（额外12秒）+ 前置
time.sleep(12)
u32.SetForegroundWindow(game); time.sleep(1.5)

# 6) 相机跳基地 → 选机器人 → 截卡
ac(197, 1270, dwell=0.5)
time.sleep(1.5)
im = ImageGrab.grab()
im.resize((1200, 675)).save('restart_v1_t.png')
ac(2046, 738, dwell=0.5)
time.sleep(1.0)
im = ImageGrab.grab()
im.crop((1800, 950, 2560, 1440)).save('restart_card.png')
im.resize((1200, 675)).save('restart_v2_t.png')
P('完成: 相机跳+选机器人+截卡 done')
