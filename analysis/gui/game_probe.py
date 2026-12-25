# 用 SC2Switcher 直载地图，判定「游戏是否崩」——比编辑器更接近真实
# 用法: python analysis/gui/game_probe.py <map.SC2Map> [观察秒数]
import os, shutil, subprocess, sys, time, glob

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
ROOT = r"I:\StarCraft II"
SWITCH = os.path.join(ROOT, "Support64", "SC2Switcher_x64.exe")
MAPS = os.path.join(ROOT, "Maps")
TEST = os.path.join(MAPS, "Test")
LOGS = os.path.join(os.path.expanduser("~"), "Documents", "StarCraft II", "GameLogs")


def sc2_alive():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SC2_x64.exe"], capture_output=True)
    return b"SC2_x64.exe" in (r.stdout or b"")


def kill_sc2():
    subprocess.run(["taskkill", "/IM", "SC2_x64.exe", "/F"], capture_output=True)


def error_dirs():
    return {p for p in glob.glob(os.path.join(LOGS, "* Error")) if os.path.isdir(p)}


def main():
    src = os.path.abspath(sys.argv[1])
    watch = float(sys.argv[2]) if len(sys.argv) > 2 else 25.0
    name = os.path.basename(src)
    os.makedirs(TEST, exist_ok=True)
    dst = os.path.join(TEST, name)
    if os.path.abspath(dst) != src:
        shutil.copyfile(src, dst)
    kill_sc2()
    time.sleep(1.0)
    before = error_dirs()
    proc = subprocess.run(
        [SWITCH, "-run", "Test\\" + name, "-displaymode", "0", "-windowed",
         "-preload", "1", "-NoUserCheats", "-reloadcheck", "-meleeMod", "Void",
         "-difficulty", "2", "-speed", "2"],
        cwd=MAPS, capture_output=True, text=True)
    t0 = time.monotonic()
    alive_at = 0.0
    while time.monotonic() - t0 < watch:
        if sc2_alive():
            alive_at = time.monotonic() - t0
        else:
            break
        time.sleep(1.0)
    alive = sc2_alive()
    new_err = error_dirs() - before
    verdict = "SURVIVED" if alive and not new_err else ("CRASHED" if new_err else "EXITED")
    print("switcher rc=%s  map=%s" % (proc.returncode, name))
    print("alive=%s  first_alive=%.1fs  new_error_dirs=%d" % (alive, alive_at, len(new_err)))
    for p in sorted(new_err):
        print("   crash report:", os.path.basename(p))
    print("VERDICT:", verdict)
    if alive:
        kill_sc2()
    return 0 if verdict == "SURVIVED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
