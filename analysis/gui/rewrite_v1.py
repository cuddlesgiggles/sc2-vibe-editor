# -*- coding: utf-8 -*-
# MPQ v1 标准重写：读任意 SC2Map 全部文件 -> 写最简 v1 结构（无 HET/BET/attributes/v3头）
import struct, zlib, sys, os
sys.path.insert(0, r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui')
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
from mpyq import MPQArchive
from inplace_patch import E

# --- MPQ 加密（与 mpyq._decrypt 对称） ---
CRYPT = {}
def _prepare():
    seed = 0x00100001
    for i in range(256):
        index = i
        for _ in range(5):
            seed = (seed * 125 + 3) % 0x2AAAAB
            t1 = (seed & 0xFFFF) << 16
            seed = (seed * 125 + 3) % 0x2AAAAB
            t2 = (seed & 0xFFFF)
            CRYPT[index] = (t1 | t2)
            index += 0x100
_prepare()

def encrypt(data, key):
    seed1 = key
    seed2 = 0xEEEEEEEE
    out = bytearray()
    for i in range(len(data) // 4):
        seed2 = (seed2 + CRYPT[0x400 + (seed1 & 0xFF)]) & 0xFFFFFFFF
        plain = struct.unpack_from('<I', data, i*4)[0]
        cipher = plain ^ ((seed1 + seed2) & 0xFFFFFFFF)
        seed1 = (((~seed1) << 0x15) + 0x11111111) | (seed1 >> 0x0B)
        seed1 &= 0xFFFFFFFF
        seed2 = (plain + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
        out += struct.pack('<I', cipher)
    return bytes(out)

def mpq_hash(name, typ):
    seed1, seed2 = 0x7FED7FED, 0xEEEEEEEE
    for ch in name.upper():
        v = ord(ch)
        seed1 = (CRYPT[typ * 0x100 + v] ^ ((seed1 + seed2) & 0xFFFFFFFF)) & 0xFFFFFFFF
        seed2 = (v + seed1 + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
    return seed1

FLAG_EXISTS = 0x80000000
FLAG_SINGLE = 0x01000000
FLAG_ZLIB = 0x00000200

def rewrite(src, dst):
    a = MPQArchive(src)
    names = [s.strip() for s in a.read_file('(listfile)').decode('utf-8', 'replace').split('\r\n') if s.strip()]
    if '(listfile)' not in names:
        names.append('(listfile)')
    files = []
    for n in names:
        try:
            d = a.read_file(n)
        except Exception as e:
            print('跳过', n, e); continue
        files.append((n, d))
    print('文件数', len(files))

    # 压缩并布局
    entries = []   # (name, offset, csize, size, flags)
    blobs = []
    pos = 32  # header 32B
    for n, d in files:
        comp = b'\x02' + zlib.compress(d, 9)
        if len(comp) < len(d):
            off, cs, sz, fl = pos, len(comp), len(d), FLAG_EXISTS | FLAG_SINGLE | FLAG_ZLIB
            blob = comp
        else:
            off, cs, sz, fl = pos, len(d), len(d), FLAG_EXISTS | FLAG_SINGLE
            blob = d
        entries.append([n, off, cs, sz, fl])
        blobs.append(blob)
        pos += len(blob)
    nfiles = len(entries)
    # hash 表 128 条
    hsize = 128
    hash_tbl = [(0xFFFFFFFF, 0xFFFF, 0xFFFF, 0xFFFF, 0xFFFFFFFF)] * hsize
    name_to_idx = {}
    for i, (n, off, cs, sz, fl) in enumerate(entries):
        ha = mpq_hash(n, 1); hb = mpq_hash(n, 2); h0 = mpq_hash(n, 0) % hsize
        placed = False
        for k in range(hsize):
            j = (h0 + k) % hsize
            if hash_tbl[j][4] == 0xFFFFFFFF:
                hash_tbl[j] = (ha, hb, 0, 0, i)
                placed = True
                break
        assert placed
        name_to_idx[n] = i
    # 加密表（4 字节对齐）
    hbytes = b''.join(struct.pack('<IIHHI', e[0], e[1], e[2], e[3], e[4]) for e in hash_tbl)
    hbytes = encrypt(hbytes, mpq_hash('(hash table)', 3))
    bbytes = b''.join(struct.pack('<iIII', e[1], e[2], e[3], e[4]) for e in entries)
    bbytes = encrypt(bbytes, mpq_hash('(block table)', 3))
    hash_pos = pos
    pos += len(hbytes)
    block_pos = pos
    pos += len(bbytes)
    archive_size = pos

    header = struct.pack('<4sIIHHIIII', b'MPQ\x1a', 32, archive_size, 0, 3,
                         hash_pos, block_pos, hsize, nfiles)
    assert len(header) == 32
    out = bytearray(header)
    for b in blobs:
        out += b
    out += hbytes
    out += bbytes
    open(dst, 'wb').write(bytes(out))
    print('已写 v1:', dst, archive_size, '字节')

    # 验证
    a2 = MPQArchive(dst)
    ok = 0
    for n in names:
        d1 = dict(files)[n]
        d2 = a2.read_file(n)
        assert d1 == d2, n
        ok += 1
    print('mpyq 回读一致: %d/%d' % (ok, len(files)))

if __name__ == '__main__':
    src = sys.argv[1] if len(sys.argv) > 1 else r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_rich.SC2Map'
    dst = sys.argv[2] if len(sys.argv) > 2 else r'I:\StarCraft II\Maps\Test\V1Test.SC2Map'
    rewrite(src, dst)
