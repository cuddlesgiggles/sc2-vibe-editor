import sys, struct, hashlib, zlib
sys.path.insert(0, '.')
from sc2maplib import SC2Map
from mpyq import MPQArchive

m = SC2Map(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
abil = m.read('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
blk12 = m.blocks[12]
off12, orig_csize, orig_size, flags12 = blk12
assert len(abil.encode('utf-8')) == orig_size

compact = ''.join(l.strip() for l in abil.split('\n'))
core = compact.replace('</Catalog>',
    '<CButton id="VoidImmortalShieldRestore"><Requirements /></CButton></Catalog>')
core = core.replace('<?xml version="1.0" encoding="utf-8"?>', '', 1)
pad_needed = orig_size - len(core.encode('utf-8')) - len('<!--  -->')
new_xml = core.replace('<Catalog>', '<Catalog>' + '<!-- ' + 'x'*pad_needed + ' -->', 1)
assert len(new_xml.encode('utf-8')) == orig_size

stored = b'\x02' + zlib.compress(new_xml.encode('utf-8'), 9)
assert len(stored) <= orig_csize
stored_padded = stored + b'\x00' * (orig_csize - len(stored))

# 原位覆写：除该块数据字节外全文件不变！
data = bytearray(m.raw)
data[off12:off12+orig_csize] = stored_padded
out = r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_stealth.SC2Map'
open(out, 'wb').write(bytes(data))

diff = sum(1 for i in range(len(m.raw)) if data[i] != m.raw[i])
print('与原地图差异字节数: %d (总 %d)' % (diff, len(m.raw)))
a = MPQArchive(out)
back = a.read_file('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
ok = sum(1 for n in m.list_files() if a.read_file(n) is not None)
print('mpyq: %d/32 | 覆写在: %s | 解压后 %d 字节 (=原size)' % (
    ok, 'VoidImmortalShieldRestore' in back, len(back.encode('utf-8'))))
