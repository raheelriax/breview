import ctypes, os, subprocess, time
from contextlib import contextmanager
from pathlib import Path

from platforms.contract import Features, Platform

ANIMATIONS = 0x1042


class Windows(Platform):
    name = "Windows"
    features = Features(copy=True, links=True)
    installs = {"gh": "winget install --id GitHub.cli", "glab": "winget install --id GLab.GLab", "ollama": "winget install --id Ollama.Ollama"}

    def __init__(self):
        """Programs are never taken from the current folder, which can be a repository under review."""
        os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"

    @contextmanager
    def alone(self, file):
        import msvcrt
        while True:
            try:
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError:
                time.sleep(0.2)
        try:
            yield
        finally:
            file.seek(0)
            msvcrt.locking(file.fileno(), msvcrt.LK_UNLCK, 1)

    def copy(self, text):
        subprocess.run([Path(os.environ["SystemRoot"]) / "System32/clip.exe"], input=text.encode("utf-16"), check=True, timeout=5)

    def open(self, link):
        os.startfile(link)

    def still(self):
        on = ctypes.c_int(1)
        return bool(ctypes.windll.user32.SystemParametersInfoW(ANIMATIONS, 0, ctypes.byref(on), 0)) and not on.value

    def first_weekday(self):
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Control Panel\International") as key:
                return int(winreg.QueryValueEx(key, "iFirstDayOfWeek")[0]) % 7
        except (OSError, ValueError):
            return 0
