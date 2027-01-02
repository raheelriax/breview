import html, os, shutil, signal, subprocess
from contextlib import suppress
from datetime import date
from pathlib import Path

from platforms import drawing
from platforms.contract import Features
from platforms.posix import Posix

CLIPBOARDS = (("WAYLAND_DISPLAY", ("wl-copy",)), ("DISPLAY", ("xclip", "-selection", "clipboard")), ("DISPLAY", ("xsel", "--clipboard", "--input")))
HERE = Path(__file__).resolve().parents[2]
NOTICE = Path(__file__).with_name("notice.sh")
CLOSE = ("gdbus", "call", "--session", "--dest", "org.freedesktop.Notifications", "--object-path", "/org/freedesktop/Notifications", "--method", "org.freedesktop.Notifications.CloseNotification")


class Linux(Posix):
    name = "Linux"
    hints = {"copy": "Install wl-clipboard, xclip or xsel", "links": "Install xdg-utils", "secrets": "Install secret-tool, which is in libsecret-tools or libsecret"}
    vault = "your keyring"
    files = "the file manager"
    how_to_install = "Use your package manager, or follow the link."
    installs = {"ollama": "curl -fsSL https://ollama.com/install.sh | sh"}

    def __init__(self, env):
        self.clipboard = next((command for screen, command in CLIPBOARDS if env.get(screen) and shutil.which(command[0])), None)
        dialogs = ("kdialog", "zenity") if "KDE" in env.get("XDG_CURRENT_DESKTOP", "").split(":") else ("zenity", "kdialog")
        self.dialog = next((name for name in dialogs if shutil.which(name)), None)
        self.shown = {}
        links = bool(shutil.which("xdg-open"))
        self.features = Features(copy=bool(self.clipboard), links=links, pictures=drawing.available(), secrets=bool(shutil.which("secret-tool")), pick=bool(self.dialog), reveal=links, notify=self.tells_clicks())

    def copy(self, text):
        subprocess.run(self.clipboard, input=text.encode(), check=True, timeout=5, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def open(self, link):
        subprocess.Popen(["xdg-open", link], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)

    def tells_clicks(self) -> bool:
        """An older notify-send can show a notification, but not say that it was clicked."""
        return bool(shutil.which("notify-send") and shutil.which("gdbus")) and "--action" in self.asked("notify-send", "--help")

    def square(self, data, side):
        return drawing.square(data, side)

    def pick(self, image, many):
        home = str(Path.home())
        if self.dialog == "kdialog":
            command = ["kdialog", "--getopenfilename", home, "Pictures (*.png *.jpg *.jpeg *.PNG *.JPG *.JPEG)"] if image else ["kdialog", "--getexistingdirectory", home]
        else:
            # A name that is not there opens the home folder. Its own name would select it, in the folder above
            command = ["zenity", "--file-selection", "--title=Choose", f"--filename={home}/.breview-none", "--separator=\n"]
            command += ["--file-filter=Pictures | *.png *.jpg *.jpeg *.PNG *.JPG *.JPEG"] if image else ["--directory"]
            command += ["--multiple"] if many else []
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, text=True)
        if done.returncode not in (0, 1):
            raise RuntimeError(f"{self.dialog} could not open")
        return [line for line in done.stdout.split("\n") if line.startswith("/")]

    def reveal(self, folder):
        self.open(str(folder))

    def notify(self, name, title, body, target):
        self.dismiss(name)
        command = ["bash", NOTICE, HERE / "run.sh", target, "--app-name=BReview", f"--icon={HERE / 'assets/logo.png'}", "--print-id", "--action=default=Open", "--", title, html.escape(body, quote=False)]
        with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, start_new_session=True) as process:
            number = process.stdout.readline().strip()
            self.shown[name] = process, number
            clicked = process.stdout.read().strip() == "default"
        if self.shown.get(name, (None,))[0] is process:
            del self.shown[name]
        if process.returncode > 0 or not number:
            raise RuntimeError("The notification could not be shown")
        return clicked

    def dismiss(self, name):
        process, number = self.shown.pop(name, (None, ""))
        if process:
            subprocess.run([*CLOSE, number], stdin=subprocess.DEVNULL, capture_output=True, timeout=5)
            with suppress(ProcessLookupError):
                os.killpg(process.pid, signal.SIGTERM)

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
