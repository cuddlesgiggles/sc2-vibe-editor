import sys, struct, hashlib, zlib
sys.path.insert(0, '.')
from sc2maplib import SC2Map
from mpyq import MPQArchive

m = SC2Map(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
abil = m.read('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
off12, orig_csize, orig_size, flags12 = m.blocks[12]

DECL = '<?xml version="1.0" encoding="utf-8"?>'
body = ''.join(l.strip() for l in abil.split('\n'))
body = body.replace(DECL, '', 1)  # 移除声明，后面统一加回
core = DECL + body.replace('</Catalog>',
    '<CButton id="VoidImmortalShieldRestore"><Requirements /></CButton></Catalog>')
pad_needed = orig_size - len(core.encode('utf-8')) - len('<!--  -->')
assert pad_needed >= 0
new_xml = core.replace('<Catalog>', '<Catalog>' + '<!-- ' + 'x'*pad_needed + ' -->', 1)
assert len(new_xml.encode('utf-8')) == orig_size
print('内容 = %d 字节 (含声明, 精确匹配原size)' % len(new_xml.encode('utf-8')))

stored = b'\x02' + zlib.compress(new_xml.encode('utf-8'), 9)
assert len(stored) <= orig_csize, (len(stored), orig_csize)
new_csize = len(stored)
print('自然 zlib 流 = %d 字节 (原 csize=%d, 槽内剩余 %d 字节为原数据尾巴, 不会被读)' % (
    new_csize, orig_csize, orig_csize - new_csize))

data = bytearray(m.raw)
data[off12:off12+new_csize] = stored
# 块表在加密表里 —— 必须更新 csize! (offset/size/flags 不变)
hashes = list(m.hash_entries)
blocks = list(m.blocks)
blocks[12] = (off12, new_csize, orig_size, flags12)
hash_off0 = m.hdr['hash_table_offset']
hb = bytearray()
for e in hashes:
    hb += struct.pack('<IIHHI', e[0], e[1], e[2], e[3], e[4])
enc_h = E.encrypt(bytes(hb), E.hash('(hash table)', 'TABLE'))
bb = bytearray()
for b in blocks:
    bb += struct.pack('<IIII', b[0], b[1], b[2], b[3])
enc_b = E.encrypt(bytes(bb), E.hash('(block table)', 'TABLE'))
# 表位置不变! (新表尺寸 = 原尺寸, hash表64条不变, 块表34条不变)
assert len(enc_h) == m.hdr['hash_table_entries'] * 16
assert len(enc_b) == len(m.blocks) * 16
hdr = bytearray(m.raw[:m.hdr['header_size']])
struct.pack_into('<16s', hdr, 0x70, hashlib.md5(enc_b).digest())
struct.pack_into('<16s', hdr, 0x80, hashlib.md5(enc_h).digest())
# 数据区只改 blk12 的字节, 表原位替换
data[off12+orig_csize: hash_off0] = m.raw[off12+orig_csize: hash_off0]  # 原样
data[hash_off0:hash_off0+len(enc_h)] = enc_h
bo = m.hdr['block_table_offset']
data[bo:bo+len(enc_b)] = enc_b
diff = sum(1 for i in range(len(m.raw)) if data[i] != m.raw[i])
print('与原地图差异: %d 字节' % diff)
out = r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_stealth2.SC2Map'
open(out, 'wb').write(bytes(data))
a = MPQArchive(out)
back = a.read_file('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
ok = sum(1 for n in m.list_files() if a.read_file(n) is not None)
print('mpyq: %d/32 | 覆写在: %s | %d 字节' % (ok, 'VoidImmortalShieldRestore' in back, len(back.encode('utf-8'))))
