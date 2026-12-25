# -*- coding: utf-8 -*-
import ctypes
import glob
import os
import sys
import time
from ctypes import wintypes

from PIL import Image, ImageChops, ImageFilter, ImageStat

from cost0_runtime_verify import (OUT, clear_transparent, click, ddx, ensure_fg,
                                  find_game)

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()


def P(*args):
    print(*args, flush=True)


def visible_game():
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


def region_diff(before, after, box):
    a = Image.open(before).convert('RGB').crop(box)
    b = Image.open(after).convert('RGB').crop(box)
    return sum(ImageStat.Stat(ImageChops.difference(a, b)).mean) / 3


def is_loading_screen(path):
    im = Image.open(path).convert('RGB')
    w, h = im.size
    minimap = im.crop((0, int(h * 0.84), int(w * 0.13), int(h * 0.99))).convert('L')
    bottom = im.crop((0, int(h * 0.80), w, int(h * 0.99)))
    minimap_edges = ImageStat.Stat(minimap.filter(ImageFilter.FIND_EDGES)).mean[0]
    bottom_mean = sum(ImageStat.Stat(bottom).mean) / 3
    return not (minimap_edges > 3 and bottom_mean < 24)


def perform_clicks(game):
    P('立即执行训练点击')
    left, top, width, height = game[1:]
    click(game[0], left + int(197 * width / 2560), top + int(1270 * height / 1440))
    click(game[0], left + int(2046 * width / 2560), top + int(738 * height / 1440))
    time.sleep(0.8)
    click(game[0], left + int(2471 * width / 2560), top + int(1270 * height / 1440))
    time.sleep(0.8)
    click(game[0], left + int(2471 * width / 2560), top + int(1270 * height / 1440))
    time.sleep(0.8)
    ddx(os.path.join(OUT, 'cost0_queue_live.png'), game, (0, 0, 1, 1))
    ddx(os.path.join(OUT, 'cost0_card_live.png'), game, (0.64, 0.64, 1, 1))
    ddx(os.path.join(OUT, 'cost0_world_live.png'), game, (0.55, 0.25, 0.95, 0.65))
    P('已保存 cost0_queue_live.png / cost0_card_live.png / cost0_world_live.png')
    return 0


def main():
    base = os.path.join(OUT, 'cost0_load_base.png')
    current = os.path.join(OUT, 'cost0_load_watch.png')
    game = visible_game()
    if not game:
        P('没有可见游戏窗口')
        return 2
    ensure_fg(game[0])
    clear_transparent(game[0])
    ddx(base, game, (0, 0, 1, 1))
    P('加载基线:', game[1:])
    if not is_loading_screen(base):
        P('监测启动时 HUD 已存在')
        return perform_clicks(game)
    start = time.time()
    timeout = int(os.environ.get('COST0_WAIT_SECONDS', '600'))
    while time.time() - start < timeout:
        time.sleep(5)
        logs = sorted(glob.glob(r'C:\Users\cuddl\Documents\StarCraft II\GameLogs\*Graphics.txt'),
                      key=os.path.getmtime, reverse=True)
        if logs and os.path.getmtime(logs[0]) >= start - 5:
            text = open(logs[0], 'r', encoding='utf-8', errors='replace').read()
            if 'TestCooperativeLevel() failed' in text:
                P('检测到 DirectX 设备挂起，停止等待')
                return 4
        game = visible_game()
        if not game:
            P('游戏窗口不可见，尝试恢复')
            continue
        ensure_fg(game[0])
        clear_transparent(game[0])
        ddx(current, game, (0, 0, 1, 1))
        w, h = Image.open(current).size
        minimap_diff = region_diff(base, current, (0, int(h * 0.80), int(w * 0.22), h))
        card_diff = region_diff(base, current, (int(w * 0.64), int(h * 0.64), int(w * 0.98), int(h * 0.94)))
        P('HUD差异:', round(minimap_diff, 2), round(card_diff, 2), '%.0fs' % (time.time() - start))
        if minimap_diff > 8 and card_diff > 8:
            P('HUD已出现')
            return perform_clicks(game)
    P('%d 秒内未检测到 HUD' % timeout)
    return 3


if __name__ == '__main__':
    sys.exit(main())
