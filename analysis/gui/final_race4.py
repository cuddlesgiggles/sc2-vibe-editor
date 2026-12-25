# final_race4: 编辑器启动 + 反竞态（损坏弹窗点"重开"重载完整文件）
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

def find_terr():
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
        if cls.value == 'D3DProxyWindow' and (r.right - r.left) > 1500 and u32.IsWindowVisible(h):
            res = h
        return True
    u32.EnumWindows(cb, 0)
    return res

def click_dialog_button(title_exact, want_texts):
    """在标题精确匹配的对话框里点指定文字的按钮，返回是否点了"""
    hs = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(60)
        u32.GetWindowTextW(h, b, 60)
        if b.value == title_exact and u32.IsWindowVisible(h):
            hs.append(h)
        return True
    u32.EnumWindows(cb, 0)
    for h in hs:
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
            if any(w in t2 for w in want_texts):
                u32.SetCursorPos(x + 10, y + 10); time.sleep(0.15)
                u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.05)
                u32.mouse_event(0x0004, 0, 0, 0, 0)
                P('已点按钮:', t2)
                return True
    return False

def corrupt_dialog_present():
    hs = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(60)
        u32.GetWindowTextW(h, b, 60)
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        if b.value == 'StarCraft II' and cls.value == '#32770' and u32.IsWindowVisible(h):
            hs.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return hs

def dismiss_all():
    n = 0
    for h in corrupt_dialog_present():
        if not click_dialog_button('StarCraft II', ['重开']):
            u32.PostMessageW(h, 0x0010, 0, 0)
        n += 1
    # 关 Editor Tips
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

# 1) 编辑器前台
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
P('编辑器前台 OK')
r = wintypes.RECT(); u32.GetWindowRect(terr, ctypes.byref(r))
fx, fy = r.left, r.top

# 2) File → Test Document（WM_COMMAND 直发，绕开弹窗与坐标）
dismiss_all()
time.sleep(1.0)
u32.PostMessageW(terr, 0x0111, 0x1E, 0)
P('已发 WM_COMMAND Test Document')

# 3) 文件守望 + 竞速补丁（0.6s 完成时游戏可能已在读旧数据->弹损坏框）
t0 = time.time()
patched = False
export_seen = False
base_size = 0
while time.time() - t0 < 60:
    time.sleep(0.15)
    if os.path.exists(EXPORT):
        sz = os.path.getsize(EXPORT)
        if sz > 5000:
            if not export_seen:
                export_seen = True
                base_size = sz
            elif sz == base_size:
                time.sleep(0.4)
                if os.path.getsize(EXPORT) == sz:
                    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
                    from export_patch import patch_export_script
                    patched = patch_export_script(EXPORT)
                    break
        else:
            export_seen = False
P('守望: seen=%s patched=%s (%.1fs)' % (export_seen, patched, time.time() - t0))

# 4) 反竞态：弹窗出现 -> 点"关闭"结束坏会话 -> 立即重新测试（第二轮带编辑器会话直进）
t1 = time.time()
rounds = 0
while time.time() - t1 < 120 and rounds < 4:
    time.sleep(1.5)
    if corrupt_dialog_present():
        rounds += 1
        P('损坏弹窗出现 (%.1fs) 第%d轮' % (time.time() - t1, rounds))
        time.sleep(0.8)
        click_dialog_button('StarCraft II', ['关闭'])
        subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
        time.sleep(3)
        dismiss_all()
        if find_terr():
            u32.PostMessageW(terr, 0x0111, 0x1E, 0)
            P('已重发 Test Document')
        continue
    if find_game():
        P('游戏窗口已出现 (%.1fs) 第%d轮' % (time.time() - t1, rounds))
        break
P('反竞态阶段结束 (%.1fs) 轮数=%d' % (time.time() - t1, rounds))

# 5) 等游戏窗口（重开/首次加载后）
game = None
t2 = time.time()
while time.time() - t2 < 120:
    time.sleep(1.5)
    dismiss_all()
    game = find_game()
    if game:
        break
if not game:
    P('游戏窗口未出现'); sys.exit(1)
P('游戏窗口:', hex(game), '(%.0fs)' % (time.time() - t2))
clear_transparent(game)

# 6) 等世界加载
t3 = time.time()
loaded = False
while time.time() - t3 < 240:
    time.sleep(4)
    dismiss_all()
    if world_loaded():
        loaded = True
        break
P('世界加载:', loaded, '(%.0fs)' % (time.time() - t3))

# 7) 相机+选人+资源帧
ensure_fg(game); clear_transparent(game)
ac(197, 1270); time.sleep(1.2)
ac(2046, 738); time.sleep(0.9)
ensure_fg(game); time.sleep(0.3)
ddx('f1_res.png', 2000, 10, 2300, 100)
ddx('f1_card.png', 1700, 950, 2560, 1440)
P('资源帧 f1')

# 8) 点Y×2
ac(2471, 1270); time.sleep(0.8)
ac(2471, 1270); time.sleep(0.7)
P('Y已双击')

# 9) 验收截图
ensure_fg(game); time.sleep(0.2)
ddx('f2_queue.png', 1700, 950, 2560, 1440)
ensure_fg(game); time.sleep(0.2)
ddx('f3_full.png')
P('验收截图完成')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
