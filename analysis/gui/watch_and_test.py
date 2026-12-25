# 等解锁 -> 等120s -> python直启引擎跑备份图对照 -> 记录结果 -> 若跑通再跑无补丁导出图
import ctypes, subprocess, time, sys, os, glob
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
u32.SetProcessDPIAware()
ENGINE = r'I:\StarCraft II\Versions\Base98370\SC2_x64.exe'
TESTDIR = r'I:\StarCraft II\Maps\Test'
LOGDIR = r'C:/Users/cuddl/Documents/StarCraft II/GameLogs'
STATE = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui\autotest_state.txt'

def log(*a):
    line = ' '.join(str(x) for x in a)
    print(line, flush=True)
    with open(STATE, 'a', encoding='utf-8') as f:
        f.write(line + '\n')

def unlocked():
    h = u32.OpenInputDesktop(0, False, 0x100)
    if h:
        u32.CloseDesktop(h)
        return True
    return False

def run_map(mapname, wait=55):
    args = [ENGINE, '-run', 'Test\\' + mapname, '-displaymode', '2', '-preload', '1',
            '-NoUserCheats', '-meleeMod', 'Void', '-difficulty', '2', '-speed', '2']
    log('启动', mapname)
    p = subprocess.Popen(args, cwd=os.path.dirname(ENGINE))
    time.sleep(wait)
    rc = p.poll()
    # 找新日志
    logs = sorted(glob.glob(LOGDIR + '/*'), key=os.path.getmtime)
    newest = os.path.basename(logs[-1]) if logs else '无'
    err = 'Error' in newest
    log(mapname, '退出码', rc, '最新日志', newest, '含Error:', err)
    subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
    time.sleep(2)
    return rc, err, newest

# 1) 等解锁
log('等待解锁...')
t0 = time.time()
while not unlocked():
    time.sleep(15)
log('解锁 (等了%.0f秒)，缓冲120秒' % (time.time() - t0))
time.sleep(120)

# 2) 备份图对照（编辑器"保存"产物）
rc1, err1, l1 = run_map('BakTest.SC2Map')
if not err1:
    log('>>> 备份图能跑！问题=测试导出格式')
else:
    log('>>> 备份图也崩。问题=引擎/数据环境')
    # 3) 试旧引擎版本对照
    old = r'I:\StarCraft II\Versions\Base97426\SC2_x64.exe'
    if os.path.exists(old):
        args = [old, '-run', 'Test\\BakTest.SC2Map', '-displaymode', '2', '-NoUserCheats', '-meleeMod', 'Void']
        log('旧引擎97426试跑')
        p = subprocess.Popen(args, cwd=os.path.dirname(old))
        time.sleep(45)
        logs = sorted(glob.glob(LOGDIR + '/*'), key=os.path.getmtime)
        log('旧引擎结果:', os.path.basename(logs[-1]) if logs else '无日志')
        subprocess.run(['cmd', '/c', 'taskkill /F /IM SC2_x64.exe'], capture_output=True)
log('对照实验完成')
