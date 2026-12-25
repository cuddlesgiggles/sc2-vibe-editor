# 查看exp地图块表详情
import sys, struct, zlib
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')
from mpyq import MPQArchive

path = r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\mod\coop_melee_exp.SC2Map'
a = MPQArchive(path)
hdr = a.header
print('header_size:', hdr['header_size'], 'hash_off:', hdr['hash_table_offset'], 'block_off:', hdr['block_table_offset'])
print('archive_size:', hdr['archive_size'])

targets = ['Base.SC2Data\\GameData\\UnitData.xml',
           'Base.SC2Data\\GameData\\AbilData.xml',
           'Base.SC2Data\\GameData\\ButtonData.xml']
for n in targets:
    data = a.read_file(n)
    print(n, '解压后', len(data), 'B')

print('--- 小块(0<csize<600) ---')
for i, b in enumerate(a.block_table):
    off, csize, size, flags = b
    if 0 < csize < 600:
        print('blk%02d off=%d csize=%d size=%d flags=0x%08X' % (i, off, csize, size, flags))

free = sum(1 for e in a.hash_table if e[4] in (0xFFFFFFFF, 0xFFFF, 0xFFFFFFFE))
print('空闲哈希槽:', free, '/', len(a.hash_table))
