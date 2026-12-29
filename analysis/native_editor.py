# -*- coding: utf-8 -*-
"""启动并截取真实 SC2Editor_x64 窗口（只操作本会话启动的进程）。"""
from __future__ import annotations

import io
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import threading
import time


EDITOR = Path(r"I:\StarCraft II\Support64\SC2Editor_x64.exe")


class NativeEditorError(ValueError):
    pass


class NativeEditorSession:
    def __init__(self, build_root: Path):
        self.build_root = Path(build_root)
        self.lock = threading.RLock()
        self.process: subprocess.Popen | None = None
        self.stage = "idle"
        self.message = ""
        self.copy_path: Path | None = None
        self.source_path: Path | None = None
        self.hwnd = 0
        self.titles: list[str] = []
        self.loaded = False
        self.started = 0.0
        self.shot_path: Path | None = None
        self.uid = "s2_cn"

    @staticmethod
    def _titles_for_pid(pid: int) -> list[tuple[int, str]]:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found: list[tuple[int, str]] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _):
            if not user32.IsWindowVisible(hwnd):
                return True
            proc_id = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(proc_id))
            if proc_id.value != pid:
                return True
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            if title.value:
                found.append((int(hwnd), title.value))
            return True

        user32.EnumWindows(callback, 0)
        return found

    def _alive(self) -> bool:
        return self.process is not None and self.process.poll() is None

    def status(self) -> dict:
        with self.lock:
            running = self._alive()
            stage = self.stage
            if running:
                try:
                    self.titles = [title for _, title in self._titles_for_pid(self.process.pid)]
                except Exception:
                    pass
            if stage == "loaded" and running and self.hwnd:
                import ctypes
                if not ctypes.windll.user32.IsWindow(self.hwnd):
                    self.hwnd = 0
                    self.loaded = False
                    self.stage = "exited"
                    self.message = "编辑器主窗口已关闭"
                    stage = "exited"
            if stage in ("starting", "loaded") and not running:
                stage = "exited"
                if self.message and not self.message.startswith("原生编辑器已"):
                    self.message = "原生编辑器已退出"
                self.loaded = False
            return {
                "stage": stage,
                "running": running,
                "loaded": bool(self.loaded and running),
                "pid": self.process.pid if self.process else None,
                "hwnd": self.hwnd,
                "titles": list(self.titles),
                "message": self.message,
                "source": str(self.source_path) if self.source_path else None,
                "copy": str(self.copy_path) if self.copy_path else None,
                "uid": self.uid,
                "editor": str(EDITOR),
                "elapsed": round(time.time() - self.started, 1) if self.started else 0,
                "hasShot": bool(self.shot_path and self.shot_path.is_file()),
            }

    def open(self, map_path: str | os.PathLike[str], *,
             editor_path: str | None = None, uid: str = "s2_cn", timeout: float = 180.0) -> dict:
        if os.name != "nt":
            raise NativeEditorError("原生编辑器仅支持 Windows")
        with self.lock:
            if self._alive():
                raise NativeEditorError("原生编辑器已在本会话中运行")
            editor = Path(editor_path) if editor_path else EDITOR
            if not editor.is_file():
                raise FileNotFoundError(f"SC2Editor_x64.exe 不存在: {editor}")
            running = subprocess.run(["tasklist", "/FI", "IMAGENAME eq SC2Editor_x64.exe"],
                                     capture_output=True)
            running_text = (running.stdout or b"").decode("mbcs", "replace")
            if "SC2Editor_x64.exe" in running_text:
                raise NativeEditorError("检测到已有 SC2Editor_x64.exe 在运行；为避免干扰，请先手动关闭它")
            source = Path(map_path).resolve()
            if not source.is_file():
                raise NativeEditorError(f"地图不存在: {source}")
            token = secrets.token_hex(5)
            # 放在安装目录 Maps/Test 下，编辑器才能复用本地 CASC 依赖（与既有运行时测试一致）。
            install_test = editor.parent.parent / "Maps" / "Test"
            if editor.parent.name.lower() == "support64" and install_test.is_dir():
                workdir = install_test / ("VibeNative_" + token)
            else:
                workdir = self.build_root / "native" / token
            workdir.mkdir(parents=True, exist_ok=True)
            copy = workdir / source.name
            shutil.copyfile(source, copy)
            self.source_path = source
            self.copy_path = copy
            self.uid = uid or "s2_cn"
            self.hwnd = 0
            self.titles = []
            self.loaded = False
            self.message = "正在启动原生编辑器…"
            self.shot_path = workdir / "native.png"
            self.started = time.time()
            self.stage = "starting"
            self.process = subprocess.Popen(
                [str(editor), str(copy), "-uid", self.uid], cwd=str(editor.parent),
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            pid = self.process.pid
        threading.Thread(target=self._watch, args=(pid, source.name, max(10.0, float(timeout))),
                         daemon=True).start()
        return self.status()

    def _viewport_ready(self, main_hwnd: int) -> bool:
        """确认 3D 视口已真正渲染出内容，避免主窗口刚出现时返回空白视口。"""
        import ctypes
        from ctypes import wintypes
        from PIL import Image, ImageStat
        user32 = ctypes.windll.user32
        g32 = ctypes.windll.gdi32
        gfx = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def child_cb(child, _):
            if not user32.IsWindowVisible(child):
                return True
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(child, cls, 128)
            if cls.value == "GfxViewClass":
                gfx.append(int(child))
            return True

        user32.EnumChildWindows(main_hwnd, child_cb, 0)
        if not gfx:
            return True
        image = self._bitblt_window(user32, g32, gfx[0], Image)
        if image is None:
            return False
        stat = ImageStat.Stat(image.convert("L"))
        if not stat.stddev:
            return False
        return stat.stddev[0] > 8.0

    def _watch(self, pid: int, needle: str, timeout: float) -> None:
        deadline = time.time() + timeout
        while True:
            with self.lock:
                proc = self.process
                if proc is None or proc.pid != pid:
                    return
                if proc.poll() is not None:
                    if self.stage not in ("blocked", "closed"):
                        self.stage = "exited"
                        self.loaded = False
                        self.hwnd = 0
                        self.message = "原生编辑器已退出"
                    return
                try:
                    titles = self._titles_for_pid(pid)
                except Exception:
                    titles = []
                self.titles = [title for _, title in titles]
                blocked = next((h for h, title in titles
                                if "downloading" in title.lower() or "下载" in title), None)
                if blocked:
                    # 依赖不在本地缓存时编辑器会请求大体积下载；默认不擅自下载，直接取消。
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait(timeout=5)
                    self.stage = "blocked"
                    self.loaded = False
                    self.hwnd = 0
                    self.message = "该地图依赖需从战网下载（编辑器弹出 Downloading Data），已自动取消以免大体积下载；请改用依赖已缓存的本地地图，如 build/visual_editor/td_game.SC2Map"
                    return
                tips = next((h for h, title in titles if title == "Editor Tips"), None)
                if tips:
                    import ctypes
                    ctypes.windll.user32.PostMessageW(int(tips), 0x0010, 0, 0)
                main = None
                for hwnd, title in titles:
                    if needle.lower() in title.lower() and "StarCraft II Editor" in title:
                        main = hwnd
                        break
                if main:
                    if not self.loaded or self.hwnd != main:
                        self.hwnd = main
                        if self._viewport_ready(main):
                            self.loaded = True
                            self.stage = "loaded"
                            self.message = "原生编辑器已打开工作副本快照"
                        else:
                            self.loaded = False
                            self.stage = "starting"
                            self.message = "编辑器窗口已出现，等待 3D 视口渲染…"
                elif self.loaded and not main:
                    self.hwnd = 0
                    self.loaded = False
                    self.stage = "exited"
                    self.message = "编辑器主窗口已关闭"
                elif time.time() >= deadline and self.stage == "starting":
                    self.stage = "timeout"
                    self.loaded = False
                    self.message = "等待原生编辑器窗口超时"
            time.sleep(1.0)

    @staticmethod
    def _bitblt_window(user32, g32, hwnd, Image):
        import ctypes
        from ctypes import wintypes
        rect = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rect))
        w, h = int(rect.right), int(rect.bottom)
        if w <= 0 or h <= 0:
            return None
        src = user32.GetDC(hwnd)
        if not src:
            return None
        mem = g32.CreateCompatibleDC(src)
        bmp = g32.CreateCompatibleBitmap(src, w, h)
        old = g32.SelectObject(mem, bmp)
        ok = g32.BitBlt(mem, 0, 0, w, h, src, 0, 0, 0x00CC0020)

        class BIH(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD)]

        bi = BIH()
        bi.biSize = ctypes.sizeof(BIH)
        bi.biWidth = w
        bi.biHeight = -h
        bi.biPlanes = 1
        bi.biBitCount = 32
        buf = ctypes.create_string_buffer(w * h * 4)
        g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
        g32.SelectObject(mem, old)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, src)
        if not ok:
            return None
        return Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")

    def _shot(self, hwnd: int) -> bytes:
        import ctypes
        import io
        from ctypes import wintypes
        from PIL import Image
        user32 = ctypes.windll.user32
        g32 = ctypes.windll.gdi32
        try:
            user32.SetProcessDPIAware()
        except Exception:
            pass
        if user32.IsIconic(hwnd):
            # 最小化时窗口客户区为 0；SW_SHOWNOACTIVATE 只恢复窗口，不抢占前台焦点。
            user32.ShowWindow(hwnd, 4)
            time.sleep(0.35)
        rect = wintypes.RECT()
        user32.GetClientRect(hwnd, ctypes.byref(rect))
        w, h = int(rect.right), int(rect.bottom)
        if w <= 0 or h <= 0:
            raise NativeEditorError("原生编辑器窗口尺寸为 0")
        hdc = user32.GetDC(hwnd)
        mem = g32.CreateCompatibleDC(hdc)
        bmp = g32.CreateCompatibleBitmap(hdc, w, h)
        old = g32.SelectObject(mem, bmp)
        ok = user32.PrintWindow(hwnd, mem, 2)

        class BIH(ctypes.Structure):
            _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG),
                        ("biHeight", wintypes.LONG), ("biPlanes", wintypes.WORD),
                        ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
                        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG),
                        ("biYPelsPerMeter", wintypes.LONG), ("biClrUsed", wintypes.DWORD),
                        ("biClrImportant", wintypes.DWORD)]

        bi = BIH()
        bi.biSize = ctypes.sizeof(BIH)
        bi.biWidth = w
        bi.biHeight = -h
        bi.biPlanes = 1
        bi.biBitCount = 32
        buf = ctypes.create_string_buffer(w * h * 4)
        g32.GetDIBits(mem, bmp, 0, h, buf, ctypes.byref(bi), 0)
        g32.SelectObject(mem, old)
        g32.DeleteObject(bmp)
        g32.DeleteDC(mem)
        user32.ReleaseDC(hwnd, hdc)
        if not ok:
            raise NativeEditorError("PrintWindow 截图失败")
        image = Image.frombuffer("RGBA", (w, h), buf.raw, "raw", "BGRA", 0, 1).convert("RGB")

        # PrintWindow 通常抓不到编辑器的 D3D 视口；再单独对 GfxViewClass 做窗口 DC BitBlt，
        # 把真实 3D 视口贴回主窗口画面，这样即使窗口被遮挡也能拿到完整原生画面。
        gfx_windows = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def child_cb(child, _):
            if not user32.IsWindowVisible(child):
                return True
            cls = ctypes.create_unicode_buffer(128)
            user32.GetClassNameW(child, cls, 128)
            if cls.value == "GfxViewClass":
                gfx_windows.append(int(child))
            return True

        user32.EnumChildWindows(hwnd, child_cb, 0)
        if gfx_windows:
            gfx = gfx_windows[0]
            view = self._bitblt_window(user32, g32, gfx, Image)
            if view is not None:
                main_origin = wintypes.POINT(0, 0)
                user32.ClientToScreen(hwnd, ctypes.byref(main_origin))
                gfx_origin = wintypes.POINT(0, 0)
                user32.ClientToScreen(gfx, ctypes.byref(gfx_origin))
                dx = gfx_origin.x - main_origin.x
                dy = gfx_origin.y - main_origin.y
                vw, vh = view.size
                # 裁剪到主窗口客户区内再粘贴
                sx = max(0, -dx)
                sy = max(0, -dy)
                dx = max(0, dx)
                dy = max(0, dy)
                cw = min(vw - sx, w - dx)
                ch = min(vh - sy, h - dy)
                if cw > 0 and ch > 0:
                    image.paste(view.crop((sx, sy, sx + cw, sy + ch)), (dx, dy))

        out = io.BytesIO()
        image.save(out, format="PNG")
        if self.shot_path:
            self.shot_path.write_bytes(out.getvalue())
        return out.getvalue()

    def capture(self) -> bytes:
        with self.lock:
            if not self._alive() or not self.loaded or not self.hwnd:
                raise NativeEditorError("原生编辑器尚未打开完成")
            return self._shot(self.hwnd)

    def close(self) -> dict:
        with self.lock:
            proc = self.process
            if proc is not None and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            self.loaded = False
            self.hwnd = 0
            self.stage = "closed"
            self.message = "原生编辑器已关闭"
            self.process = None
        return self.status()
