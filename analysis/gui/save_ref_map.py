# Win32 菜单 API 零鼠标：枚举 File 菜单 -> Save As -> 填路径 -> 保存 -> Test Document
import ctypes, time, sys, subprocess, os, glob
from ctypes import wintypes
sys.stdout.reconfigure(encoding='utf-8', errors='replace')
u32 = ctypes.windll.user32

def find_terr():
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        b = ctypes.create_unicode_buffer(200)
        u32.GetWindowTextW(h, b, 200)
        if 'Terrain' in b.value and u32.IsWindowVisible(h):
            res.append(h)
        return True
    u32.EnumWindows(cb, 0)
    return res[0] if res else None

def enum_menu(hmenu):
    items = []
    n = u32.GetMenuItemCount(hmenu)
    for i in range(n):
        info = ctypes.create_unicode_buffer(100)
        u32.GetMenuStringW(hmenu, i, info, 100, 0x400)  # MF_BYPOSITION
        mid = u32.GetMenuItemID(hmenu, i)
        r = wintypes.RECT()
        u32.GetMenuItemRect(None, hmenu, i, ctypes.byref(r))
        items.append((i, info.value, mid, (r.left, r.top, r.right, r.bottom)))
    return items

terr = find_terr()
print('编辑器', hex(terr))
hmenu = u32.GetMenu(terr)
file_menu = u32.GetSubMenu(hmenu, 0)
print('--- File 菜单项 ---')
for i, name, mid, rect in enum_menu(file_menu):
    print(' ', i, repr(name), 'id=', hex(mid) if mid not in (0xFFFFFFFF,) else 'popup', 'rect=', rect)

# 找 Save As 的菜单 id（名称含 Save As）
saveas_id = None
for i, name, mid, rect in enum_menu(file_menu):
    if 'Save As' in name:
        saveas_id = mid
print('Save As id =', hex(saveas_id) if saveas_id is not None else None)

if saveas_id is None:
    sys.exit(1)

# 弹 Save As 对话框
u32.PostMessageW(terr, 0x0111, saveas_id, 0)  # WM_COMMAND
time.sleep(2)

# 找保存对话框（Qt 对话框，找带 Edit 控件的可见窗口）
def find_save_dialog():
    res = []
    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, lp):
        cls = ctypes.create_unicode_buffer(60)
        u32.GetClassNameW(h, cls, 60)
        b = ctypes.create_unicode_buffer(120)
        u32.GetWindowTextW(h, b, 120)
        if u32.IsWindowVisible(h) and ('Save' in b.value or 'save' in b.value or '另存' in b.value):
            res.append((h, cls.value, b.value))
        return True
    u32.EnumWindows(cb, 0)
    return res

dlg = None
t0 = time.time()
while time.time() - t0 < 8:
    time.sleep(0.5)
    cands = find_save_dialog()
    if cands:
        dlg = cands[0]
        break
print('保存对话框:', dlg)
if not dlg:
    sys.exit(2)

dh, dcls, dtitle = dlg
# 枚举子控件找 Edit
edits = []
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cbe(h, lp):
    cls = ctypes.create_unicode_buffer(60)
    u32.GetClassNameW(h, cls, 60)
    if 'Edit' in cls.value or 'edit' in cls.value.lower() or 'Qt' in cls.value:
        edits.append((int(h), cls.value))
    return True
u32.EnumChildWindows(dh, cbe, 0)
print('Edit控件:', edits[:6])

target = r'I:\StarCraft II\Maps\Test\PureRef.SC2Map'
if edits:
    eh = edits[0][0]
    u32.SetWindowTextW(eh, target)
    time.sleep(0.4)
    print('已填路径')
# 找保存按钮
save_btn = []
@ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
def cbb(h, lp):
    b = ctypes.create_unicode_buffer(80)
    u32.GetWindowTextW(h, b, 80)
    cls = ctypes.create_unicode_buffer(60)
    u32.GetClassNameW(h, cls, 60)
    if cls.value == 'Button':
        save_btn.append((int(h), b.value))
    return True
u32.EnumChildWindows(dh, cbb, 0)
print('按钮:', save_btn[:8])
clicked = False
for hh, t in save_btn:
    if '保存' in t or 'Save' in t:
        u32.SendMessageW(hh, 0x00F5, 0, 0)  # BM_CLICK
        clicked = True
        print('已点保存')
        break
if not clicked and edits:
    # 退路：Edit 里发回车
    u32.PostMessageW(edits[0][0], 0x0102, 0x0D, 0)  # WM_CHAR enter
    print('Edit发回车')
time.sleep(3)
print('文件存在:', os.path.exists(target))
