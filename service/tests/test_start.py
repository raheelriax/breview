"""What the service leaves on disk when it starts."""
import os, subprocess, sys, tempfile, time
from pathlib import Path

with tempfile.TemporaryDirectory() as folder:
    home, port = Path(folder), Path(folder) / "port"
    cache = home / ".cache/breview"
    cache.mkdir(parents=True, mode=0o755)
    running = subprocess.Popen([sys.executable, Path(__file__).parents[1] / "main.py", port, folder], env={**os.environ, "HOME": folder})
    try:
        until = time.time() + 20
        while not (port.exists() and port.read_text()) and time.time() < until:
            time.sleep(0.05)
        modes = {p.name: oct(p.stat().st_mode & 0o777) for p in (cache, cache / "sessions.sqlite", port)}
        assert modes == {"breview": "0o700", "sessions.sqlite": "0o600", "port": "0o600"}, modes
    finally:
        running.kill()
        running.wait()
