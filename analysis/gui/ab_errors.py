# 打开地图并截取编辑器 Errors 窗口，用于读取 Galaxy 编译错误
# 用法: python analysis/gui/ab_errors.py <map.SC2Map> [等待秒数]
import ctypes, glob, os, subprocess, sys, time
from ctypes import wintypes

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()

EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
OUT_DIR = os.path.dirname(os.path.abspath(__file__))


def titles(pid):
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


def grab(path):
    ff = glob.glob(r"C:/Users/cuddl/AppData/Local/Microsoft/WinGet/Packages/Gyan.FFmpeg*/ffmpeg-*/bin/ffmpeg.exe")[0]
    r = subprocess.run([ff, "-y", "-f", "lavfi", "-i", "ddagrab=framerate=2",
                        "-vf", "hwdownload,format=bgra", "-frames:v", "1", path],
                       capture_output=True, text=True)
    return r.returncode == 0 and os.path.exists(path)


def main():
    mp = os.path.abspath(sys.argv[1])
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else 30.0
    proc = subprocess.Popen([EDITOR, mp], cwd=os.path.dirname(EDITOR))
    deadline = time.monotonic() + wait
    hit = None
    try:
        while time.monotonic() < deadline:
            if proc.poll() is not None:
                print("编辑器已退出 rc=%s" % proc.returncode)
                break
            ws = titles(proc.pid)
            err = [w for w in ws if w[1].strip().lower() == "errors"]
            if err:
                hit = err[0]
                break
            time.sleep(1.0)
        ws = titles(proc.pid)
        print("窗口:", [w[1] for w in ws])
        if hit is None:
            print("未出现 Errors 窗口")
            return 1
        time.sleep(1.0)
        hwnd, title, rect = hit
        print("Errors 窗口 rect:", rect.left, rect.top, rect.right, rect.bottom)
        full = os.path.join(OUT_DIR, "ab_errors_full.png")
        if not grab(full):
            print("截图失败")
            return 2
        from PIL import Image
        im = Image.open(full)
        sx = im.width / u32.GetSystemMetrics(0)
        sy = im.height / u32.GetSystemMetrics(1)
        box = (int(rect.left * sx), int(rect.top * sy), int(rect.right * sx), int(rect.bottom * sy))
        crop = im.crop(box)
        crop = crop.resize((crop.width * 2, crop.height * 2), Image.LANCZOS) if crop.width < 700 else crop
        out = os.path.join(OUT_DIR, "ab_errors_win.png")
        crop.save(out)
        print("已保存", out, crop.size)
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
