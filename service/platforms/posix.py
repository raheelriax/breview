"""What macOS and Linux share."""
import subprocess
from contextlib import contextmanager

from platforms.contract import Platform


class Posix(Platform):
    @staticmethod
    def asked(*command: str) -> str:
        """What a command answers, or nothing when it is not there."""
        try:
            return subprocess.run(command, capture_output=True, text=True, timeout=10).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""

    @contextmanager
    def alone(self, file):
        import fcntl
        fcntl.flock(file, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(file, fcntl.LOCK_UN)
