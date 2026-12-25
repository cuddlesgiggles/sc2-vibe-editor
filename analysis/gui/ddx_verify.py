# DXGI验收版重启链：GDI不可信，全程用ddagrab看真实扫描输出
import ctypes, time, sys, subprocess, os
from ctypes import wintypes
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

def P(*a):
    sys.stdout.buffer.write((' '.join(str(x) for x in a) + '\n').encode('utf-8'))

FF = None
import glob
cands = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')
if cands: FF = cands[0]

def ddx(out, x1=0, y1=0, x2=2560, y2=1440):
    """DXGI抓帧并裁剪保存"""
    subprocess.run([FF, '-y', '-f', 'lavfi', '-i', 'ddagrab=framerate=2',
                    '-vf', 'hwdownload,format=bgra,crop=%d:%d:%d:%d' % (x2-x1, y2-y1, x1, y1),
                    '-frames:v', '1', out], capture_output=True)

def ac(x, y, dwell=0.3):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.07)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.3)

# 0) 杀掉终局游戏
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
time.sleep(4)

# 1) 编辑器前台 + 菜单启动
TW = 0xff0308
u32.ShowWindow(TW, 9); time.sleep(0.8)
u32.SetForegroundWindow(TW); time.sleep(0.7)
if u32.GetForegroundWindow() != TW:
    u32.keybd_event(0x12, 0, 0, 0); u32.keybd_event(0x12, 0, 2, 0); time.sleep(0.2)
    u32.SetForegroundWindow(TW); time.sleep(0.6)
ac(95, 160)          # File
time.sleep(0.9)
ac(128, 703)         # Test Document
P('已点 Test Document')

# 2) 轮询游戏窗口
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
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))

# 3) 等加载完（14秒），DXGI看真实世界
time.sleep(14)
u32.SetForegroundWindow(game); time.sleep(0.8)
ddx('w1_world.png')
P('已抓世界帧 w1')

# 4) 相机跳基地 → DXGI验证
ac(197, 1270); time.sleep(1.4)
ddx('w2_camp.png')
P('已抓相机帧 w2')

# 5) 选机器人 → DXGI验证
ac(2046, 738); time.sleep(1.2)
ddx('w3_sel.png', 1800, 950, 2560, 1440)
ddx('w3_full.png')
P('已抓选人帧 w3')
