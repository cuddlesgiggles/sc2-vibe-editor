# -*- coding: utf-8 -*-
# 最小差异原位补丁：所有块的位置/大小/压缩尺寸完全不变
# 只改：脚本块内容(等长压缩+补零) + (attributes) 的 CRC32/MD5
# HET/BET/块表/哈希表/头部 一次都不动 —— 编辑器校验应全部通过
import struct, zlib, hashlib, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
from mpyq import MPQArchive

SRC = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp.SC2Map'
DST = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_rich.SC2Map'

raw = bytearray(open(SRC, 'rb').read())
a = MPQArchive(SRC)
blocks = [tuple(b) for b in a.block_table]
nblocks = len(blocks)

# ---- 定位块 ----
def find_block(name):
    ha1, hb1 = None, None
    # 通过哈希表定位
    n = 64
    h0 = 0
    # mpyq 没暴露 hash(name) -> 用 sc2maplib 的 E
    from inplace_patch import E
    h0 = E.hash(name, 'TABLE_OFFSET') & (n - 1)
    ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
    ht = a.hash_table
    FREE = (0xFFFFFFFF, 0xFFFF, 0xFFFFFFFE)
    for k in range(n):
        e = ht[(h0 + k) % n]
        if e[0] == ha and e[1] == hb and e[4] not in FREE:
            return e[4]
    return None

script_idx = find_block('MapScript.galaxy')
# attributes: 内容特征 (ver=100)
attr_idx = None
for i, b in enumerate(blocks):
    off, csize, size, flags = b
    if csize == size and size == 728:
        d = raw[off:off + size]
        if struct.unpack_from('<I', d, 0)[0] == 100:
            attr_idx = i
            attr_off, attr_csize = off, csize
            break
assert script_idx is not None and attr_idx is not None, (script_idx, attr_idx)
soff, scsize, ssize, sflags = blocks[script_idx]
print('脚本块 idx=%d off=%d csize=%d size=%d flags=0x%08X' % (script_idx, soff, scsize, ssize, sflags))
print('attributes idx=%d off=%d csize=%d' % (attr_idx, attr_off, attr_csize))

# ---- 1) 构造新脚本(注入 + 精确等长填充) ----
script = a.read_file('MapScript.galaxy').decode('utf-8')
anchor = 'MeleeInitResources();'
assert anchor in script
inject = (
    'MeleeInitResources();\r\n'
    '    PlayerModifyPropertyInt(1, c_playerPropMinerals, c_playerPropOperSetTo, 50000);\r\n'
    '    PlayerModifyPropertyInt(1, c_playerPropGas, c_playerPropOperSetTo, 5000);\r\n'
)
new = script.replace(anchor, inject, 1)

def try_fit(text):
    comp = b'\x02' + zlib.compress(text.encode('utf-8'), 9)
    return comp if len(comp) <= scsize else None

candidate = None
# 先试原样
c = try_fit(new)
if c:
    candidate = (new, c)
else:
    # 剥注释行再试(保持总长不变靠填充)
    lines = [ln for ln in new.split('\r\n')
             if not ln.strip().startswith('//====')]
    stripped = '\r\n'.join(lines)
    c = try_fit(stripped)
    if c:
        candidate = (stripped, c)
    else:
        # 全剥注释
        lines2 = [ln for ln in stripped.split('\r\n')
                  if not ln.strip().startswith('//') and ln.strip()]
        c = try_fit('\r\n'.join(lines2))
        if c:
            candidate = ('\r\n'.join(lines2), c)
assert candidate, '压缩后仍超出 csize=%d' % scsize
new_text, _old_comp = candidate
# 精确填充到原解压长度（先填充再压缩，保证解压长度=块size字段）
pad = ssize - len(new_text.encode('utf-8'))
assert pad >= 0, '新脚本超过原解压长度'
new_text_padded = new_text.encode('utf-8') + b'\r\n' * (pad // 2) + b' ' * (pad - 2 * (pad // 2))
assert len(new_text_padded) == ssize
new_comp = b'\x02' + zlib.compress(new_text_padded, 9)
assert len(new_comp) <= scsize, '填充后压缩 %d > csize %d' % (len(new_comp), scsize)
print('脚本: 解压长度 %d 保持, 压缩 %d <= %d [OK]' % (len(new_text_padded), len(new_comp), scsize))

# ---- 2) 写脚本块(等 csize, 尾部补零) ----
raw[soff:soff + len(new_comp)] = new_comp
if len(new_comp) < scsize:
    raw[soff + len(new_comp):soff + scsize] = b'\x00' * (scsize - len(new_comp))

# ---- 3) 重算该块解压内容 (用于attributes) ----
def decompress_block(idx):
    off, csize, size, flags = blocks[idx]
    d = bytes(raw[off:off + csize])
    if flags & 0x01000000:
        if (flags & 0x200) and size > csize and d[:1] == b'\x02':
            return zlib.decompress(d[1:])
        return d
    sec = 4096
    nsec = (size + sec - 1) // sec
    offs = struct.unpack_from('<%dI' % (nsec + 1), d, 0)
    out = b''
    for i in range(nsec):
        ch = d[offs[i]:offs[i + 1]]
        if (flags & 0x200) and ch[:1] == b'\x02':
            out += zlib.decompress(ch[1:])
        else:
            out += ch
    return out[:size]

# 校验块内数据可正确解压
chk = decompress_block(script_idx)
if chk != new_text_padded:
    print('chk len:', len(chk), 'want:', len(new_text_padded))
    n = min(len(chk), len(new_text_padded))
    for i in range(n):
        if chk[i] != new_text_padded[i]:
            print('first diff @', i)
            print('chk  :', repr(chk[max(0, i-40):i+40]))
            print('want :', repr(new_text_padded[max(0, i-40):i+40]))
            break
    else:
        print('prefix same; tails:')
        print('chk  :', repr(chk[-60:]))
        print('want :', repr(new_text_padded[-60:]))
    raise SystemExit(1)
print('块内数据解压一致 [OK]')

# ---- 4) 更新 (attributes): blk script_idx 的 CRC32/MD5 (未压缩原位) ----
attr = bytearray(raw[attr_off:attr_off + attr_csize])
flags_a = struct.unpack_from('<I', attr, 4)[0]
pos = 8
if flags_a & 0x1:
    pos += nblocks * 4
if flags_a & 0x4:
    pos += nblocks * 16
new_crc = zlib.crc32(chk) & 0xFFFFFFFF
new_md5 = hashlib.md5(chk).digest()
# flags&1: crc at 8 + idx*4 ; flags&4: md5 at 8+nblocks*4 + idx*16
struct.pack_into('<I', attr, 8 + script_idx * 4, new_crc)
md5_base = 8 + (nblocks * 4 if flags_a & 1 else 0)
attr[md5_base + script_idx * 16: md5_base + script_idx * 16 + 16] = new_md5
raw[attr_off:attr_off + attr_csize] = bytes(attr)
print('attributes: CRC=%08X MD5=%s 已写入' % (new_crc, new_md5.hex()[:16]))

# ---- 5) 保存 ----
open(DST, 'wb').write(bytes(raw))
print('已保存:', DST)

# ---- 6) mpyq 回读校验 ----
a2 = MPQArchive(DST)
s2 = a2.read_file('MapScript.galaxy').decode('utf-8')
print('注入回读:', 'PlayerModifyPropertyInt(1, c_playerPropMinerals' in s2)
same, diff = 0, []
for n in [s.strip() for s in a.read_file('(listfile)').decode('utf-8', 'replace').split('\r\n') if s.strip()]:
    d1, d2 = a.read_file(n), a2.read_file(n)
    if d1 == d2:
        same += 1
    else:
        diff.append(n)
print('其余文件一致: %d, 变化: %s' % (same, diff))
