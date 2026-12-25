# 打开地图 → 关掉依赖弹窗 → 把 Errors 列表窗口拉宽 → 截图读全文
# 用法: python analysis/gui/ab_errors3.py <map.SC2Map> [输出前缀]
import ctypes, glob, os, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
OUT_DIR = os.path.dirname(os.path.abspath(__file__))
VK_Y, KEYEVENTF_KEYUP = 0x59, 0x0002


def wins(pid):
    found = []

    def cb(h, _):
        p = wintypes.DWORD()
        u32.GetWindowThreadProcessId(h, ctypes.byref(p))
        if p.value == pid and u32.IsWindowVisible(h):
            b = ctypes.create_unicode_buffer(512)
            u32.GetWindowTextW(h, b, 512)
            if b.value:
                r = wintypes.RECT()
                u32.GetWindowRect(h, ctypes.byref(r))
                found.append((h, b.value, r))
        return True

    u32.EnumWindows(ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)(cb), 0)
    return found


def grab(rect, tag):
    full = os.path.join(OUT_DIR, "_tmp_full.png")
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    subprocess.run([ff, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=2",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1", full],
                   capture_output=True, text=True)
    from PIL import Image
    im = Image.open(full)
    sx, sy = im.width / u32.GetSystemMetrics(0), im.height / u32.GetSystemMetrics(1)
    crop = im.crop((int(rect.left * sx), int(rect.top * sy), int(rect.right * sx), int(rect.bottom * sy)))
    if crop.width < 1400:
        crop = crop.resize((crop.width * 2, crop.height * 2), Image.LANCZOS)
    out = os.path.join(OUT_DIR, tag)
    crop.save(out)
    return out, crop.size


def main():
    mp = os.path.abspath(sys.argv[1])
    tag = sys.argv[2] if len(sys.argv) > 2 else "ab3_errors.png"
    proc = subprocess.Popen([EDITOR, mp, "-uid", "s2_cn"], cwd=os.path.dirname(EDITOR))
    clicked = False
    try:
        deadline = time.monotonic() + 90
        shot = False
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                print("编辑器退出 rc=%s" % proc.returncode)
                break
            ws = wins(proc.pid)
            err = next((w for w in ws if w[1].strip().lower() == "errors"), None)
            if err and not clicked and os.environ.get("AB_NO_DIALOG") != "1":
                u32.SetForegroundWindow(err[0])
                time.sleep(0.3)
                u32.keybd_event(VK_Y, 0, 0, 0)
                u32.keybd_event(VK_Y, 0, KEYEVENTF_KEYUP, 0)
                clicked = True
                time.sleep(8)
                continue
            if err and (clicked or os.environ.get("AB_NO_DIALOG") == "1") and not shot:
                u32.MoveWindow(err[0], 60, 60, 1500, 420, True)
                time.sleep(1.5)
                r = wintypes.RECT()
                u32.GetWindowRect(err[0], ctypes.byref(r))
                p, size = grab(r, tag)
                print("截图", p, size)
                shot = True
                break
            if not clicked and time.monotonic() > deadline - 80:
                pass
            time.sleep(1.0)
        print("窗口:", [w[1] for w in wins(proc.pid)])
        return 0
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
