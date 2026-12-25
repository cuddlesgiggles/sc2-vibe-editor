# -*- coding: utf-8 -*-
import ctypes
import hashlib
import os
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from ctypes import wintypes

from cost0_runtime_verify import (OUT, clear_transparent, click, diff_metric, ddx,
                                  ensure_fg, find_game, minimize_workbuddy,
                                  process_running)
from inplace_patch import MPQInPlace

sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EDITOR = r'I:\StarCraft II\Support64\SC2Editor_x64.exe'
SUPPORT = r'I:\StarCraft II\Support64'
MAP = sys.argv[1] if len(sys.argv) > 1 else r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_cost0.SC2Map'
TITLE_TOKEN = os.path.splitext(os.path.basename(MAP))[0]
EXPECT_COST0 = TITLE_TOKEN.endswith('cost0')
EXPORT = r'I:\StarCraft II\Maps\Test\EditorTest.SC2Map'
UNIT_DATA = r'Base.SC2Data\GameData\UnitData.xml'
ABIL_DATA = r'Base.SC2Data\GameData\AbilData.xml'


def P(*args):
    print(*args, flush=True)


def find_terrain():
    found = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        title = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, title, 512)
        if 'Terrain' in title.value and TITLE_TOKEN in title.value and u32.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    u32.EnumWindows(cb, 0)
    return found[0] if found else None


def dismiss_editor_popups():
    closed = 0
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, lparam):
        nonlocal closed
        title = ctypes.create_unicode_buffer(80)
        u32.GetWindowTextW(hwnd, title, 80)
        if title.value in ('Editor Tips', 'Console - Editor', 'Messages - Editor') and u32.IsWindowVisible(hwnd):
            u32.PostMessageW(hwnd, 0x0010, 0, 0)
            closed += 1
        return True
    u32.EnumWindows(cb, 0)
    return closed


def verify_export():
    archive = MPQInPlace(EXPORT)
    root = ET.fromstring(archive.read_file(UNIT_DATA))
    unit = root.find("CUnit[@id='FenixTaldarinImmortal']")
    if EXPECT_COST0:
        if unit is None:
            raise Exception('测试导出丢失 FenixTaldarinImmortal 覆盖')
        for resource in ('Minerals', 'Vespene'):
            cost = unit.find("CostResource[@index='%s']" % resource)
            if cost is None or cost.get('value') != '0':
                raise Exception('测试导出费用未归零: ' + resource)
        P('导出图 UnitData 零费用覆盖存在')
    else:
        P('A/B 基线图不含零费用覆盖')
    abil = archive.read_file(ABIL_DATA)
    if b'FenixTaldarinImmortal' not in abil or b'VoidImmortalShieldRestore' not in abil:
        raise Exception('测试导出丢失 Y 按钮生产链')
    P('导出图 AbilData Y 链存在')
    P('导出图 SHA-256:', hashlib.sha256(open(EXPORT, 'rb').read()).hexdigest())


def main():
    if process_running('SC2_x64.exe') or process_running('SC2Editor_x64.exe'):
        raise Exception('检测到已有 SC2 进程，为避免干扰已停止')
    backup = os.path.join(OUT, 'EditorTest_before_cost0.SC2Map')
    if os.path.exists(EXPORT) and not os.path.exists(backup):
        shutil.copy2(EXPORT, backup)
    minimize_workbuddy()
    proc = subprocess.Popen([EDITOR, MAP], cwd=SUPPORT)
    P('编辑器 PID:', proc.pid)
    terrain = None
    start = time.time()
    while time.time() - start < 360:
        time.sleep(3)
        dismiss_editor_popups()
        terrain = find_terrain()
        if terrain:
            break
        if proc.poll() is not None:
            P('编辑器提前退出:', hex(proc.returncode & 0xFFFFFFFF))
            return 2
    if not terrain:
        P('6 分钟内未加载 cost0 地图')
        return 3
    P(TITLE_TOKEN, '地图已加载:', hex(terrain), '%.0fs' % (time.time() - start))
    time.sleep(5)
    dismiss_editor_popups()
    if not ensure_fg(terrain):
        P('无法激活编辑器窗口')
        return 4
    rect = wintypes.RECT()
    u32.GetWindowRect(terrain, ctypes.byref(rect))
    click(terrain, rect.left + 35, rect.top + 60)
    time.sleep(1)
    click(terrain, rect.left + 68, rect.top + 603)
    P('已点击 Test Document')
    game = None
    start = time.time()
    while time.time() - start < 100:
        game = find_game()
        if game:
            break
        if proc.poll() is not None:
            P('测试导出前编辑器退出:', hex(proc.returncode & 0xFFFFFFFF))
            return 5
        time.sleep(1.5)
    if not game:
        P('100 秒内无游戏窗口')
        return 6
    P('游戏窗口:', hex(game[0]), game[1:], '%.0fs' % (time.time() - start))
    clear_transparent(game[0])
    verify_export()
    game_pid = wintypes.DWORD()
    u32.GetWindowThreadProcessId(game[0], ctypes.byref(game_pid))
    with open(os.path.join(OUT, 'cost0_game_hwnd.txt'), 'w') as f:
        f.write('%d %d %d' % (game[0], game_pid.value, proc.pid))
    time.sleep(5)
    latest = find_game()
    if latest:
        game = latest
    left, top, width, height = game[1:]
    click(game[0], left + int(197 * width / 2560), top + int(1270 * height / 1440))
    click(game[0], left + int(2046 * width / 2560), top + int(738 * height / 1440))
    P('已按实际窗口尺寸发送小地图与机械台选择点击')
    time.sleep(5)
    latest = find_game()
    if latest:
        game = latest
    left, top, width, height = game[1:]
    if not ensure_fg(game[0]):
        P('游戏窗口在加载后无法激活')
        return 7
    clear_transparent(game[0])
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
    return 0


if __name__ == '__main__':
    sys.exit(main())
