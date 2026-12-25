# 冷启动编辑器并加载 rich 图，等待 Terrain 窗口就绪
import ctypes, time, sys, subprocess, os
from ctypes import wintypes
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

EDITOR = r'I:\StarCraft II\Support64\SC2Editor_x64.exe'
MAP = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_rich.SC2Map'

def P(*a):
    sys.stdout.buffer.write((' '.join(str(x) for x in a) + '\n').encode('utf-8'))

def find_terr():
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(300)
        u32.GetWindowTextW(h, b, 300)
        if 'Terrain' in b.value and 'rich' in b.value and u32.IsWindowVisible(h):
            res.append((h, b.value))
        return True
    u32.EnumWindows(cb, 0)
    return res

def kill_popups():
    n = 0
    def close_by_title(title):
        nonlocal n
        hs = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb(h, lp):
            b = ctypes.create_unicode_buffer(80)
            u32.GetWindowTextW(h, b, 80)
            if b.value == title and u32.IsWindowVisible(h):
                hs.append(h)
            return True
        u32.EnumWindows(cb, 0)
        for h in hs:
            u32.PostMessageW(h, 0x0010, 0, 0)
            n += 1
    for t in ['Editor Tips', 'Console - Editor', 'Messages - Editor']:
        close_by_title(t)
    return n

# 0) 清场
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2Editor_x64.exe'], capture_output=True)
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
time.sleep(2)

# 1) 启动编辑器带地图参数
P('启动编辑器:', MAP)
subprocess.Popen([EDITOR, MAP], cwd=os.path.dirname(EDITOR))
P('PID/已提交，等待 Terrain 窗口...')

# 2) 轮询 Terrain 标题（最多 4 分钟）
t0 = time.time()
terr = None
while time.time() - t0 < 240:
    time.sleep(4)
    kill_popups()
    r = find_terr()
    if r:
        terr, title = r[0]
        P('Terrain 窗口出现 (%.0fs):' % (time.time() - t0), title)
        break
    if int(time.time() - t0) % 20 == 0:
        P('  等待中 %.0fs...' % (time.time() - t0))

if not terr:
    P('FAIL: Terrain 窗口未出现')
    sys.exit(1)

# 3) 就绪缓冲（编辑器还需加载数据，标题出现≠可用）
time.sleep(20)
kill_popups()
u32.ShowWindow(terr, 9)
u32.SetForegroundWindow(terr)

rect = wintypes.RECT()
u32.GetWindowRect(terr, ctypes.byref(rect))
P('编辑器就绪 hwnd=%s rect=(%d,%d,%d,%d)' % (hex(terr), rect.left, rect.top, rect.right, rect.bottom))
with open(r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui\editor_ready.txt', 'w') as f:
    f.write('%d %d %d %d %d' % (terr, rect.left, rect.top, rect.right, rect.bottom))
P('OK: 编辑器已加载 rich 图')
