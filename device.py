"""透過 ADB 截圖、點擊 MuMu 模擬器。

adb.exe 會自動找：設定頁指定的路徑 → PATH → MuMu 安裝資料夾（從 Windows 已安裝程式紀錄、常見位置找）。
所以不用自己把 adb 加進 PATH。
"""
import glob
import os
import random
import shutil
import subprocess
import sys
import time

import cv2
import numpy as np

# 介面的設定頁會設定這個（使用者手動指定的 adb.exe）；空字串 = 自動找
_adb_override = ""
# Windows 上不要每次呼叫 adb 都閃一個黑色主控台視窗（之後打包成 exe 時尤其明顯）
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class AdbError(RuntimeError):
    """ADB 相關的錯誤，訊息是給使用者看的。"""


class AdbNotFound(AdbError):
    pass


def set_adb_path(path: str | None) -> None:
    global _adb_override
    _adb_override = (path or "").strip()


def _mumu_dirs_from_registry() -> list[str]:
    """從 Windows「已安裝的程式」紀錄找 MuMu 的安裝資料夾。"""
    if sys.platform != "win32":
        return []
    import winreg
    found = []
    roots = [(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall")]
    for hive, path in roots:
        try:
            key = winreg.OpenKey(hive, path)
        except OSError:
            continue
        with key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    with winreg.OpenKey(key, winreg.EnumKey(key, i)) as sub:
                        name = str(winreg.QueryValueEx(sub, "DisplayName")[0])
                        if "mumu" not in name.lower():
                            continue
                        for value in ("InstallLocation", "UninstallString", "DisplayIcon"):
                            try:
                                v = str(winreg.QueryValueEx(sub, value)[0]).strip('"').split('",')[0]
                            except OSError:
                                continue
                            d = v if os.path.isdir(v) else os.path.dirname(v)
                            if d and os.path.isdir(d):
                                found.append(d)
                except OSError:
                    continue
    return found


def _common_mumu_dirs() -> list[str]:
    bases = {os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", ""),
             r"C:\Program Files", r"D:\Program Files", r"C:\Netease", r"D:\Netease"}
    dirs = []
    for b in filter(None, bases):
        dirs += glob.glob(os.path.join(b, "Netease", "MuMu*"))
        dirs += glob.glob(os.path.join(b, "MuMu*"))
    return dirs


def _adb_in(folder: str) -> str | None:
    """在 MuMu 資料夾裡找 adb.exe：shell\\ 底下的優先（MuMu 12 / nx_device\\*\\shell）。"""
    hits = glob.glob(os.path.join(folder, "**", "adb.exe"), recursive=True)
    if not hits:
        return None
    hits.sort(key=lambda p: (0 if os.sep + "shell" + os.sep in p else 1, len(p)))
    return hits[0]


def find_adb() -> str:
    """回傳 adb 的路徑；找不到就丟 AdbNotFound（訊息教使用者怎麼指定）。"""
    if _adb_override:
        if os.path.isfile(_adb_override):
            return _adb_override
        raise AdbNotFound(f"設定頁指定的 adb 不存在：{_adb_override}")
    on_path = shutil.which("adb")
    if on_path:
        return on_path
    for folder in _mumu_dirs_from_registry() + _common_mumu_dirs():
        hit = _adb_in(folder)
        if hit:
            return hit
    raise AdbNotFound("找不到 adb.exe。請到「設定」頁的「ADB 程式」按「瀏覽…」，選 MuMu 安裝資料夾裡的 adb.exe"
                      r"（例如 C:\Program Files\Netease\MuMuPlayer\nx_device\15.0\shell\adb.exe）。")


class Device:
    def __init__(self, serial="127.0.0.1:16384"):  # MuMu 預設 port，雷電是 5555
        self.serial = serial
        self.adb = find_adb()
        self._run("connect", serial, with_serial=False)

    def _run(self, *args, with_serial=True) -> bytes:
        cmd = [self.adb, *(["-s", self.serial] if with_serial else []), *args]
        try:
            return subprocess.run(cmd, capture_output=True, creationflags=_NO_WINDOW).stdout
        except FileNotFoundError as e:
            raise AdbNotFound(f"執行 adb 失敗（{self.adb}）：{e}") from e

    def _adb(self, *args):
        return self._run(*args)

    def screenshot(self):
        raw = self._adb("exec-out", "screencap")
        if len(raw) < 16:
            raise AdbError(f"截不到畫面：模擬器沒開，或 ADB 位址 {self.serial} 不對（MuMu 預設 127.0.0.1:16384）。")
        w, h = np.frombuffer(raw[:8], dtype=np.uint32)
        offset = len(raw) - w * h * 4  # header 長度依 Android 版本不同（12 或 16 bytes），從尾端回推
        if offset < 0:
            raise AdbError("截圖資料不完整，請確認模擬器有正常開啟。")
        img = np.frombuffer(raw[offset:], dtype=np.uint8).reshape(h, w, 4)
        return cv2.cvtColor(img, cv2.COLOR_RGBA2BGR)

    def tap(self, x, y, jitter=5):
        # 加隨機偏移和延遲，比較像人在點
        x += random.randint(-jitter, jitter)
        y += random.randint(-jitter, jitter)
        self._adb("shell", "input", "tap", str(x), str(y))
        time.sleep(random.uniform(0.3, 0.6))

    def swipe(self, x1, y1, x2, y2, duration_ms=500):
        self._adb("shell", "input", "swipe", str(x1), str(y1), str(x2), str(y2), str(duration_ms))
        time.sleep(random.uniform(0.8, 1.2))  # 等列表慣性停下來


if __name__ == "__main__":
    print("adb:", find_adb())
    d = Device()
    t = time.time()
    cv2.imwrite("screen.png", d.screenshot())
    print(f"screenshot: {time.time() - t:.2f}s")
