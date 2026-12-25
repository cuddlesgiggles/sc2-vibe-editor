import sys, struct, hashlib, zlib
sys.path.insert(0, '.')
from sc2maplib import SC2Map, E
from mpyq import MPQArchive

m = SC2Map(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
abil = m.read('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
off12, orig_csize, orig_size, flags12 = m.blocks[12]

DECL = '<?xml version="1.0" encoding="utf-8"?>'
body = ''.join(l.strip() for l in abil.split('\n'))
assert body.startswith(DECL), body[:50]
body = body[len(DECL):]
core = body.replace('</Catalog>',
    '<CButton id="VoidImmortalShieldRestore"><Requirements /></CButton></Catalog>')
pad_needed = orig_size - len(core.encode('utf-8')) - 9
assert pad_needed >= 0, pad_needed
new_xml = core.replace('<Catalog>', '<Catalog>' + '<!-- ' + 'x' * pad_needed + ' -->', 1)
assert len(new_xml.encode('utf-8')) == orig_size
print('content bytes:', len(new_xml.encode('utf-8')), '(no decl)')

stored = b'\x02' + zlib.compress(new_xml.encode('utf-8'), 9)
new_csize = len(stored)
assert new_csize <= orig_csize, (new_csize, orig_csize)
print('stream =', new_csize, 'slot =', orig_csize)

data = bytearray(m.raw)
data[off12:off12 + new_csize] = stored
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
data[hash_off0:hash_off0 + len(enc_h)] = enc_h
bo = m.hdr['block_table_offset']
data[bo:bo + len(enc_b)] = enc_b
diff = sum(1 for i in range(len(m.raw)) if data[i] != m.raw[i])
print('diff bytes:', diff)
out = r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/zz_stealth3.SC2Map'
open(out, 'wb').write(bytes(data))
a = MPQArchive(out)
back = a.read_file('Base.SC2Data\GameData\AbilData.xml').decode('utf-8')
ok = sum(1 for n in m.list_files() if a.read_file(n) is not None)
print('mpyq:', ok, '/32 | override in:', 'VoidImmortalShieldRestore' in back, '| bytes:', len(back.encode('utf-8')))
