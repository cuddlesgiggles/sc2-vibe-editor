# 终极验收脚本：单脚本完成 启动→相机→选人→秘籍→点Y→验证，全程不给焦点流失机会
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
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.07)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.3)

def key(vk, dur=0.06):
    u32.keybd_event(vk, 0, 0, 0); time.sleep(dur); u32.keybd_event(vk, 0, 2, 0)

def send_unicode(s):
    """SendInput KEYEVENTF_UNICODE 逐字符发送，绕过IME"""
    class KI(ctypes.Structure):
        _fields_ = [('wVk', wintypes.WORD), ('wScan', wintypes.WORD),
                    ('dwFlags', wintypes.DWORD), ('time', wintypes.DWORD),
                    ('dwExtraInfo', ctypes.POINTER(ctypes.c_ulong))]
    class INPUT(ctypes.Structure):
        _fields_ = [('type', wintypes.DWORD), ('ki', KI), ('padding', ctypes.c_ubyte*8)]
    KEYEVENTF_UNICODE = 0x0004; KEYEVENTF_KEYUP = 0x0002
    INPUT_KEYBOARD = 1
    for ch in s:
        code = ord(ch)
        for flags in (KEYEVENTF_UNICODE, KEYEVENTF_UNICODE | KEYEVENTF_KEYUP):
            inp = INPUT(); inp.type = INPUT_KEYBOARD
            inp.ki = KI(0, code, flags, 0, None)
            u32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
            time.sleep(0.02)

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

def clock_region(img):
    return img.crop((330, 1020, 440, 1065))

def clock_now():
    ddx('_clk.png', 330, 1020, 440, 1065)
    return Image.open('_clk.png').convert('RGB')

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
ac(128, 703)   # Test Document
P('已启动Test Document')

# 2) 等游戏窗口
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
        break
if not game:
    P('游戏窗口未出现'); sys.exit(1)
P('游戏窗口:', hex(game), '(%.0fs)' % (time.time() - t0))

# 3) 加载等待 + 相机 + 选人（不给焦点流失机会）
time.sleep(14)
ensure_fg(game)
ac(197, 1270); time.sleep(1.3)     # 相机跳基地
ac(2046, 738); time.sleep(1.0)     # 选机械台
ddx('s1_sel.png', 1800, 950, 2560, 1440)
P('选人完成，已抓帧 s1')

# 4) 秘籍：Enter开聊天 → Unicode输入 → Enter发送
key(0x0D); time.sleep(0.6)
send_unicode('MoreDotsMoreDots')
time.sleep(0.4)
key(0x0D); time.sleep(1.0)
ddx('s2_res.png', 2000, 10, 2300, 100)
P('秘籍已发，资源帧 s2')

# 5) 点Y
ac(2471, 1270); time.sleep(1.5)
ddx('s3_queue.png', 1700, 1050, 2560, 1440)
ddx('s3_full.png')
P('Y已点击，验证帧 s3')

# 6) 再点一次Y（保险，双队列确认）
ac(2471, 1270); time.sleep(1.2)
ddx('s4_queue.png', 1700, 1050, 2560, 1440)
ddx('s4_full.png')
P('二次Y完成，帧 s4')
P('ALL DONE')
