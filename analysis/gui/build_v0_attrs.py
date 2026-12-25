import sys, struct, hashlib, zlib
sys.path.insert(0, '.')
import mpq_build as MB
from sc2maplib import SC2Map, _decompress_block

# 用 sc2maplib 读原地图拿到解压数据
m = SC2Map(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
names = m.list_files()
files = []
for n in names:
    files.append((n, m.read_dec(m._find_block(n))))
# attributes 内容
attrs_idx = m.attrs_idx
attrs_raw = m.a.read_file('(attributes')
if attrs_raw is None:
    attrs_raw = m.a.read_file('(attributes)')
files.append(('(attributes)', attrs_raw))
lf = '\r\n'.join(names) + '\r\n'
files.append(('(listfile)', lf.encode('utf-8')))
print('文件数:', len(files), '(含 attributes+listfile)')

E = MB.E
n = len(files)
data_start = 32
blocks = []
off = data_start
for name, data in files:
    blocks.append((off, len(data), len(data), 0x81000000))
    off += len(data)
hash_size = 64
hash_off = off
table = [dict(ha=0xFFFFFFFF, hb=0xFFFFFFFF, locale=0xFFFF, platform=0xFFFF, block=0xFFFF) for _ in range(hash_size)]
for bi, (name, data) in enumerate(files):
    i = E.hash(name, 'TABLE_OFFSET') & (hash_size - 1)
    ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
    for k in range(hash_size):
        e = table[(i + k) % hash_size]
        if e['block'] == 0xFFFF:
            e.update(ha=ha, hb=hb, locale=0, platform=0, block=bi)
            break
    else:
        raise Exception('满')
hb_bytes = bytearray()
for e in table:
    hb_bytes += struct.pack('<IIHHI', e['ha'], e['hb'], e['locale'], e['platform'], e['block'])
block_off = hash_off + hash_size * 16
bb = bytearray()
for off, csize, size, flags in blocks:
    bb += struct.pack('<IIII', off, csize, size, flags)
enc_h = E.encrypt(bytes(hb_bytes), E.hash('(hash table)', 'TABLE'))
enc_b = E.encrypt(bytes(bb), E.hash('(block table)', 'TABLE'))
archive_size = block_off + len(enc_b)
header = struct.pack('<4sIIHHIIII', b'MPQ\x1a', 32, archive_size, 0, 3,
    hash_off, block_off, hash_size, n)
header += b'\x00' * (32 - len(header))
with open(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_v0attr.SC2Map', 'wb') as f:
    f.write(header)
    for (name, data), (boff, csize, size, flags) in zip(files, blocks):
        f.write(data)
    f.write(enc_h)
    f.write(enc_b)
print('v0+attributes 已写出', archive_size)
# mpyq 校验
from mpyq import MPQArchive
a = MPQArchive(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_v0attr.SC2Map')
ok = sum(1 for nm, d in files if a.read_file(nm) == d)
print('mpyq 回读:', ok, '/', len(files))
