# -*- coding: utf-8 -*-
# 导出图脚本原位补丁（独立模块）
import struct, zlib, hashlib, sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, r'C:\Users\cuddl\AppData\Local\Programs\Python\Python312\Lib\site-packages')


def patch_export_script(path):
    """原位补丁: 向导出图的 MapScript.galaxy 注入资源设置。返回是否成功"""
    from mpyq import MPQArchive
    from inplace_patch import E, FREE
    try:
        a = MPQArchive(path)
        blocks = [tuple(b) for b in a.block_table]
        nblocks = len(blocks)
        attr_idx = None
        raw_head = open(path, 'rb').read()
        for i, b in enumerate(blocks):
            off, csize, size, flags = b
            if csize == size and size >= 8:
                d = raw_head[off:off + size]
                if len(d) >= 8 and struct.unpack_from('<I', d, 0)[0] == 100:
                    attr_idx = i
        script_idx = None
        hsize = a.header.get('hash_table_size') or a.header.get('hash_table_entries') or 64
        h0 = E.hash('MapScript.galaxy', 'TABLE_OFFSET') & (hsize - 1)
        ha, hb = E.hash('MapScript.galaxy', 'HASH_A'), E.hash('MapScript.galaxy', 'HASH_B')
        for k in range(hsize):
            e = a.hash_table[(h0 + k) % hsize]
            if e[0] == ha and e[1] == hb and e[4] not in FREE:
                script_idx = e[4]
                break
        if script_idx is None or attr_idx is None:
            print('补丁: 未找到脚本/attributes块')
            return False
        soff, scsize, ssize, sflags = blocks[script_idx]
        script = a.read_file('MapScript.galaxy').decode('utf-8')
        anchor = 'MeleeInitResources();'
        if anchor not in script:
            print('补丁: 无锚点')
            return False
        inject = ('MeleeInitResources();\r\n'
                  '    PlayerModifyPropertyInt(1, c_playerPropMinerals, c_playerPropOperSetTo, 50000);\r\n'
                  '    PlayerModifyPropertyInt(1, c_playerPropGas, c_playerPropOperSetTo, 5000);\r\n')
        new = script.replace(anchor, inject, 1)
        pad = ssize - len(new.encode('utf-8'))
        if pad < 0:
            # 全剥注释与空行（galaxy 编译器忽略，功能无损）
            lines = [ln for ln in new.split('\r\n')
                     if not ln.strip().startswith('//') and ln.strip()]
            new = '\r\n'.join(lines)
            pad = ssize - len(new.encode('utf-8'))
            if pad < 0:
                print('补丁: 全剥后仍超长')
                return False
        padded = new.encode('utf-8') + b'\r\n' * (pad // 2) + b' ' * (pad - 2 * (pad // 2))
        comp = b'\x02' + zlib.compress(padded, 9)
        if len(comp) > scsize:
            print('补丁: 压缩 %d > csize %d' % (len(comp), scsize))
            return False
        # 等长原位写（不截断文件，游戏并发读安全）
        f = open(path, 'r+b')
        f.seek(soff)
        f.write(comp)
        if len(comp) < scsize:
            f.write(b'\x00' * (scsize - len(comp)))
        aoff, acsize, asize, aflags = blocks[attr_idx]
        f.seek(aoff)
        attr = bytearray(f.read(acsize))
        fa = struct.unpack_from('<I', attr, 4)[0]
        new_crc = zlib.crc32(padded) & 0xFFFFFFFF
        new_md5 = hashlib.md5(padded).digest()
        # 脱毒：flags=0 让引擎跳过 CRC/MD5 校验（PureRef 健康图无 attributes 的等价规避）
        struct.pack_into('<I', attr, 4, 0)
        fa = 0
        if fa & 1:
            struct.pack_into('<I', attr, 8 + script_idx * 4, new_crc)
        if fa & 4:
            base = 8 + (nblocks * 4 if fa & 1 else 0)
            attr[base + script_idx * 16: base + script_idx * 16 + 16] = new_md5
        f.seek(aoff)
        f.write(bytes(attr))
        f.close()
        print('补丁完成: 等长原位写 %dB' % len(comp))
        return True
    except Exception as e:
        print('补丁异常:', e)
        return False
