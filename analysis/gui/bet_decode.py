import sys, struct
sys.path.insert(0, '.')
from sc2maplib import E
from mpyq import MPQArchive
a = MPQArchive(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
raw = open(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map','rb').read()
bet_enc = raw[23932+12:23932+564] + b'\x00'*4
bet = a._decrypt(bet_enc, E.hash('(block table)', 'TABLE'))
blocks = a.block_table
print('BET 解密 %d 字节, 头部:' % len(bet), bet[:40].hex())

offs = [b[0] for b in blocks]
csizes = [b[1] for b in blocks]
sizes = [b[2] for b in blocks]
flags = [b[3] for b in blocks]

def get_bits(data, bitoff, nbits):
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

arrays = {'off': offs, 'csize': csizes, 'size': sizes}
print('=== 连续打包搜索 (LSB/MSB) ===')
for order_name, bits in (('lsb', get_bits), ('msb', bits_msb)):
    for start in range(16, 64):   # 跳过头部, 从各处试
        for N in range(8, 25):
            seq = [bits(bet, start*8 + i*N, N) for i in range(34)]
            if None in seq: continue
            for aname, vals in arrays.items():
                mask = (1 << N) - 1
                m = sum(1 for s, v in zip(seq, vals) if s == (v & mask))
                if m >= 30:
                    print('★ %s start=%#x N=%d %s: %d/34' % (order_name, start, N, aname, m))
print('=== 完 ===')
