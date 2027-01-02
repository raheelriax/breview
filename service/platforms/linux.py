import shutil, subprocess
from datetime import date

from platforms.contract import Features
from platforms.posix import Posix

CLIPBOARDS = (("WAYLAND_DISPLAY", ("wl-copy",)), ("DISPLAY", ("xclip", "-selection", "clipboard")), ("DISPLAY", ("xsel", "--clipboard", "--input")))


class Linux(Posix):
    name = "Linux"
    hints = {"copy": "Install wl-clipboard, xclip or xsel", "links": "Install xdg-utils"}

    def __init__(self, env):
        self.clipboard = next((command for screen, command in CLIPBOARDS if env.get(screen) and shutil.which(command[0])), None)
        self.features = Features(copy=bool(self.clipboard), links=bool(shutil.which("xdg-open")))

    def copy(self, text):
        subprocess.run(self.clipboard, input=text.encode(), check=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open(self, link):
        subprocess.Popen(["xdg-open", link], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def still(self):
        return self.asked("gsettings", "get", "org.gnome.desktop.interface", "enable-animations") == "false"

    def first_weekday(self):
        """The locale gives a date whose weekday is day one, and which day after it starts the week."""
        told = self.asked("locale", "week-1stday", "first_weekday").split()
        if len(told) != 2 or not all(n.isdigit() for n in told) or len(told[0]) != 8:
            return 0
        return (date(int(told[0][:4]), int(told[0][4:6]), int(told[0][6:])).weekday() + int(told[1]) - 1) % 7
