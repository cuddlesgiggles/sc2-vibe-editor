# 受控实验：同一容器只换 MapScript，进游戏后按像素统计自动判定"进图 / 无法打开地图"
# 用法:
#   python analysis/gui/ab_probe.py one  <x.galaxy> [等待秒]      # 单个探测
#   python analysis/gui/ab_probe.py matrix                        # 跑受控矩阵
import ctypes, glob, os, shutil, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

PROJ = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT"
ROOT = r"I:\StarCraft II"
SWITCH = os.path.join(ROOT, "Support64", "SC2Switcher_x64.exe")
MAPS = os.path.join(ROOT, "Maps")
TEST = os.path.join(MAPS, "Test")
OUT = os.path.join(PROJ, "build", "ab")
SHOTS = os.path.join(PROJ, "analysis", "gui")
BASE = os.path.join(OUT, "base5.SC2Map")
FF = None


class NotForeground(RuntimeError):
    """游戏窗口抢不到前台：像素判据不可用（不能当成崩溃，也不能当成进图）。"""


def ffmpeg():
    global FF
    if FF is None:
        candidates = []
        candidates += glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")
        which = shutil.which("ffmpeg")
        if which:
            candidates.append(which)
        # 本机没有独立 ffmpeg 时用剪映自带的完整构建（含 lavfi + ddagrab）
        candidates += glob.glob(r"E:/JianyingPro/*/ffmpeg.exe")
        for cand in candidates:
            if os.path.isfile(cand):
                FF = cand
                break
        else:
            raise FileNotFoundError("找不到 ffmpeg.exe（winget install Gyan.FFmpeg 或改 ffmpeg() 里的候选路径）")
        print("    ffmpeg=%s" % FF)
    return FF


def game_rect():
    """返回游戏窗口客户区在屏幕上的矩形（只认 class == 'StarCraft II'）"""
    best = [None]

    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        b = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(h, b, 256)
        if b.value != "StarCraft II":
            return True
        cr = wintypes.RECT()
        u32.GetClientRect(h, ctypes.byref(cr))
        pt = wintypes.POINT(0, 0)
        u32.ClientToScreen(h, ctypes.byref(pt))
        x0, y0 = pt.x, pt.y
        x1, y1 = x0 + cr.right, y0 + cr.bottom
        area = (x1 - x0) * (y1 - y0)
        if best[0] is None or area > best[0][0]:
            best[0] = (area, (x0, y0, x1, y1))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    if not best[0]:
        return None
    # 夹到屏幕范围内，避免把桌面算进来
    sw = u32.GetSystemMetrics(0)
    sh = u32.GetSystemMetrics(1)
    x0, y0, x1, y1 = best[0][1]
    return (max(0, x0), max(0, y0), min(sw, x1), min(sh, y1))


def game_hwnd():
    """最大的 StarCraft II 顶层窗口句柄。"""
    best = [None]

    def cb(h, _):
        if not u32.IsWindowVisible(h):
            return True
        b = ctypes.create_unicode_buffer(256)
        u32.GetClassNameW(h, b, 256)
        if b.value != "StarCraft II":
            return True
        cr = wintypes.RECT()
        u32.GetClientRect(h, ctypes.byref(cr))
        area = cr.right * cr.bottom
        if best[0] is None or area > best[0][0]:
            best[0] = (area, h)
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return best[0][1] if best[0] else None


def activate_game():
    """把游戏窗口提到前台。截图是抓桌面再裁剪，窗口在后台会截到别的程序（假阳性）。

    返回 True 表示**确认已在后台之前**（GetForegroundWindow 就是游戏窗口）。
    """
    hwnd = game_hwnd()
    if not hwnd:
        return False
    u32.ShowWindow(hwnd, 9)                      # SW_RESTORE
    u32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, 0x0001 | 0x0002)  # HWND_TOPMOST, NOSIZE|NOMOVE
    u32.BringWindowToTop(hwnd)
    for _ in range(3):
        fg = u32.GetForegroundWindow()
        fg_tid = u32.GetWindowThreadProcessId(fg, None) if fg else 0
        cur_tid = ctypes.windll.kernel32.GetCurrentThreadId()
        attached = bool(fg_tid) and fg_tid != cur_tid and \
            bool(u32.AttachThreadInput(fg_tid, cur_tid, True))
        # SetForegroundWindow 受前台锁限制；发一次空 Alt 解锁
        u32.keybd_event(0x12, 0, 0, 0)
        u32.keybd_event(0x12, 0, 2, 0)
        time.sleep(0.15)
        u32.SetForegroundWindow(hwnd)
        u32.BringWindowToTop(hwnd)
        if attached:
            u32.AttachThreadInput(fg_tid, cur_tid, False)
        time.sleep(0.6)
        if u32.GetForegroundWindow() == hwnd:
            return True
        # 最后手段：Alt-Tab 同款 API，绕过前台锁
        u32.SwitchToThisWindow(hwnd, True)
        time.sleep(0.6)
        if u32.GetForegroundWindow() == hwnd:
            return True
        time.sleep(0.4)
    return False



def printwindow_game():
    """用 PrintWindow(PW_RENDERFULLCONTENT) 直接抓游戏窗口客户区，不需要抢前台。

    D3D 窗口在部分驱动下会返回全黑，这时返回 None，调用方再走"必须前台"的老路。
    """
    hwnd = game_hwnd()
    if not hwnd:
        return None
    g32 = ctypes.windll.gdi32
    cr = wintypes.RECT()
    u32.GetClientRect(hwnd, ctypes.byref(cr))
    w, h = cr.right, cr.bottom
    if w <= 0 or h <= 0:
        return None
    hdc = u32.GetDC(hwnd)
    if not hdc:
        return None
    mem = g32.CreateCompatibleDC(hdc)
    bmp = g32.CreateCompatibleBitmap(hdc, w, h)
    old = g32.SelectObject(mem, bmp)
    ok = u32.PrintWindow(hwnd, mem, 2)          # PW_RENDERFULLCONTENT
    g32.SelectObject(mem, old)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                    ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                    ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                    ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                    ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                    ("biClrImportant", wintypes.DWORD)]

    bi = BITMAPINFOHEADER()
    bi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bi.biWidth = w
    bi.biHeight = -h          # top-down
    bi.biPlanes = 1
    bi.biBitCount = 32
    buf = ctypes.create_string_buffer(w * h * 4)
    lines = g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
    g32.DeleteObject(bmp)
    g32.DeleteDC(mem)
    u32.ReleaseDC(hwnd, hdc)
    if not ok or lines != h:
        return None
    from PIL import Image
    im = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")
    px = list(im.resize((32, 24)).getdata())
    if len({(r // 16, g // 16, b // 16) for r, g, b in px}) < 3:
        return None           # 全黑/单色：D3D 没渲染进 DIB
    return im


def grab(tag):
    # 首选 PrintWindow：直接抓该窗口客户区，不用抢前台，也不会把桌面截进来。
    direct = printwindow_game()
    if direct is not None:
        # PrintWindow 偶尔返回纯黑（D3D 表面没进 DIB）；这种帧不能当判据，
        # 退回前台 + 桌面抓取，否则会把"已进图"误判成"无法打开地图"。
        black, colors = metrics(direct)
        if black <= 0.95 and colors >= 20:
            direct.thumbnail((1200, 900))
            path = os.path.join(SHOTS, tag)
            direct.save(path)
            print("    client=PrintWindow %dx%d" % direct.size)
            return direct, path
        print("    PrintWindow 全黑（black=%.3f colors=%d），改用前台抓屏" % (black, colors))
    fore = activate_game()
    full = os.path.join(SHOTS, "_probe_full.png")
    subprocess.run([ffmpeg(), "-y", "-f", "lavfi", "-i", "ddagrab=framerate=2",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1", full],
                   capture_output=True, text=True)
    from PIL import Image
    im = Image.open(full).convert("RGB")
    r = game_rect()
    if not r:
        # 没有游戏窗口 = 崩溃/退出，优先这么判；不能拿"不在前台"掩盖
        im.thumbnail((1200, 900))
        p = os.path.join(SHOTS, tag)
        im.save(p)
        return None, p
    if not fore:
        # 窗口没拿到前台，但 activate_game 已把它设成 TOPMOST；只要仍是 topmost，
        # 桌面抓取里它就是最上层，裁剪仍然有效。否则才判"判据无效"。
        hwnd = game_hwnd()
        ex_style = u32.GetWindowLongW(hwnd, -20) if hwnd else 0
        print("    activate: fore=%s hwnd=%s ex=0x%08x fg=%s"
              % (fore, hwnd, ex_style & 0xFFFFFFFF, u32.GetForegroundWindow()))
        if not (ex_style & 0x00000008):  # WS_EX_TOPMOST
            im.thumbnail((1200, 900))
            p = os.path.join(SHOTS, tag)
            im.save(p)
            raise NotForeground("游戏窗口不在前台，像素判据不可用")
        print("    前台未拿到，但窗口是 TOPMOST，继续用桌面裁剪")
    im = im.crop((max(0, r[0]), max(0, r[1]), r[2], r[3]))
    print("    client=%s -> %dx%d" % (r, im.width, im.height))
    im.thumbnail((1200, 900))
    p = os.path.join(SHOTS, tag)
    im.save(p)
    return im, p


def metrics(im):
    """黑占比 + 颜色丰富度。无法打开地图 = 客户区几乎全黑 + 颜色种类极少"""
    small = im.resize((160, 120))
    px = list(small.getdata())
    n = len(px)
    black = sum(1 for r, g, b in px if r < 40 and g < 40 and b < 40)
    colors = len({(r // 16, g // 16, b // 16) for r, g, b in px})
    return black / n, colors


def script_error(im):
    """识别左上角的 Galaxy 编译错误浮层。

    SC2 在脚本编译失败时仍会进图并在左上角盖一块半透明黑底 + 红字；
    只看黑占比/颜色数会把它误判成「已进图」。错误框约占左上 50%x22%，
    特征是「大片暗底 + 饱和红字」，正常 HUD/地形不会同时满足。
    """
    w, h = im.size
    box = im.crop((0, 0, int(w * 0.5), int(h * 0.22)))
    box = box.resize((max(1, box.width // 2), max(1, box.height // 2)))
    px = list(box.getdata())
    n = len(px)
    if not n:
        return False
    dark = sum(1 for r, g, b in px if r < 55 and g < 55 and b < 55)
    red = sum(1 for r, g, b in px if r >= 180 and g <= 45 and b <= 45
              and r >= g * 2 and r >= b * 2)
    return dark / n > 0.20 and red > 25


def inject(gx, tag):
    mp = os.path.join(OUT, "%s.SC2Map" % tag)
    r = subprocess.run([sys.executable, "-m", "analysis.editor_agent", "replace",
                        BASE, "MapScript.galaxy", gx, mp],
                       cwd=PROJ, capture_output=True, text=True)
    if r.returncode != 0:
        print("  [replace 失败]", (r.stderr or r.stdout).strip()[:300])
        return None
    return mp


def kill_game(timeout=20.0):
    """杀干净并等进程真正退出，避免上一局的残留窗口被截到"""
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SC2_x64.exe"], capture_output=True)
        if b"SC2_x64.exe" not in (r.stdout or b""):
            return True
        time.sleep(0.5)
    return False


def wait_window(timeout=90.0):
    """等 StarCraft II 窗口真正出现（而不是固定 sleep）"""
    t0 = time.time()
    while time.time() - t0 < timeout:
        if game_rect():
            return True
        time.sleep(0.5)
    return False


def run(mp, wait, melee="Void"):
    name = os.path.basename(mp)
    os.makedirs(TEST, exist_ok=True)
    # 先杀干净再拷贝：上一局还占着 Maps\Test\<name> 时 copyfile 会 PermissionError
    kill_game()
    time.sleep(2.0)
    shutil.copyfile(mp, os.path.join(TEST, name))
    args = [SWITCH, "-run", "Test\\" + name, "-displaymode", "0", "-windowed",
            "-preload", "1", "-NoUserCheats", "-reloadcheck"]
    if melee:
        args += ["-meleeMod", melee]
    # 本地 mod 的运行时入口：-run 只校验依赖存在，不会把 mod GameData 合进来；
    # -testmod 才是客户端真正加载 mod 数据链的开关（VS Code launcher 同口径）。
    test_mod = os.environ.get("SC2_TEST_MOD")
    if test_mod:
        args += ["-testmod", test_mod]
    args += ["-difficulty", "2", "-speed", "2"]
    subprocess.run(args, cwd=MAPS, capture_output=True)
    if not wait_window(90):
        print("    窗口未出现")
    time.sleep(wait)
    im, p = grab("probe_%s.png" % os.path.splitext(name)[0])
    kill_game()
    return im, p


def probe(gx, tag, wait=22.0, tries=2):
    """跑最多 tries 次，只要有一次进图就判为进图（消除偶发假阴性）"""
    gx = os.path.abspath(gx)
    size = os.path.getsize(gx)
    mp = inject(gx, tag)
    if not mp:
        return None
    verdicts = []
    for k in range(tries):
        try:
            im, p = run(mp, wait)
        except NotForeground:
            verdicts.append("判据无效")
            print("    第%d次 窗口不在前台 -> 判据无效（不计入崩溃/进图）" % (k + 1))
            continue
        if im is None:
            verdicts.append("崩溃/无窗口")
            print("    第%d次 无游戏窗口 -> 崩溃" % (k + 1))
            continue
        blk, cols = metrics(im)
        if script_error(im):
            v = "脚本错误"
        else:
            v = "无法打开地图" if (blk > 0.85 and cols < 80) else "已进图"
        verdicts.append(v)
        print("    第%d次 black=%.3f colors=%-4d -> %s" % (k + 1, blk, cols, v))
        if v == "已进图":
            break
    if "脚本错误" in verdicts:
        verdict = "脚本错误（Galaxy 编译失败）"
    elif "已进图" in verdicts:
        verdict = "已进图"
    elif verdicts and all(v == "判据无效" for v in verdicts):
        verdict = "判据无效（窗口不在前台）"
    elif verdicts and all(v == "崩溃/无窗口" for v in verdicts):
        verdict = "崩溃/无窗口"
    else:
        verdict = "无法打开地图"
    print("  %-14s %6dB -> %s  (%s)" % (tag, size, verdict, os.path.basename(p)))
    return verdict


# ---------------- 受控矩阵 ----------------
ENTRY = '''include "TriggerLibs/NativeLib"

%s
void InitGlobals ()
{
}

void InitLibs ()
{
    libNtve_InitLib();
}

void InitTriggers ()
{
}

void InitMap ()
{
    InitLibs();
    InitGlobals();
    InitTriggers();
%s}
'''


def gen(tag, body, calls):
    text = ENTRY % (body, calls)
    gx = os.path.join(OUT, "%s.galaxy" % tag)
    open(gx, "w", encoding="utf-8", newline="\n").write(text)
    return gx


def matrix(wait):
    cases = []

    # M1: 30 个空 void，InitMap 不调用 —— 已知可行基线
    body = "".join("void abVoid%d ()\n{\n}\n\n" % i for i in range(30))
    cases.append(("m1_30void", gen("m1_30void", body, "")))

    # M2: 30 个空 void，InitMap 逐个调用 —— 只加 30 条调用语句
    calls = "".join("    abVoid%d();\n" % i for i in range(30))
    cases.append(("m2_30call", gen("m2_30call", body, calls)))

    # M3: 60 个空 void，不调用 —— 只加体积/函数数
    body60 = "".join("void abVoid%d ()\n{\n}\n\n" % i for i in range(60))
    cases.append(("m3_60void", gen("m3_60void", body60, "")))

    # M4: 30 个带参返回值函数 + 全局累加 —— 复刻 e_called 的写法
    body4 = "".join("int abFn%d (int a)\n{\n    return a + %d;\n}\n\n" % (i, i) for i in range(30))
    body4 += "int gv_unused = 0;\n\n"
    calls4 = "".join("    gv_unused += abFn%d(1);\n" % i for i in range(30))
    cases.append(("m4_ret_global", gen("m4_ret_global", body4, calls4)))

    # M5: 30 个带参返回值函数，但 InitMap 不调用（无全局）—— 只测函数定义
    body5 = "".join("int abFn%d (int a)\n{\n    return a + %d;\n}\n\n" % (i, i) for i in range(30))
    cases.append(("m5_ret_only", gen("m5_ret_only", body5, "")))

    print("受控矩阵（容器固定 base5，仅换 MapScript）:")
    res = {}
    for tag, gx in cases:
        res[tag] = probe(gx, tag, wait)
    print("\n汇总:")
    for k, v in res.items():
        print("  %-14s %s" % (k, v))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else "matrix"
    if mode == "one":
        probe(sys.argv[2], os.path.splitext(os.path.basename(sys.argv[2]))[0],
              float(sys.argv[3]) if len(sys.argv) > 3 else 30.0)
    else:
        matrix(float(sys.argv[2]) if len(sys.argv) > 2 else 30.0)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
