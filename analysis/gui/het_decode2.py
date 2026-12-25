import sys, struct
sys.path.insert(0, '.')
from sc2maplib import E
from mpyq import MPQArchive
a = MPQArchive(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
raw = open(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map','rb').read()
het_enc = raw[23793+12:23793+123] + b'\x00'*4
het = a._decrypt(het_enc, E.hash('(hash table)', 'TABLE'))
names = [n for n in a.read_file('(listfile)').decode('utf-8','replace').split('\r\n') if n.strip()]
BS = chr(92)
def no_slash(s): return s.replace(BS, '').replace('/', '')
funcs = {}
funcs['hash3'] = [E.hash(n, 'TABLE') for n in names]
funcs['hash3_ns'] = [E.hash(no_slash(n), 'TABLE') for n in names]
funcs['hash1'] = [E.hash(n, 'HASH_A') for n in names]
funcs['hash2'] = [E.hash(n, 'HASH_B') for n in names]
funcs['hash0'] = [E.hash(n, 'TABLE_OFFSET') for n in names]
# 附加: 文件名去掉扩展名? 名字倒序?
funcs['hash3_lower'] = [E.hash(n.lower(), 'TABLE') for n in names]

def bits_lsb(data, bitoff, nbits):
    v = 0
    for i in range(nbits):
        idx = (bitoff + i) >> 3
        if idx >= len(data): return None
        v |= ((data[idx] >> ((bitoff + i) & 7)) & 1) << i
    return v

def bits_msb(data, bitoff, nbits):
    v = 0
    for i in range(nbits):
        idx = (bitoff + i) >> 3
        if idx >= len(data): return None
        v = (v << 1) | ((data[idx] >> (7 - ((bitoff + i) & 7))) & 1)
    return v

hits = []
for order_name, bits in (('lsb', bits_lsb), ('msb', bits_msb)):
    for start in range(0x10, 0x40):
        for N in range(4, 49):
            total_bits = (len(het) - start) * 8
            # 槽位布局: 64 槽
            if 64 * N <= total_bits:
                slots = [bits(het, start*8 + i*N, N) for i in range(64)]
                if None in slots: continue
                nz = [s for s in slots if s]
                if len(nz) >= 24:
                    for fn, hs in funcs.items():
                        hset = set(h & ((1 << N) - 1) for h in hs)
                        m = sum(1 for s in nz if s in hset)
                        if m >= len(nz) * 0.8:
                            print('★槽 %s start=%#x N=%d %s: %d/%d' % (order_name, start, N, fn, m, len(nz)))
                            hits.append((order_name, start, N, fn))
            # 连续布局: 34 项
            seq = [bits(het, start*8 + i*N, N) for i in range(34)]
            if None in seq: continue
            nz = [s for s in seq if s]
            if len(nz) < 30: continue
            for fn, hs in funcs.items():
                hset = set(h & ((1 << N) - 1) for h in hs)
                m = sum(1 for s in seq if s in hset)
                if m >= 30:
                    print('★连续 %s start=%#x N=%d %s: %d/34' % (order_name, start, N, fn, m))
                    hits.append((order_name, start, N, fn))
print('候选:', len(hits))
