"""PINOCCHIO in the Windows tray: the server runs hidden, a "P" icon sits next to the clock.

    pinocchio-tray            (installed by `pip install -e .`; opens no console window)

It does what start_pinocchio.bat does, without a window:

* the same settings: the model at http://127.0.0.1:1234/v1 with 1,024 output tokens, the
  server on http://127.0.0.1:8000;
* the server's output goes to data/logs/server.log (Open server log in the menu);
* if a PINOCCHIO server is already answering on port 8000 (started by the .bat file, say),
  the tray leaves it alone and only watches it.

Menu: Open PINOCCHIO (also a double-click on the icon), server and model status, Restart
server, Open server log, Start with Windows, Quit. "Start with Windows" adds one value under
HKEY_CURRENT_USER\\Software\\Microsoft\\Windows\\CurrentVersion\\Run, the place other tray apps
such as ngrok use; untick it to remove it. Only one tray runs at a time.

Starting LM Studio and loading the model is LM Studio's own job: its settings can start it at
login and load the model on the first request.
"""

from __future__ import annotations

import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any

from pinocchio.core.paths import PROJECT_ROOT, data_dir

SITE = "http://127.0.0.1:8000/"
MODEL = "http://127.0.0.1:1234/v1/models"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
RUN_NAME = "PINOCCHIO"
MUTEX_NAME = "Local\\PINOCCHIO_tray"
CREATE_NO_WINDOW = 0x08000000
LOG_LIMIT = 5 * 1024 * 1024  # start a fresh log past 5 MB (the old one is kept as server.log.1)
POLL_S = 5


def server_env(base: dict[str, str] | None = None) -> dict[str, str]:
    """The environment the server starts with: the launcher's settings on top of this one."""
    env = dict(os.environ if base is None else base)
    env["PYTHONPATH"] = str(PROJECT_ROOT / "src")
    env["PINOCCHIO_LLM_BASE_URL"] = "http://127.0.0.1:1234/v1"
    env["PINOCCHIO_LLM_MAX_TOKENS"] = "1024"
    return env


def console_python() -> str:
    """python.exe next to the running interpreter (the tray itself runs under pythonw.exe)."""
    exe = Path(sys.executable)
    candidate = exe.with_name("python.exe")
    return str(candidate) if candidate.exists() else str(exe)


def server_command(python: str | None = None) -> list[str]:
    return [python or console_python(), "-m", "uvicorn", "pinocchio.web.app:app",
            "--host", "127.0.0.1", "--port", "8000"]


def answering(url: str, timeout: float = 1.5) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=timeout):
            return True
    except Exception:  # noqa: BLE001 - any failure means "not answering"
        return False


def log_path() -> Path:
    return data_dir() / "logs" / "server.log"


def public_url() -> str:
    """Where people reach this server: PINOCCHIO_PUBLIC_URL from the environment or .env."""
    value = os.environ.get("PINOCCHIO_PUBLIC_URL", "").strip()
    if not value:
        try:
            from dotenv import dotenv_values

            value = (dotenv_values(PROJECT_ROOT / ".env").get("PINOCCHIO_PUBLIC_URL") or "").strip()
        except Exception:  # noqa: BLE001 - no .env or no dotenv: fall back to the local address
            value = ""
    return (value or SITE).rstrip("/") + "/"


class Server:
    """The PINOCCHIO server this tray started (if it started one)."""

    def __init__(self, python: str | None = None, popen: Any = subprocess.Popen) -> None:
        self._python = python
        self._popen = popen
        self.proc: Any = None

    @property
    def owned(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self) -> str:
        """'already running' (someone else's, left alone), 'running' (ours) or 'started'."""
        if self.owned:
            return "running"
        if answering(SITE):
            return "already running"
        log = log_path()
        log.parent.mkdir(parents=True, exist_ok=True)
        if log.exists() and log.stat().st_size > LOG_LIMIT:
            log.replace(log.with_name("server.log.1"))
        out = open(log, "a", encoding="utf-8")  # noqa: SIM115 - the child keeps it open
        out.write(f"\n===== started by the tray {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        out.flush()
        flags = CREATE_NO_WINDOW if os.name == "nt" else 0
        self.proc = self._popen(server_command(self._python), cwd=str(PROJECT_ROOT), env=server_env(),
                                stdout=out, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                                creationflags=flags)
        return "started"

    def stop(self) -> bool:
        """Stops the server only if this tray started it. True if it stopped one."""
        if not self.owned:
            return False
        self.proc.terminate()
        try:
            self.proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            self.proc.kill()
        self.proc = None
        return True


# --------------------------------------------------------------------------- start with Windows


def run_command(python: str | None = None) -> str:
    """What Windows runs at sign-in: pythonw.exe (no console window) -m pinocchio.tray."""
    exe = Path(python or sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    if python is None and not pythonw.exists():
        pythonw = exe
    return f'"{pythonw}" -m pinocchio.tray'


def _reg(reg: Any = None) -> Any:
    if reg is not None:
        return reg
    import winreg  # Windows only

    return winreg


def autostart_enabled(reg: Any = None) -> bool:
    try:
        r = _reg(reg)
        with r.OpenKey(r.HKEY_CURRENT_USER, RUN_KEY) as key:
            r.QueryValueEx(key, RUN_NAME)
        return True
    except (OSError, ImportError):
        return False


def set_autostart(on: bool, reg: Any = None, command: str | None = None) -> None:
    r = _reg(reg)
    with r.OpenKey(r.HKEY_CURRENT_USER, RUN_KEY, 0, r.KEY_SET_VALUE) as key:
        if on:
            r.SetValueEx(key, RUN_NAME, 0, r.REG_SZ, command or run_command())
        else:
            try:
                r.DeleteValue(key, RUN_NAME)
            except FileNotFoundError:
                pass


# --------------------------------------------------------------------------- the tray icon


def make_image(size: int = 64) -> Any:
    """A purple rounded square with a white "P", drawn here so no image file is needed."""
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, size - 1, size - 1), radius=size // 5, fill=(91, 75, 232, 255))
    u = size / 64
    white = (255, 255, 255, 255)
    d.rectangle((18 * u, 13 * u, 27 * u, 51 * u), fill=white)                     # stem
    d.ellipse((14 * u, 13 * u, 48 * u, 39 * u), fill=white)                        # bowl
    d.ellipse((27 * u, 20 * u, 39 * u, 32 * u), fill=(91, 75, 232, 255))           # hole
    return img


def _single_instance() -> bool:
    """False if another tray is already running (Windows named mutex; elsewhere always True)."""
    if os.name != "nt":
        return True
    import ctypes

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW(None, False, MUTEX_NAME)
    return kernel32.GetLastError() != 183  # ERROR_ALREADY_EXISTS


def main() -> None:
    if not _single_instance():
        webbrowser.open(public_url())  # a second start just opens the site
        return
    import pystray

    server = Server()
    server.start()
    state = {"site": False, "model": False}

    def status_text(_item: Any) -> str:
        return "Server: running" if state["site"] else "Server: starting or stopped"

    def model_text(_item: Any) -> str:
        return "Model: ready" if state["model"] else "Model: not answering (open LM Studio)"

    def open_site(icon: Any, _item: Any) -> None:
        webbrowser.open(public_url())

    def restart(icon: Any, _item: Any) -> None:
        if not server.owned and answering(SITE):
            icon.notify("This server was started outside the tray. Close the window titled "
                        "\"PINOCCHIO backend\", then choose Restart again.", "PINOCCHIO")
            return
        server.stop()
        server.start()
        icon.notify("Restarting the server…", "PINOCCHIO")

    def open_log(icon: Any, _item: Any) -> None:
        path = log_path()
        if path.exists() and os.name == "nt":
            os.startfile(path)  # noqa: S606 - opens the log in the default text editor

    def toggle_autostart(icon: Any, _item: Any) -> None:
        set_autostart(not autostart_enabled())

    def quit_tray(icon: Any, _item: Any) -> None:
        server.stop()
        icon.stop()

    icon = pystray.Icon("PINOCCHIO", make_image(), "PINOCCHIO", menu=pystray.Menu(
        pystray.MenuItem("Open PINOCCHIO", open_site, default=True),
        pystray.MenuItem(status_text, None, enabled=False),
        pystray.MenuItem(model_text, None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Restart server", restart),
        pystray.MenuItem("Open server log", open_log),
        pystray.MenuItem("Start with Windows", toggle_autostart, checked=lambda _item: autostart_enabled()),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Quit (stops the server)", quit_tray),
    ))

    def watch() -> None:
        warned = False
        while True:
            state["site"], state["model"] = answering(SITE), answering(MODEL)
            icon.title = ("PINOCCHIO: " + ("running" if state["site"] else "starting or stopped")
                          + (", model ready" if state["model"] else ", model not answering"))
            if not state["model"] and not warned and state["site"]:
                icon.notify("LM Studio is not answering on port 1234. Open it and load the model, "
                            "or verifications will fail.", "PINOCCHIO")
                warned = True
            if state["model"]:
                warned = False
            icon.update_menu()
            time.sleep(POLL_S)

    def setup(icon: Any) -> None:
        icon.visible = True
        threading.Thread(target=watch, daemon=True).start()

    icon.run(setup=setup)


if __name__ == "__main__":
    main()
