"""The tray app (v4.1): how it starts the server, and the Start-with-Windows setting.

No real tray icon, server or registry is touched: the server start uses a fake Popen and the
registry a small fake with the same functions as winreg.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from pinocchio import tray
from pinocchio.core.paths import PROJECT_ROOT


def test_server_command_and_settings_match_the_launcher() -> None:
    assert tray.server_command("py.exe") == ["py.exe", "-m", "uvicorn", "pinocchio.web.app:app",
                                             "--host", "127.0.0.1", "--port", "8000"]
    env = tray.server_env({"KEEP": "me", "PINOCCHIO_LLM_BASE_URL": "https://old.ngrok.example/v1"})
    assert env["KEEP"] == "me", "the rest of the environment is kept"
    assert env["PINOCCHIO_LLM_BASE_URL"] == "http://127.0.0.1:1234/v1", "the local model, as start_pinocchio.bat sets"
    assert env["PINOCCHIO_LLM_MAX_TOKENS"] == "1024"
    assert env["PYTHONPATH"] == str(PROJECT_ROOT / "src")


class FakePopen:
    def __init__(self) -> None:
        self.calls: list[tuple[list[str], dict[str, Any]]] = []
        self.running = True

    def __call__(self, cmd: list[str], **kwargs: Any) -> "FakePopen":
        self.calls.append((cmd, kwargs))
        return self

    def poll(self) -> int | None:
        return None if self.running else 0

    def terminate(self) -> None:
        self.running = False

    def wait(self, timeout: float) -> int:
        return 0


def test_a_running_server_is_left_alone(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakePopen()
    monkeypatch.setattr(tray, "answering", lambda url, timeout=1.5: True)
    server = tray.Server("py.exe", popen=fake)
    assert server.start() == "already running" and fake.calls == []
    assert server.stop() is False, "never stops a server it did not start"


def test_starts_hidden_with_a_log(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    fake = FakePopen()
    monkeypatch.setattr(tray, "answering", lambda url, timeout=1.5: False)
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path))
    server = tray.Server("py.exe", popen=fake)
    assert server.start() == "started"
    cmd, kwargs = fake.calls[0]
    assert cmd[0] == "py.exe" and kwargs["cwd"] == str(PROJECT_ROOT)
    assert kwargs["stderr"] is subprocess.STDOUT and kwargs["stdout"].name == str(tmp_path / "logs" / "server.log")
    if tray.os.name == "nt":
        assert kwargs["creationflags"] == tray.CREATE_NO_WINDOW, "no console window"
    assert server.start() == "running", "a second start does not launch another"
    assert server.stop() is True and server.owned is False
    kwargs["stdout"].close()


class FakeReg:
    HKEY_CURRENT_USER, KEY_SET_VALUE, REG_SZ = "HKCU", 2, 1

    def __init__(self) -> None:
        self.values: dict[str, str] = {}

    class _Key:
        def __enter__(self) -> "FakeReg._Key":
            return self

        def __exit__(self, *exc: object) -> None:
            return None

    def OpenKey(self, root: str, path: str, reserved: int = 0, access: int = 0) -> "FakeReg._Key":  # noqa: N802
        assert root == "HKCU" and path == tray.RUN_KEY
        return self._Key()

    def QueryValueEx(self, key: Any, name: str) -> tuple[str, int]:  # noqa: N802
        if name not in self.values:
            raise FileNotFoundError(name)
        return self.values[name], self.REG_SZ

    def SetValueEx(self, key: Any, name: str, reserved: int, kind: int, value: str) -> None:  # noqa: N802
        self.values[name] = value

    def DeleteValue(self, key: Any, name: str) -> None:  # noqa: N802
        if name not in self.values:
            raise FileNotFoundError(name)
        del self.values[name]


def test_start_with_windows_on_and_off() -> None:
    reg = FakeReg()
    assert tray.autostart_enabled(reg) is False
    tray.set_autostart(True, reg, command='"C:\\x\\pythonw.exe" -m pinocchio.tray')
    assert tray.autostart_enabled(reg) is True and reg.values["PINOCCHIO"].endswith("-m pinocchio.tray")
    tray.set_autostart(False, reg)
    tray.set_autostart(False, reg)  # removing twice is fine
    assert tray.autostart_enabled(reg) is False


def test_run_command_uses_pythonw_so_no_console_opens() -> None:
    cmd = tray.run_command(str(Path("C:/proj/.venv/Scripts/python.exe")))
    assert cmd.startswith('"') and "pythonw.exe" in cmd and cmd.endswith('" -m pinocchio.tray')


def test_public_url_and_icon(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINOCCHIO_PUBLIC_URL", "https://pinocchio.example.com")
    assert tray.public_url() == "https://pinocchio.example.com/"
    img = tray.make_image()
    assert img.size == (64, 64) and img.mode == "RGBA"
