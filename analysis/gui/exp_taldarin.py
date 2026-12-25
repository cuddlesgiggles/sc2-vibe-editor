# 决定性实验: 三文件覆写 (Train19塔达林 + 按钮绑定 + 命令卡新槽)
import ctypes, sys, shutil, os
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
SRC = r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee.SC2Map'
DST = r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee_exp.SC2Map'
shutil.copyfile(SRC, DST)

dll = ctypes.CDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')

# 读原 AbilData (mpyq)
sys.path.insert(0, '.')
from sc2maplib import SC2Map
m = SC2Map(SRC)
abil = m.read('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml').decode('utf-8')

# 1) AbilData: Train19 = 塔达林 (在已移除的槽位上复活)
abil_new = abil.replace(
    '<InfoArray index="Train19" Time="0">'
    '<Button DefaultButtonFace="" State="Available"/>'
    '<Unit index="0" removed="1"/>'
    '</InfoArray>',
    '<InfoArray index="Train19" Time="0">'
    '<Button DefaultButtonFace="VoidImmortalShieldRestore" State="Available"/>'
    '<Unit index="0" value="FenixTaldarinImmortal"/>'
    '</InfoArray>')
assert 'Train19' in abil_new and 'removed="1"' not in abil_new.split('Train19')[1][:400], 'Train19 替换失败'
print('AbilData: Train19 已改为塔达林训练', len(abil_new), 'bytes')

# 2) ButtonData: 给按钮绑定能力命令
button_xml = '''<?xml version="1.0" encoding="utf-8"?>
<Catalog>
    <CButton id="VoidImmortalShieldRestore">
        <AbilCmd value="RoboticsFacilityTrain,Train19"/>
        <Icon value="Assets\Textures\btn-ability-protoss-shieldrestore"/>
    </CButton>
</Catalog>
'''
print('ButtonData:', len(button_xml), 'bytes')

# 3) UnitData: 命令卡 index=11 (row2,col1, G按钮右边)
unit_xml = '''<?xml version="1.0" encoding="utf-8"?>
<Catalog>
    <CUnit id="RoboticsFacility">
        <CommandCard>
            <CardButtonArray index="11" Button="VoidImmortalShieldRestore"/>
        </CommandCard>
    </CUnit>
</Catalog>
'''
print('UnitData:', len(unit_xml), 'bytes')

# StormLib 写入
MPQ_FILE_EXISTS = ctypes.c_uint(0x80000000)
MPQ_FILE_COMPRESS = ctypes.c_uint(0x00000200)
MPQ_COMPRESSION_ZLIB = ctypes.c_uint(0x00000002)
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(ctypes.c_wchar_p(DST), ctypes.c_uint(0), ctypes.c_uint(0), ctypes.byref(h))
assert r and dll.SFileGetMaxFileCount(h) == 64, 'open failed'
r1 = dll.SFileRemoveFile(h, ctypes.c_char_p(('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml').encode('ascii')), ctypes.c_uint(0))
r2 = dll.SFileCreateFile(h, ctypes.c_char_p(('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml').encode('ascii')), None, ctypes.c_uint(len(abil_new)), ctypes.c_uint(0), MPQ_FILE_EXISTS | MPQ_FILE_COMPRESS, ctypes.byref(hf1 := ctypes.c_void_p()))
r3 = dll.SFileWriteFile(hf1, abil_new.encode('utf-8'), ctypes.c_uint(len(abil_new.encode('utf-8'))), MPQ_COMPRESSION_ZLIB, None)
dll.SFileCloseFile(hf1)
print('AbilData 写入:', r1, r2, r3)

def add(path, data):
    r = dll.SFileCreateFile(h, ctypes.c_char_p(path.encode('ascii')), None, ctypes.c_uint(len(data)), ctypes.c_uint(0), MPQ_FILE_EXISTS | MPQ_FILE_COMPRESS, ctypes.byref(hx := ctypes.c_void_p()))
    w = dll.SFileWriteFile(hx, data.encode('utf-8'), ctypes.c_uint(len(data.encode('utf-8'))), MPQ_COMPRESSION_ZLIB, None)
    dll.SFileCloseFile(hx)
    print(path.split(chr(92))[-1], '写入:', r, w)
add('Base.SC2Data' + BS + 'GameData' + BS + 'ButtonData.xml', button_xml)
add('Base.SC2Data' + BS + 'GameData' + BS + 'UnitData.xml', unit_xml)

print('flush:', dll.SFileFlushArchive(h))
dll.SFileCloseArchive(h)

# mpyq 全量校验
from mpyq import MPQArchive
a = MPQArchive(DST)
ok = 0
for n in m.list_files():
    if a.read_file(n) is not None: ok += 1
nb = a.read_file('Base.SC2Data' + BS + 'GameData' + BS + 'ButtonData.xml')
nu = a.read_file('Base.SC2Data' + BS + 'GameData' + BS + 'UnitData.xml')
na = a.read_file('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml')
print('mpyq 校验: 原文件 %d/%d 可读' % (ok, len(m.list_files())))
print('ButtonData:', len(nb) if nb else None, '| UnitData:', len(nu) if nu else None)
print('AbilData Train19 塔达林:', 'Train19' in na.decode('utf-8','replace') and 'FenixTaldarinImmortal' in na.decode('utf-8','replace'))
print('完成 →', DST)
