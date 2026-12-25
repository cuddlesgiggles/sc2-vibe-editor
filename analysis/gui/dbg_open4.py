import ctypes
BS = chr(92)
dll = ctypes.WinDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
h = ctypes.c_void_p()
# 宽字符路径 (UNICODE build)
path = ctypes.c_wchar_p('C:' + BS + 'temp_sc2' + BS + 'test.SC2Map')
r = dll.SFileOpenArchive(path, 0, 0, ctypes.byref(h))
print('open r:', r, 'GLE:', ctypes.GetLastError(), 'h:', h.value)
if r:
    fname = ctypes.create_unicode_buffer(512)
    hFind = ctypes.c_void_p()
    hFind.value = dll.SFileFindFirstFile(h, ctypes.c_wchar_p('*'), fname, None)
    if hFind.value:
        print('first:', fname.value)
        n = 1
        while dll.SFileFindNextFile(hFind, fname, None):
            n += 1
        print('files:', n)
        dll.SFileFindClose(hFind)
    # 读一个文件
    hf = ctypes.c_void_p()
    ok = dll.SFileOpenFileEx(h, ctypes.c_wchar_p('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml'), 0, ctypes.byref(hf))
    print('openfile:', ok)
    if ok:
        sz = ctypes.c_int()
        dll.SFileGetFileSize(hf, ctypes.byref(sz))
        print('AbilData size:', sz.value)
        dll.SFileCloseFile(hf)
