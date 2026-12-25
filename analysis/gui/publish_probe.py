# 发布链路探针：启动国服编辑器打开交付图 -> 等待文档窗口 -> 截图
# 用法:
#   python analysis/gui/publish_probe.py launch      # 启动并等待，成功后截图
#   python analysis/gui/publish_probe.py shot NAME   # 对当前编辑器窗口截图
#   python analysis/gui/publish_probe.py titles      # 只打印所有可见顶层窗口标题
import ctypes, json, os, subprocess, sys, time
from ctypes import wintypes

EDITOR = r"I:\StarCraft II\Support64\SC2Editor_x64.exe"
MAP = r"F:\SC2Publish\AgentEditorFinal.SC2Map"
OUTDIR = r"G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\runtime_acceptance"

u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
EnumProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)


def enum_windows(pid=None):
    out = []

    def cb(hwnd, lp):
        if not u32.IsWindowVisible(hwnd):
            return True
        wpid = wintypes.DWORD()
        u32.GetWindowThreadProcessId(hwnd, ctypes.byref(wpid))
        if pid is not None and wpid.value != pid:
            return True
        buf = ctypes.create_unicode_buffer(512)
        u32.GetWindowTextW(hwnd, buf, 512)
        r = wintypes.RECT()
        u32.GetWindowRect(hwnd, ctypes.byref(r))
        out.append({
            "hwnd": hwnd,
            "pid": wpid.value,
            "title": buf.value,
            "rect": [r.left, r.top, r.right, r.bottom],
            "area": (r.right - r.left) * (r.bottom - r.top),
        })
        return True

    u32.EnumWindows(EnumProc(cb), 0)
    return out


def editor_pids():
    ps = subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Get-Process SC2Editor_x64 -ErrorAction SilentlyContinue | ForEach-Object { $_.Id }"],
        capture_output=True, text=True)
    return [int(x) for x in ps.stdout.split() if x.strip().isdigit()]


def doc_window(pids):
    best = None
    for pid in pids:
        for w in enum_windows(pid):
            if "Editor" in w["title"] and (best is None or w["area"] > best["area"]):
                best = w
    return best


def screenshot(rect, path):
    l, t, r, b = rect
    ps = ("Add-Type -AssemblyName System.Drawing;"
          "$b=New-Object System.Drawing.Bitmap({0},{1});"
          "$g=[System.Drawing.Graphics]::FromImage($b);"
          "$g.CopyFromScreen({2},{3},0,0,$b.Size);"
          "$b.Save('{4}')").format(r - l, b - t, l, t, path.replace("\\", "\\\\"))
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], check=True)


def cmd_titles():
    for w in sorted(enum_windows(), key=lambda x: -x["area"])[:15]:
        print(w["pid"], w["rect"], repr(w["title"])[:120])


def cmd_shot(name):
    pids = editor_pids()
    if not pids:
        raise SystemExit("没有 SC2Editor_x64 进程")
    win = doc_window(pids)
    if not win:
        raise SystemExit("找不到编辑器文档窗口")
    path = os.path.join(OUTDIR, name + ".png")
    screenshot(win["rect"], path)
    print(json.dumps({"path": path, "title": win["title"], "rect": win["rect"]},
                     ensure_ascii=False))


def cmd_launch():
    pids = editor_pids()
    if pids:
        raise SystemExit("已有编辑器进程 %s，拒绝重复启动" % pids)
    if not os.path.exists(MAP):
        raise SystemExit("地图不存在: %s" % MAP)
    p = subprocess.Popen([EDITOR, MAP, "-uid", "s2_cn"],
                         cwd=os.path.dirname(EDITOR),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("launched pid=%d" % p.pid, flush=True)
    deadline = time.time() + 240
    win = None
    while time.time() < deadline:
        if p.poll() is not None:
            raise SystemExit("编辑器进程已退出，returncode=%s" % p.returncode)
        w = doc_window([p.pid])
        if w and ("SC2Map" in w["title"] or "Editor" in w["title"]):
            win = w
            break
        time.sleep(2)
    if not win:
        raise SystemExit("等待窗口超时")
    time.sleep(3)
    win = doc_window([p.pid]) or win
    path = os.path.join(OUTDIR, "publish_step1_loaded.png")
    screenshot(win["rect"], path)
    print(json.dumps({"pid": p.pid, "title": win["title"], "rect": win["rect"],
                      "shot": path}, ensure_ascii=False))


def editor_args():
    extra = os.environ.get("SC2_EDITOR_EXTRA", "").split()
    return [EDITOR, MAP] + extra


def cmd_hold(minutes=40):
    """启动编辑器并保持父进程存活，避免子进程被上层 shell 清理。"""
    pids = editor_pids()
    if pids:
        raise SystemExit("已有编辑器进程 %s，拒绝重复启动" % pids)
    p = subprocess.Popen(editor_args(),
                         cwd=os.path.dirname(EDITOR),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    print("launched pid=%d args=%s" % (p.pid, editor_args()), flush=True)
    deadline = time.time() + minutes * 60
    shot_done = False
    while time.time() < deadline:
        rc = p.poll()
        if rc is not None:
            print("editor exited rc=%s" % rc, flush=True)
            return
        if not shot_done:
            w = doc_window([p.pid])
            if w and "SC2Map" in w["title"]:
                time.sleep(3)
                w = doc_window([p.pid]) or w
                path = os.path.join(OUTDIR, "publish_step1_loaded.png")
                screenshot(w["rect"], path)
                print(json.dumps({"pid": p.pid, "title": w["title"],
                                  "rect": w["rect"], "shot": path},
                                 ensure_ascii=False), flush=True)
                shot_done = True
        time.sleep(3)
    print("hold timeout, editor still alive", flush=True)


def cmd_shotwin(sub, name):
    cands = [w for w in enum_windows() if sub.lower() in w["title"].lower()]
    if not cands:
        raise SystemExit("找不到标题包含 %r 的窗口" % sub)
    win = max(cands, key=lambda x: x["area"])
    path = os.path.join(OUTDIR, name + ".png")
    screenshot(win["rect"], path)
    print(json.dumps({"path": path, "title": win["title"], "rect": win["rect"]},
                     ensure_ascii=False))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "titles"
    if cmd == "launch":
        cmd_launch()
    elif cmd == "hold":
        cmd_hold(int(sys.argv[2]) if len(sys.argv) > 2 else 40)
    elif cmd == "shot":
        cmd_shot(sys.argv[2] if len(sys.argv) > 2 else "publish_shot")
    elif cmd == "shotwin":
        cmd_shotwin(sys.argv[2], sys.argv[3])
    elif cmd == "titles":
        cmd_titles()
    else:
        raise SystemExit("unknown cmd")
