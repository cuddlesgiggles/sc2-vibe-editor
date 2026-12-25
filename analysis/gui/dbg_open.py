import ctypes, os
p = 'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map'
print('exists:', os.path.exists(p))
pb = p.replace('/', chr(92)).encode('mbcs')
print('gbk bytes:', pb)
dll = ctypes.WinDLL(r'F:' + chr(92) + 'projects' + chr(92) + 'starcarft逆向' + chr(92) + 'analysis' + chr(92) + 'stormlib' + chr(92) + 'x64' + chr(92) + 'StormLib.dll')
h = ctypes.c_void_p()
r = dll.SFileOpenArchive(pb, 0, 0, ctypes.byref(h))
print('open r:', r, 'GLE:', ctypes.GetLastError(), 'h:', h.value)
if not r:
    for flags in (0x00000000, 0x000000FF):
        r2 = dll.SFileOpenArchive(pb, 0, flags, ctypes.byref(h))
        print('flags', hex(flags), 'r:', r2, 'GLE:', ctypes.GetLastError())
        if r2:
            break
