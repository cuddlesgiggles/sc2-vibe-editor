import ctypes, sys, struct
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
path = r'F:' + chr(92) + 'projects' + chr(92) + 'starcarft逆向' + chr(92) + 'analysis' + chr(92) + 'stormlib' + chr(92) + 'x64' + chr(92) + 'StormLib.dll'
d = open(path, 'rb').read()
# PE header
pe_off = struct.unpack_from('<I', d, 0x3C)[0]
nsec = struct.unpack_from('<H', d, pe_off+6)[0]
opt_size = struct.unpack_from('<H', pe_off:=pe_off+0)[0] if False else struct.unpack_from('<H', d, pe_off+20)[0]
opt_off = pe_off + 24
magic = struct.unpack_from('<H', d, opt_off)[0]
# PE32+ (x64): data directories start at opt_off + 112
dd_off = opt_off + (112 if magic == 0x20b else 96)
export_rva, export_size = struct.unpack_from('<II', d, dd_off)
# section table
sec_off = opt_off + opt_size
secs = []
for i in range(nsec):
    off = sec_off + i*40
    name = d[off:off+8].rstrip(b'\0').decode()
    vsz = struct.unpack_from('<I', d, off+8)[0]
    va = struct.unpack_from('<I', d, off+12)[0]
    rsz = struct.unpack_from('<I', d, off+16)[0]
    roff = struct.unpack_from('<I', d, off+20)[0]
    secs.append((va, vsz, roff))
def rva2off(rva):
    for va, vsz, roff in secs:
        if va <= rva < va+max(vsz, 0x1000):
            return roff + (rva - va)
    return None
eo = rva2off(export_rva)
# IMAGE_EXPORT_DIRECTORY
nfuncs = struct.unpack_from('<I', d, eo+24)[0]
nnames = struct.unpack_from('<I', d, eo+28)[0]
addr_tab, name_tab, ord_tab = struct.unpack_from('<III', d, eo+28)
names_off = rva2off(name_tab)
names = []
for i in range(nnames):
    if names_off + i*4 + 4 > len(d): break
    nrva = struct.unpack_from('<I', d, names_off + i*4)[0]
    no = rva2off(nrva)
    end = d.index(b'\0', no)
    names.append(d[no:end].decode('ascii', 'replace'))
print('导出函数名数:', nnames)
sfile = [n for n in names if 'SFile' in n]
for n in sfile[:40]: print(' ', n)
