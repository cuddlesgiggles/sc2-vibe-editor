# -*- coding: utf-8 -*-
import hashlib
import os
import struct
import sys
import xml.etree.ElementTree as ET
import zlib

from inplace_patch import E, MPQInPlace, _read_bits

SRC = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp.SC2Map'
DST = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp_cost0.SC2Map'
UNIT_DATA = r'Base.SC2Data\GameData\UnitData.xml'
UNIT_ID = 'FenixTaldarinImmortal'


def make_unit_data(data):
    root = ET.fromstring(data)
    unit = root.find("CUnit[@id='%s']" % UNIT_ID)
    if unit is None:
        unit = ET.SubElement(root, 'CUnit', {'id': UNIT_ID})
    for resource in ('Minerals', 'Vespene'):
        cost = unit.find("CostResource[@index='%s']" % resource)
        if cost is None:
            cost = ET.SubElement(unit, 'CostResource', {'index': resource})
        cost.set('value', '0')
    for element in root.iter():
        element.text = None
        element.tail = None
    return ET.tostring(root, encoding='utf-8', xml_declaration=True) + b'\n'


def patch_unit_data_layout(m, content):
    idx = m._find_named_block(UNIT_DATA)
    if idx is None:
        raise Exception('未找到 UnitData 块')
    off, csize, size, flags = m.blocks[idx]
    if flags & 0x200 == 0:
        raise Exception('UnitData 不是压缩块')
    comp = m._compress(content, flags)
    het_pos = struct.unpack_from('<I', m.raw, 0x3C)[0]
    if m.raw[het_pos:het_pos + 4] != b'HET\x1a':
        raise Exception('HET 位置无效')
    affected = sorted((i for i, b in enumerate(m.blocks)
                       if off <= b[0] < het_pos), key=lambda i: m.blocks[i][0])
    if not affected or affected[0] != idx:
        raise Exception('UnitData 不是数据区首块')
    payloads = {i: bytes(m.raw[m.blocks[i][0]:m.blocks[i][0] + m.blocks[i][1]])
                for i in affected if i != idx}
    layout = [(idx, comp)] + [(i, payloads[i]) for i in affected if i != idx]
    total = sum(len(payload) for _, payload in layout)
    if total > het_pos - off:
        raise Exception('重排需要 %dB，可用 %dB' % (total, het_pos - off))
    m.raw[off:het_pos] = b'\x00' * (het_pos - off)
    cursor = off
    for i, payload in layout:
        m.raw[cursor:cursor + len(payload)] = payload
        _, old_csize, old_size, block_flags = m.blocks[i]
        new_size = len(content) if i == idx else old_size
        m.blocks[i] = (cursor, len(payload), new_size, block_flags)
        cursor += len(payload)
    m._sync_attributes()
    m._write_block_table()
    return idx, affected, len(comp), cursor


def validate_attributes(m):
    ad = m._decompress(m.attr_idx)
    version, flags = struct.unpack_from('<II', ad, 0)
    if version != 100:
        raise Exception('attributes 版本异常: %d' % version)
    pos = 8
    internal_zero_blocks = {m.attr_idx, m._find_named_block('(listfile)')}
    for bit, size, name in ((0x1, 4, 'CRC32'), (0x4, 16, 'MD5')):
        if flags & bit == 0:
            continue
        for i in range(m.nblocks):
            expected = ad[pos:pos + size]
            if i in internal_zero_blocks and expected == b'\x00' * size:
                pos += size
                continue
            if i == m.attr_idx:
                actual = b'\x00' * size
            else:
                data = m._decompress(i)
                actual = (zlib.crc32(data) & 0xFFFFFFFF).to_bytes(4, 'little') \
                    if bit == 0x1 else hashlib.md5(data).digest()
            if expected != actual:
                raise Exception('attributes %s 不匹配: block=%d' % (name, i))
            pos += size
    if pos != len(ad):
        raise Exception('attributes 尾部长度异常')


def _attr_content_md5(m):
    """返回 attributes 中的内容 MD5 列表；未启用 MD5 位则返回 None。"""
    ad = m._decompress(m.attr_idx)
    version, flags = struct.unpack_from('<II', ad, 0)
    if version != 100 or not flags & 0x4:
        return None
    pos = 8
    if flags & 0x1:
        pos += 4 * m.nblocks
    return [bytes(ad[pos + i * 16:pos + (i + 1) * 16]) for i in range(m.nblocks)]


def validate_raw_md5(m):
    internal = {m.attr_idx, m._find_named_block('(listfile)')}
    base = getattr(m, 'base_off', 0)
    content_md5 = None
    offsets = sorted(b[0] for b in m.blocks)
    for i, (off, csize, size, flags) in enumerate(m.blocks):
        # 先判断"这个块后面到底有没有 MD5 槽"：没有就跳过，不能拿邻居块的头 16B 当 MD5
        if i not in internal and m.has_trailing_md5(i):
            expected = hashlib.md5(bytes(m.raw[base + off:base + off + csize])).digest()
            actual = bytes(m.raw[base + off + csize:base + off + csize + 16])
            if actual != expected:
                # 判断该块后面是否真的追加了 raw MD5：紧邻下一个块（间隔恰为
                # 16 字节）时按严格校验；否则视为未存储，改用 attributes 的
                # 内容 MD5 校验完整性。
                nxt = next((o for o in offsets if o > off), None)
                tight = nxt is not None and (nxt - (off + csize)) == 16
                if not tight:
                    if content_md5 is None:
                        content_md5 = _attr_content_md5(m)
                    if content_md5 is not None and \
                            content_md5[i] == hashlib.md5(m._decompress(i)).digest():
                        continue
                raise Exception('单文件原始 MD5 不匹配: block=%d' % i)


def validate_tables(m):
    raw = m.raw
    base = getattr(m, 'base_off', 0)
    hsize = m.hdr['hash_table_entries']
    boff = base + m.hdr['block_table_offset']
    block_plain = struct.pack('<%dI' % (m.nblocks * 4),
                              *(value for block in m.blocks for value in block))
    block_enc = E.encrypt(block_plain, E.hash('(block table)', 'TABLE'))
    if raw[boff:boff + len(block_enc)] != block_enc:
        raise Exception('经典块表回读不一致')
    hs = base + m.hdr['hash_table_offset']
    hash_enc = bytes(raw[hs:hs + hsize * 16])
    bet_pos = struct.unpack_from('<I', raw, base + 0x34)[0] + base
    bet_size = struct.unpack_from('<I', raw, base + 0x64)[0]
    het_pos = struct.unpack_from('<I', raw, base + 0x3C)[0] + base
    het_size = struct.unpack_from('<I', raw, base + 0x5C)[0]
    in_range = lambda pos, size: 0 <= pos <= len(raw) and 0 <= size <= len(raw) - pos
    has_bet = bool(bet_size) and in_range(bet_pos, bet_size) \
        and raw[bet_pos:bet_pos + 4] == b'BET\x1a'
    has_het = bool(het_size) and in_range(het_pos, het_size) \
        and raw[het_pos:het_pos + 4] == b'HET\x1a'
    bet = bytes(raw[bet_pos:bet_pos + bet_size]) if has_bet else b''
    het = bytes(raw[het_pos:het_pos + het_size]) if has_het else b''
    checks = [
        (base + 0x70, block_enc),
        (base + 0x80, hash_enc),
        (base + 0xC0, bytes(raw[base:base + 0xC0])),
    ]
    # 没有 HET/BET 的图（纯 v1 头 / v4 头但不带这两张表，或 StormLib 重打包
    # 未写这两张表）：头部字段可能是垃圾值，不能把文件尾部任意切片当表校验。
    if has_bet:
        checks.append((base + 0xA0, bet))
    if has_het:
        checks.append((base + 0xB0, het))
    for offset, data in checks:
        if raw[offset:offset + 16] != hashlib.md5(data).digest():
            raise Exception('头部 MD5 不匹配: 0x%X' % offset)
    if not has_bet:
        return
    if bet[:4] != b'BET\x1a' or len(bet) != struct.unpack_from('<I', bet, 8)[0] + 12:
        raise Exception('BET 表头异常')
    plain = E.decrypt(bet[12:], E.hash('(block table)', 'TABLE'))
    file_count = struct.unpack_from('<I', plain, 4)[0]
    entry_bits = struct.unpack_from('<I', plain, 0x0C)[0]
    idx_pos, idx_size, idx_cmp, idx_flag = struct.unpack_from('<4I', plain, 0x10)
    cnt_pos, cnt_size, cnt_cmp, cnt_flag = struct.unpack_from('<4I', plain, 0x24)
    flag_count = struct.unpack_from('<I', plain, 0x48)[0]
    if file_count != m.nblocks:
        raise Exception('BET 文件数不一致')
    masks = [struct.unpack_from('<I', plain, 0x4C + i * 4)[0]
             for i in range(flag_count)]
    table_off = 0x4C + flag_count * 4
    table_len = (file_count * entry_bits + 7) // 8
    table = plain[table_off:table_off + table_len]
    for i, (off, csize, size, flags) in enumerate(m.blocks):
        base = i * entry_bits
        actual = (
            _read_bits(table, base + idx_pos, cnt_pos),
            _read_bits(table, base + idx_size, cnt_size),
            _read_bits(table, base + idx_cmp, cnt_cmp),
        )
        if actual != (off, size, csize):
            raise Exception('BET 块字段不一致: block=%d %s' % (i, actual))
        flag_index = _read_bits(table, base + idx_flag, cnt_flag)
        if masks[flag_index] != flags:
            raise Exception('BET 块标志不一致: block=%d' % i)


def validate_map(src, dst, unit_idx):
    source = MPQInPlace(src)
    result = MPQInPlace(dst)
    if len(source.raw) != len(result.raw):
        raise Exception('地图文件长度变化')
    changed = []
    for i in range(source.nblocks):
        if source._decompress(i) != result._decompress(i):
            changed.append(i)
    if changed != [unit_idx, result.attr_idx]:
        raise Exception('内容变化块异常: %s' % changed)
    unit = ET.fromstring(result.read_file(UNIT_DATA))
    target = unit.find("CUnit[@id='%s']" % UNIT_ID)
    if target is None:
        raise Exception('UnitData 缺少目标单位')
    for resource in ('Minerals', 'Vespene'):
        cost = target.find("CostResource[@index='%s']" % resource)
        if cost is None or cost.get('value') != '0':
            raise Exception('%s 费用未归零' % resource)
    if result.read_file('MapScript.galaxy') != source.read_file('MapScript.galaxy'):
        raise Exception('MapScript 被意外修改')
    het_pos = struct.unpack_from('<I', source.raw, 0x3C)[0]
    het_size = struct.unpack_from('<I', source.raw, 0x5C)[0]
    if source.raw[het_pos:het_pos + het_size] != result.raw[het_pos:het_pos + het_size]:
        raise Exception('HET 被意外修改')
    validate_attributes(result)
    validate_tables(result)
    return changed


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else SRC
    dst = sys.argv[2] if len(sys.argv) > 2 else DST
    if os.path.abspath(src) == os.path.abspath(dst):
        raise Exception('输出不能覆盖源图')
    m = MPQInPlace(src)
    content = make_unit_data(m.read_file(UNIT_DATA))
    unit_idx, affected, csize, end = patch_unit_data_layout(m, content)
    m.save(dst)
    changed = validate_map(src, dst, unit_idx)
    digest = hashlib.sha256(open(dst, 'rb').read()).hexdigest()
    print('输出:', dst)
    print('UnitData:', len(content), 'B ->', csize, 'B; block', unit_idx)
    print('重排块:', affected, '; 数据区结束:', end)
    print('变化内容块:', changed, '(UnitData + attributes)')
    print('验证: MPQ回读 / attributes CRC+MD5 / BET / 头部MD5 / HET / 其余文件 全部通过')
    print('SHA-256:', digest)


if __name__ == '__main__':
    main()
