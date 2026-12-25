# 解析 BET 表对比 32 位块表（定位游戏与 mpyq 读法差异）
import struct, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui')
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')

p = r'I:\StarCraft II\Maps\Test\EditorTest.SC2Map'
raw = open(p, 'rb').read()

# --- 32位块表 ---
blocks = [struct.unpack_from('<IIII', raw, 26296 + i*16) for i in range(36)]
print('块表 script blk23:', [hex(x) for x in blocks[23]])

# --- BET 表 ---
bet_pos = 24661
assert raw[bet_pos:bet_pos+4] == b'BET\x1a'
ver, datasize = struct.unpack_from('<II', raw, bet_pos+4)
o = bet_pos + 12
tbl_size, pos_max, flag_count, ob_total, ob_detail, fs_total, fs_detail = struct.unpack_from('<7I', raw, o)
o += 28
ob_bits, fs_bits, flag_bits, nfiles = struct.unpack_from('<4I', raw, o)
o += 16
print('BET: tbl_size', tbl_size, 'pos_max', pos_max, 'flag_count', flag_count,
      'offsetbits', ob_bits, 'sizebits', fs_bits, 'flagbits', flag_bits, 'nfiles', nfiles)
flags_masks = [struct.unpack_from('<I', raw, o + 4*i)[0] for i in range(flag_count)]
o += 4 * flag_count
print('flags masks:', [hex(m) for m in flags_masks])

def read_bits(buf, bitoff, nbits):
    v = 0
    for i in range(nbits):
        byte = buf[(bitoff + i) // 8]
        bit = (byte >> ((bitoff + i) % 8)) & 1
        v |= bit << i
    return v

data = raw[o:bet_pos + 12 + tbl_size]
print('bits 数据起始文件偏移', o, '长度', len(data))
print()
print('%3s %10s %8s %12s  vs 块表' % ('idx', 'offset', 'size', 'flags'))
for i in range(nfiles):
    base = i * (ob_bits + fs_bits + flag_bits)
    off = read_bits(data, base, ob_bits)
    size = read_bits(data, base + ob_bits, fs_bits)
    fv = read_bits(data, base + ob_bits + fs_bits, flag_bits)
    # 展开 flags
    fl = 0
    for j, m in enumerate(flags_masks):
        if (fv >> j) & 1:
            fl |= m
    mark = ' <-- script' if i == 23 else ''
    if i < 6 or i == 23 or i == nfiles-1:
        print('%3d %10d %8d %12s  blk表: %s%s' % (i, off, size, hex(fl), [hex(x) for x in blocks[i]], mark))
