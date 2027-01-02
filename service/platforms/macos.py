import re, subprocess, tempfile
from pathlib import Path

from platforms.contract import Features
from platforms.posix import Posix

WEEK = "ObjC.import('Foundation'); $.NSCalendar.currentCalendar.firstWeekday"


ITEM, LONGEST, ABSENT = "BReview", 4000, 44


class MacOS(Posix):
    images = "PNG, JPEG or HEIC"
    name = "macOS"
    features = Features(copy=True, links=True, pictures=True, secrets=True)
    vault = "your Mac's Keychain"
    installs = {"gh": "brew install gh", "glab": "brew install glab", "ollama": "brew install --cask ollama-app"}
    unlock = "ssh-add --apple-use-keychain"

    def copy(self, text):
        subprocess.run(["pbcopy"], input=text.encode(), check=True, timeout=5)

    def open(self, link):
        subprocess.run(["open", link], check=True, timeout=10)

    def square(self, data, side):
        with tempfile.TemporaryDirectory() as folder:
            source, square, small = (Path(folder) / n for n in ("source", "square.png", "small.bmp"))
            source.write_bytes(data)
            asked = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", source], capture_output=True, text=True, timeout=20).stdout
            short = min(int(n) for n in re.findall(r"pixel(?:Width|Height): (\d+)", asked))
            subprocess.run(["sips", "-s", "format", "png", "-c", str(short), str(short), source, "--out", square], check=True, capture_output=True, timeout=20)
            subprocess.run(["sips", "-s", "format", "bmp", "-z", str(side), str(side), square, "--out", small], check=True, capture_output=True, timeout=20)
            return small.read_bytes()

    @staticmethod
    def security(*args, send=""):
        return subprocess.run(["security", *args], input=send, capture_output=True, text=True, timeout=30)

    def secret(self, name):
        done = self.security("find-generic-password", "-s", ITEM, "-a", name, "-w")
        if done.returncode not in (0, ABSENT):
            raise RuntimeError("The Keychain did not give BReview your token. Unlock it, then test again")
        return "" if done.returncode else done.stdout.strip()

    def keep_secret(self, name, text):
        line = f'add-generic-password -U -s "{ITEM}" -a "{name}" -w "{text}"\n'
        if len(line) > LONGEST:
            raise RuntimeError("This token is too long to keep")
        self.security("-i", send=line)

    def forget_secret(self, name):
        self.security("delete-generic-password", "-s", ITEM, "-a", name)

    def still(self):
        return self.asked("defaults", "read", "com.apple.universalaccess", "reduceMotion") == "1"

    def first_weekday(self):
        day = self.asked("osascript", "-l", "JavaScript", "-e", WEEK)
        return (int(day) - 2) % 7 if day.isdigit() else 0
