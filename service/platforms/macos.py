import re, subprocess, tempfile
from pathlib import Path

from platforms.contract import Features
from platforms.posix import Posix

WEEK = "ObjC.import('Foundation'); $.NSCalendar.currentCalendar.firstWeekday"


class MacOS(Posix):
    name = "macOS"
    features = Features(copy=True, links=True, pictures=True)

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

    def still(self):
        return self.asked("defaults", "read", "com.apple.universalaccess", "reduceMotion") == "1"

    def first_weekday(self):
        day = self.asked("osascript", "-l", "JavaScript", "-e", WEEK)
        return (int(day) - 2) % 7 if day.isdigit() else 0
