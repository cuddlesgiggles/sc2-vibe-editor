import ctypes, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
dll = ctypes.CDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(ctypes.c_wchar_p('C:' + BS + 'temp_sc2' + BS + 'test.SC2Map'), 0, 0, ctypes.byref(h))
print('open r:', r, 'h:', h.value)
# 句柄真实性: SFileGetMaxFileCount(HANDLE)
cnt = dll.SFileGetMaxFileCount(h)
print('max file count:', cnt)
# SFileHasFile 两种编码
abl_w = ctypes.c_wchar_p('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml')
r1 = dll.SFileHasFile(h, abl_w)
print('hasfile wchar:', r1)
r2 = dll.SFileHasFile(h, ctypes.c_char_p(('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml').encode('ascii')))
print('hasfile ansi:', r2)
# 另一个已知文件
r3 = dll.SFileHasFile(h, ctypes.c_wchar_p('DocumentHeader'))
print('hasfile DocumentHeader wchar:', r3)
