# MPQ v0 构建器：重打包 SC2Map（未压缩单扇区文件 + 加密哈希/块表）
# 用法: python mpq_build.py <原地图> <输出地图>
import struct, sys, time

# ---- 从 mpyq 导入经过验证的哈希/解密 ----
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
from mpyq import MPQArchive

class _E:
    """借用 mpyq 的加密表与哈希"""
    _inst = None
    def __init__(self):
        arch = MPQArchive.__new__(MPQArchive)
        self.table = arch.encryption_table if hasattr(arch, 'encryption_table') else None
        if self.table is None:
            self.table = MPQArchive._prepare_encryption_table()
    def hash(self, s, hash_type):
        types = {'TABLE_OFFSET': 0, 'HASH_A': 1, 'HASH_B': 2, 'TABLE': 3}
        seed1, seed2 = 0x7FED7FED, 0xEEEEEEEE
        for ch in s.upper():
            if not isinstance(ch, int): ch = ord(ch)
            v = self.table[(types[hash_type] << 8) + ch]
            seed1 = (v ^ (seed1 + seed2)) & 0xFFFFFFFF
            seed2 = (ch + seed1 + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
        return seed1
    def decrypt(self, data, key):
        seed1, seed2 = key, 0xEEEEEEEE
        out = bytearray()
        for i in range(len(data)//4):
            seed2 = (seed2 + self.table[0x400 + (seed1 & 0xFF)]) & 0xFFFFFFFF
            v = int.from_bytes(data[i*4:i*4+4], 'little')
            v = (v ^ (seed1 + seed2)) & 0xFFFFFFFF
            seed1 = (((~seed1) << 0x15) + 0x11111111 | (seed1 >> 0x0B)) & 0xFFFFFFFF
            seed2 = (v + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
            out += v.to_bytes(4, 'little')
        return bytes(out)
    def encrypt(self, data, key):
        seed1, seed2 = key, 0xEEEEEEEE
        out = bytearray()
        for i in range(len(data)//4):
            seed2 = (seed2 + self.table[0x400 + (seed1 & 0xFF)]) & 0xFFFFFFFF
            v = int.from_bytes(data[i*4:i*4+4], 'little')
            c = (v ^ (seed1 + seed2)) & 0xFFFFFFFF
            seed1 = (((~seed1) << 0x15) + 0x11111111 | (seed1 >> 0x0B)) & 0xFFFFFFFF
            seed2 = (v + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
            out += c.to_bytes(4, 'little')
        return bytes(out)

E = _E()
# 自洽校验：加密后解密应还原
_t = b'ABCDEF01' * 4
assert E.decrypt(E.encrypt(_t, 0x12345678), 0x12345678) == _t, 'encrypt/decrypt 不自洽'


def build(files, out_path, hash_size=64):
    """files: [(name(str), data(bytes)), ...]  -> 写出 MPQ v0"""
    n = len(files)
    # 布局: 头(32) + 文件数据 + 哈希表 + 块表
    data_start = 32
    blocks = []
    off = data_start
    for name, data in files:
        blocks.append((off, len(data), len(data), 0x81000000))  # exists+single-unit+uncompressed
        off += len(data)
    hash_off = off
    hash_bytes = bytearray()
    empty = dict(ha=0xFFFFFFFF, hb=0xFFFFFFFF, locale=0xFFFF, platform=0xFFFF, block=0xFFFF)
    table = [dict(empty) for _ in range(hash_size)]
    for bi, (name, data) in enumerate(files):
        i = E.hash(name, 'TABLE_OFFSET') & (hash_size - 1)
        ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
        placed = False
        for k in range(hash_size):
            e = table[(i + k) % hash_size]
            if e['block'] == 0xFFFF:
                e.update(ha=ha, hb=hb, locale=0, platform=0, block=bi)
                placed = True
                break
        if not placed:
            raise Exception('哈希表满')
    for e in table:
        hash_bytes += struct.pack('<IIHHI', e['ha'], e['hb'], e['locale'], e['platform'], e['block'])
    block_off = hash_off + hash_size * 16
    block_bytes = bytearray()
    for off, csize, size, flags in blocks:
        block_bytes += struct.pack('<IIII', off, csize, size, flags)
    # 加密两表
    enc_hash = E.encrypt(bytes(hash_bytes), E.hash('(hash table)', 'TABLE'))
    enc_block = E.encrypt(bytes(block_bytes), E.hash('(block table)', 'TABLE'))
    archive_size = block_off + len(enc_block)
    # 头 v0
    header = struct.pack('<4sIIHHIIII',
        b'MPQ\x1a', 32, archive_size, 0, 3,
        hash_off, block_off, hash_size, n)
    header += b'\x00' * (32 - len(header))
    with open(out_path, 'wb') as f:
        f.write(header)
        for (name, data), (boff, csize, size, flags) in zip(files, blocks):
            f.write(data)
        f.write(enc_hash)
        f.write(enc_block)
        # 补齐到 archive_size
        cur = f.tell()
        if cur < archive_size:
            f.write(b'\x00' * (archive_size - cur))


def read_all(path):
    a = MPQArchive(path)
    files = []
    for name in a.read_file('(listfile)').decode('utf-8', 'replace').replace('\r', '').split('\n'):
        name = name.strip()
        if not name:
            continue
        d = a.read_file(name)
        files.append((name, d))
    return files


if __name__ == '__main__':
    src, dst = sys.argv[1], sys.argv[2]
    files = read_all(src)
    print('读出 %d 个文件' % len(files))
    build(files, dst)
    print('已写出', dst)
    # 自校验
    a = MPQArchive(dst)
    ok = 0
    for name, _ in files:
        d2 = a.read_file(name)
        if d2 is not None:
            ok += 1
    print('回读校验: %d/%d' % (ok, len(files)))
