# 后台轮询锁屏状态：解锁后记录并退出（不自动跑 GUI 任务）
import ctypes, time, sys, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32
STATE = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui\unlock_state.txt'

def unlocked():
    h = u32.OpenInputDesktop(0, False, 0x100)
    if h:
        u32.CloseDesktop(h)
        return True
    return False

t0 = time.time()
while True:
    if unlocked():
        with open(STATE, 'w') as f:
            f.write('unlocked %d' % int(time.time() - t0))
        print('解锁! 等待 %.0f 秒' % (time.time() - t0))
        break
    time.sleep(20)
    # 状态文件实时刷新心跳
    with open(STATE, 'w') as f:
        f.write('locked waiting %.0f' % (time.time() - t0))
