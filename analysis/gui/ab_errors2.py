# 打开地图 → 点掉 Errors 弹窗（是）→ 继续观察是否加载文档 / 是否出现脚本错误
# 用法: python analysis/gui/ab_errors2.py <map.SC2Map>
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


def grab(path, rect=None, tag=None):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    subprocess.run([ff, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=2",
                    "-vf", "hwdownload,format=bgra", "-frames:v", "1", path],
                   capture_output=True, text=True)
    if not os.path.exists(path):
        return None
    if rect is None:
        return path
    from PIL import Image
    im = Image.open(path)
    sx, sy = im.width / u32.GetSystemMetrics(0), im.height / u32.GetSystemMetrics(1)
    crop = im.crop((int(rect.left * sx), int(rect.top * sy), int(rect.right * sx), int(rect.bottom * sy)))
    if crop.width < 800:
        crop = crop.resize((crop.width * 2, crop.height * 2), Image.LANCZOS)
    out = os.path.join(OUT_DIR, tag or "ab2_win.png")
    crop.save(out)
    return out


def main():
    mp = os.path.abspath(sys.argv[1])
    proc = subprocess.Popen([EDITOR, mp], cwd=os.path.dirname(EDITOR))
    clicked = False
    doc = False
    try:
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                print("编辑器退出 rc=%s" % proc.returncode)
                break
            ws = wins(proc.pid)
            names = [w[1] for w in ws]
            err = next((w for w in ws if w[1].strip().lower() == "errors"), None)
            if err and not clicked:
                print("命中 Errors 弹窗，按 是(Y)")
                u32.SetForegroundWindow(err[0])
                time.sleep(0.4)
                u32.keybd_event(VK_Y, 0, 0, 0)
                u32.keybd_event(VK_Y, 0, KEYEVENTF_KEYUP, 0)
                clicked = True
                time.sleep(6)
                continue
            if any(mp.split(os.sep)[-1] in n and "StarCraft II Editor" in n for n in names):
                doc = True
                print("文档已加载:", names)
                break
            time.sleep(1.0)
        ws = wins(proc.pid)
        print("最终窗口:", [w[1] for w in ws])
        err = next((w for w in ws if w[1].strip().lower() == "errors"), None)
        if err:
            p = grab(os.path.join(OUT_DIR, "ab2_full.png"), err[2], "ab2_errors.png")
            print("Errors 截图:", p)
        print("document_loaded=%s clicked=%s" % (doc, clicked))
        return 0 if doc else 1
    finally:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()


if __name__ == "__main__":
    raise SystemExit(main())
