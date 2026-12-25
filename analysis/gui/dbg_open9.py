import ctypes, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
dll = ctypes.CDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(ctypes.c_wchar_p('C:' + BS + 'temp_sc2' + BS + 'test.SC2Map'), 0, 0, ctypes.byref(h))
assert r
# 用 Find 枚举拿真实文件名（先分配大缓冲, 2参数版本）
fd = ctypes.create_string_buffer(16384)
hF = ctypes.c_void_p()
hF.value = dll.SFileFindFirstFile(h, ctypes.c_wchar_p('*'), fd, None)
print('findfirst h:', hF.value, 'GLE:', ctypes.GetLastError())
if hF.value:
    # SFILE_FIND_DATA UNICODE: cFileName[260]wchar + cPlainFileName[260]wchar + 7*DWORD
    name = ctypes.wstring_at(ctypes.addressof(fd), 260).split(chr(0))[0]
    print('first file:', repr(name))
    cnt = 1
    while True:
        rr = dll.SFileFindNextFile(hF, fd)
        if not rr: break
        name = ctypes.wstring_at(ctypes.addressof(fd), 260).split(chr(0))[0]
        cnt += 1
        if cnt <= 40 and not name.startswith('('): print(' ', name)
    print('总文件数:', cnt)
    dll.SFileFindClose(hF)
dll.SFileCloseArchive(h)
