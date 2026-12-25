import ctypes
BS = chr(92)
dll = ctypes.WinDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
h = ctypes.c_void_p()
path = ('C:' + BS + 'temp_sc2' + BS + 'test.SC2Map').encode('ascii')
r = dll.SFileOpenArchive(path, 0, 0, ctypes.byref(h))
print('open r:', r, 'GLE:', ctypes.GetLastError(), 'h:', h.value)
if r:
    fname = ctypes.create_unicode_buffer(512)
    hFind = ctypes.c_void_p()
    hFind.value = dll.SFileFindFirstFile(h, b'*', fname, None)
    if hFind.value:
        print('first:', fname.value)
        n = 1
        while dll.SFileFindNextFile(hFind, fname, None):
            n += 1
        print('files:', n)
        dll.SFileFindClose(hFind)
    else:
        print('find failed GLE', ctypes.GetLastError())
