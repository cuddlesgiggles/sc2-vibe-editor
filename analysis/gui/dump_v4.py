# 解析 MPQ header 全部 208 字节（v3+v4 扩展字段）
import struct, sys
sys.stdout.reconfigure(encoding='utf-8', errors='replace')

def dump(path):
    raw = open(path, 'rb').read()
    h = raw[:208]
    names = [
        ('magic', '<4s'), ('header_size', '<I'), ('archive_size', '<I'), ('format_version', '<H'),
        ('sector_size_shift', '<H'), ('hash_table_offset', '<I'), ('block_table_offset', '<I'),
        ('hash_table_entries', '<I'), ('block_table_entries', '<I'),
    ]
    print('===', path)
    pos = 0
    vals = {}
    for n, f in names:
        v = struct.unpack_from(f, h, pos)[0]
        vals[n] = v
        if n == 'magic':
            print(' ', n, v)
            pos += 4
        else:
            print(' ', n, v)
            pos += struct.calcsize(f)
    # v3 扩展 (offset 32..): v1: end 44. v3 继续:
    # BlockTableSize64, HashTableSize64, HiBlockTablePos64, HiBlockTableSize64 (v3, 4x8B = 32B -> offset 32..64)
    # v4 (offset 64..208): ArchiveSize64, BetTablePos64, BetTableSize64, HetTablePos64, HetTableSize64,
    #   HashTablePos64, HashTableSize64, BlockTablePos64, BlockTableSize64, HiBlockTablePos64, HiBlockTableSize64,
    #   RawChunkSize, MD5BlockTablePos64, MD5BlockTableSize64, MD5HashTablePos64, MD5HashTableSize64,
    #   MD5HiBlockTablePos64, MD5HiBlockTableSize64, MD5MutableHeaderPos64, MD5MutableHeaderSize64 (各8B=144B -> 64+144=208) ✓
    v3x = ['BlockTableSize64', 'HashTableSize64', 'HiBlockTablePos64', 'HiBlockTableSize64']
    v4x = ['ArchiveSize64', 'BetTablePos64', 'BetTableSize64', 'HetTablePos64', 'HetTableSize64',
           'HashTablePos64', 'HashTableSize64', 'BlockTablePos64', 'BlockTableSize64',
           'HiBlockTablePos64', 'HiBlockTableSize64', 'RawChunkSize',
           'MD5BlockTablePos64', 'MD5BlockTableSize64', 'MD5HashTablePos64', 'MD5HashTableSize64',
           'MD5HiBlockTablePos64', 'MD5HiBlockTableSize64', 'MD5MutableHeaderPos64', 'MD5MutableHeaderSize64']
    for n in v3x:
        v = struct.unpack_from('<Q', h, pos)[0]; pos += 8
        print('  v3x', n, '=', v)
    for n in v4x:
        v = struct.unpack_from('<Q', h, pos)[0]; pos += 8
        print('  v4x', n, '=', v)
    print('  解析到', pos, '字节 (header_size=%d)' % vals['header_size'])

dump(r'I:\StarCraft II\Maps\Test\EditorTest.SC2Map')
dump(r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee.SC2Map')
