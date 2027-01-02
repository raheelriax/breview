import shutil, subprocess
from datetime import date

from platforms.contract import Features
from platforms.posix import Posix

CLIPBOARDS = (("WAYLAND_DISPLAY", ("wl-copy",)), ("DISPLAY", ("xclip", "-selection", "clipboard")), ("DISPLAY", ("xsel", "--clipboard", "--input")))


class Linux(Posix):
    name = "Linux"
    hints = {"copy": "Install wl-clipboard, xclip or xsel", "links": "Install xdg-utils", "secrets": "Install secret-tool, which is in libsecret-tools or libsecret"}
    vault = "your keyring"
    how_to_install = "Use your package manager, or follow the link."
    installs = {"ollama": "curl -fsSL https://ollama.com/install.sh | sh"}

    def __init__(self, env):
        self.clipboard = next((command for screen, command in CLIPBOARDS if env.get(screen) and shutil.which(command[0])), None)
        self.features = Features(copy=bool(self.clipboard), links=bool(shutil.which("xdg-open")), secrets=bool(shutil.which("secret-tool")))

    def copy(self, text):
        subprocess.run(self.clipboard, input=text.encode(), check=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open(self, link):
        subprocess.Popen(["xdg-open", link], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    @staticmethod
    def keyring(action, name, *label, send=""):
        return subprocess.run(["secret-tool", action, *label, "service", "BReview", "server", name], input=send, capture_output=True, text=True, timeout=60)

    def secret(self, name):
        done = self.keyring("lookup", name)
        if done.returncode and done.stderr.strip():
            raise RuntimeError("The keyring did not give BReview your token. Unlock it, then test again")
        return done.stdout.strip()

    def keep_secret(self, name, text):
        if self.keyring("store", name, "--label=BReview", send=text).returncode:
            raise RuntimeError("The keyring did not keep the token. Unlock it, then try again")

    def forget_secret(self, name):
        self.keyring("clear", name)

    def still(self):
        return self.asked("gsettings", "get", "org.gnome.desktop.interface", "enable-animations") == "false"

    def first_weekday(self):
        """The locale gives a date whose weekday is day one, and which day after it starts the week."""
        told = self.asked("locale", "week-1stday", "first_weekday").split()
        if len(told) != 2 or not all(n.isdigit() for n in told) or len(told[0]) != 8:
            return 0
        return (date(int(told[0][:4]), int(told[0][4:6]), int(told[0][6:])).weekday() + int(told[1]) - 1) % 7
