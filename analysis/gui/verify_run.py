# 完整验证：直启 EditorTest -> 窗口监测 -> 世界加载(绿点) -> 截图存档
import subprocess, sys, os, time, glob, ctypes
from ctypes import wintypes
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
ENGINE = r'I:\StarCraft II\Versions\Base98370\SC2_x64.exe'
SUPPORT = r'I:\StarCraft II\Support64'
FF = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')[0]
LOGDIR = r'C:/Users/cuddl/Documents/StarCraft II/GameLogs'

def find_game():
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        r = wintypes.RECT()
        u32.GetWindowRect(h, ctypes.byref(r))
        if cls.value == 'D3DProxyWindow' and u32.IsWindowVisible(h) and (r.right - r.left) > 1500:
            res.append((h, r.left, r.top, r.right - r.left, r.bottom - r.top))
        return True
    u32.EnumWindows(cb, 0)
    return res[0] if res else None

def ddx(out, x1=0, y1=0, x2=2560, y2=1440):
    subprocess.run([FF, '-y', '-f', 'lavfi', '-i', 'ddagrab=framerate=2',
                    '-vf', 'hwdownload,format=bgra,crop=%d:%d:%d:%d' % (x2-x1, y2-y1, x1, y1),
                    '-frames:v', '1', out], capture_output=True)

def green_cluster():
    ddx('_g.png', 180, 1230, 320, 1390)
    from PIL import Image
    im = Image.open('_g.png').convert('RGB')
    px = im.load()
    green = 0
    for yy in range(0, im.size[1], 2):
        for xx in range(0, im.size[0], 2):
            r, g, b = px[xx, yy]
            if g > 120 and g > r + 60 and g > b + 60:
                green += 1
    return green

mapname = sys.argv[1] if len(sys.argv) > 1 else 'EditorTest.SC2Map'
tag = sys.argv[2] if len(sys.argv) > 2 else 'run'
args = [ENGINE, '-run', 'Test\\' + mapname, '-displaymode', '2', '-preload', '1',
        '-NoUserCheats', '-meleeMod', 'Void', '-difficulty', '2', '-speed', '2']
env = dict(os.environ)
env['PATH'] = SUPPORT + ';' + env.get('PATH', '')
print('启动', mapname, flush=True)
p = subprocess.Popen(args, cwd=SUPPORT, env=env)
t0 = time.time()
game = None
while time.time() - t0 < 90 and not game:
    time.sleep(2)
    game = find_game()
if game:
    print('游戏窗口', hex(game[0]), game[3], 'x', game[4], '(%.0fs)' % (time.time()-t0), flush=True)
    # 等世界加载
    t1 = time.time()
    loaded = False
    while time.time() - t1 < 180:
        time.sleep(4)
        g = green_cluster()
        print('  绿点', g, flush=True)
        if g >= 12:
            loaded = True
            break
    print('世界加载:', loaded, '(%.0fs)' % (time.time()-t1), flush=True)
    if loaded:
        ddx(tag + '_world.png')
        from PIL import Image
        im = Image.open(tag + '_world.png'); im.thumbnail((1280, 720)); im.save(tag + '_world_s.png')
        print('已截图', tag + '_world_s.png', flush=True)
rc = p.poll()
print('进程状态 rc =', hex(rc) if rc is not None else '运行中', flush=True)
logs = sorted(glob.glob(LOGDIR + '/*'), key=os.path.getmtime)
print('最新日志:', os.path.basename(logs[-1]) if logs else '无', flush=True)
subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
