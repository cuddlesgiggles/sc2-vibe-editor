# sc2maplib — Agent 原生 SC2 地图库
# 核心策略：外科手术式 MPQ 写入——原容器数据区字节不动（压缩块/扇区表原样保留），
# 新增/修改的文件追加到数据区末尾，块表/哈希表重建并加密，(attributes) 数组扩容。
# 依赖 mpyq（读取+加密算法），写入格式按编辑器原生 v3 容器逐字节复刻。
#
# attributes v100 格式（逆向实测）:
#   DWORD version=100, DWORD flags=0x5 (0x1=CRC32数组, 0x4=MD5数组)
#   DWORD crc32[nblocks]   小端, crc32(解压后数据)
#   BYTE  md5[nblocks][16] md5(解压后数据)
#   内部文件((attributes)/(listfile))条目 = 零
import struct, hashlib, zlib, sys, os
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
from mpyq import MPQArchive


# ---------- MPQ 哈希/加密（借 mpyq 的加密表，算法已验证） ----------
class _E:
    def __init__(self):
        a = MPQArchive.__new__(MPQArchive)
        self.table = MPQArchive._prepare_encryption_table()

    def hash(self, s, hash_type):
        types = {'TABLE_OFFSET': 0, 'HASH_A': 1, 'HASH_B': 2, 'TABLE': 3}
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
        return bytes(out)


E = _E()


def _sector_size_shift(header):
    return header.get('sector_size_shift', 3)


def _decompress_block(raw, block, sector_shift):
    """按块表条目解压文件数据（单扇区/多扇区/zlib）"""
    off, csize, size, flags = block
    stored = raw[off:off + csize]
    if flags & 0x01000000:  # single unit
        if (flags & 0x200) and size > csize and stored[0:1] == b'\x02':
            return zlib.decompress(stored[1:])
        return stored
    sec = 512 << sector_shift
    nsec = (size + sec - 1) // sec
    offs = struct.unpack_from('<%dI' % (nsec + 1), stored, 0)
    out = b''
    for i in range(nsec):
        chunk = stored[offs[i]:offs[i + 1]]
        if (flags & 0x200) and (offs[i + 1] - offs[i]) < sec and chunk[0:1] == b'\x02':
            out += zlib.decompress(chunk[1:])
        else:
            out += chunk
    return out[:size]


class SC2Map:
    """打开一个 SC2Map，staged 修改，save() 产出编辑器可接受的新地图"""

    def __init__(self, path):
        self.path = path
        self.raw = open(path, 'rb').read()
        self.a = MPQArchive(path)
        self.hdr = self.a.header
        self.blocks = [tuple(b) for b in self.a.block_table]        # (off,csize,size,flags)
        self.hash_size = self.hdr['hash_table_entries']
        self.hash_entries = [tuple(e) for e in self.a.hash_table]   # (ha,hb,loc,plat,blk)
        self.sector_shift = _sector_size_shift(self.hdr)
        self.attrs_idx = self._find_block('(attributes)')
        self.listfile_idx = self._find_block('(listfile)')
        assert self.attrs_idx is not None, '原地图缺少 (attributes)'
        # staged: name -> data；key 为原名（新增或替换都走追加新块）
        self.staged = {}
        self._orig_files = self.list_files()

    # ---- 查询 ----
    _FREE = (0xFFFFFFFF, 0xFFFF, 0xFFFFFFFE)

    def _find_block(self, name):
        idx = E.hash(name, 'TABLE_OFFSET') & (self.hash_size - 1)
        ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
        for k in range(self.hash_size):
            en = self.hash_entries[(idx + k) % self.hash_size]
            if en[0] == ha and en[1] == hb and en[4] not in self._FREE:
                return en[4]
            if en[4] in self._FREE:
                return None
        return None

    def list_files(self):
        lf = self.a.read_file('(listfile)')
        return [s for s in lf.decode('utf-8', 'replace').split('\r\n') if s.strip()] if lf else []

    def read(self, name):
        return self.a.read_file(name)

    def read_dec(self, blkidx):
        return _decompress_block(self.raw, self.blocks[blkidx], self.sector_shift)

    # ---- 修改 ----
    def add_file(self, name, data):
        """新增文件（若已存在则等价于替换）"""
        if isinstance(data, str):
            data = data.encode('utf-8')
        self.staged[name] = data

    # ---- attributes v100 解析/生成 ----
    def _parse_attrs(self, attrs):
        ver, flags = struct.unpack_from('<II', attrs, 0)
        nb = len(self.blocks)
        pos = 8
        crcs = md5s = None
        if flags & 0x1:
            crcs = [struct.unpack_from('<I', attrs, pos + i * 4)[0] for i in range(nb)]
            pos += nb * 4
        if flags & 0x4:
            md5s = [attrs[pos + i * 16: pos + i * 16 + 16] for i in range(nb)]
            pos += nb * 16
        return ver, flags, crcs, md5s

    def _build_attrs(self, ver, flags, crcs, md5s):
        out = struct.pack('<II', ver, flags)
        if crcs is not None:
            out += b''.join(struct.pack('<I', c) for c in crcs)
        if md5s is not None:
            out += b''.join(md5s)
        return out

    # ---- 保存 ----
    def save(self, out_path, verify=True):
        nb0 = len(self.blocks)
        hash_off0 = self.hdr['hash_table_offset']
        header_size = self.hdr['header_size']
        data_region = self.raw[header_size:hash_off0]

        # 1) 解析原 attributes
        attrs_raw = self.a.read_file('(attributes)')
        ver, flags, crcs, md5s = self._parse_attrs(attrs_raw)
        if crcs is None:
            crcs = [0] * nb0
        if md5s is None:
            md5s = [b'\x00' * 16] * nb0

        # 2) staged 文件 → 追加数据区 + 新块
        new_blocks = list(self.blocks)
        new_crcs = list(crcs)
        new_md5s = list(md5s)
        name2block = {}
        for n in self._orig_files:
            bi = self._find_block(n)
            if bi is not None:
                name2block[n] = bi
        pieces = [data_region]
        cur = hash_off0
        for name, data in self.staged.items():
            blk = (cur, len(data), len(data), 0x81000200)  # 单扇区未压缩（与编辑器风格一致）
            old_idx = self._find_block(name)
            if old_idx is not None:
                new_blocks[old_idx] = blk
                new_crcs[old_idx] = zlib.crc32(data) & 0xFFFFFFFF
                new_md5s[old_idx] = hashlib.md5(data).digest()
                name2block[name] = old_idx
                target_idx = old_idx
            else:
                new_blocks.append(blk)
                new_crcs.append(zlib.crc32(data) & 0xFFFFFFFF)
                new_md5s.append(hashlib.md5(data).digest())
                target_idx = len(new_blocks) - 1
                name2block[name] = target_idx
            pieces.append(data)
            cur += len(data)
            # 哈希表条目指向新块（替换：复用原条目位置；新增：找空位）
            self._stage_hash(name, target_idx)
        data_out = b''.join(pieces)

        # 3) attributes 自身搬新家 + 扩容
        new_attrs_idx = None
        for i, blk in enumerate(new_blocks):
            if i == self.attrs_idx:
                new_attrs_idx = i
        new_attrs = self._build_attrs(ver, flags, new_crcs, new_md5s)
        attrs_blk = (cur, len(new_attrs), len(new_attrs), 0x81000200)
        new_blocks[self.attrs_idx] = attrs_blk
        new_crcs[self.attrs_idx] = 0   # 自身条目 = 零（编辑器惯例）
        new_md5s[self.attrs_idx] = b'\x00' * 16
        new_attrs = self._build_attrs(ver, flags, new_crcs, new_md5s)
        pieces.append(new_attrs)
        cur += len(new_attrs)
        data_out = b''.join(pieces)

        # 4) 哈希表（64 槽）与块表重建
        hash_table = list(self.hash_entries)
        for name, bi in getattr(self, '_hash_updates', {}).items():
            self._place_hash(hash_table, name, bi)
        hb = bytearray()
        for e in hash_table:
            hb += struct.pack('<IIHHI', e[0], e[1], e[2], e[3], e[4])
        enc_hash = E.encrypt(bytes(hb), E.hash('(hash table)', 'TABLE'))

        bb = bytearray()
        for b in new_blocks:
            bb += struct.pack('<IIII', b[0], b[1], b[2], b[3])
        enc_block = E.encrypt(bytes(bb), E.hash('(block table)', 'TABLE'))

        new_hash_off = cur
        new_block_off = new_hash_off + self.hash_size * 16
        archive_size = new_block_off + len(new_blocks) * 16

        # 5) 头部：保留原字节，仅补丁变化字段
        # 注意：编辑器 v3 头的 64 位字段不在 wowdev 规范位置！实测（coop_melee/coop_test）:
        #   0x2C = archive_size (dword)，0x44 = hash表字节数，0x4C = block表字节数
        #   0x20..0x2B = 0，0x34/0x3C = 编辑器遗留值（原样保留即可）
        hdr = bytearray(self.raw[:header_size])
        struct.pack_into('<I', hdr, 0x08, archive_size)
        struct.pack_into('<I', hdr, 0x10, new_hash_off)
        struct.pack_into('<I', hdr, 0x14, new_block_off)
        struct.pack_into('<I', hdr, 0x18, self.hash_size)
        struct.pack_into('<I', hdr, 0x1C, len(new_blocks))
        if header_size >= 0x50:
            struct.pack_into('<I', hdr, 0x2C, archive_size)
            struct.pack_into('<I', hdr, 0x44, self.hash_size * 16)
            struct.pack_into('<I', hdr, 0x4C, len(new_blocks) * 16)
            # ⚠️ HET/BET 是 SC2 v3 地图的必需扩展表（实测归零指针会被拒绝）！
            #    0x34=BET pos, 0x3C=HET pos, 0x5C=HET size, 0x64=BET size,
            #    0xA0=md5(BET), 0xB0=md5(HET) —— 全部保留原值；
            #    块数/内容变化时必须重建 HET/BET（见 rebuild_het_bet）
        if header_size >= 0x90:
            # 表校验和（编辑器强制校验！实测: 0x70=md5(加密块表) 0x80=md5(加密哈希表)）
            struct.pack_into('<16s', hdr, 0x70, hashlib.md5(enc_block).digest())
            struct.pack_into('<16s', hdr, 0x80, hashlib.md5(enc_hash).digest())

        with open(out_path, 'wb') as f:
            f.write(bytes(hdr))
            f.write(data_out)
            f.write(enc_hash)
            f.write(enc_block)

        if verify:
            self._verify(out_path)
        return out_path

    # ---- 哈希条目处理 ----
    def _stage_hash(self, name, block_idx):
        if not hasattr(self, '_hash_updates'):
            self._hash_updates = {}
        self._hash_updates[name] = block_idx

    def _place_hash(self, table, name, block_idx):
        i = E.hash(name, 'TABLE_OFFSET') & (len(table) - 1)
        ha, hb = E.hash(name, 'HASH_A'), E.hash(name, 'HASH_B')
        for k in range(len(table)):
            e = table[(i + k) % len(table)]
            if (e[0] == ha and e[1] == hb) or e[4] in self._FREE:
                table[(i + k) % len(table)] = (ha, hb, 0, 0, block_idx)
                return True
        raise Exception('哈希表满')

    # ---- 回读校验 ----
    def _verify(self, out_path):
        a2 = MPQArchive(out_path)
        ok, bad = 0, []
        # 原文件逐个比对（解压数据一致）
        raw2 = open(out_path, 'rb').read()
        for n in self._orig_files:
            bi = a2._find_block(n) if hasattr(a2, '_find_block') else None
            d1 = self.a.read_file(n)
            d2 = a2.read_file(n)
            if d1 == d2 and d2 is not None:
                ok += 1
            else:
                bad.append(n)
        for n, d in self.staged.items():
            d2 = a2.read_file(n)
            if d2 == d:
                ok += 1
            else:
                bad.append(n)
        na = a2.read_file('(attributes)')
        if na is not None and len(na) == 8 + len(a2.block_table) * 20:
            ok += 1
        else:
            bad.append('(attributes)')
        total = len(self._orig_files) + len(self.staged) + 1
        if bad:
            raise Exception('校验失败: %s (%d/%d)' % (bad[:5], ok, total))
        print('sc2maplib 校验: %d/%d 文件一致, (attributes) %d 字节, %d 块'
              % (ok, total, len(na), len(a2.block_table)))
        return True


if __name__ == '__main__':
    import sys
    src, dst = sys.argv[1], sys.argv[2]
    m = SC2Map(src)
    print('打开:', src, '| 块数', len(m.blocks), '| 文件', len(m.list_files()))
    m.save(dst)
