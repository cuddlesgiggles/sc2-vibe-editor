import ctypes, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
dll = ctypes.WinDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(ctypes.c_wchar_p('C:' + BS + 'temp_sc2' + BS + 'test.SC2Map'), 0, 0, ctypes.byref(h))
assert r
# SFILE_FIND_DATA: 2x MAX_PATH wchar + 7 DWORD ≈ 1076 bytes (UNICODE build)
find_data = ctypes.create_string_buffer(8192)
hFind = ctypes.c_void_p()
hFind.value = dll.SFileFindFirstFile(h, ctypes.c_wchar_p('*'), find_data, None)
files = []
if hFind.value:
    files.append(ctypes.wstring_at(ctypes.addressof(find_data), 260).rstrip(chr(0)))
    while dll.SFileFindNextFile(hFind, find_data):
        files.append(ctypes.wstring_at(ctypes.addressof(find_data), 260).rstrip(chr(0)))
    dll.SFileFindClose(hFind)
print('文件数:', len(files))
for f in sorted(files):
    if not f.startswith('('): print(' ', f)
# 读 AbilData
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
    print('size:', rd.value, '| 含Train5覆写:', 'FenixTaldarinImmortal' in txt)
    dll.SFileCloseFile(hf)
dll.SFileCloseArchive(h)
print('DONE')
