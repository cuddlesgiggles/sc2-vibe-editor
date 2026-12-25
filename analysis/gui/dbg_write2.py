import ctypes, sys, shutil
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
dll = ctypes.CDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
shutil.copyfile(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee.SC2Map', 'C:' + BS + 'temp_sc2' + BS + 'wtest.SC2Map')
MPQ_FILE_EXISTS = 0x80000000
MPQ_FILE_COMPRESS = 0x00000200
MPQ_COMPRESSION_ZLIB = 0x00000002
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(ctypes.c_wchar_p('C:' + BS + 'temp_sc2' + BS + 'wtest.SC2Map'), 0, 0, ctypes.byref(h))
assert r and dll.SFileGetMaxFileCount(h) == 64
old = ('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml').encode('ascii')
r1 = dll.SFileRemoveFile(h, ctypes.c_char_p(old), 0)
print('remove:', r1)
sys.path.insert(0, '.')
from sc2maplib import SC2Map
m = SC2Map(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee.SC2Map')
abil = m.read('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml')
flags = MPQ_FILE_EXISTS | MPQ_FILE_COMPRESS
r2 = dll.SFileCreateFile(h, ctypes.c_char_p(old), None, len(abil), 0, flags, None)
print('createfile:', r2)
if r2:
    r3 = dll.SFileWriteFile(h, abil, len(abil), MPQ_COMPRESSION_ZLIB, None)
    print('writefile:', r3)
    print('closefile:', dll.SFileCloseFile(h))
print('flush:', dll.SFileFlushArchive(h))
print('close:', dll.SFileCloseArchive(h))
# mpyq 回读验证
from mpyq import MPQArchive
a = MPQArchive('C:' + BS + 'temp_sc2' + BS + 'wtest.SC2Map')
back = a.read_file('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml')
print('mpyq 回读:', len(back) if back else None, '| 内容一致:', back == abil)
