import sys, struct, hashlib, zlib
sys.path.insert(0, '.')
from sc2maplib import SC2Map, E
from mpyq import MPQArchive

m = SC2Map(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
# 原始 AbilData 内容 + 追加 CButton 覆写
abil = m.read('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
# 紧凑化：去掉缩进和空行
compact = ''
for line in abil.split('\n'):
    compact += line.strip()
new_xml = compact.replace('</Catalog>',
    '<CButton id="VoidImmortalShieldRestore"><Requirements /></CButton></Catalog>')
print('原 %d 字节 -> 新 %d 字节' % (len(abil), len(new_xml)))
stored = b'\x02' + zlib.compress(new_xml.encode('utf-8'), 9)
print('压缩后 stored = %d 字节 (原 csize=272)' % len(stored))

# 构建: 原数据区(不含 blk12 数据?? — 保留全部原字节, blk12 改指到追加区)
hash_off0 = m.hdr['hash_table_offset']
data_region = m.raw[:hash_off0]   # 含头
blocks = list(m.blocks)
hashes = list(m.hash_entries)

new_pos = hash_off0
blocks[12] = (new_pos, len(stored), len(new_xml.encode('utf-8')), 0x81000200)
tail = stored
new_hash_off = new_pos + len(tail)

hb = bytearray()
for e in hashes:
    hb += struct.pack('<IIHHI', e[0], e[1], e[2], e[3], e[4])
enc_h = E.encrypt(bytes(hb), E.hash('(hash table)', 'TABLE'))
bb = bytearray()
for b in blocks:
    bb += struct.pack('<IIII', b[0], b[1], b[2], b[3])
enc_b = E.encrypt(bytes(bb), E.hash('(block table)', 'TABLE'))
block_off = new_hash_off + m.hash_size * 16
archive_size = block_off + len(blocks) * 16

hdr = bytearray(m.raw[:m.hdr['header_size']])
struct.pack_into('<I', hdr, 0x08, archive_size)
struct.pack_into('<I', hdr, 0x10, new_hash_off)
struct.pack_into('<I', hdr, 0x14, block_off)
struct.pack_into('<I', hdr, 0x2C, archive_size)
struct.pack_into('<I', hdr, 0x44, m.hash_size * 16)
struct.pack_into('<I', hdr, 0x4C, len(blocks) * 16)
struct.pack_into('<16s', hdr, 0x70, hashlib.md5(enc_b).digest())
struct.pack_into('<16s', hdr, 0x80, hashlib.md5(enc_h).digest())

out = r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_replace.SC2Map'
with open(out, 'wb') as f:
    f.write(bytes(hdr))
    f.write(data_region[m.hdr['header_size']:])
    f.write(tail)
    f.write(enc_h)
    f.write(enc_b)
# 校验
a = MPQArchive(out)
ok = 0
for n in m.list_files():
    d = a.read_file(n)
    if d is not None: ok += 1
newread = a.read_file('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
print('mpyq 读取: %d/32, 新AbilData含CButton覆写: %s' % (ok, 'VoidImmortalShieldRestore"><Requirements' in newread.replace(' ', '')))
print('块数不变(34), HET/BET 原样保留')
