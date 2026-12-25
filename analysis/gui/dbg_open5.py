import ctypes, sys, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
dll = ctypes.WinDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
h = ctypes.c_void_p()
path = ctypes.c_wchar_p('C:' + BS + 'temp_sc2' + BS + 'test.SC2Map')
r = dll.SFileOpenArchive(path, 0, 0, ctypes.byref(h))
assert r, 'open failed'
fname = ctypes.create_unicode_buffer(512)
hFind = ctypes.c_void_p()
hFind.value = dll.SFileFindFirstFile(h, ctypes.c_wchar_p('*'), fname, None)
files = []
if hFind.value:
    files.append(fname.value)
    while dll.SFileFindNextFile(hFind, fname, None):
        files.append(fname.value)
    dll.SFileFindClose(hFind)
print('文件数:', len(files))
for f in sorted(files): print(' ', f)
# 读 AbilData 验证
hf = ctypes.c_void_p()
abl = 'Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml'
ok = dll.SFileOpenFileEx(h, ctypes.c_wchar_p(abl), 0, ctypes.byref(hf))
print('openfile AbilData:', ok)
if ok:
    sz = ctypes.c_int()
    dll.SFileGetFileSize(hf, ctypes.byref(sz))
    buf = ctypes.create_string_buffer(sz.value + 1)
    rd = ctypes.c_int()
    dll.SFileReadFile(hf, buf, sz.value, ctypes.byref(rd), None)
    txt = buf.raw[:rd.value].decode('utf-8', 'replace')
    print('size:', rd.value)
    print('含Train5覆写:', 'FenixTaldarinImmortal' in txt)
    dll.SFileCloseFile(hf)
dll.SFileCloseArchive(h)
print('close ok')
