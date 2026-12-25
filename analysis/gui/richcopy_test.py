# 一锤定音：编辑器重存 rich -> RichCopy -> 立即测试
# 成功 = 解法定型（修改图经编辑器重存后游戏必收）
import ctypes, time, sys, subprocess, os
from ctypes import wintypes
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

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

def ac(x, y, dwell=0.3):
    u32.SetCursorPos(x, y); time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.4)

def key(vk, dur=0.04):
    u32.keybd_event(vk, 0, 0, 0); time.sleep(dur); u32.keybd_event(vk, 0, 2, 0)

def type_vk(s):
    for ch in s:
        r = u32.VkKeyScanW(ord(ch))
        if r == -1:
            print('无映射:', repr(ch))
            continue
        vk, shift = r & 0xFF, (r >> 8) & 1
        if shift: u32.keybd_event(0x10, 0, 0, 0)
        key(vk)
        if shift: u32.keybd_event(0x10, 0, 2, 0)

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

def click_dialog_button(want):
    for h in starcraft_popups():
        btns = []
        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def cb2(hh, lp):
            cls = ctypes.create_unicode_buffer(60)
            u32.GetClassNameW(hh, cls, 60)
            b = ctypes.create_unicode_buffer(80)
            u32.GetWindowTextW(hh, b, 80)
            r = wintypes.RECT()
            u32.GetWindowRect(hh, ctypes.byref(r))
            if cls.value == 'Button':
                btns.append((b.value, r.left, r.top))
            return True
        u32.EnumChildWindows(h, cb2, 0)
        for t, x, y in btns:
            if want in t:
                ac(x + 10, y + 10, 0.2)
                return True
    return False

TARGET = r'I:\StarCraft II\Maps\Test\RichCopy.SC2Map'
if os.path.exists(TARGET):
    os.remove(TARGET)

terr = find_terr()
print('编辑器', hex(terr), flush=True)
# 清 Editor Tips / Console 等启动弹窗
for _ in range(3):
    hs = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cbt(h, lp):
        b = ctypes.create_unicode_buffer(80)
        u32.GetWindowTextW(h, b, 80)
        if u32.IsWindowVisible(h) and b.value in ('Editor Tips', 'Console - Editor', 'Messages - Editor'):
            u32.PostMessageW(h, 0x0010, 0, 0)
        return True
    u32.EnumWindows(cbt, 0)
    time.sleep(0.5)
u32.SetForegroundWindow(terr); time.sleep(0.5)
u32.PostMessageW(terr, 0x0111, 0x17, 0)  # Save As...
time.sleep(3)

# 对话框总在屏幕左上（物理 0,0-1268,706），文件名框中心物理(620,500)，保存按钮(1026,662)
ac(620, 500)
u32.keybd_event(0x11, 0, 0, 0); key(0x41); u32.keybd_event(0x11, 0, 2, 0)
time.sleep(0.25)
type_vk(r'I:\StarCraft II\Maps\Test\RichCopy.SC2Map')
time.sleep(0.4)
ac(1026, 662)
time.sleep(5)
ok = os.path.exists(TARGET)
print('RichCopy 存在:', ok, os.path.getsize(TARGET) if ok else '', flush=True)
if not ok:
    sys.exit(1)

# 测试
u32.PostMessageW(terr, 0x0111, 0x1E, 0)
print('已发 Test Document @', time.strftime('%H:%M:%S'), flush=True)
for i in range(16):
    time.sleep(5)
    sc = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq SC2_x64.exe'], capture_output=True, text=True).stdout
    gw = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        if u32.IsWindowVisible(h) and cls.value == 'D3DProxyWindow' and (r.right - r.left) > 1500:
            gw.append(hex(h))
        return True
    u32.EnumWindows(cb, 0)
    pops = starcraft_popups()
    st = '损坏弹窗!' if pops else ('游戏窗口!' if gw else ('SC2运行' if 'SC2_x64' in sc else '等待'))
    print(i * 5, st, flush=True)
    if pops or gw:
        break
