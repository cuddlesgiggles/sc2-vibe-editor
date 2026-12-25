# 完整时序复现：切回rich -> 测试 -> 追踪 EditorTest 锁持有者时间线
import ctypes, time, sys, subprocess, os, glob
from ctypes import wintypes
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
HANDLE_EXE = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Microsoft.Sysinternals.Handle*/handle*.exe')
HANDLE_EXE = HANDLE_EXE[0] if HANDLE_EXE else None
print('handle.exe:', HANDLE_EXE, flush=True)

def find_terr(title_part='rich'):
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(200)
        u32.GetWindowTextW(h, b, 200)
        if 'Terrain' in b.value and u32.IsWindowVisible(h):
            res.append((h, b.value))
        return True
    u32.EnumWindows(cb, 0)
    for h, b in res:
        if title_part in b:
            return h
    return res[0][0] if res else None

def who_locks(path):
    if not HANDLE_EXE:
        return 'no-handle-exe'
    r = subprocess.run([HANDLE_EXE, '-nobanner', '-accepteula', path], capture_output=True, text=True, errors='replace')
    out = (r.stdout or '') + (r.stderr or '')
    lines = [l.strip() for l in out.split('\n') if 'SC2Map' in l or '.exe' in l and 'pid:' in l.lower()]
    return lines[:6] if lines else out[-300:]

TARGET = r'I:\StarCraft II\Maps\Test\EditorTest.SC2Map'

# 1) 切回 rich（最近文件 1）
terr = find_terr()
print('编辑器', hex(terr), flush=True)
u32.PostMessageW(terr, 0x0111, 0x21, 0)   # WM_COMMAND: 打开最近文件1(rich)
time.sleep(15)
terr = find_terr('rich')
print('当前 Terrain:', 'rich' if terr else '未变', flush=True)

# 2) 测试
u32.PostMessageW(terr, 0x0111, 0x1E, 0)
print('已发 Test Document @', time.strftime('%H:%M:%S'), flush=True)

# 3) 时间线追踪 90 秒
t0 = time.time()
seen_popup = False
while time.time() - t0 < 90:
    time.sleep(2)
    ts = '%.0fs' % (time.time() - t0)
    ex = os.path.exists(TARGET)
    lock = who_locks(TARGET) if ex else '文件不存在'
    print(ts, '存在' if ex else '无', '|', lock if isinstance(lock, str) else lock, flush=True)
    if isinstance(lock, list) and lock:
        pass
    # 弹窗检测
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
    if hs and not seen_popup:
        print(ts, '=== 损坏弹窗出现 ===', flush=True)
        print('此刻锁持有:', who_locks(TARGET), flush=True)
        seen_popup = True
        break
print('追踪结束, popup =', seen_popup, flush=True)
