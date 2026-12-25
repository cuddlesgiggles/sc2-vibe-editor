# 直接探查文件结构：HET/BET magic、可能的块 MD5 表
import struct, sys, zlib, hashlib
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui')
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')

p = r'I:\StarCraft II\Maps\Test\EditorTest.SC2Map'
raw = open(p, 'rb').read()
n = len(raw)
print('文件大小', n)

# 1) 候选 HET/BET 位置
for pos, size, name in [(1024, 576, 'HET@1024'), (24661, 144, 'BET@24661'), (24517, 144, 'BET@24517')]:
    d = raw[pos:pos+16]
    print(name, '->', d[:8])

# 2) hash 表 (25272..26296) 与 块表 (26296..26872) —— 已知
# 3) 找文件里所有 HET\x1a / BET\x1a magic
for magic in [b'HET\x1a', b'BET\x1a']:
    idx = 0
    while True:
        i = raw.find(magic, idx)
        if i < 0: break
        ver, datasize = struct.unpack_from('<II', raw, i+4)
        print('magic', magic, 'at', i, 'ver', ver, 'datasize', datasize)
        idx = i + 1

# 4) 头内 MD5 区验证：0x70..0x90 (32B) = 2个MD5？0xA0..0xD0 = 48B = 3个MD5?
#    MPQ v4 头尾 MD5: blocktable, hashtable, hi blocktable, BET, HET, mutableheader
#    对文件里实际表算 MD5 对账
hash_tbl = raw[25272:26296]
block_tbl = raw[26296:26872]
md5_hash = hashlib.md5(hash_tbl).digest()
md5_block = hashlib.md5(block_tbl).digest()
h = raw[:208]
print('md5(hash表) =', md5_hash.hex())
print('md5(块表)   =', md5_block.hex())
print('头 0x70..0x90:', h[0x70:0x90].hex())
print('头 0xA0..0xD0:', h[0xA0:0xD0].hex())

# 5) 块 MD5 表（每块 16B × 36 = 576B）在文件哪？搜 HetSize 区间附近或文件中任意
#    尝试：对每个块算 md5（压缩后字节），在文件中搜这个 md5 串
blocks_off = 26296
blocks = [struct.unpack_from('<iIII', raw, blocks_off + i*16) for i in range(36)]
for i, (off, cs, sz, fl) in enumerate(blocks[:6]):
    data = raw[off:off+cs]
    m = hashlib.md5(data).digest()
    pos = raw.find(m)
    print('blk%d md5(压缩后) %s 在文件中位置: %s' % (i, m.hex()[:12], pos))
