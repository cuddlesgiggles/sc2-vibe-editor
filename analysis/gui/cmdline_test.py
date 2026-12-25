# 命令行直启引擎跑图（PATH 注入 Support64，解决 DLL_NOT_FOUND）
import subprocess, sys, os, time, glob
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
ENGINE = r'I:\StarCraft II\Versions\Base98370\SC2_x64.exe'
SUPPORT = r'I:\StarCraft II\Support64'
LOGDIR = r'C:/Users/cuddl/Documents/StarCraft II/GameLogs'

def run_map(mapname, wait=55):
    args = [ENGINE, '-run', 'Test\\' + mapname, '-displaymode', '2', '-preload', '1',
            '-NoUserCheats', '-meleeMod', 'Void', '-difficulty', '2', '-speed', '2']
    env = dict(os.environ)
    env['PATH'] = SUPPORT + ';' + env.get('PATH', '')
    print('启动', mapname, flush=True)
    p = subprocess.Popen(args, cwd=SUPPORT, env=env)
    time.sleep(wait)
    rc = p.poll()
    logs = sorted(glob.glob(LOGDIR + '/*'), key=os.path.getmtime)
    newest = os.path.basename(logs[-1]) if logs else '无'
    err = 'Error' in newest
    print(mapname, '退出码', hex(rc) if rc is not None else '仍在跑', '| 最新日志:', newest, '| 含Error:', err, flush=True)
    subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
    time.sleep(2)
    return rc, err

if __name__ == '__main__':
    name = sys.argv[1] if len(sys.argv) > 1 else 'EditorTest.SC2Map'
    run_map(name)
