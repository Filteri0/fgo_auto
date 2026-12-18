"""device.py：自動尋找 adb、錯誤訊息。不需要模擬器（用假的資料夾和假的 adb 輸出）。"""
import pytest

import device


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    device.set_adb_path("")
    monkeypatch.setattr(device.shutil, "which", lambda name: None)          # PATH 裡沒有 adb
    monkeypatch.setattr(device, "_mumu_dirs_from_registry", lambda: [])
    monkeypatch.setattr(device, "_common_mumu_dirs", lambda: [])
    yield
    device.set_adb_path("")


def _touch(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")
    return path


def test_override_used_when_exists(tmp_path):
    adb = _touch(tmp_path / "custom" / "adb.exe")
    device.set_adb_path(str(adb))
    assert device.find_adb() == str(adb)


def test_override_missing_is_reported(tmp_path):
    device.set_adb_path(str(tmp_path / "nope" / "adb.exe"))
    with pytest.raises(device.AdbNotFound, match="設定頁指定的 adb 不存在"):
        device.find_adb()


def test_path_used_before_mumu(tmp_path, monkeypatch):
    monkeypatch.setattr(device.shutil, "which", lambda name: r"C:\sdk\adb.exe")
    assert device.find_adb() == r"C:\sdk\adb.exe"


def test_found_in_mumu_folder_prefers_shell(tmp_path, monkeypatch):
    """實機：朋友的電腦 PATH 沒有 adb → 從 MuMu 安裝資料夾找，shell\\ 裡的優先（不是 nx_main）。"""
    mumu = tmp_path / "Netease" / "MuMuPlayer"
    _touch(mumu / "nx_main" / "adb.exe")
    shell_adb = _touch(mumu / "nx_device" / "15.0" / "shell" / "adb.exe")
    monkeypatch.setattr(device, "_mumu_dirs_from_registry", lambda: [str(mumu)])
    assert device.find_adb() == str(shell_adb)


def test_common_locations_used_when_registry_empty(tmp_path, monkeypatch):
    mumu = tmp_path / "MuMuPlayer-12.0"
    adb = _touch(mumu / "shell" / "adb.exe")
    monkeypatch.setattr(device, "_common_mumu_dirs", lambda: [str(mumu)])
    assert device.find_adb() == str(adb)


def test_not_found_tells_where_to_set_it():
    with pytest.raises(device.AdbNotFound) as e:
        device.find_adb()
    assert "設定" in str(e.value) and "adb.exe" in str(e.value)


def test_empty_screenshot_explains_emulator_not_running():
    d = object.__new__(device.Device)
    d.serial, d.adb = "127.0.0.1:16384", "adb"
    d._run = lambda *a, **k: b""  # adb 有跑，但模擬器沒開 → 沒有資料
    with pytest.raises(device.AdbError, match="模擬器沒開"):
        d.screenshot()


def test_registry_scan_does_not_crash():
    """真的讀一次 Windows 登錄檔：沒裝 MuMu 也只是回傳空的，不會出錯。"""
    import importlib
    real = importlib.reload(device)
    assert isinstance(real._mumu_dirs_from_registry(), list)
