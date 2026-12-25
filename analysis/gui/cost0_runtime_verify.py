# -*- coding: utf-8 -*-
import ctypes
import glob
import os
import shutil
import subprocess
import sys
import time
from ctypes import wintypes

from PIL import Image, ImageChops, ImageStat

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
FF = glob.glob(r'C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe')[0]
ENGINE = r'I:\StarCraft II\Versions\Base98370\SC2_x64.exe'
SUPPORT = r'I:\StarCraft II\Support64'
SRC = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_cost0.SC2Map'
TEST_MAP = r'I:\StarCraft II\Maps\Test\Cost0Test.SC2Map'
OUT = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui'


def P(*args):
    print(*args, flush=True)


def process_running(image):
    result = subprocess.run(['tasklist', '/FI', 'IMAGENAME eq ' + image],
                            capture_output=True, text=True)
    return image.lower() in result.stdout.lower()


def minimize_workbuddy():
    handles = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        title = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, title, 512)
        if 'WorkBuddy' in title.value and u32.IsWindowVisible(hwnd):
            handles.append(hwnd)
        return True
    u32.EnumWindows(cb, 0)
    for hwnd in handles:
        u32.ShowWindow(hwnd, 6)


def find_game():
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        cls = ctypes.create_unicode_buffer(80)
        u32.GetClassNameW(hwnd, cls, 80)
        rect = wintypes.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(rect))
        if cls.value in ('D3DProxyWindow', 'StarCraft II') and u32.IsWindowVisible(hwnd) and rect.right - rect.left > 800:
            found.append((hwnd, rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top))
        return True
    u32.EnumWindows(cb, 0)
    return found[0] if found else None


def ensure_fg(hwnd):
    for _ in range(6):
        if u32.GetForegroundWindow() == hwnd:
            return True
        u32.ShowWindow(hwnd, 9)
        time.sleep(0.3)
        u32.SetForegroundWindow(hwnd)
        time.sleep(0.5)
        if u32.GetForegroundWindow() == hwnd:
            return True
        u32.keybd_event(0x12, 0, 0, 0)
        u32.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.15)
    return False


def clear_transparent(hwnd):
    ex = u32.GetWindowLongW(hwnd, -20)
    if ex & 0x20:
        u32.SetWindowLongW(hwnd, -20, ex & ~0x20)


def click(hwnd, x, y, dwell=0.25):
    if not ensure_fg(hwnd):
        raise Exception('无法激活游戏窗口')
    clear_transparent(hwnd)
    u32.SetCursorPos(x, y)
    time.sleep(dwell)
    u32.mouse_event(0x0002, 0, 0, 0, 0)
    time.sleep(0.05)
    u32.mouse_event(0x0004, 0, 0, 0, 0)
    time.sleep(0.3)


def ddx(path, game, box):
    left, top, width, height = game[1:]
    x1, y1, x2, y2 = box
    x1 = left + int(width * x1)
    y1 = top + int(height * y1)
    x2 = left + int(width * x2)
    y2 = top + int(height * y2)
    result = subprocess.run([FF, '-y', '-f', 'lavfi', '-i', 'ddagrab=framerate=2',
                             '-vf', 'hwdownload,format=bgra,crop=%d:%d:%d:%d' %
                             (x2 - x1, y2 - y1, x1, y1),
                             '-frames:v', '1', path], capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode or not os.path.exists(path):
        raise Exception('截图失败: ' + result.stderr.decode('utf-8', errors='replace'))
    if not u32.IsWindowVisible(game[0]) or u32.GetForegroundWindow() != game[0]:
        ensure_fg(game[0])


def world_loaded(game):
    path = os.path.join(OUT, 'cost0_green.png')
    ddx(path, game, (180 / 2560, 1230 / 1440, 320 / 2560, 1390 / 1440))
    im = Image.open(path).convert('RGB')
    px = im.load()
    green = 0
    for y in range(0, im.height, 2):
        for x in range(0, im.width, 2):
            r, g, b = px[x, y]
            if g > 120 and g > r + 60 and g > b + 60:
                green += 1
    return green


def diff_metric(before, after):
    a = Image.open(before).convert('RGB')
    b = Image.open(after).convert('RGB')
    stat = ImageStat.Stat(ImageChops.difference(a, b))
    return sum(stat.mean) / 3


def main():
    if process_running('SC2_x64.exe') or process_running('SC2Editor_x64.exe'):
        raise Exception('检测到已有 SC2 进程，为避免干扰已停止')
    shutil.copy2(SRC, TEST_MAP)
    minimize_workbuddy()
    args = [ENGINE, '-run', r'Test\Cost0Test.SC2Map', '-displaymode', '2', '-preload', '1',
            '-NoUserCheats', '-meleeMod', 'Void', '-difficulty', '2', '-speed', '2']
    env = dict(os.environ)
    env['PATH'] = SUPPORT + ';' + env.get('PATH', '')
    P('启动:', ' '.join(args))
    proc = subprocess.Popen(args, cwd=SUPPORT, env=env)
    P('PID:', proc.pid)
    game = None
    start = time.time()
    while time.time() - start < 90:
        game = find_game()
        if game:
            break
        if proc.poll() is not None:
            P('引擎提前退出:', hex(proc.returncode & 0xFFFFFFFF))
            return 2
        time.sleep(1.5)
    if not game:
        P('90 秒内无游戏窗口')
        return 3
    P('游戏窗口:', hex(game[0]), game[1:], '%.0fs' % (time.time() - start))
    clear_transparent(game[0])
    with open(os.path.join(OUT, 'cost0_game_hwnd.txt'), 'w') as f:
        f.write('%d %d' % (game[0], proc.pid))
    time.sleep(12)
    if not ensure_fg(game[0]):
        P('游戏窗口无法激活')
        return 4
    left, top, width, height = game[1:]
    click(game[0], left + int(197 * width / 2560), top + int(1270 * height / 1440))
    click(game[0], left + int(2046 * width / 2560), top + int(738 * height / 1440))
    P('已发送小地图与机械台选择点击')
    load_start = time.time()
    loaded = False
    while time.time() - load_start < 360:
        time.sleep(4)
        green = world_loaded(game)
        P('绿点:', green, '%.0fs' % (time.time() - load_start))
        if green >= 12:
            loaded = True
            break
        if proc.poll() is not None:
            P('加载中引擎退出:', hex(proc.returncode & 0xFFFFFFFF))
            return 5
    if not loaded:
        ddx(os.path.join(OUT, 'cost0_hang.png'), game, (0, 0, 1, 1))
        P('世界加载超时')
        return 6
    P('世界加载完成 %.0fs' % (time.time() - load_start))
    before_card = os.path.join(OUT, 'cost0_card_before.png')
    before_world = os.path.join(OUT, 'cost0_world_before.png')
    before_res = os.path.join(OUT, 'cost0_res_before.png')
    ddx(before_card, game, (1700 / 2560, 950 / 1440, 1, 1))
    ddx(before_world, game, (0.6, 0.3, 0.95, 0.65))
    ddx(before_res, game, (2000 / 2560, 10 / 1440, 2300 / 2560, 100 / 1440))
    click(game[0], left + int(2046 * width / 2560), top + int(738 * height / 1440))
    time.sleep(0.8)
    click(game[0], left + int(2471 * width / 2560), top + int(1270 * height / 1440))
    time.sleep(0.8)
    click(game[0], left + int(2471 * width / 2560), top + int(1270 * height / 1440))
    time.sleep(0.8)
    after_card = os.path.join(OUT, 'cost0_card_after.png')
    after_world = os.path.join(OUT, 'cost0_world_after.png')
    after_res = os.path.join(OUT, 'cost0_res_after.png')
    full = os.path.join(OUT, 'cost0_full_after.png')
    ddx(after_card, game, (1700 / 2560, 950 / 1440, 1, 1))
    ddx(after_world, game, (0.6, 0.3, 0.95, 0.65))
    ddx(after_res, game, (2000 / 2560, 10 / 1440, 2300 / 2560, 100 / 1440))
    ddx(full, game, (0, 0, 1, 1))
    P('卡片平均像素差:', diff_metric(before_card, after_card))
    P('世界区域平均像素差:', diff_metric(before_world, after_world))
    P('截图:', full)
    P('进程状态:', proc.poll())
    return 0


if __name__ == '__main__':
    sys.exit(main())
