# 极简 MPQ v1-v3 读取器（SC2Map 用）
# 用法: python mpq.py <map文件> [列出|文件名]
import struct, sys, zlib

def make_crypt_table():
    t = []
    seed = 0x00100001
    for i in range(0x100):
        for j in range(0x100):
            seed = (seed * 125 + 3) % 0x2AAAAB
            a = (seed & 0xFFFF) << 0x10
            seed = (seed * 125 + 3) % 0x2AAAAB
            b = seed & 0xFFFF
            t.append(a | b)
    return t

CT = make_crypt_table()

def mpq_hash(s, typ):
    seed1, seed2 = 0x7FED7FED, 0xEEEEEEEE
    for ch in s.upper().encode('ascii', 'replace'):
        seed1 = (CT[(typ << 8) + ch] ^ (seed1 + seed2)) & 0xFFFFFFFF
        seed2 = (ch + seed1 + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
    return seed1

def decrypt(data, key):
    out = bytearray()
    seed = key
    n = len(data) // 4
    vals = list(struct.unpack('<%dI' % n, data[:n * 4]))
    for i in range(n):
        v = vals[i]
        ch = seed ^ v
        vals[i] = ((CT[ch & 0xFF] ^ (ch >> 8)) & 0xFFFFFFFF)
        seed = ((~key + ((seed << 1) + 1) + i) & 0xFFFFFFFF) ^ vals[i]
    return struct.pack('<%dI' % n, *vals)

class MPQ:
    def __init__(self, path):
        self.d = open(path, 'rb').read()
        d = self.d
        self.hdr_size = struct.unpack_from('<I', d, 4)[0]
        self.ver = struct.unpack_from('<H', d, 12)[0]
        self.sector_shift = struct.unpack_from('<H', d, 14)[0]
        self.hash_off, self.block_off = struct.unpack_from('<II', d, 0x10)
        self.hash_n, self.block_n = struct.unpack_from('<II', d, 0x18)
        ht = decrypt(d[self.hash_off:self.hash_off + self.hash_n * 16],
                     mpq_hash('(hash table)', 3))
        bt = decrypt(d[self.block_off:self.block_off + self.block_n * 16],
                     mpq_hash('(block table)', 3))
        self.hash = [struct.unpack_from('<2I2H', ht, i * 16) for i in range(self.hash_n)]
        self.block = [struct.unpack_from('<3Ii', bt, i * 16) for i in range(self.block_n)]

    def find(self, name):
        i = mpq_hash(name, 0) & (self.hash_n - 1)
        ha, hb = mpq_hash(name, 1), mpq_hash(name, 2)
        for k in range(self.hash_n):
            e = self.hash[(i + k) % self.hash_n]
            if e[0] == ha and e[1] == hb and e[3] != 0xFFFF:
                return self.block[e[3]]
            if e[3] == 0xFFFF:
                return None
        return None

    def read(self, name):
        b = self.find(name)
        if not b:
            return None
        off, size, csize, flags = b
        raw = self.d[off:off + csize]
        if flags & 0x01000000:  # single unit
            if flags & 0x00000100 and raw and raw[0] == 2:
                return zlib.decompress(raw[1:])
            return raw
        # 分扇区存储
        nsec = (size + (1 << (self.sector_shift + 9)) - 1) >> (self.sector_shift + 9)
        # 修正: sector_size = 512 << sector_shift? v1: sectorSize=0x1000<<..; SC2 常规 0x1000
        secsize = 512 << self.sector_shift if self.sector_shift else 4096
        nsec = (size + secsize - 1) // secsize
        offs = list(struct.unpack_from('<%dI' % (nsec + 1), raw, 0))
        out = bytearray()
        for i in range(nsec):
            chunk = raw[offs[i]:offs[i + 1]]
            if flags & 0x00000100 and len(chunk) < secsize and chunk and chunk[0] == 2:
                out += zlib.decompress(chunk[1:])
            else:
                out += chunk
        return bytes(out[:size])

    def list_files(self):
        lf = self.read('(listfile)')
        if lf:
            return [s for s in lf.decode('utf-8', 'replace').split('\r\n') if s]
        return []

if __name__ == '__main__':
    m = MPQ(sys.argv[1])
    if len(sys.argv) < 3 or sys.argv[2] == '列出':
        for f in m.list_files():
            print(f)
        if not m.list_files():
            print('(无 listfile) hash 条目 %d, block 条目 %d' % (m.hash_n, m.block_n))
    else:
        data = m.read(sys.argv[2])
        if data is None:
            print('未找到'); sys.exit(1)
        sys.stdout.buffer.write(data[:200000])
