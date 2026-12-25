import ctypes, sys, shutil
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
dll = ctypes.CDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')

# 复制测试
shutil.copyfile(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee.SC2Map', 'C:' + BS + 'temp_sc2' + BS + 'wtest.SC2Map')

MPQ_FILE_EXISTS = 0x80000000
MPQ_FILE_REPLACEEXISTING = 0x80000000
MPQ_FILE_COMPRESS = 0x00000200
MPQ_COMPRESSION_ZLIB = 0x00000002

h = ctypes.c_void_p()
r = dll.SFileOpenArchive(ctypes.c_wchar_p('C:' + BS + 'temp_sc2' + BS + 'wtest.SC2Map'), 0, 0, ctypes.byref(h))
print('open:', r)
assert r

# 删旧 + 写新 AbilData (不变内容, 验证写链路)
old = r'Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml'
r1 = dll.SFileRemoveFile(h, ctypes.c_wchar_p(old), 0)
print('remove:', r1, 'GLE:', ctypes.GetLastError())

# 从 mpyq 读原文
sys.path.insert(0, r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'gui')
from sc2maplib import SC2Map
m = SC2Map(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee.SC2Map')
abil = m.read('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml')
print('原 AbilData:', len(abil), 'bytes')

flags = MPQ_FILE_EXISTS | MPQ_FILE_COMPRESS
r2 = dll.SFileCreateFile(h, ctypes.c_wchar_p(old), None, len(abil), 0, flags, None)
print('createfile:', r2, 'GLE:', ctypes.GetLastError())
if r2:
    r3 = dll.SFileWriteFile(h, abil, len(abil), MPQ_COMPRESSION_ZLIB, None)
    print('writefile:', r3, 'GLE:', ctypes.GetLastError())
    r4 = dll.SFileCloseFile(h)
    print('closefile:', r4)
r5 = dll.SFileFlushArchive(h)
print('flush:', r5, 'GLE:', ctypes.GetLastError())
dll.SFileCloseArchive(h)
print('DONE 写链路')
