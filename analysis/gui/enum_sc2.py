# 直启游戏后宽枚举所有窗口（找弹窗）
import subprocess, sys, os, time, ctypes
from ctypes import wintypes
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
ENGINE = r'I:\StarCraft II\Versions\Base98370\SC2_x64.exe'
SUPPORT = r'I:\StarCraft II\Support64'

args = [ENGINE, '-run', 'Test\\EditorTest.SC2Map', '-displaymode', '2', '-preload', '1',
        '-NoUserCheats', '-meleeMod', 'Void', '-difficulty', '2', '-speed', '2']
env = dict(os.environ)
env['PATH'] = SUPPORT + ';' + env.get('PATH', '')
p = subprocess.Popen(args, cwd=SUPPORT, env=env)
print('PID', p.pid, flush=True)

for round_ in range(6):
    time.sleep(4)
    wins = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        if not u32.IsWindowVisible(h):
            return True
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        b = ctypes.create_unicode_buffer(120)
        u32.GetWindowTextW(h, b, 120)
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        # 只列有标题或 SC2 相关类
        if b.value or cls.value in ('D3DProxyWindow', 'SDIWindowClass'):
            pid = wintypes.DWORD()
            u32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            wins.append((hex(h), cls.value, b.value[:50], pid.value == p.pid, r.right-r.left, r.bottom-r.top))
        return True
    u32.EnumWindows(cb, 0)
    print('--- 轮次', round_, '---', flush=True)
    for w in wins:
        if w[3]:  # 本进程的窗口
            print('  SELF', w, flush=True)
        elif w[1] not in ('Windows.UI.Core.CoreWindow',) and w[4] > 100:
            print('  other', w, flush=True)
    if p.poll() is not None:
        print('进程退出 rc =', hex(p.poll()), flush=True)
        break
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
