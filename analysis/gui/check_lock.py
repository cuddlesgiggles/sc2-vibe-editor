# 检测桌面锁屏状态
import ctypes, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
wts = ctypes.windll.wtsapi32
k32 = ctypes.windll.kernel32
u32 = ctypes.windll.user32

# 1) 活动控制台会话
k32.WTSGetActiveConsoleSessionId.restype = ctypes.c_ulong
sid = k32.WTSGetActiveConsoleSessionId()
print('活动控制台会话ID:', sid)

# 2) 会话状态
pbuf = ctypes.c_void_p(); plen = ctypes.c_uint()
if wts.WTSQuerySessionInformationW(0, sid, 12, ctypes.byref(pbuf), ctypes.byref(plen)):  # 12 = WTSSessionState
    state = ctypes.cast(pbuf, ctypes.POINTER(ctypes.c_int)).contents.value
    names = {0: 'Active', 1: 'Connected', 2: 'Disconnected(锁屏/断开)', 3: 'Idle', 4: 'Listening', 5: 'Reset', 6: 'Shadow'}
    print('会话状态:', state, names.get(state))
    wts.WTSFreeMemory(pbuf)

# 3) 输入桌面可开性
h = u32.OpenInputDesktop(0, False, 0x100)  # DESKTOP_SWITCHDESKTOP
if h:
    print('输入桌面: 可打开（未锁屏）')
    u32.CloseDesktop(h)
else:
    print('输入桌面: 打不开（很可能是锁屏/安全桌面）')

# 4) 前台窗口
fg = u32.GetForegroundWindow()
b = ctypes.create_unicode_buffer(200)
u32.GetWindowTextW(fg, b, 200)
print('前台窗口:', hex(fg), repr(b.value[:60]))
