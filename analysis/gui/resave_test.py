# 零对话框实验：Ctrl+S(WM_COMMAND 0x16) 原地重存 rich -> 守望 mtime -> 测试 -> 观察结果
import ctypes, time, sys, subprocess, os
from ctypes import wintypes
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
RICH = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_rich.SC2Map'

def find_terr():
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(200)
        u32.GetWindowTextW(h, b, 200)
        if 'Terrain' in b.value and u32.IsWindowVisible(h):
            res.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return res[0] if res else None

def starcraft_popups():
    hs = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(60)
        u32.GetWindowTextW(h, b, 60)
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        if u32.IsWindowVisible(h) and cls.value == '#32770' and b.value == 'StarCraft II':
            hs.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return hs

def game_window():
    res = None
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        nonlocal res
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        if cls.value == 'D3DProxyWindow' and (r.right - r.left) > 1500 and u32.IsWindowVisible(h):
            res = h
        return True
    u32.EnumWindows(cb, 0)
    return res

terr = find_terr()
print('编辑器', hex(terr), flush=True)
mtime0 = os.path.getmtime(RICH)
print('rich mtime0:', mtime0, flush=True)

# 1) Ctrl+S 原地保存（WM_COMMAND 0x16）
u32.SetForegroundWindow(terr); time.sleep(0.5)
u32.PostMessageW(terr, 0x0111, 0x16, 0)
print('已发 Save(0x16)', flush=True)

# 2) 守望 mtime 变化（最多 60s）
t0 = time.time()
saved = False
while time.time() - t0 < 60:
    time.sleep(2)
    if os.path.getmtime(RICH) != mtime0:
        saved = True
        print('rich 已重存 (%.0fs) 新mtime' % (time.time() - t0), flush=True)
        break
    p = starcraft_popups()
    if p:
        print('弹窗出现 (%.0fs)' % (time.time() - t0), flush=True)
        break
if not saved:
    print('!! 60s 未重存（可能弹窗/失败）', flush=True)
    sys.exit(1)

# 3) mpyq 快检新 rich
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
from mpyq import MPQArchive
a = MPQArchive(RICH)
s = a.read_file('MapScript.galaxy').decode('utf-8', errors='replace')
print('重存后脚本长度', len(s), '含注入:', '50000' in s, flush=True)

# 4) 测试
time.sleep(3)
u32.PostMessageW(terr, 0x0111, 0x1E, 0)
print('已发 Test Document @', time.strftime('%H:%M:%S'), flush=True)
for i in range(16):
    time.sleep(5)
    sc = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq SC2_x64.exe'], capture_output=True, text=True).stdout
    gw = game_window()
    pops = starcraft_popups()
    st = '损坏弹窗!' if pops else ('游戏窗口!' if gw else ('SC2运行' if 'SC2_x64' in sc else '等待'))
    print(i * 5, st, flush=True)
    if pops or gw:
        break
