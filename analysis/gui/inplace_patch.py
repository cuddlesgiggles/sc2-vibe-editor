# -*- coding: utf-8 -*-
# sc2maplib 原位补丁模块：不重建容器，块内修改 + 表内同步
# 原理：
#   1. 目标文件解压→修改→zlib重压缩，写回原块偏移（可生长进块后空闲区）
#   2. 块表解密→改 csize→整表重加密回写（表大小不变）→ 头部 md5 同步
#   3. (attributes) 的 CRC32/MD5 同步重写（同样原位）
#   4. HET/BET/哈希表不动（无新增文件、无改名）
import struct, zlib, bz2, hashlib, os, sys
from mpyq import MPQArchive

# ---- MPQ 加密（与 mpq_build.py 相同的已验证实现）----
class _E:
    def __init__(self):
        self.table = MPQArchive._prepare_encryption_table()

    def hash(self, s, hash_type):
        types = {'TABLE_OFFSET': 0, 'HASH_A': 1, 'HASH_B': 2, 'TABLE': 3, 'FILE_KEY': 3}
        if isinstance(s, str):
            # MPQ 文件名按字节哈希；含中文等非 ASCII 字符时用 UTF-8 字节序列，
            # 与客户端写入 listfile 的编码保持一致。
            s = s.encode('ascii') if s.isascii() else s.encode('utf-8')
        seed1, seed2 = 0x7FED7FED, 0xEEEEEEEE
        for ch in s.upper():
            if not isinstance(ch, int):
                ch = ord(ch)
            v = self.table[(types[hash_type] << 8) + ch]
            seed1 = (v ^ (seed1 + seed2)) & 0xFFFFFFFF
            seed2 = (ch + seed1 + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
        return seed1

    def encrypt(self, data, key):
        seed1, seed2 = key, 0xEEEEEEEE
        out = bytearray()
        for i in range(len(data) // 4):
            seed2 = (seed2 + self.table[0x400 + (seed1 & 0xFF)]) & 0xFFFFFFFF
            v = int.from_bytes(data[i * 4:i * 4 + 4], 'little')
            c = (v ^ (seed1 + seed2)) & 0xFFFFFFFF
            seed1 = (((~seed1) << 0x15) + 0x11111111 | (seed1 >> 0x0B)) & 0xFFFFFFFF
            seed2 = (v + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
            out += c.to_bytes(4, 'little')
        out += data[len(data) // 4 * 4:]
        return bytes(out)

    def decrypt(self, data, key):
        seed1, seed2 = key, 0xEEEEEEEE
        out = bytearray()
        for i in range(len(data) // 4):
            seed2 = (seed2 + self.table[0x400 + (seed1 & 0xFF)]) & 0xFFFFFFFF
            v = int.from_bytes(data[i * 4:i * 4 + 4], 'little')
            p = (v ^ (seed1 + seed2)) & 0xFFFFFFFF
            seed1 = (((~seed1) << 0x15) + 0x11111111 | (seed1 >> 0x0B)) & 0xFFFFFFFF
            seed2 = (p + seed2 + (seed2 << 5) + 3) & 0xFFFFFFFF
            out += p.to_bytes(4, 'little')
        out += data[len(data) // 4 * 4:]
        return bytes(out)

E = _E()
FREE = (0xFFFFFFFF, 0xFFFF, 0xFFFFFFFE)


def _read_bits(buf, bitpos, nbits):
    value = 0
    for i in range(nbits):
        value |= ((buf[(bitpos + i) // 8] >> ((bitpos + i) % 8)) & 1) << i
    return value


def _write_bits(buf, bitpos, nbits, value):
    for i in range(nbits):
        byte = bitpos // 8
        bit = bitpos % 8
        buf[byte] = (buf[byte] & ~(1 << bit)) | (((value >> i) & 1) << bit)
        bitpos += 1


# ---- Jenkins lookup3 / SC2 HET-BET 名字哈希 ----
# 依据 SC2Diff 的实测结论（references/peer-reviews/07-sc2diff.md）：
#   * HET 只存 64 位名字哈希的高 8 位；0x00 是空槽，所以有效名字哈希最高位必须为 1
#     （StormLib 的 OrMask 就是 1 << 63）；
#   * BET 存低 56 位，用来复核 HET 候选；不匹配要继续探测，不能命中即返回；
#   * 名字先转 latin-1 小写；SC2 归档路径用反斜杠。
_M32 = 0xFFFFFFFF


def _rot32(x, k):
    return ((x << k) | (x >> (32 - k))) & _M32


def _lookup3_mix(a, b, c):
    a = (a - c) & _M32; a ^= _rot32(c, 4); c = (c + b) & _M32
    b = (b - a) & _M32; b ^= _rot32(a, 6); a = (a + c) & _M32
    c = (c - b) & _M32; c ^= _rot32(b, 8); b = (b + a) & _M32
    a = (a - c) & _M32; a ^= _rot32(c, 16); c = (c + b) & _M32
    b = (b - a) & _M32; b ^= _rot32(a, 19); a = (a + c) & _M32
    c = (c - b) & _M32; c ^= _rot32(b, 4); b = (b + a) & _M32
    return a, b, c


def _lookup3_final(a, b, c):
    c ^= b; c = (c - _rot32(b, 14)) & _M32
    a ^= c; a = (a - _rot32(c, 11)) & _M32
    b ^= a; b = (b - _rot32(a, 25)) & _M32
    c ^= b; c = (c - _rot32(b, 16)) & _M32
    a ^= c; a = (a - _rot32(c, 4)) & _M32
    b ^= a; b = (b - _rot32(a, 14)) & _M32
    c ^= b; c = (c - _rot32(b, 24)) & _M32
    return a, b, c


def _hashlittle2(key):
    """StormLib HashStringJenkins 的 lookup3 hashlittle2（init 2/1）。"""
    n = len(key)
    a = b = c = (0xDEADBEEF + n + 2) & _M32
    c = (c + 1) & _M32
    pos = 0
    while n - pos > 12:
        a = (a + struct.unpack_from('<I', key, pos)[0]) & _M32
        b = (b + struct.unpack_from('<I', key, pos + 4)[0]) & _M32
        c = (c + struct.unpack_from('<I', key, pos + 8)[0]) & _M32
        a, b, c = _lookup3_mix(a, b, c)
        pos += 12
    tail = key[pos:]
    rem = len(tail)
    if rem >= 1: a = (a + tail[0]) & _M32
    if rem >= 2: a = (a + (tail[1] << 8)) & _M32
    if rem >= 3: a = (a + (tail[2] << 16)) & _M32
    if rem >= 4: a = (a + (tail[3] << 24)) & _M32
    if rem >= 5: b = (b + tail[4]) & _M32
    if rem >= 6: b = (b + (tail[5] << 8)) & _M32
    if rem >= 7: b = (b + (tail[6] << 16)) & _M32
    if rem >= 8: b = (b + (tail[7] << 24)) & _M32
    if rem >= 9: c = (c + tail[8]) & _M32
    if rem >= 10: c = (c + (tail[9] << 8)) & _M32
    if rem >= 11: c = (c + (tail[10] << 16)) & _M32
    if rem >= 12: c = (c + (tail[11] << 24)) & _M32
    a, b, c = _lookup3_final(a, b, c)
    return c, b


def het_name_hash(name, bits=64):
    """SC2 的 64 位名字哈希：小写 lookup3 + 最高位置 1。"""
    norm = name.replace('/', chr(92)).lower().encode('latin-1', 'replace')
    secondary, primary = _hashlittle2(norm)
    raw = ((primary << 32) | secondary) & 0xFFFFFFFFFFFFFFFF
    if bits != 64:
        raw &= (1 << bits) - 1
    return raw | (1 << (bits - 1))


class MPQInPlace:
    """打开一个 SC2Map（原始字节），提供原位补丁能力"""

    def __init__(self, path):
        self.path = path
        with open(path, 'rb') as f:
            self.raw = bytearray(f.read())
        # 不能先读 (listfile)：StormLib 产物常把它加密，mpyq 会在构造时抛
        # NotImplementedError。哈希表/块表本身仍可读，listfile 交给 _decompress。
        self.a = MPQArchive(path, listfile=False)
        self.hdr = self.a.header
        # MPQ 头在文件内的起始偏移。普通地图为 0；带 user data header（魔数 'MPQ\x1b'）
        # 的图（如从 CASC 导出的战役图）非 0，块表里的偏移全部相对该基址。
        self.base_off = int(self.hdr.get('offset') or 0)
        self.blocks = [tuple(b) for b in self.a.block_table]   # (off,csize,size,flags)
        self.nblocks = len(self.blocks)
        # 定位 (attributes) 块
        self.attr_idx = self._find_attr_block()
        # 定位 MapScript.galaxy 块
        self.script_idx = self._find_named_block('MapScript.galaxy')

    def require_writable(self):
        """带 user data header 的容器（MPQ 头不在文件起始处）暂不支持原位写入。

        这类图（如从 CASC 导出的战役图）块偏移相对 MPQ 头计算，重写块表/头部摘要
        需要整体重排，尚未实现；此处显式拒绝，避免静默损坏容器。
        """
        if self.base_off:
            raise ValueError(
                '该图 MPQ 头位于偏移 %d（带 user data header），'
                '原位写入尚未适配；读取与校验不受影响' % self.base_off)

    def _find_named_block(self, name):
        """按名字找块表索引"""
        # 通过哈希表定位（不调用 mpyq.read_file：非 ASCII 文件名会让它的
        # _hash 索引越界）
        hs = self.hdr['hash_table_offset']
        n = self.hdr.get('hash_table_size') or self.hdr.get('hash_table_entries') or 64
        h0 = E.hash(name, 'TABLE_OFFSET') & (n - 1)
        ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
        ht = self.a.hash_table
        for k in range(n):
            e = ht[(h0 + k) % n]
            if e[0] == ha and e[1] == hb and e[4] not in FREE:
                return e[4]
        return None

    def het_lookup_exact(self, name):
        """HET 查找 + BET 64 位哈希复核（SC2Diff 语义）。

        HET 只存名字哈希高 8 位，命中只是候选；必须用 BET 的完整哈希复核，
        不匹配要继续探测。只比较高 8 位会把碰撞名字误判成存在。
        """
        base = self.base_off
        het_pos = struct.unpack_from('<I', self.raw, base + 0x3C)[0]
        het_size = struct.unpack_from('<I', self.raw, base + 0x5C)[0]
        if not het_pos or het_size < 44:
            return None
        table = bytes(self.raw[base + het_pos:base + het_pos + het_size])
        if table[:4] != b'HET\x1a':
            return None
        plain = E.decrypt(table[12:], E.hash('(hash table)', 'TABLE'))
        if len(plain) < 32:
            return None
        (_, _, total, hash_bits, index_size_total, _, index_size,
         index_table_size) = struct.unpack_from('<8I', plain, 0)
        if hash_bits != 64 or total <= 0:
            return None
        name_hashes = plain[32:32 + total]
        index_bits = plain[32 + total:32 + total + index_table_size]
        if len(name_hashes) != total or index_size <= 0:
            return None
        # BET 复核表
        bet_pos = struct.unpack_from('<I', self.raw, base + 0x34)[0]
        bet_size = struct.unpack_from('<I', self.raw, base + 0x64)[0]
        bet_name_hash = b''
        bet_bit_total = 56
        bet_bit_count = 56
        if bet_pos and bet_size >= 12:
            bet = bytes(self.raw[base + bet_pos:base + bet_pos + bet_size])
            if bet[:4] == b'BET\x1a':
                bp = E.decrypt(bet[12:], E.hash('(block table)', 'TABLE'))
                if len(bp) >= 76:
                    bf = struct.unpack_from('<19I', bp, 0)
                    bet_bit_total = bf[14]
                    bet_bit_count = bf[16]
                    flag_count = bf[18]
                    file_bits_off = 76 + flag_count * 4
                    file_bits_len = (bf[3] * bf[1] + 7) // 8
                    nh_off = file_bits_off + file_bits_len
                    bet_name_hash = bp[nh_off:nh_off + bf[17]]
        value = het_name_hash(name, 64)
        nh1 = (value >> 56) & 0xFF
        bucket = value % total
        start = bucket
        while name_hashes[bucket] != 0:
            if name_hashes[bucket] == nh1:
                candidate = _read_bits(index_bits, bucket * index_size, index_size)
                empty = (1 << index_size) - 1
                if candidate != empty and candidate < len(self.blocks):
                    if not bet_name_hash:
                        return candidate
                    pos = bet_bit_total * candidate
                    if pos + bet_bit_count <= len(bet_name_hash) * 8:
                        got = _read_bits(bet_name_hash, pos, bet_bit_count)
                        mask = (1 << bet_bit_count) - 1
                        if (value & mask) == got:
                            return candidate
            bucket = (bucket + 1) % total
            if bucket == start:
                break
        return None

    def _find_attr_block(self):
        # 优先认哈希表里的 (attributes)：增删成员后新表是追加块，老表留作孤儿，
        # 两者首部都是 version=100，只能靠名字区分。
        named = self._find_named_block('(attributes)')
        if named is not None and 0 <= named < len(self.blocks):
            return named
        for i, b in enumerate(self.blocks):
            if b[0] <= 0 or b[3] & 0x01000000 == 0:
                continue
            try:
                d = self._decompress(i)
                if len(d) >= 8 and struct.unpack_from('<I', d, 0)[0] == 100:
                    return i
            except Exception:
                pass
        return None

    @staticmethod
    def _inflate(data):
        """按 MPQ 压缩掩码首字节解压一段数据；未压缩则原样返回。"""
        if not data:
            return b''
        mask, body = data[0], data[1:]
        if mask == 0x02:          # zlib / deflate
            return zlib.decompress(body)
        if mask == 0x10:          # bzip2
            return bz2.decompress(body)
        if mask == 0x08:          # PKWARE implode
            raise NotImplementedError('MPQ 压缩方式 PKWARE implode(0x08) 未支持')
        if mask == 0x12:          # LZMA
            raise NotImplementedError('MPQ 压缩方式 LZMA(0x12) 未支持')
        return data               # 0x00 或无掩码：视为未压缩

    def _decompress(self, idx, name=None):
        off, csize, size, flags = self.blocks[idx]
        if size == 0 or csize == 0:
            return b""
        data = bytes(self.raw[self.base_off + off:self.base_off + off + csize])
        key = None
        if flags & 0x00010000:  # MPQ_FILE_ENCRYPTED
            if not name:
                raise ValueError('加密块缺少文件名，无法生成 FILE_KEY: block=%d' % idx)
            key = E.hash(name, 'FILE_KEY')
            if flags & 0x00020000:  # MPQ_FILE_KEY_V2 / FIX_KEY
                key = ((key + off) ^ size) & 0xFFFFFFFF
        if flags & 0x01000000:  # single unit
            if key is not None:
                data = E.decrypt(data, key)
            return self._inflate(data)[:size] if flags & 0x200 else data
        # 多扇区：扇区偏移表 + 逐扇区压缩。
        # MPQ 的扇区表用 key-1，各扇区数据用 key+i，不能整块一次性解密。
        sec = 512 << self.hdr['sector_size_shift']
        nsec = (size + sec - 1) // sec
        table_len = 4 * (nsec + 1)
        if key is not None:
            table = E.decrypt(data[:table_len], (key - 1) & 0xFFFFFFFF)
            offsets = struct.unpack_from('<%dI' % (nsec + 1), table, 0)
        else:
            offsets = struct.unpack_from('<%dI' % (nsec + 1), data, 0)
        out = b''
        for i in range(nsec):
            chunk = data[offsets[i]:offsets[i + 1]]
            if key is not None:
                chunk = E.decrypt(chunk, (key + i) & 0xFFFFFFFF)
            out += self._inflate(chunk) if flags & 0x200 else chunk
        return out[:size]

    def has_trailing_md5(self, idx):
        """块后是否真的跟着 16B MD5。

        规则不是"flags & 0x01000000 & 0x200 就有"这么绝对：本机样本里
        antiga 的 MapScript（0x81000200）后面直接就是下一个块，没有 MD5 槽。
        判据：后 16B 恰好是下一块/表区起点，或这 16B 等于 md5(块数据) —— 两者
        占其一才算有；否则按没有处理（避免写坏邻居块）。
        """
        off, csize, size, flags = self.blocks[idx]
        if csize == 0:
            return False
        data = bytes(self.raw[self.base_off + off:self.base_off + off + csize])
        tail = bytes(self.raw[self.base_off + off + csize:self.base_off + off + csize + 16])
        # 最可靠：紧随其后的 16B 就是 md5(压缩块字节)。v4 里 t3Terrain 这类
        # 0x84000200（SECTOR_CRC，非 SINGLE_UNIT）也带 MD5，旧 flags 规则会漏。
        if hashlib.md5(data).digest() == tail:
            return True
        if csize == size:
            # csize == size = 按原始字节存（原生 (attributes)/(listfile) 就是这样），
            # 样本里这种块后面一律没有 MD5 槽。
            return False
        nxt = min((b[0] for b in self.blocks if b[0] > off),
                  default=min(v for v in (
                      struct.unpack_from('<I', self.raw, self.base_off + 0x34)[0] or 1 << 62,
                      struct.unpack_from('<I', self.raw, self.base_off + 0x3C)[0] or 1 << 62,
                      struct.unpack_from('<I', self.raw, self.base_off + 0x10)[0] or 1 << 62,
                  ) if v < 1 << 62))
        end = off + csize
        if end + 16 <= nxt and end + 16 == nxt:
            # 下一块恰好从 16B 之后开始：这是 MD5 槽（即使当前内容已过期）。
            return True
        return False

    def _room_for(self, idx):
        """该块可生长到的最大 csize（到下一个按偏移排序的块为止）"""
        off = self.blocks[idx][0]
        nxt = min((b[0] for b in self.blocks if b[0] > off), default=self.hdr['hash_table_offset'])
        return nxt - off

    def _compress(self, content, flags):
        compressed = b'\x02' + zlib.compress(content)
        if flags & 0x01000000:
            return compressed
        sector_size = 512 << self.hdr['sector_size_shift']
        chunks = [b'\x02' + zlib.compress(content[start:start + sector_size])
                  for start in range(0, len(content), sector_size)]
        # 0x04000000（SECTOR_CRC）：表里要多一个空的 CRC 扇区槽。
        # 原生样本（base5 的 t3Terrain 等）都是 n+2 个偏移、最后两个相等；
        # 少了这个槽、flags 却仍置位，游戏会按“文件已损坏”拒绝加载。
        crc_slot = 1 if flags & 0x04000000 else 0
        offsets = []
        pos = (len(chunks) + 1 + crc_slot) * 4
        for chunk in chunks:
            offsets.append(pos)
            pos += len(chunk)
        offsets.append(pos)
        if crc_slot:
            offsets.append(pos)
        return struct.pack('<%dI' % len(offsets), *offsets) + b''.join(chunks)

    def patch_block(self, idx, new_content, note=''):
        """用新内容原位替换块 idx，并同步块表/attributes"""
        self.require_writable()
        off, csize, size, flags = self.blocks[idx]
        room = self._room_for(idx)
        comp = self._compress(new_content, flags) if flags & 0x200 else new_content
        raw_md5 = self.has_trailing_md5(idx)
        needed = len(comp) + (16 if raw_md5 else 0)
        if needed > room:
            raise Exception('块%d 新数据 %dB > 可用 %dB %s' % (idx, needed, room, note))
        b = self.base_off + off
        end = b + needed
        old_end = b + csize + (16 if raw_md5 else 0)
        clear_end = max(end, old_end)
        self.raw[b:clear_end] = b'\x00' * (clear_end - b)
        self.raw[b:b + len(comp)] = comp
        if raw_md5:
            self.raw[b + len(comp):b + len(comp) + 16] = hashlib.md5(comp).digest()
        # 2) 更新块表 csize
        self.blocks[idx] = (off, len(comp), len(new_content), flags)
        # 3) (attributes) 同步
        self._sync_attributes()
        # 4) 块表重加密回写 + 头部 md5
        self._write_block_table()
        return len(comp)

    def relocate_block(self, idx, new_off):
        """把块 idx 的数据原样搬到新偏移（内容不变，仅改块表偏移）"""
        self.require_writable()
        off, csize, size, flags = self.blocks[idx]
        raw_md5 = bool(flags & 0x01000000 and flags & 0x200)
        extent = csize + (16 if raw_md5 else 0)
        src = self.base_off + off
        dst = self.base_off + new_off
        data = bytes(self.raw[src:src + extent])
        self.raw[dst:dst + extent] = data
        self.raw[src:src + extent] = b'\x00' * extent
        self.blocks[idx] = (new_off, csize, size, flags)

    def table_insert_point(self):
        """块区末尾 / 表区起点：新块就写在这里。没有 HET 时取哈希表/块表较早者。"""
        base = self.base_off
        het = struct.unpack_from('<I', self.raw, base + 0x3c)[0]
        if het > 0:
            return het
        hash_pos = struct.unpack_from('<I', self.raw, base + 0x10)[0]
        bt_pos = struct.unpack_from('<I', self.raw, base + 0x14)[0]
        candidates = [v for v in (hash_pos, bt_pos) if v > 0]
        if not candidates:
            raise Exception('缺少表区偏移，无法在块区末尾扩展')
        return min(candidates)

    def grow_tail(self, needed):
        """在块区末尾（HET 表之前）插入 needed 字节，表区整体后移。

        关键：**不动任何已有块的偏移**。块数据与其后 16 字节 MD5 全部留在原地，
        只有 HET/BET/哈希表/块表向后平移。SC2 的块级 MD5 校验与块偏移绑定，
        重排布局会让游戏认为数据被篡改（表现为"无法打开地图"或直接崩溃），
        因此扩展容器比重建布局安全得多。返回空出来的起始偏移。
        """
        base = self.base_off
        het_pos = struct.unpack_from('<I', self.raw, base + 0x3c)[0]
        if het_pos <= 0:
            # 没有 HET 的表（纯 v1 / v4 头但不带 HET-BET）：表区就是哈希表+块表，
            # 插在两者中较早的那个之前，同样只移动表、不动块。
            hash_pos = struct.unpack_from('<I', self.raw, base + 0x10)[0]
            bt_pos = struct.unpack_from('<I', self.raw, base + 0x14)[0]
            candidates = [v for v in (hash_pos, bt_pos) if v > 0]
            if not candidates:
                raise Exception('缺少表区偏移，无法在块区末尾扩展')
            het_pos = min(candidates)
        if needed <= 0:
            return het_pos
        self.raw[base + het_pos:base + het_pos] = b'\x00' * needed
        # 头部里所有指向表区的偏移统一后移
        for off_f in (0x10, 0x14, 0x34, 0x3c):
            v = struct.unpack_from('<I', self.raw, base + off_f)[0]
            if v >= het_pos:
                struct.pack_into('<I', self.raw, base + off_f, v + needed)
        for off_f in (0x08, 0x2c):
            v = struct.unpack_from('<I', self.raw, base + off_f)[0]
            if v:
                struct.pack_into('<I', self.raw, base + off_f, v + needed)
        self.hdr['archive_size'] = int(self.hdr.get('archive_size') or 0) + needed
        for key in ('hash_table_offset', 'block_table_offset'):
            if key in self.hdr:
                self.hdr[key] = int(self.hdr[key]) + needed
        return het_pos

    def _sync_attributes(self):
        if self.attr_idx is None:
            raise Exception('未找到 (attributes)')
        ad = self._decompress(self.attr_idx)
        buf = bytearray(ad)
        struct.pack_into('<I', buf, 0, 100)  # version
        flags = struct.unpack_from('<I', buf, 4)[0]
        pos = 8
        if flags & 0x1:
            for i in range(self.nblocks):
                d = self._decompress(i) if i != self.attr_idx else b''
                struct.pack_into('<I', buf, pos + i * 4, zlib.crc32(d) & 0xFFFFFFFF)
            pos += self.nblocks * 4
        if flags & 0x4:
            for i in range(self.nblocks):
                d = self._decompress(i) if i != self.attr_idx else b'\x00' * 16
                h = hashlib.md5(d).digest() if i != self.attr_idx else b'\x00' * 16
                buf[pos + i * 16: pos + i * 16 + 16] = h
            pos += self.nblocks * 16
        # (attributes) 是未压缩块（csize==size）→ 原位写原始字节
        off, csize, size, flags_b = self.blocks[self.attr_idx]
        assert len(buf) == size, 'attributes 长度变化 %d != %d' % (len(buf), size)
        self.raw[self.base_off + off:self.base_off + off + size] = bytes(buf)
        self.blocks[self.attr_idx] = (off, size, size, flags_b)

    def _sync_bet(self):
        bet_pos = struct.unpack_from('<I', self.raw, self.base_off + 0x34)[0]
        bet_size = struct.unpack_from('<I', self.raw, self.base_off + 0x64)[0]
        if not bet_pos or bet_size < 12:
            return
        bet_pos += self.base_off
        table = bytearray(self.raw[bet_pos:bet_pos + bet_size])
        if table[:4] != b'BET\x1a':
            raise Exception('BET 表签名无效')
        data_size = struct.unpack_from('<I', table, 8)[0]
        if len(table) != data_size + 12:
            raise Exception('BET 表长度无效')
        plain = bytearray(E.decrypt(bytes(table[12:]), E.hash('(block table)', 'TABLE')))
        if len(plain) < 0x4c:
            raise Exception('BET 头过短')
        file_count = struct.unpack_from('<I', plain, 4)[0]
        entry_bits = struct.unpack_from('<I', plain, 0x0c)[0]
        old_entry_bits = entry_bits
        idx_pos, idx_size, idx_cmp, idx_flag = struct.unpack_from('<4I', plain, 0x10)
        cnt_pos, cnt_size, cnt_cmp, cnt_flag = struct.unpack_from('<4I', plain, 0x24)
        flag_count = struct.unpack_from('<I', plain, 0x48)[0]
        if file_count != len(self.blocks):
            raise Exception('BET 文件数不一致: %d != %d' % (file_count, len(self.blocks)))
        flags_off = 0x4c
        masks = [struct.unpack_from('<I', plain, flags_off + i * 4)[0]
                 for i in range(flag_count)]
        # 块偏移可能越过原 BET 的位宽（例如 MapScript 变大把 t3Terrain 推过 32KB）。
        # BET 是文件末尾的最后一张表，尾随还有填充空间；加宽位域、把尾部哈希整体
        # 后移，不改任何块偏移。这样块表和 BET 都保持自洽，游戏仍从块表读文件。
        off_bits = max(1, cnt_pos)
        size_bits = max(1, cnt_size)
        cmp_bits = max(1, cnt_cmp)
        for off, csize, usize, flags in self.blocks:
            off_bits = max(off_bits, off.bit_length())
            size_bits = max(size_bits, usize.bit_length())
            cmp_bits = max(cmp_bits, csize.bit_length())
        old_table_len = (file_count * entry_bits + 7) // 8
        if (off_bits, size_bits, cmp_bits) != (cnt_pos, cnt_size, cnt_cmp):
            entry_bits = off_bits + size_bits + cmp_bits + cnt_flag
            idx_size = off_bits
            idx_cmp = off_bits + size_bits
            idx_flag = off_bits + size_bits + cmp_bits
            new_table_len = (file_count * entry_bits + 7) // 8
            head_end = flags_off + flag_count * 4
            plain2 = (bytearray(plain[:head_end]) + bytearray(new_table_len)
                      + plain[head_end + old_table_len:])
            struct.pack_into('<I', plain2, 0, len(plain2))
            struct.pack_into('<I', plain2, 0x0c, entry_bits)
            struct.pack_into('<I', plain2, 0x10, 0)
            struct.pack_into('<I', plain2, 0x14, idx_size)
            struct.pack_into('<I', plain2, 0x18, idx_cmp)
            struct.pack_into('<I', plain2, 0x1c, idx_flag)
            struct.pack_into('<I', plain2, 0x24, off_bits)
            struct.pack_into('<I', plain2, 0x28, size_bits)
            struct.pack_into('<I', plain2, 0x2c, cmp_bits)
            file_table = bytearray(new_table_len)
            for i, (off, csize, usize, flags) in enumerate(self.blocks):
                base = i * entry_bits
                for value, bitpos, nbits in ((off, 0, off_bits),
                                             (usize, idx_size, size_bits),
                                             (csize, idx_cmp, cmp_bits)):
                    if value >= (1 << nbits):
                        raise Exception('BET 字段超宽: block=%d value=%d bits=%d' %
                                        (i, value, nbits))
                    _write_bits(file_table, base + bitpos, nbits, value)
                try:
                    flag_index = masks.index(flags)
                except ValueError:
                    raise Exception('BET 缺少块标志: 0x%08X' % flags)
                _write_bits(file_table, base + idx_flag, cnt_flag, flag_index)
            plain2[head_end:head_end + new_table_len] = file_table
            new_table = (b'BET\x1a' + struct.pack('<II', 1, len(plain2))
                         + E.encrypt(bytes(plain2), E.hash('(block table)', 'TABLE')))
            if bet_pos + len(new_table) > len(self.raw):
                raise Exception('BET 加宽后超出文件尾')
            # BET 后面通常紧跟哈希表/块表。加宽若直接覆盖，会改写哈希表槽位，
            # 表现为“HET 能查到、经典哈希表查不到某个成员”。这里把 BET 之后的
            # 表区整体右移，只动表、不动任何块偏移。
            delta = max(0, len(new_table) - bet_size)
            if delta:
                insert_at = bet_pos + bet_size
                self.raw[insert_at:insert_at] = b'\x00' * delta
                base = self.base_off
                for off_f in (0x10, 0x14):
                    value = struct.unpack_from('<I', self.raw, base + off_f)[0]
                    if value >= insert_at:
                        struct.pack_into('<I', self.raw, base + off_f,
                                         value + delta)
                for key in ('hash_table_offset', 'block_table_offset'):
                    if int(self.hdr.get(key) or 0) >= insert_at:
                        self.hdr[key] = int(self.hdr[key]) + delta
                self.hdr['archive_size'] = int(self.hdr.get('archive_size') or 0) + delta
                struct.pack_into('<I', self.raw, base + 0x08,
                                 int(self.hdr['archive_size']))
            self.raw[bet_pos:bet_pos + len(new_table)] = new_table
            struct.pack_into('<I', self.raw, self.base_off + 0x64, len(new_table))
            struct.pack_into('<16s', self.raw, self.base_off + 0xa0,
                             hashlib.md5(new_table).digest())
            return
        file_table_off = flags_off + flag_count * 4
        file_table_len = (file_count * entry_bits + 7) // 8
        old_table_len = (file_count * old_entry_bits + 7) // 8
        if file_table_off + file_table_len > len(plain):
            raise Exception('BET 文件表越界（加宽后 %d > %d）' %
                            (file_table_off + file_table_len, len(plain)))
        clear_len = max(old_table_len, file_table_len)
        file_table = bytearray(clear_len)
        for i, (off, csize, size, flags) in enumerate(self.blocks):
            base = i * entry_bits
            for value, bitpos, nbits in ((off, idx_pos, cnt_pos),
                                         (size, idx_size, cnt_size),
                                         (csize, idx_cmp, cnt_cmp)):
                if value >= (1 << nbits):
                    raise Exception('BET 字段超宽: block=%d value=%d bits=%d' %
                                    (i, value, nbits))
                _write_bits(file_table, base + bitpos, nbits, value)
            try:
                flag_index = masks.index(flags)
            except ValueError:
                raise Exception('BET 缺少块标志: 0x%08X' % flags)
            _write_bits(file_table, base + idx_flag, cnt_flag, flag_index)
        plain[file_table_off:file_table_off + clear_len] = file_table
        table[12:] = E.encrypt(bytes(plain), E.hash('(block table)', 'TABLE'))
        self.raw[bet_pos:bet_pos + bet_size] = table
        struct.pack_into('<16s', self.raw, self.base_off + 0xa0,
                         hashlib.md5(bytes(table)).digest())

    # ---------------- 新增成员：块区末尾追加 + 表内原位插入 ----------------
    #
    # 关键约束（2026-12 实测）：块偏移一律不动。新块写到块区末尾（原 HET 位置），
    # 表区整体后移；既有块的 offset 与块后 MD5 保持原值，游戏才能加载。
    #
    # 三张表的分工（实测结论）：
    #   * 经典哈希表：按名字查块的入口。落槽 = TABLE_OFFSET 哈希线性探测
    #     （原生 entry 全部符合，且 slot 前没有空洞），新增只需填 home 起第一个空槽。
    #   * HET：既有条目一律沿用原生字节（自研哈希只对约 44% 的名字成立），
    #     只往空桶插新条目，并同步 max_count / block_table_size。
    #   * BET：按块表重建；尾部每文件 7 字节的 BET 哈希对新增成员补零（算法未知）。

    # ---------------- 精确重建 HET/BET（SC2Diff 语义） ----------------
    #
    # 与旧的“HET 一律不动”不同：这里按 SC2Diff 实测的 64 位名字哈希重建整张
    # HET/BET。已验证：对 36 个命名块、无孤儿块的 v4 地图，重建出的 HET/BET
    # 与原表逐字节相同（AgentEditorFinal / base5 / Base / AgentProbe）。
    # 新增成员后 BET 的 nameHash 数组覆盖全部块；孤儿块（旧 listfile/attributes）
    # 保留在原位、不进 HET，但仍在块表/BET 里占一个条目。

    def _bet_template(self):
        bet_pos = struct.unpack_from('<I', self.raw, self.base_off + 0x34)[0]
        bet_size = struct.unpack_from('<I', self.raw, self.base_off + 0x64)[0]
        if not bet_pos or bet_size < 12:
            return {'unknown08': 16, 'entry_count': 0, 'name_hash_bytes': b'',
                    'bit_total_nh2': 56}
        table = bytes(self.raw[self.base_off + bet_pos:self.base_off + bet_pos + bet_size])
        if table[:4] != b'BET\x1a':
            raise ValueError('BET 表签名无效')
        plain = E.decrypt(table[12:], E.hash('(block table)', 'TABLE'))
        if len(plain) < 76:
            raise ValueError('BET 头过短')
        fields = struct.unpack_from('<19I', plain, 0)
        flag_count = fields[18]
        file_bits_off = 76 + flag_count * 4
        file_bits_len = (fields[3] * fields[1] + 7) // 8
        nh_off = file_bits_off + file_bits_len
        nh_len = fields[17]
        return {
            'unknown08': fields[2],
            'entry_count': fields[1],
            'bit_total_nh2': fields[14],
            'name_hash_bytes': bytes(plain[nh_off:nh_off + nh_len]),
        }

    def _build_het_exact(self, name_to_index, template=None):
        """name_to_index: {block_index: name}，只含仍可被名字查到的块。"""
        pairs = sorted((int(i), n) for i, n in name_to_index.items())
        entry_count = len(pairs)
        if entry_count == 0:
            total = 1
            index_size_total = 1
        else:
            max_index = max(i for i, _ in pairs)
            total = max(1, (entry_count * 4) // 3, entry_count)
            index_size_total = max(1, entry_count.bit_length(),
                                   (max_index + 1).bit_length())
        if (template and template.get('entry_count') == entry_count
                and template.get('total_count', 0) >= entry_count
                and template.get('index_size_total', 0) >= index_size_total):
            total = template['total_count']
            index_size_total = template['index_size_total']
        index_table_size = ((total * index_size_total) + 7) // 8
        name_hashes = bytearray(total)          # 0x00 == HET_ENTRY_FREE
        index_bits = bytearray(b'\xFF' * index_table_size)
        for block_index, name in pairs:
            value = het_name_hash(name, 64)
            bucket = value % total
            start = bucket
            while name_hashes[bucket] != 0:
                bucket = (bucket + 1) % total
                if bucket == start:
                    raise ValueError('HET 哈希表已满')
            name_hashes[bucket] = (value >> 56) & 0xFF
            _write_bits(index_bits, bucket * index_size_total,
                        index_size_total, block_index)
        table_size = 32 + total + index_table_size
        plain = struct.pack('<8I', table_size, entry_count, total, 64,
                            index_size_total, 0, index_size_total,
                            index_table_size)
        plain += bytes(name_hashes) + bytes(index_bits)
        return b'HET\x1a' + struct.pack('<II', 1, len(plain)) + \
            E.encrypt(plain, E.hash('(hash table)', 'TABLE'))

    def _build_bet_exact(self, name_to_index, template=None):
        """按块表重建 BET；孤儿块保留原 nameHash 或补 0。"""
        blocks = self.blocks
        n = len(blocks)
        flags = []
        flag_indexes = []
        for _, _, _, flag in blocks:
            if flag not in flags:
                flags.append(flag)
            flag_indexes.append(flags.index(flag))
        def bits(value):
            return max(1, int(value).bit_length())
        bc_pos = bits(max((b[0] for b in blocks), default=0))
        bc_fsize = bits(max((b[2] for b in blocks), default=0))
        bc_csize = bits(max((b[1] for b in blocks), default=0))
        bc_flag = bits(max(flag_indexes, default=0) + 1)
        bi_pos = 0
        bi_fsize = bc_pos
        bi_csize = bi_fsize + bc_fsize
        bi_flag = bi_csize + bc_csize
        entry_bits = bi_flag + bc_flag
        nh2 = 56
        nh_size = (nh2 * n + 7) // 8
        file_bits = bytearray((entry_bits * n + 7) // 8)
        name_hash_bits = bytearray(nh_size)
        template = template or {}
        template_hashes = template.get('name_hash_bytes', b'')
        for i, (off, csize, fsize, _) in enumerate(blocks):
            base = i * entry_bits
            _write_bits(file_bits, base + bi_pos, bc_pos, off)
            _write_bits(file_bits, base + bi_fsize, bc_fsize, fsize)
            _write_bits(file_bits, base + bi_csize, bc_csize, csize)
            _write_bits(file_bits, base + bi_flag, bc_flag, flag_indexes[i])
            if i in name_to_index:
                value = het_name_hash(name_to_index[i], 64)
                _write_bits(name_hash_bits, nh2 * i, nh2, value & ((1 << nh2) - 1))
            elif template_hashes and (i * nh2 + nh2) <= len(template_hashes) * 8:
                _write_bits(name_hash_bits, nh2 * i, nh2,
                            _read_bits(template_hashes, nh2 * i, nh2))
        table_size = 76 + len(flags) * 4 + len(file_bits) + len(name_hash_bits)
        unknown08 = int(template.get('unknown08', 16))
        head = [table_size, n, unknown08, entry_bits,
                bi_pos, bi_fsize, bi_csize, bi_flag, entry_bits,
                bc_pos, bc_fsize, bc_csize, bc_flag, 0,
                nh2, 0, nh2, len(name_hash_bits), len(flags)]
        body = struct.pack('<19I', *head)
        body += b''.join(struct.pack('<I', flag) for flag in flags)
        body += bytes(file_bits) + bytes(name_hash_bits)
        return b'BET\x1a' + struct.pack('<II', 1, len(body)) + \
            E.encrypt(body, E.hash('(block table)', 'TABLE'))

    def _build_classic_hash(self, name_to_index):
        old = int(self.hdr.get('hash_table_entries') or 64)
        count = max(4, old)
        while count < max(4, len(name_to_index) * 2):
            count <<= 1
        slots = [None] * count
        for index, name in name_to_index.items():
            start = E.hash(name, 'TABLE_OFFSET') & (count - 1)
            probe = 0
            while slots[(start + probe) & (count - 1)] is not None:
                probe += 1
                if probe >= count:
                    raise ValueError('经典哈希表已满')
            slots[(start + probe) & (count - 1)] = (
                E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B'), index)
        out = bytearray()
        for slot in slots:
            if slot is None:
                out += struct.pack('<IIHHI', 0xFFFFFFFF, 0xFFFFFFFF,
                                   0xFFFF, 0xFFFF, 0xFFFFFFFF)
            else:
                out += struct.pack('<IIHHI', slot[0], slot[1], 0, 0, slot[2])
        return count, E.encrypt(bytes(out), E.hash('(hash table)', 'TABLE'))

    def rebuild_tables_exact(self, name_to_index):
        """重写 HET/BET/经典哈希/块表为一段连续表区；所有块偏移不变。"""
        self.require_writable()
        name_to_index = {int(i): n for i, n in name_to_index.items()}
        for index in name_to_index:
            if index < 0 or index >= len(self.blocks):
                raise ValueError('HET 索引越界: %d' % index)
        het_pos = struct.unpack_from('<I', self.raw, self.base_off + 0x3C)[0]
        bet_pos = struct.unpack_from('<I', self.raw, self.base_off + 0x34)[0]
        hash_pos = struct.unpack_from('<I', self.raw, self.base_off + 0x10)[0]
        block_pos = struct.unpack_from('<I', self.raw, self.base_off + 0x14)[0]
        if not het_pos or not bet_pos:
            raise ValueError('地图缺少 HET/BET，不能走精确重建')
        table_start = min(p for p in (het_pos, bet_pos, hash_pos, block_pos) if p > 0)
        for off, csize, _, _ in self.blocks:
            if off + csize > table_start:
                raise ValueError('表区之前仍有块数据，拒绝截断')
        template = self._bet_template()
        het = self._build_het_exact(name_to_index)
        bet = self._build_bet_exact(name_to_index, template)
        hash_count, hash_table = self._build_classic_hash(name_to_index)
        block_table = bytearray()
        for off, csize, size, flags in self.blocks:
            block_table += struct.pack('<IIII', off, csize, size, flags)
        block_table = E.encrypt(bytes(block_table), E.hash('(block table)', 'TABLE'))
        new_het = table_start
        new_bet = new_het + len(het)
        new_hash = new_bet + len(bet)
        new_block = new_hash + len(hash_table)
        end = new_block + len(block_table)
        need = self.base_off + end - len(self.raw)
        if need > 0:
            self.raw.extend(b'\x00' * need)
        self.raw[self.base_off + new_het:self.base_off + new_bet] = het
        self.raw[self.base_off + new_bet:self.base_off + new_hash] = bet
        self.raw[self.base_off + new_hash:self.base_off + new_block] = hash_table
        self.raw[self.base_off + new_block:self.base_off + end] = block_table
        del self.raw[self.base_off + end:]
        struct.pack_into('<I', self.raw, self.base_off + 0x08, end)
        struct.pack_into('<I', self.raw, self.base_off + 0x2C, 0)
        struct.pack_into('<I', self.raw, self.base_off + 0x10, new_hash)
        struct.pack_into('<I', self.raw, self.base_off + 0x14, new_block)
        struct.pack_into('<I', self.raw, self.base_off + 0x18, hash_count)
        struct.pack_into('<I', self.raw, self.base_off + 0x1C, len(self.blocks))
        struct.pack_into('<I', self.raw, self.base_off + 0x34, new_bet)
        struct.pack_into('<I', self.raw, self.base_off + 0x3C, new_het)
        struct.pack_into('<I', self.raw, self.base_off + 0x5C, len(het))
        struct.pack_into('<I', self.raw, self.base_off + 0x64, len(bet))
        self.hdr.update({
            'archive_size': end,
            'hash_table_offset': new_hash,
            'block_table_offset': new_block,
            'hash_table_entries': hash_count,
            'block_table_entries': len(self.blocks),
            'bet_table_offset': new_bet,
            'het_table_offset': new_het,
            'bet_table_size': len(bet),
            'het_table_size': len(het),
        })
        self.sync_header_md5()
        return {'het_size': len(het), 'bet_size': len(bet),
                'hash_entries': hash_count, 'block_count': len(self.blocks),
                'table_start': table_start, 'archive_size': end}

    def _het_tables(self):
        pos = struct.unpack_from('<I', self.raw, self.base_off + 0x3C)[0] + self.base_off
        size = struct.unpack_from('<I', self.raw, self.base_off + 0x5C)[0]
        raw = bytes(self.raw[pos:pos + size])
        if raw[:4] != b'HET\x1a':
            raise Exception('HET 表签名无效')
        plain = bytearray(E.decrypt(raw[12:], E.hash('(hash table)', 'TABLE')))
        fields = list(struct.unpack_from('<8I', plain, 0))
        return pos, raw, plain, fields

    def insert_het_entry(self, name, block_index, bump_counts=True):
        """在原生 HET 里插入一条 (指纹, 块索引)。表大小不变，只改计数与空桶。"""
        from editor_agent import _het_hash
        pos, raw, plain, fields = self._het_tables()
        (table_size, max_count, hash_bytes, hash_bits,
         total_idx, idx_extra, index_bits, block_size) = fields
        if block_index >= (1 << index_bits):
            raise Exception('HET 索引位宽不足（%d 位），无法容纳块 %d' % (index_bits, block_index))
        fps_off = 32
        idx_off = 32 + hash_bytes
        empty = (1 << index_bits) - 1
        value = _het_hash(name)
        bucket = value % hash_bytes
        start = bucket
        while _read_bits(plain, idx_off * 8 + bucket * index_bits, index_bits) != empty:
            bucket = (bucket + 1) % hash_bytes
            if bucket == start:
                raise Exception('HET 哈希表已满，无法插入 %s' % name)
        plain[fps_off + bucket] = value >> 56
        _write_bits(plain, idx_off * 8 + bucket * index_bits, index_bits, block_index)
        fields[0] = len(plain)
        if bump_counts:
            fields[1] = max_count + 1
            fields[7] = max(block_size, block_index + 1)
        struct.pack_into('<8I', plain, 0, *fields)
        new_raw = b'HET\x1a' + struct.pack('<II', 1, len(plain)) + \
            E.encrypt(bytes(plain), E.hash('(hash table)', 'TABLE'))
        if len(new_raw) != len(raw):
            raise Exception('HET 表大小发生变化（%d -> %d），当前实现不支持'
                            % (len(raw), len(new_raw)))
        self.raw[pos:pos + len(new_raw)] = new_raw
        return len(new_raw)

    def alive_block_indices(self):
        """经典哈希表里仍然可查到的块索引集合。"""
        pos, entries, plain = self._classic_hash_table()
        alive = set()
        for i in range(entries):
            blk = struct.unpack_from('<I', plain, i * 16 + 12)[0]
            if blk not in (0xFFFFFFFF, 0xFFFFFFFE):
                alive.add(blk)
        return alive

    def orphan_het_indices(self):
        """HET 里指向"已经查不到"的块的索引（删除/改指向后留下的孤儿）。"""
        pos, raw, plain, fields = self._het_tables()
        (table_size, max_count, hash_bytes, hash_bits,
         total_idx, idx_extra, index_bits, block_size) = fields
        idx_off = 32 + hash_bytes
        empty = (1 << index_bits) - 1
        alive = self.alive_block_indices()
        orphans = set()
        for bucket in range(hash_bytes):
            v = _read_bits(plain, idx_off * 8 + bucket * index_bits, index_bits)
            if v != empty and v not in alive:
                orphans.add(v)
        return orphans

    def deleted_hash_entry(self, name):
        """该名字在经典哈希表里是否已被标记删除（0xFFFFFFFE）。"""
        pos, entries, plain = self._classic_hash_table()
        ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
        for i in range(entries):
            if struct.unpack_from('<II', plain, i * 16) == (ha, hb):
                return struct.unpack_from('<I', plain, i * 16 + 12)[0] == 0xFFFFFFFE
        return False

    def repoint_het_index(self, old_index, new_index):
        """把 HET 里所有等于 old_index 的块索引改成 new_index。

        HET 的桶位置与容量都不动（只改 6 位索引值），避免触发游戏对 HET 的拒绝。
        用于 (listfile)/(attributes) 追加新块后的改指向。
        """
        pos, raw, plain, fields = self._het_tables()
        (table_size, max_count, hash_bytes, hash_bits,
         total_idx, idx_extra, index_bits, block_size) = fields
        idx_off = 32 + hash_bytes
        if new_index >= (1 << index_bits):
            # 索引位宽由 max_count 推出（30 块 -> 5 位，只能到 31）。装不下就跳过，
            # 表结构保持原样；引擎若走经典哈希表仍然能找到新块。
            return 0
        hits = 0
        for bucket in range(hash_bytes):
            bitpos = idx_off * 8 + bucket * index_bits
            if _read_bits(plain, bitpos, index_bits) == old_index:
                _write_bits(plain, bitpos, index_bits, new_index)
                hits += 1
        if not hits:
            return 0
        new_raw = b'HET' + struct.pack('<II', 1, len(plain)) +             E.encrypt(bytes(plain), E.hash('(hash table)', 'TABLE'))
        self.raw[pos:pos + len(new_raw)] = new_raw
        return hits

    def _classic_hash_table(self):
        pos = struct.unpack_from('<I', self.raw, self.base_off + 0x10)[0] + self.base_off
        entries = struct.unpack_from('<I', self.raw, self.base_off + 0x18)[0]
        raw = bytes(self.raw[pos:pos + entries * 16])
        plain = bytearray(E.decrypt(raw, E.hash('(hash table)', 'TABLE')))
        return pos, entries, plain

    def insert_named_hash_entry(self, name, block_index):
        """经典哈希表插入一条 entry：home 起第一个空槽（原生表全部符合该规则）。"""
        pos, entries, plain = self._classic_hash_table()
        ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
        for i in range(entries):
            if struct.unpack_from('<II', plain, i * 16) == (ha, hb):
                struct.pack_into('<HHI', plain, i * 16 + 8, 0, 0, block_index)
                enc = E.encrypt(bytes(plain), E.hash('(hash table)', 'TABLE'))
                self.raw[pos:pos + len(enc)] = enc
                return i
        home = E.hash(name, 'TABLE_OFFSET') & (entries - 1)
        for k in range(entries):
            slot = (home + k) % entries
            if struct.unpack_from('<I', plain, slot * 16 + 12)[0] == 0xFFFFFFFF:
                struct.pack_into('<IIHHI', plain, slot * 16, ha, hb, 0, 0, block_index)
                enc = E.encrypt(bytes(plain), E.hash('(hash table)', 'TABLE'))
                self.raw[pos:pos + len(enc)] = enc
                return slot
        raise Exception('经典哈希表已满，无法插入 %s' % name)

    def mark_hash_entry_deleted(self, name):
        """把经典哈希表里该名字的块索引改成 0xFFFFFFFE（MPQ 的"已删除"标记）。

        查表遇到 0xFFFFFFFE 会继续往后探测，所以不会打断同一簇里其它名字的查找；
        块本身仍留在块表里（偏移不动），只是再也查不到 —— 这就是不移动任何块偏移
        的删除语义。
        """
        pos, entries, plain = self._classic_hash_table()
        ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
        for i in range(entries):
            if struct.unpack_from('<II', plain, i * 16) == (ha, hb):
                struct.pack_into('<HHI', plain, i * 16 + 8, 0, 0, 0xFFFFFFFE)
                enc = E.encrypt(bytes(plain), E.hash('(hash table)', 'TABLE'))
                self.raw[pos:pos + len(enc)] = enc
                self.sync_header_md5()
                return True
        return False

    def _shift_fields_from(self, start, delta):
        """把头部里所有 >= start 的表区偏移加上 delta。"""
        base = self.base_off
        for off_f in (0x10, 0x14, 0x34, 0x3C):
            v = struct.unpack_from('<I', self.raw, base + off_f)[0]
            if v and v >= start:
                struct.pack_into('<I', self.raw, base + off_f, v + delta)

    def append_block(self, name, content, flags=0x81000200):
        """把新成员作为新块追加到块区末尾（原 HET 位置）。返回块索引。

        只做块本身：调用方随后要重建/写回 BET、块表并把新名字写进经典哈希表与 HET。
        """
        self.require_writable()
        if self._find_named_block(name) is not None:
            raise Exception('成员已存在: %s' % name)
        payload = self._compress(content, flags) if flags & 0x200 else bytes(content)
        if flags & 0x200 and flags & 0x01000000 and len(payload) >= len(content):
            # 压不动就按原始字节存（csize == size），但保留 COMPRESSED 位：
            # 原生 (attributes) 就是这个形态（flags=0x81000200 + csize==size）。
            # 反过来（csize > size）游戏会判容器非法，直接"无法打开地图"。
            payload = bytes(content)
        raw_md5 = bool(flags & 0x01000000 and flags & 0x200)
        needed = len(payload) + (16 if raw_md5 else 0)
        het_pos = self.table_insert_point()
        new_off = self.grow_tail(needed)
        if new_off != het_pos:
            raise Exception('grow_tail 返回值异常: %d != %d' % (new_off, het_pos))
        self.raw[new_off:new_off + len(payload)] = payload
        if raw_md5:
            self.raw[new_off + len(payload):new_off + needed] = hashlib.md5(payload).digest()
        index = len(self.blocks)
        self.blocks.append((new_off, len(payload), len(content), flags))
        self.nblocks = len(self.blocks)
        return index

    def rebuild_het_bet_hashtable(self, new_members):
        """写完新块后统一重建表区：BET/块表按新块表重算，经典哈希表与 HET 只插入。

        new_members: [(name, block_index), ...]，按追加顺序。
        BET 变长需要额外空间，所以在 BET 起始处插空，随后整体重排
        BET → 经典哈希表 → 块表；HET 在这之前，不受影响。
        """
        from editor_agent import _build_bet
        base = self.base_off
        bet_pos = struct.unpack_from('<I', self.raw, base + 0x34)[0]
        bet_size = struct.unpack_from('<I', self.raw, base + 0x64)[0]
        hash_pos = struct.unpack_from('<I', self.raw, base + 0x10)[0]
        hash_entries = struct.unpack_from('<I', self.raw, base + 0x18)[0]
        bt_pos = struct.unpack_from('<I', self.raw, base + 0x14)[0]
        old_bt_len = len(self.blocks) - len(new_members)
        bet_new = _build_bet(self, self.blocks) if bet_pos else None
        bet_growth = (len(bet_new) - bet_size) if bet_new else 0
        table_growth = 16 * len(new_members)
        if bet_growth:
            # BET 在经典哈希表/块表之前，就地插空把自己变长的部分让出来
            self.raw[base + bet_pos:base + bet_pos] = b'\x00' * bet_growth
            for off_f, value in ((0x10, hash_pos + bet_growth), (0x14, bt_pos + bet_growth)):
                struct.pack_into('<I', self.raw, base + off_f, value)
            self.hdr['hash_table_offset'] = hash_pos + bet_growth
            self.hdr['block_table_offset'] = bt_pos + bet_growth
        if table_growth:
            # 块表变长只能加在文件末尾（插在前面会把表头位置越推越远）
            self.raw.extend(b'\x00' * table_growth)
        if bet_growth or table_growth:
            struct.pack_into('<I', self.raw, base + 0x08, len(self.raw))
            struct.pack_into('<I', self.raw, base + 0x2C, 0)
        # BET（无 BET 的图跳过）
        if bet_new:
            self.raw[base + bet_pos:base + bet_pos + len(bet_new)] = bet_new
            struct.pack_into('<I', self.raw, base + 0x64, len(bet_new))
        # 经典哈希表插入（游戏按名字查块的入口）
        for name, index in new_members:
            self.insert_named_hash_entry(name, index)
        # 实验开关：只往 HET 空桶插条目、不改 max_count/block_table_size
        if os.environ.get("SC2_HET_INSERT") and het_pos_rel:
            for name, index in new_members:
                if not name.startswith("("):
                    try:
                        self.insert_het_entry(name, index, bump_counts=False)
                    except Exception as exc:
                        print("  [het] 插入失败 %s: %s" % (name, exc))
        # HET 一律不动。2026-12 实测（ab_probe 判据）：
        #   只把 HET 的 max_count/block_table_size 从 36 改成 37、再往空桶插一条，
        #   游戏就报"无法打开地图"；而**整张 HET 原样保留**、块表 37 条时正常进图。
        #   也就是说引擎不把 HET 与块数做一致性校验，但会拒绝被改写过的 HET
        #   （哈希桶/容量语义未知，见 analysis/scratch/het_* 的对照实验）。
        #   代价：新增成员只在经典哈希表里可见，不再出现在 HET。
        # 块表
        struct.pack_into('<I', self.raw, base + 0x1C, len(self.blocks))
        self._write_block_table()
        self.sync_header_md5()

    def sync_header_md5(self):
        """按原生 map 的约定重算头部 5 个 MD5（0x70/0x80/0xA0/0xB0/0xC0）。"""
        base = self.base_off
        hsize = self.hdr.get('hash_table_entries') or 64
        hs = base + struct.unpack_from('<I', self.raw, base + 0x10)[0]
        boff = base + struct.unpack_from('<I', self.raw, base + 0x14)[0]
        bet_pos_rel = struct.unpack_from('<I', self.raw, base + 0x34)[0]
        het_pos_rel = struct.unpack_from('<I', self.raw, base + 0x3C)[0]
        bet_pos = base + bet_pos_rel
        bet_size = struct.unpack_from('<I', self.raw, base + 0x64)[0]
        het_pos = base + het_pos_rel
        het_size = struct.unpack_from('<I', self.raw, base + 0x5C)[0]
        block_enc = bytes(self.raw[boff:boff + self.nblocks * 16])
        hash_enc = bytes(self.raw[hs:hs + hsize * 16])
        bet = bytes(self.raw[bet_pos:bet_pos + bet_size])
        het = bytes(self.raw[het_pos:het_pos + het_size])
        struct.pack_into('<16s', self.raw, base + 0x70, hashlib.md5(block_enc).digest())
        struct.pack_into('<16s', self.raw, base + 0x80, hashlib.md5(hash_enc).digest())
        if bet_pos_rel:
            struct.pack_into('<16s', self.raw, base + 0xA0, hashlib.md5(bet).digest())
        if het_pos_rel:
            struct.pack_into('<16s', self.raw, base + 0xB0, hashlib.md5(het).digest())
        struct.pack_into('<16s', self.raw, base + 0xC0,
                         hashlib.md5(bytes(self.raw[base:base + 0xC0])).digest())

    def _write_block_table(self):
        """重加密块表/BET 回写并同步头部摘要"""
        bb = bytearray()
        for b in self.blocks:
            bb += struct.pack('<IIII', b[0], b[1], b[2], b[3])
        enc = E.encrypt(bytes(bb), E.hash('(block table)', 'TABLE'))
        assert len(enc) == len(bb)
        boff = self.base_off + self.hdr['block_table_offset']
        if boff + len(enc) > len(self.raw):
            self.raw.extend(b'\x00' * (boff + len(enc) - len(self.raw)))
        self.raw[boff:boff + len(enc)] = enc
        self._sync_bet()
        self.sync_header_md5()

    def save(self, out_path=None):
        out = out_path or self.path
        with open(out, 'wb') as f:
            f.write(bytes(self.raw))
        return out

    def read_file(self, name):
        idx = self._find_named_block(name)
        if idx is None:
            return None
        return self._decompress(idx, name=name)


def patch_script_resources(src_path, dst_path=None,
                           minerals=50000, gas=5000, player=1):
    """向 MapScript.galaxy 的 MeleeInitResources() 后注入资源设置"""
    m = MPQInPlace(src_path)
    script = m.read_file('MapScript.galaxy').decode('utf-8')
    # 剥掉纯注释横幅行（省空间，功能无损）
    lines = [ln for ln in script.split('\r\n')
             if not ln.strip().startswith('//====') and ln.strip() not in ('//', '')]
    script = '\r\n'.join(lines)
    anchor = 'MeleeInitResources();'
    assert anchor in script, '脚本中找不到锚点'
    inject = (
        'MeleeInitResources();\r\n'
        '    PlayerModifyPropertyInt(%d, c_playerPropMinerals, c_playerModifySet, %d);\r\n'
        '    PlayerModifyPropertyInt(%d, c_playerPropGas, c_playerModifySet, %d);\r\n'
    ) % (player, minerals, player, gas)
    new = script.replace(anchor, inject, 1)
    if new == script:
        raise Exception('注入失败(锚点替换未生效)')
    idx = m.script_idx
    comp_len = len(b'\x02' + zlib.compress(new.encode('utf-8'), 9))
    # 1) (attributes) 未压缩块（728B）先搬到真实尾部空闲区
    #    （原位置 23773..24501 腾出，可作干涉块的安置区）
    attr_idx = m.attr_idx
    aoff = m.blocks[attr_idx][0]
    attr_new = m.hdr['hash_table_offset'] - m.blocks[attr_idx][2]  # 25272-728=24544
    m.relocate_block(attr_idx, attr_new)
    # 2) 搬迁挡路的干涉块（脚本块与 脚本+comp_len 之间的单单元块）到旧 attributes 区
    off, csize, size, flags = m.blocks[idx]
    moved = []
    park = aoff + 80   # 旧 attributes 区内部安置位（已腾空）
    for j in range(len(m.blocks)):
        if j == idx or m.blocks[j][0] <= off:
            continue
        b = m.blocks[j]
        if b[0] < off + comp_len and b[3] & 0x01000000:
            m.relocate_block(j, park)
            moved.append((j, b[1]))
            park += b[1] + 16
        if m._room_for(idx) >= comp_len:
            break
    print('搬迁:', moved, 'attributes->', hex(attr_new), 'room now', m._room_for(idx))
    if comp_len > m._room_for(idx):
        raise Exception('搬迁后仍不足: %d < %d' % (m._room_for(idx), comp_len))
    n = m.patch_block(idx, new.encode('utf-8'), 'script')
    out = m.save(dst_path)
    return out, n


if __name__ == '__main__':
    src = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp.SC2Map'
    dst = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_rich.SC2Map'
    out, n = patch_script_resources(src, dst)
    print('补丁完成:', out, '新csize=', n)
    # 校验
    a2 = MPQArchive(out)
    s = a2.read_file('MapScript.galaxy').decode('utf-8')
    assert 'PlayerModifyPropertyInt(1' in s, '回读缺注入'
    print('回读校验: 注入存在 ✓')
    a1 = MPQArchive(src)
    ok = 0
    for name in ['Base.SC2Data\\GameData\\AbilData.xml', 'Base.SC2Data\\GameData\\UnitData.xml',
                 'Base.SC2Data\\GameData\\ButtonData.xml', 'Triggers', 'Objects', 'DocumentHeader']:
        if a1.read_file(name) == a2.read_file(name):
            ok += 1
    print('其余文件一致性: %d/6' % ok)
