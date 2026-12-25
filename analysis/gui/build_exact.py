import sys, struct, hashlib, zlib
sys.path.insert(0, '.')
from sc2maplib import SC2Map, E
from mpyq import MPQArchive

m = SC2Map(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
abil = m.read('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
blk12 = m.blocks[12]
orig_csize, orig_size = blk12[1], blk12[2]
print('原块12: csize=%d size=%d | 原内容=%d 字节' % (orig_csize, orig_size, len(abil)))
assert len(abil.encode('utf-8')) == orig_size, '大小不符!'

compact = ''.join(l.strip() for l in abil.split('\n'))
core = compact.replace('</Catalog>',
    '<CButton id="VoidImmortalShieldRestore"><Requirements /></CButton></Catalog>')
core = core.replace('<?xml version="1.0" encoding="utf-8"?>', '', 1)
# 用 XML 注释填充到精确 orig_size
pad_needed = orig_size - len(core.encode('utf-8')) - len('<!--  -->')
assert pad_needed >= 0, '内容超长 %d' % pad_needed
new_xml = core.replace('<Catalog>', '<Catalog>' + '<!-- ' + 'x'*pad_needed + ' -->', 1)
assert len(new_xml.encode('utf-8')) == orig_size, (len(new_xml.encode('utf-8')), orig_size)
print('填充后内容 = %d 字节 (精确匹配)' % len(new_xml.encode('utf-8')))

stored = b'\x02' + zlib.compress(new_xml.encode('utf-8'), 9)
print('压缩流 = %d, 目标 csize = %d' % (len(stored), orig_csize))
if len(stored) <= orig_csize:
    stored_padded = stored + b'\x00' * (orig_csize - len(stored))
else:
    raise Exception('压缩后超长 %d > %d' % (len(stored), orig_csize))

hash_off0 = m.hdr['hash_table_offset']
blocks = list(m.blocks)
blocks[12] = (hash_off0, orig_csize, orig_size, 0x81000200)
hashes = list(m.hash_entries)
new_hash_off = hash_off0 + orig_csize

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
struct.pack_into('<16s', hdr, 0x70, hashlib.md5(enc_b).digest())
struct.pack_into('<16s', hdr, 0x80, hashlib.md5(enc_h).digest())

out = r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_exact.SC2Map'
with open(out, 'wb') as f:
    f.write(bytes(hdr))
    f.write(m.raw[m.hdr['header_size']:hash_off0])
    f.write(stored_padded)
    f.write(enc_h)
    f.write(enc_b)
a = MPQArchive(out)
ok = sum(1 for n in m.list_files() if a.read_file(n) is not None)
back = a.read_file('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
print('mpyq: %d/32 | 内容含覆写: %s | 内容大小: %d' % (
    ok, 'VoidImmortalShieldRestore' in back, len(back.encode('utf-8'))))
