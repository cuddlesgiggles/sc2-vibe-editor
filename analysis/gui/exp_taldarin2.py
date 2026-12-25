# 决定性实验 v2: Train19 复活 + 按钮绑定 + 命令卡新槽
import ctypes, sys, shutil
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
BS = chr(92)
SRC = r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee.SC2Map'
DST = r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'mod' + BS + 'coop_melee_exp.SC2Map'
shutil.copyfile(SRC, DST)
dll = ctypes.CDLL(r'F:' + BS + 'projects' + BS + 'starcarft逆向' + BS + 'analysis' + BS + 'stormlib' + BS + 'x64' + BS + 'StormLib.dll')
sys.path.insert(0, '.')
from sc2maplib import SC2Map
m = SC2Map(SRC)
abil = m.read('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml').decode('utf-8')
CRLF = chr(13) + chr(10)
old19 = ('<InfoArray index="Train19" Time="0">' + CRLF +
         '            <Button DefaultButtonFace="" State="Available"/>' + CRLF +
         '            <Unit index="0" removed="1"/>' + CRLF +
         '        </InfoArray>')
new19 = ('<InfoArray index="Train19" Time="0">' + CRLF +
         '            <Button DefaultButtonFace="VoidImmortalShieldRestore" State="Available"/>' + CRLF +
         '            <Unit index="0" value="FenixTaldarinImmortal"/>' + CRLF +
         '        </InfoArray>')
assert old19 in abil, 'old19 未找到'
abil_new = abil.replace(old19, new19)
print('AbilData 替换成功', len(abil_new))

button_xml = ('<?xml version="1.0" encoding="utf-8"?>' + CRLF +
    '<Catalog>' + CRLF +
    '    <CButton id="VoidImmortalShieldRestore">' + CRLF +
    '        <AbilCmd value="RoboticsFacilityTrain,Train19"/>' + CRLF +
    '    </CButton>' + CRLF +
    '</Catalog>' + CRLF)
unit_xml = ('<?xml version="1.0" encoding="utf-8"?>' + CRLF +
    '<Catalog>' + CRLF +
    '    <CUnit id="RoboticsFacility">' + CRLF +
    '        <CommandCard>' + CRLF +
    '            <CardButtonArray index="11" Button="VoidImmortalShieldRestore"/>' + CRLF +
    '        </CommandCard>' + CRLF +
    '    </CUnit>' + CRLF +
    '</Catalog>' + CRLF)

MPQ_FE = ctypes.c_uint(0x80000000)
MPQ_C = ctypes.c_uint(0x00000200)
MPQ_Z = ctypes.c_uint(0x00000002)
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(ctypes.c_wchar_p(DST), ctypes.c_uint(0), ctypes.c_uint(0), ctypes.byref(h))
assert r and dll.SFileGetMaxFileCount(h) == 64
def replace_file(path, data):
    dat = data.encode('utf-8')
    dll.SFileRemoveFile(h, ctypes.c_char_p(path.encode('ascii')), ctypes.c_uint(0))
    r2 = dll.SFileCreateFile(h, ctypes.c_char_p(path.encode('ascii')), None, ctypes.c_uint(len(dat)), ctypes.c_uint(0), 0x80000200, ctypes.byref(hx := ctypes.c_void_p()))
    w = dll.SFileWriteFile(hx, dat, ctypes.c_uint(len(dat)), MPQ_Z, None)
    dll.SFileCloseFile(hx)
    return r2, w
print('AbilData:', replace_file('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml', abil_new))
print('ButtonData:', replace_file('Base.SC2Data' + BS + 'GameData' + BS + 'ButtonData.xml', button_xml))
print('UnitData:', replace_file('Base.SC2Data' + BS + 'GameData' + BS + 'UnitData.xml', unit_xml))
print('flush:', dll.SFileFlushArchive(h))
dll.SFileCloseArchive(h)
# 校验
from mpyq import MPQArchive
a = MPQArchive(DST)
ok = sum(1 for n in m.list_files() if a.read_file(n) is not None)
na = a.read_file('Base.SC2Data' + BS + 'GameData' + BS + 'AbilData.xml').decode('utf-8')
nb = a.read_file('Base.SC2Data' + BS + 'GameData' + BS + 'ButtonData.xml').decode('utf-8')
nu = a.read_file('Base.SC2Data' + BS + 'GameData' + BS + 'UnitData.xml').decode('utf-8')
print('原文件可读: %d/%d' % (ok, len(m.list_files())))
print('Train19塔达林:', 'value="FenixTaldarinImmortal"' in na.split('Train19')[1][:300])
print('AbilCmd绑定:', 'AbilCmd' in nb)
print('卡位11:', 'index="11"' in nu)
print('DONE →', DST)
