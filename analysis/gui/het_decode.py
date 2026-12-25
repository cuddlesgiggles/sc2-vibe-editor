import sys, struct
sys.path.insert(0, '.')
from sc2maplib import E
from mpyq import MPQArchive
a = MPQArchive(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
raw = open(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map','rb').read()
het_enc = raw[23793+12:23793+123]
het_enc_padded = het_enc + b'\x00' * ((4 - len(het_enc) % 4) % 4)
het = a._decrypt(het_enc_padded, E.hash('(hash table)', 'TABLE'))
names = [n for n in a.read_file('(listfile)').decode('utf-8','replace').split('\r\n') if n.strip()]
print('文件数:', len(names), 'HET 解密后:', len(het), '字节')

BS = chr(92)
def no_slash(s): return s.replace(BS, '').replace('/', '')
cand_funcs = {
    'hash3': lambda n: E.hash(n, 'TABLE'),
    'hash3_noslash': lambda n: E.hash(no_slash(n), 'TABLE'),
    'hash1': lambda n: E.hash(n, 'HASH_A'),
    'hash2': lambda n: E.hash(n, 'HASH_B'),
    'hash3_lower': lambda n: E.hash(n.lower(), 'TABLE'),
    'hash3_noslash_lower': lambda n: E.hash(no_slash(n).lower(), 'TABLE'),
}
allhash = {}
for fn_name, f in cand_funcs.items():
    allhash[fn_name] = {f(n): n for n in names}

def get_bits(data, bitoff, nbits):
    v = 0
    for i in range(nbits):
        idx = (bitoff + i) // 8
        if idx >= len(data):
            return None  # 越界
        bit = (data[idx] >> ((bitoff + i) % 8)) & 1
        v |= bit << i
    return v

found = []
for start in (0x20, 0x1C, 0x18, 0x14, 0x10):
    for N in range(6, 65):
        if start + 64*N//8 > len(het) + 4: continue
        slots = [get_bits(het, start*8 + i*N, N) for i in range(64)]
        if any(s is None for s in slots): continue
        nonzero = [s for s in slots if s]
        if len(nonzero) < 20: continue
        for fn_name, hm in allhash.items():
            hset = set(h & ((1 << N) - 1) for h in hm.keys())
            match = sum(1 for s in nonzero if s in hset)
            if match >= len(nonzero) * 0.85:
                print('★ N=%d start=%s fn=%s: %d/%d 槽匹配' % (N, hex(start), fn_name, match, len(nonzero)))
                found.append((start, N, fn_name, slots))
print('结果:', len(found), '个候选')
if found:
    start, N, fn, slots = found[0]
    hm = allhash[fn]
    full = {}
    for h, n in hm.items():
        full[h & ((1<<N)-1)] = n
    for i, s in enumerate(slots):
        if s: print('  slot%2d: %0*x = %s' % (i, (N+3)//4, s, full.get(s, '???')))
