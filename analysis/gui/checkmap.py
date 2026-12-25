import sys
sys.path.insert(0, '.')
from mpyq import MPQArchive
import hashlib, os
base = r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod'
for f in ['coop_melee.SC2Map', 'coop_melee_exp.SC2Map']:
    p = os.path.join(base, f)
    h = hashlib.md5(open(p,'rb').read()).hexdigest()
    a = MPQArchive(p)
    files = [s for s in a.read_file('(listfile)').decode('utf-8','replace').split('\r\n') if s.strip()]
    print('=== %s md5=%s files=%d' % (f, h[:12], len(files)))
    ud_path = 'Base.SC2Data' + chr(92) + 'GameData' + chr(92) + 'UnitData.xml'
    ab_path = 'Base.SC2Data' + chr(92) + 'GameData' + chr(92) + 'AbilData.xml'
    try:
        ud = a.read_file(ud_path)
        print('  UnitData:', len(ud) if ud else '无')
        if ud: print('  ', ud.decode('utf-8','replace')[:250].replace(chr(10), ' | '))
    except Exception as e:
        print('  UnitData 读失败:', e)
    try:
        ab = a.read_file(ab_path)
        print('  AbilData:', len(ab), '| Train5 在:', b'FenixTaldarinImmortal' in ab, '| VoidImmortal:', b'VoidImmortalShieldRestore' in ab)
    except Exception as e:
        print('  AbilData 读失败:', e)
