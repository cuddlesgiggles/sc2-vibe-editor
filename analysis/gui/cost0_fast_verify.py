# -*- coding: utf-8 -*-
import ctypes
import os
import subprocess
import sys
import time
from ctypes import wintypes

from PIL import Image, ImageStat

from cost0_runtime_verify import (OUT, clear_transparent, click, ddx, ensure_fg,
                                  find_game, minimize_workbuddy, process_running)
from cost0_wait_click import is_loading_screen

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EDITOR = r'I:\StarCraft II\Support64\SC2Editor_x64.exe'
SUPPORT = r'I:\StarCraft II\Support64'
MAP = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_cost0.SC2Map'


def P(*args):
    print(*args, flush=True)


def find_terrain():
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        title = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, title, 512)
        if 'Terrain' in title.value and 'coop_melee_exp_cost0' in title.value and u32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    u32.EnumWindows(cb, 0)
    return found[0] if found else None


def clear_game_windows(game):
    pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(game[0], ctypes.byref(pid))
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        value = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(value))
        if value.value == pid.value and u32.IsWindowVisible(hwnd):
            clear_transparent(hwnd)
        return True
    u32.EnumWindows(cb, 0)


def green_centroid(game):
    path = os.path.join(OUT, 'cost0_minimap_check.png')
    ddx(path, game, (0, 0.84, 0.13, 0.99))
    im = Image.open(path).convert('RGB')
    px = im.load()
    xs, ys = [], []
    for y in range(0, im.height, 2):
        for x in range(0, im.width, 2):
            r, g, b = px[x, y]
            if g > 120 and g > r + 60 and g > b + 60:
                xs.append(x)
                ys.append(y)
    if not xs:
        return None
    left, top, width, height = game[1:]
    cx = left + int((sum(xs) / len(xs) / im.width) * width * 0.13)
    cy = top + int((0.84 + sum(ys) / len(ys) / im.height * 0.15) * height)
    return cx, cy, len(xs)


def card_mean(game, path):
    ddx(path, game, (0.64, 0.64, 0.98, 0.94))
    return sum(ImageStat.Stat(Image.open(path).convert('RGB')).mean) / 3


def main():
    if process_running('SC2_x64.exe'):
        raise Exception('已有游戏进程，停止')
    minimize_workbuddy()
    terrain = find_terrain()
    if not terrain:
        proc = subprocess.Popen([EDITOR, MAP], cwd=SUPPORT)
        P('启动编辑器:', proc.pid)
        start = time.time()
        while time.time() - start < 360:
            time.sleep(3)
            terrain = find_terrain()
            if terrain:
                break
        if not terrain:
            raise Exception('编辑器未加载地图')
    P('Terrain:', hex(terrain))
    ensure_fg(terrain)
    if not u32.PostMessageW(terrain, 0x0111, 0x1E, 0):
        raise Exception('Test Document 消息发送失败')
    game = None
    start = time.time()
    while time.time() - start < 45:
        game = find_game()
        if game:
            break
        time.sleep(0.5)
    if not game:
        raise Exception('游戏窗口未出现')
    P('游戏窗口:', game[1:])
    while time.time() - start < 180:
        ensure_fg(game[0])
        clear_game_windows(game)
        shot = os.path.join(OUT, 'cost0_fast_hud_check.png')
        ddx(shot, game, (0, 0, 1, 1))
        if not is_loading_screen(shot):
            break
        time.sleep(1)
    else:
        raise Exception('HUD 未出现')
    P('HUD 已出现')
    centroid = green_centroid(game)
    P('小地图绿色重心:', centroid)
    if centroid:
        click(game[0], centroid[0], centroid[1], dwell=0.4)
    else:
        left, top, width, height = game[1:]
        click(game[0], left + int(width * 0.06), top + int(height * 0.93), dwell=0.4)
    time.sleep(0.8)
    left, top, width, height = game[1:]
    candidates = [(2046 / 2560, 738 / 1440),
                  (2000 / 2560, 700 / 1440),
                  (2100 / 2560, 780 / 1440)]
    selected = False
    for i, (nx, ny) in enumerate(candidates):
        click(game[0], left + int(width * nx), top + int(height * ny), dwell=0.4)
        time.sleep(0.7)
        mean = card_mean(game, os.path.join(OUT, 'cost0_fast_card_%d.png' % i))
        P('指挥卡亮度:', i, round(mean, 2))
        if mean > 25:
            selected = True
            break
    if not selected:
        raise Exception('未能选中机械台')
    click(game[0], left + int(width * 2471 / 2560), top + int(height * 1270 / 1440), dwell=0.4)
    time.sleep(0.7)
    click(game[0], left + int(width * 2471 / 2560), top + int(height * 1270 / 1440), dwell=0.4)
    time.sleep(0.7)
    ddx(os.path.join(OUT, 'cost0_final_queue.png'), game, (0, 0, 1, 1))
    ddx(os.path.join(OUT, 'cost0_final_card.png'), game, (0.62, 0.60, 1, 1))
    ddx(os.path.join(OUT, 'cost0_final_resource.png'), game, (2000 / 2560, 10 / 1440, 2300 / 2560, 100 / 1440))
    P('已保存 cost0_final_queue.png / cost0_final_card.png / cost0_final_resource.png')
    return 0


if __name__ == '__main__':
    sys.exit(main())
