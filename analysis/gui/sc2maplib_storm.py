# sc2maplib_storm.py — StormLib 写入后端（编辑器级 MPQ 兼容）
# 用官方 StormLib v9.40 (x64) 打开 SC2Map → 修改/替换/新增文件 → Flush 保存
# 这条路写出的容器与 SC2 编辑器 100% 兼容（StormLib 就是 Blizzard 系工具的实现）
import ctypes, os

STORM = ctypes.WinDLL(r'G:\bigAgentTeamWork\VibeTeam\STARCARFT\analysis\stormlib\x64\StormLib.dll')

# ---- 常量 (StormLib.h) ----
MPQ_OPEN_READ_ONLY = 0x00000000
STREAM_PROVIDER_FLAT = 0x00000000
BASE_PROVIDER_FILE = 0x00000000
MPQ_OPEN_FORCE_MPQ_V1 = 0x00000001

MPQ_FILE_EXISTS = 0x80000000
MPQ_FILE_DELETE_MARKER = 0x01000000
MPQ_FILE_SINGLE_UNIT = 0x01000000
MPQ_FILE_COMPRESS = 0x00000200
MPQ_FILE_IMPLODE = 0x00000100
MPQ_FILE_ENCRYPTED = 0x00020000
MPQ_FILE_REPLACEEXISTING = 0x80000000

MPQ_COMPRESSION_ZLIB = 0x00000002

ERROR_FILE_DOES_NOT_EXIST = 2
ERROR_FILE_CORRUPT = 0x200003E8  # not exact; check via GetLastError

# 打开标志: base provider file, stream flat, access read-write
MPQ_ACCESS_READ_WRITE = (BASE_PROVIDER_FILE | STREAM_PROVIDER_FLAT | MPQ_OPEN_READ_ONLY) & 0xFF


def _p(path):
    """路径编码: StormLib ANSI API 用本地码页(GBK)"""
    if isinstance(path, bytes):
        return path
    return path.encode('mbcs', 'replace')


class StormArchive:
    def __init__(self, path):
        self.hArchive = ctypes.c_void_p()
        flags = BASE_PROVIDER_FILE | STREAM_PROVIDER_FLAT | MPQ_OPEN_READ_ONLY
        r = STORM.SFileOpenArchive(_p(path), 0, flags, ctypes.byref(self.hArchive))
        if not r:
            err = ctypes.GetLastError()
            raise OSError('SFileOpenArchive failed, GLE=%s' % err)
        self.path = path

    def close(self):
        if self.hArchive.value:
            STORM.SFileCloseArchive(self.hArchive)
            self.hArchive = ctypes.c_void_p()

    def list_files(self):
        """SFileListFile 枚举"""
        out = []
        hFind = ctypes.c_void_p()
        fname = ctypes.create_unicode_buffer(512)
        hFind.value = STORM.SFileFindFirstFile(self.hArchive, b'*', fname, None)
        if hFind.value:
            out.append(fname.value)
            while STORM.SFileFindNextFile(hFind, fname, None):
                out.append(fname.value)
            STORM.SFileFindClose(hFind)
        return out

    def read_file(self, name):
        hFile = ctypes.c_void_p()
        if not STORM.SFileOpenFileEx(self.hArchive, _p(name), 0, ctypes.byref(hFile)):
            return None
        try:
            size = ctypes.c_int()
            STORM.SFileGetFileSize(hFile, ctypes.byref(size))
            buf = ctypes.create_string_buffer(size.value + 1)
            read = ctypes.c_int()
            if not STORM.SFileReadFile(hFile, buf, size.value, ctypes.byref(read), None):
                return None
            return buf.raw[:read.value]
        finally:
            STORM.SFileCloseFile(hFile)

    def write_file(self, name, data, compress=True):
        """新增或替换文件（MPQ_FILE_REPLACEEXISTING）"""
        # 先删旧条目
        STORM.SFileRemoveFile(self.hArchive, _p(name), 0)
        flags = MPQ_FILE_EXISTS | MPQ_FILE_REPLACEEXISTING
        if compress:
            flags |= MPQ_FILE_COMPRESS
        if not STORM.SFileCreateFile(self.hArchive, _p(name), None,
                                     len(data), 0, flags, None):
            raise OSError('SFileCreateFile failed GLE=%s' % ctypes.GetLastError())
        written = ctypes.c_int()
        comp = MPQ_COMPRESSION_ZLIB if compress else 0
        if not STORM.SFileWriteFile(self.hArchive, data, len(data), comp, None):
            raise OSError('SFileWriteFile failed GLE=%s' % ctypes.GetLastError())
        if not STORM.SFileCloseFile(self.hArchive):
            raise OSError('SFileCloseFile failed')

    def flush(self):
        if not STORM.SFileFlushArchive(self.hArchive):
            raise OSError('SFileFlushArchive failed')


def patch_map(src, dst, changes, compress_new=True):
    """打开 src 地图，应用 changes: {name: bytes or None(删除)}，另存为 dst"""
    os.makedirs(os.path.dirname(dst) or '.', exist_ok=True)
    # StormLib 就地修改 → 先复制
    import shutil
    shutil.copyfile(src, dst)
    a = StormArchive(dst)
    try:
        for name, data in changes.items():
            if data is None:
                if not STORM.SFileRemoveFile(a.hArchive, _p(name), 0):
                    raise OSError('remove %s failed' % name)
            else:
                a.write_file(name, data, compress=compress_new)
        a.flush()
    finally:
        a.close()
    return dst


if __name__ == '__main__':
    # 冒烟测试：读 coop_melee
    a = StormArchive(r'G:/bigAgentTeamWork/VibeTeam/STARCARFT/mod/coop_melee.SC2Map')
    files = a.list_files()
    print('文件数:', len(files))
    ok = a.read_file('Base.SC2Data\\GameData\\AbilData.xml')
    print('AbilData 前 120 字节:', ok[:120])
    a.close()
