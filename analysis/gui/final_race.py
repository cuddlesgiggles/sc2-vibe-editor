# 终极竞速管线：删坏导出 → 编辑器测试 → 文件守望 → 原位补丁注入 → 游戏读补丁图 → 点Y验收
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

def patch_export_script(path):
    """原位补丁: 向导出图的 MapScript.galaxy 注入资源设置。返回是否成功"""
    import struct, zlib, hashlib
    sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
    from mpyq import MPQArchive
    from inplace_patch import E, FREE
    try:
        a = MPQArchive(path)
        blocks = [tuple(b) for b in a.block_table]
        nblocks = len(blocks)
        # 定位脚本块与 attributes 块
        script_idx = attr_idx = None
        for i, b in enumerate(blocks):
            off, csize, size, flags = b
            if csize == size and size >= 8:
                d = open(path, 'rb').read()[off:off+size]
                if len(d) >= 8 and struct.unpack_from('<I', d, 0)[0] == 100:
                    attr_idx = i
        script_idx = None
        hs = a.header['hash_table_offset']
        hsize = a.header.get('hash_table_size') or a.header.get('hash_table_entries') or 64
        h0 = E.hash('MapScript.galaxy', 'TABLE_OFFSET') & (hsize - 1)
        ha, hb = E.hash('MapScript.galaxy', 'HASH_A'), E.hash('MapScript.galaxy', 'HASH_B')
        for k in range(hsize):
            e = a.hash_table[(h0 + k) % hsize]
            if e[0] == ha and e[1] == hb and e[4] not in FREE:
                script_idx = e[4]
                break
        if script_idx is None or attr_idx is None:
            P('补丁: 未找到脚本/attributes块')
            return False
        soff, scsize, ssize, sflags = blocks[script_idx]
        script = a.read_file('MapScript.galaxy').decode('utf-8')
        anchor = 'MeleeInitResources();'
        if anchor not in script:
            P('补丁: 无锚点')
            return False
        inject = ('MeleeInitResources();\r\n'
                  '    PlayerModifyPropertyInt(1, c_playerPropMinerals, c_playerPropOperSetTo, 50000);\r\n'
                  '    PlayerModifyPropertyInt(1, c_playerPropGas, c_playerPropOperSetTo, 5000);\r\n')
        new = script.replace(anchor, inject, 1)
        pad = ssize - len(new.encode('utf-8'))
        if pad < 0:
            # 剥注释减容
            lines = [ln for ln in new.split('\r\n')
                     if not ln.strip().startswith('//====') and ln.strip() not in ('//',)]
            new = '\r\n'.join(lines)
            pad = ssize - len(new.encode('utf-8'))
            if pad < 0:
                P('补丁: 剥注释后仍超长')
                return False
        padded = new.encode('utf-8') + b'\r\n' * (pad // 2) + b' ' * (pad - 2 * (pad // 2))
        comp = b'\x02' + zlib.compress(padded, 9)
        if len(comp) > scsize:
            P('补丁: 压缩 %d > csize %d' % (len(comp), scsize))
            return False
        raw = bytearray(open(path, 'rb').read())
        end = soff + len(comp)
        raw[soff:end] = comp
        if end < soff + scsize:
            raw[end:soff + scsize] = b'\x00' * (soff + scsize - end)
        # 同步 attributes（未压缩块）
        aoff, acsize, asize, aflags = blocks[attr_idx]
        attr = bytearray(raw[aoff:aoff + acsize])
        fa = struct.unpack_from('<I', attr, 4)[0]
        new_crc = zlib.crc32(padded) & 0xFFFFFFFF
        new_md5 = hashlib.md5(padded).digest()
        if fa & 1:
            struct.pack_into('<I', attr, 8 + script_idx * 4, new_crc)
        if fa & 4:
            base = 8 + (nblocks * 4 if fa & 1 else 0)
            attr[base + script_idx * 16: base + script_idx * 16 + 16] = new_md5
        raw[aoff:aoff + acsize] = bytes(attr)
        open(path, 'wb').write(bytes(raw))
        P('补丁完成: 脚本注入 %dB' % len(comp))
        return True
    except Exception as e:
        P('补丁异常:', e)
        return False

# 0) 清场
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
time.sleep(3)
# 删除陈旧坏导出（强制编辑器重新导出）
if os.path.exists(EXPORT):
    os.remove(EXPORT)
    P('已删除陈旧 EditorTest.SC2Map')

# 1) 编辑器激活 → Test Document
terr = 0x508e6
tips = []
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cbt(h, lp):
    b = ctypes.create_unicode_buffer(80)
    u32.GetWindowTextW(h, b, 80)
    if b.value == 'Editor Tips':
        tips.append(h)
    return True
u32.EnumWindows(cbt, 0)
for h in tips:
    u32.PostMessageW(h, 0x0010, 0, 0)
fg_ok = False
for attempt in range(3):
    u32.SetCursorPos(300, 112); time.sleep(0.3)
    u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
    u32.mouse_event(0x0004, 0, 0, 0, 0); time.sleep(0.5)
    if u32.GetForegroundWindow() == terr:
        fg_ok = True
        break
P('编辑器前台:', fg_ok)
u32.SetCursorPos(100, 162); time.sleep(0.25)
u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
u32.mouse_event(0x0004, 0, 0, 0, 0)
time.sleep(1.0)
u32.SetCursorPos(177, 703); time.sleep(0.3)
u32.mouse_event(0x0002, 0, 0, 0, 0); time.sleep(0.06)
u32.mouse_event(0x0004, 0, 0, 0, 0)
P('已点 Test Document')

# 2) 文件守望：等导出完成 → 立即补丁（竞速）
t0 = time.time()
patched = False
export_seen = False
base_size = 0
while time.time() - t0 < 120:
    time.sleep(0.15)
    if os.path.exists(EXPORT):
        sz = os.path.getsize(EXPORT)
        if sz > 5000:
            if not export_seen:
                export_seen = True
                base_size = sz
                P('导出文件出现 %dB' % sz)
            else:
                # 大小稳定两次 → 写完
                if sz == base_size:
                    time.sleep(0.25)
                    sz2 = os.path.getsize(EXPORT)
                    if sz2 == sz:
                        patched = patch_export_script(EXPORT)
                        break
        else:
            export_seen = False
P('守望结果: seen=%s patched=%s (%.1fs)' % (export_seen, patched, time.time() - t0))

# 3) 等游戏窗口
game = None
t1 = time.time()
while time.time() - t1 < 90:
    time.sleep(1.5)
    found = None
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb2(h, lp):
        global found
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        if cls.value == 'D3DProxyWindow' and (r.right - r.left) > 2000 and u32.IsWindowVisible(h):
            found = h
        return True
    u32.EnumWindows(cb2, 0)
    if found:
        game = found
        break
if not game:
    P('游戏窗口未出现'); sys.exit(1)
P('游戏窗口:', hex(game), '(%.0fs)' % (time.time() - t1))
clear_transparent(game)

# 4) 等世界加载
t2 = time.time()
loaded = False
while time.time() - t2 < 300:
    time.sleep(4)
    if world_loaded():
        loaded = True
        break
P('世界加载:', loaded, '(%.0fs)' % (time.time() - t2))

# 5) 相机+选人+资源帧
ensure_fg(game); clear_transparent(game)
ac(197, 1270); time.sleep(1.2)
ac(2046, 738); time.sleep(0.9)
ensure_fg(game); time.sleep(0.3)
ddx('f1_res.png', 2000, 10, 2300, 100)
ddx('f1_card.png', 1700, 950, 2560, 1440)
P('资源帧 f1')

# 6) 点Y×2
ac(2471, 1270); time.sleep(0.8)
ac(2471, 1270); time.sleep(0.7)
P('Y已双击')

# 7) 验收截图
ensure_fg(game); time.sleep(0.2)
ddx('f2_queue.png', 1700, 950, 2560, 1440)
ensure_fg(game); time.sleep(0.2)
ddx('f3_full.png')
P('验收截图完成')
with open('game_hwnd.txt', 'w') as f:
    f.write(str(game))
