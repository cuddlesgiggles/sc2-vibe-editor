# 结构对比：PureRef(健康) vs EditorTest(游戏拒收)
import struct, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
sys.path.insert(0, r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\gui')
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
from mpyq import MPQArchive

def brief(path, tag):
    print('=' * 20, tag, path.split(chr(92))[-1])
    raw = open(path, 'rb').read()
    a = MPQArchive(path)
    h = a.header
    print('size', len(raw), 'header_size', h['header_size'], 'ver', h['format_version'],
          'shift', h['sector_size_shift'], 'hash_entries', h.get('hash_table_entries'),
          'block_entries', h.get('block_table_entries'))
    print('hash_off', h['hash_table_offset'], 'block_off', h['block_table_offset'])
    blocks = [tuple(b) for b in a.block_table]
    names = [s.strip() for s in a.read_file('(listfile)').decode('utf-8', 'replace').split('\r\n') if s.strip()]
    print('文件数(listfile)', len(names), '块数', len(blocks))
    # 未压缩块 (attributes)
    attr_idx = None
    for i, (off, cs, sz, fl) in enumerate(blocks):
        if cs == sz and sz >= 8:
            d = raw[off:off+min(sz, 8)]
            if len(d) >= 4 and struct.unpack_from('<I', d, 0)[0] == 100:
                attr_idx = i
    print('attributes块 idx', attr_idx)
    if attr_idx is not None:
        off, cs, sz, fl = blocks[attr_idx]
        attr = raw[off:off+cs]
        fa = struct.unpack_from('<I', attr, 4)[0]
        nb = struct.unpack_from('<I', attr, 8)[0] if len(attr) > 12 else -1
        print('  attributes flags', hex(fa), '前两DWORD之后首值(疑nblocks)', nb, 'csize', cs)
        # script 块的存储 CRC/MD5 与两种口径
        sidx = None
        from inplace_patch import E
        hsize = h.get('hash_table_entries') or 64
        h0 = E.hash('MapScript.galaxy', 'TABLE_OFFSET') % hsize
        ha, hb = E.hash('MapScript.galaxy', 'HASH_A'), E.hash('MapScript.galaxy', 'HASH_B')
        FREE = (0xFFFFFFFF, 0xFFFF, 0xFFFFFFFE)
        ht = a.hash_table
        for k in range(hsize):
            e = ht[(h0 + k) % hsize]
            if e[0] == ha and e[1] == hb and e[4] not in FREE:
                sidx = e[4]; break
        import zlib, hashlib
        if sidx is not None:
            soff, scs, ssz, sfl = blocks[sidx]
            comp = raw[soff:soff+scs]
            decomp = a.read_file('MapScript.galaxy')
            sc = struct.unpack_from('<I', attr, 8 + sidx*4)[0]
            base = 8 + (len(blocks)*4 if fa & 1 else 0)
            sm = attr[base + sidx*16: base + sidx*16 + 16]
            print('  script blk', sidx, 'off', soff, 'csize', scs, 'size', ssz, 'flags', hex(sfl))
            print('  存储CRC %08X | crc(压缩) %08X | crc(解压) %08X' % (
                sc, zlib.crc32(comp) & 0xFFFFFFFF, zlib.crc32(decomp) & 0xFFFFFFFF))
            print('  存储MD5', sm.hex()[:12], '| md5(压缩)', hashlib.md5(comp).hexdigest()[:12],
                  '| md5(解压)', hashlib.md5(decomp).hexdigest()[:12])
    return names

n1 = brief(r'I:\StarCraft II\Maps\Test\PureRef.SC2Map', '健康保存版')
n2 = brief(r'I:\StarCraft II\Maps\Test\EditorTest.SC2Map', '测试导出版')
print()
print('文件集差异: PureRef独有', sorted(set(n1) - set(n2))[:10])
print('           EditorTest独有', sorted(set(n2) - set(n1))[:10])
