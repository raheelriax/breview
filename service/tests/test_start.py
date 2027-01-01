"""What the service leaves on disk when it starts."""
import os, socket, subprocess, sys, tempfile, time
from pathlib import Path

from api import server

real, looked = socket.getfqdn, []
socket.getfqdn = lambda name="": looked.append(name) or name
with server.Server(("127.0.0.1", 0), server.Handler) as opened:
    assert opened.server_port > 0 and not looked, "starting must not wait for DNS"
socket.getfqdn = real

with tempfile.TemporaryDirectory() as folder:
    home, port = Path(folder), Path(folder) / "port"
    cache = home / ".cache/breview"
    cache.mkdir(parents=True, mode=0o755)
    running = subprocess.Popen([sys.executable, Path(__file__).parents[1] / "main.py", port, folder], env={**os.environ, "HOME": folder})
    try:
        until = time.time() + 20
        while not (port.exists() and port.read_text()) and time.time() < until:
            time.sleep(0.05)
        assert port.exists() and port.read_text(), "the service did not start"
        modes = {p.name: oct(p.stat().st_mode & 0o777) for p in (cache, cache / "sessions.sqlite", port)}
        assert port.read_text().splitlines()[2:] == ["dark", server.motion(), "violet", "en"]
        assert modes == {"breview": "0o700", "sessions.sqlite": "0o600", "port": "0o600"}, modes
    finally:
        running.kill()
        running.wait()
