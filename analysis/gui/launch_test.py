# 快速重启测试链 v2：菜单式启动 + 加载期零干扰 + 启动后立刻验收
import ctypes, time, sys, subprocess
from ctypes import wintypes
from PIL import ImageGrab
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

def P(*a):
    sys.stdout.buffer.write((' '.join(str(x) for x in a) + '\n').encode('utf-8'))

def ac(x, y, dwell=0.3):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.07)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.3)

# 0) 杀残留SC2
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
time.sleep(3)

# 1) 编辑器前台
TW = 0xff0308
u32.ShowWindow(TW, 9); time.sleep(0.8)
u32.SetForegroundWindow(TW); time.sleep(0.7)
if u32.GetForegroundWindow() != TW:
    u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.2)
    u32.SetForegroundWindow(TW); time.sleep(0.6)
P('编辑器前台:', hex(u32.GetForegroundWindow()))

# 2) 菜单启动测试文档
ac(95, 160)          # File
time.sleep(0.9)
ac(128, 703)         # Test Document
P('已点 Test Document')

# 3) 轮询游戏窗口（加载期零干扰）
game = None
t0 = time.time()
while time.time() - t0 < 80:
    time.sleep(2)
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
        P('游戏窗口: %s (%.0fs)' % (hex(game), time.time() - t0))
        break
if not game:
    P('未出现游戏窗口'); sys.exit(1)

# 4) 世界加载等待（不碰窗口，只看前台是否被抢）
time.sleep(14)
fg = u32.GetForegroundWindow()
P('加载后前台:', hex(fg), 'GAME?', fg == game)

# 5) 若前台仍是游戏→直接验收；否则用ensure_fg
def ensure_fg():
    for i in range(5):
        if u32.GetForegroundWindow() == game:
            return True
        u32.ShowWindow(game, 9); time.sleep(0.4)
        u32.SetForegroundWindow(game); time.sleep(0.6)
        if u32.GetForegroundWindow() == game:
            return True
        u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.2)
    return False

if ensure_fg():
    ac(197, 1270); time.sleep(1.2)   # 相机跳基地
    ac(2046, 738); time.sleep(1.0)   # 选机器人
    im = ImageGrab.grab()
    im.crop((1800, 950, 2560, 1440)).save('card_native.png')
    im.resize((1200, 675)).save('check_t.png')
    P('相机+选人+截图完成')
else:
    P('焦点拿不到')
    ImageGrab.grab().resize((1200, 675)).save('fail_t.png')
