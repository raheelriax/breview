"""Not part of the suite: uses the notifications, the folder dialog and the keyring of a real Linux session. The Linux workflow runs it."""
import os, subprocess, sys, tempfile, threading, time
from pathlib import Path

import platforms

desk = platforms.here()
print(desk.features)
assert all(vars(desk.features).values()), "a tool is missing"


def shown(name):
    """Starts a notification, and gives where its answer will be."""
    answer = []
    threading.Thread(target=lambda: answer.append(desk.notify(name, "Review finished", "o/r #1: 2 notes", "o/r#1")), daemon=True).start()
    until(lambda: name in desk.shown)
    time.sleep(1)
    return answer


def until(ready):
    for _ in range(100):
        if ready():
            return
        time.sleep(0.1)
    raise AssertionError("nothing happened in 10 seconds")


clicked = shown("one")
subprocess.run(["dunstctl", "action"], check=True)
until(lambda: clicked)
assert clicked == [True]
dismissed = shown("two")
desk.dismiss("two")
until(lambda: dismissed)
assert dismissed == [False]
assert subprocess.run(["dunstctl", "count", "displayed"], capture_output=True, text=True).stdout.strip() == "0"
print("notifications: click and dismiss")

with tempfile.TemporaryDirectory() as folder:
    run, said = Path(folder) / "run.sh", Path(folder) / "said"
    run.write_text(f'#!/bin/bash\necho "$@" > {said}\n')
    run.chmod(0o755)
    service = subprocess.Popen([sys.executable, "-c", f"import pathlib, platforms; from platforms import linux; linux.HERE = pathlib.Path({folder!r}); platforms.here().notify('a', 'Left over', 'b', 'o/r#7')"])
    until(lambda: subprocess.run(["dunstctl", "count", "displayed"], capture_output=True, text=True).stdout.strip() == "1")
    service.kill()
    service.wait()
    subprocess.run(["dunstctl", "action"], check=True)
    until(said.exists)
    time.sleep(0.5)
    assert said.read_text() == "o/r#7\n"
print("notifications: a click after quitting starts BReview")

chosen = []
threading.Thread(target=lambda: chosen.append(desk.pick(False, True)), daemon=True).start()
until(lambda: subprocess.run(["xdotool", "search", "--name", "Choose"], capture_output=True).returncode == 0)
time.sleep(2)
subprocess.run(["import", "-window", "root", os.environ["PICTURE"]], check=True)
window = subprocess.run(["xdotool", "search", "--name", "Choose"], capture_output=True, text=True).stdout.split()[-1]
told = subprocess.run(["xdotool", "getwindowgeometry", "--shell", window], capture_output=True, text=True).stdout.split()
at = dict(line.split("=") for line in told)
subprocess.run(["xdotool", "mousemove", str(int(at["X"]) + int(at["WIDTH"]) - 40), str(int(at["Y"]) + int(at["HEIGHT"]) - 30), "click", "1"], check=True)
until(lambda: chosen)
print("folders:", chosen[0])
assert chosen[0] == [os.path.expanduser("~")]

desk.keep_secret("test.example", "SECRET")
assert desk.secret("test.example") == "SECRET"
desk.forget_secret("test.example")
assert desk.secret("test.example") == ""
print("keyring: keeps and forgets")
