"""Local service. Every request is a POST that streams NDJSON events. Run: python main.py PORT_FILE [FOLDER [OWNER/REPO#NUMBER]]"""
import hmac, json, os, secrets, select, socket, socketserver, subprocess, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from agents import sdk
from api import trouble
from api.service import Service
from config import settings
from notes.store import Store



class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        service, token = self.server.service, self.server.token
        routes = {"/prs": service.pulls.list_prs, "/open": service.pulls.open_pr, "/viewed": service.pulls.set_viewed, "/overview": service.overview.show, "/resolve": service.overview.resolve, "/reply": service.overview.reply,
                  "/prefs": service.pulls.set_prefs, "/custom": service.pulls.set_custom, "/prepare": service.reviews.prepare,
                  "/ask": service.questions.ask, "/chat": service.chats.chat, "/chats": service.chats.show, "/review": service.reviews.review, "/prompt": service.reviews.prompt,
                  "/draft": service.drafts.draft, "/settings": service.options.settings, "/guide": service.options.guide, "/submit": service.drafts.submit,
                  "/home": service.home.show, "/see": service.home.see, "/pictures": service.pictures.show, "/status": service.standing.status, "/update": service.updates.update, "/keep": service.updates.keep,
                  "/connections": service.connections.show, "/add": service.adding.add}
        if not hmac.compare_digest(self.headers.get("Authorization", ""), f"Bearer {token}") or self.path not in routes:
            self.send_error(403)
            return
        args = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or "{}")
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.end_headers()

        def emit(event):
            if not emit.closed():
                self.wfile.write(json.dumps(event, ensure_ascii=False).encode() + b"\n")

        emit.closed = lambda: bool(select.select([self.connection], [], [], 0)[0]) and not self.connection.recv(1, socket.MSG_PEEK)
        try:
            routes[self.path](args, emit)
            emit({"type": "done"})
        except (sdk.Stopped, BrokenPipeError, ConnectionResetError):
            pass
        except Exception as error:
            emit({"type": "error", "text": str(error) or type(error).__name__, "why": trouble.why(error), "who": getattr(error, "who", "")})

    def log_message(self, *_):
        pass


class Server(ThreadingHTTPServer):
    def server_bind(self):
        """Without the name lookup of the standard one, which can hold up the start for as long as DNS is slow."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address


def motion():
    try:
        asked = subprocess.run(["defaults", "read", "com.apple.universalaccess", "reduceMotion"], capture_output=True, text=True)
    except FileNotFoundError:
        return "full"
    return "still" if asked.stdout.strip() == "1" else "full"


def main():
    settings.CACHE.mkdir(parents=True, exist_ok=True)
    settings.CACHE.chmod(0o700)
    server = Server(("127.0.0.1", 0), Handler)
    server.token = secrets.token_hex(32)
    store = Store(settings.CACHE / "sessions.sqlite")
    store.forget_unsaved()
    server.service = Service(store, settings.CACHE, settings.CONFIG, *sys.argv[2:4])
    with os.fdopen(os.open(sys.argv[1], os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as out:
        theme, tint, language = (settings.read(settings.CONFIG).get("defaults", {}).get(key, settings.BY_KEY[key]["default"]) for key in ("theme", "agent_color", "language"))
        out.write(f"{server.server_port}\n{server.token}\n{theme}\n{motion()}\n{tint}\n{language}\n")
    server.serve_forever()
