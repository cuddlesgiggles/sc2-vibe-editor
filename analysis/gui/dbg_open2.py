import ctypes
dll = ctypes.WinDLL(r'F:' + chr(92) + 'projects' + chr(92) + 'starcarft' + chr(0x9006) + chr(0x5411) + chr(92) + 'analysis' + chr(92) + 'stormlib' + chr(92) + 'x64' + chr(92) + 'StormLib.dll')
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(b'C:' + chr(92) + b'temp_sc2' + chr(92) + b'test.SC2Map', 0, 0, ctypes.byref(h))
print('open r:', r, 'GLE:', ctypes.GetLastError(), 'h:', h.value)
if r:
    # 枚举文件
    fname = ctypes.create_unicode_buffer(512)
    hFind = ctypes.c_void_p()
    hFind.value = dll.SFileFindFirstFile(h, b'*', fname, None)
    print('first:', fname.value if hFind.value else None)
    if hFind.value:
        n = 1
        while dll.SFileFindNextFile(hFind, fname, None):
            n += 1
        print('文件数:', n)
        dll.SFileFindClose(hFind)
