import ctypes, os, subprocess, time
from contextlib import contextmanager
from ctypes import wintypes
from pathlib import Path

from platforms import drawing
from platforms.contract import Features, Platform

ANIMATIONS = 0x1042
GENERIC, LOCAL_MACHINE, NOT_FOUND = 1, 2, 1168


class Credential(ctypes.Structure):
    _fields_ = [("flags", wintypes.DWORD), ("kind", wintypes.DWORD), ("target", wintypes.LPWSTR), ("comment", wintypes.LPWSTR), ("written", wintypes.FILETIME), ("size", wintypes.DWORD),
                ("blob", ctypes.POINTER(ctypes.c_char)), ("persist", wintypes.DWORD), ("attribute_count", wintypes.DWORD), ("attributes", ctypes.c_void_p), ("alias", wintypes.LPWSTR), ("user", wintypes.LPWSTR)]


class Windows(Platform):
    name = "Windows"
    features = Features(copy=True, links=True, pictures=drawing.available(), secrets=True)
    vault = "Windows Credential Manager"
    installs = {"gh": "winget install --id GitHub.cli", "glab": "winget install --id GLab.GLab", "ollama": "winget install --id Ollama.Ollama"}

    def __init__(self):
        """Programs are never taken from the current folder, which can be a repository under review."""
        os.environ["NoDefaultCurrentDirectoryInExePath"] = "1"
        self.vault_calls = ctypes.WinDLL("advapi32", use_last_error=True)
        self.vault_calls.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.POINTER(Credential))]
        self.vault_calls.CredWriteW.argtypes = [ctypes.POINTER(Credential), wintypes.DWORD]
        self.vault_calls.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
        self.vault_calls.CredFree.argtypes = [ctypes.c_void_p]
        self.vault_calls.CredFree.restype = None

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

    def square(self, data, side):
        return drawing.square(data, side)

    def secret(self, name):
        found = ctypes.POINTER(Credential)()
        if not self.vault_calls.CredReadW(f"BReview:{name}", GENERIC, 0, ctypes.byref(found)):
            if ctypes.get_last_error() == NOT_FOUND:
                return ""
            raise RuntimeError("Windows did not give BReview your token. Sign in to Windows again, then test again")
        try:
            return ctypes.string_at(found.contents.blob, found.contents.size).decode()
        finally:
            self.vault_calls.CredFree(found)

    def keep_secret(self, name, text):
        data = text.encode()
        kept = Credential(kind=GENERIC, target=f"BReview:{name}", size=len(data), blob=ctypes.create_string_buffer(data, max(len(data), 1)), persist=LOCAL_MACHINE, user="BReview")
        if not self.vault_calls.CredWriteW(ctypes.byref(kept), 0):
            raise RuntimeError("Windows did not keep the token")

    def forget_secret(self, name):
        self.vault_calls.CredDeleteW(f"BReview:{name}", GENERIC, 0)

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
