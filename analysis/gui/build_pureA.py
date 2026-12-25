import sys, struct, hashlib, zlib
sys.path.insert(0, '.')
from sc2maplib import SC2Map, E
from mpyq import MPQArchive

m = SC2Map(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
abil_bytes = m.read('Base.SC2Data\GameData\AbilData.xml')  # 原808字节, 一字不改
off12, orig_csize, orig_size, flags12 = m.blocks[12]
assert len(abil_bytes) == orig_size

stored = b'\x02' + zlib.compress(abil_bytes, 9)
new_csize = len(stored)
print('原内容重压缩: %d 字节 (原 csize=%d)' % (new_csize, orig_csize))
assert new_csize <= orig_csize

data = bytearray(m.raw)
data[off12:off12+new_csize] = stored
blocks = list(m.blocks)
blocks[12] = (off12, new_csize, orig_size, flags12)
hash_off0 = m.hdr['hash_table_offset']
hb = bytearray()
for e in m.hash_entries:
    hb += struct.pack('<IIHHI', e[0], e[1], e[2], e[3], e[4])
enc_h = E.encrypt(bytes(hb), E.hash('(hash table)', 'TABLE'))
bb = bytearray()
for b in blocks:
    bb += struct.pack('<IIII', b[0], b[1], b[2], b[3])
enc_b = E.encrypt(bytes(bb), E.hash('(block table)', 'TABLE'))
hdr = bytearray(m.raw[:m.hdr['header_size']])
struct.pack_into('<16s', hdr, 0x70, hashlib.md5(enc_b).digest())
struct.pack_into('<16s', hdr, 0x80, hashlib.md5(enc_h).digest())
data[hash_off0:hash_off0+len(enc_h)] = enc_h
bo = m.hdr['block_table_offset']
data[bo:bo+len(enc_b)] = enc_b
diff = sum(1 for i in range(len(m.raw)) if data[i] != m.raw[i])
print('与原地图差异: %d 字节' % diff)
out = r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_pureA.SC2Map'
open(out, 'wb').write(bytes(data))
a = MPQArchive(out)
back = a.read_file('Base.SC2Data\GameData\AbilData.xml')
print('mpyq 内容与原一致:', back == abil_bytes, '| 32文件:', sum(1 for n in m.list_files() if a.read_file(n)))
