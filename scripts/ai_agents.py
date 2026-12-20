"""Start the single-presenter NovaBank agent lab on loopback."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from secrets import token_urlsafe
from threading import Lock
import webbrowser

from ai_runtime import Lab

UI = Path(__file__).resolve().parents[1] / "infrastructure/ispm/agents"


class Server(ThreadingHTTPServer):
    def __init__(self, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.origin = f"http://127.0.0.1:{self.server_port}"
        self.token = token_urlsafe(32)
        self.lab = Lab()
        self.lock = Lock()


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # Keep request details off the presentation console.

    def reply(self, body, mime="text/plain", status=200, download=False):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if self.path != "/report":
            self.send_header("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none'; "
                             "object-src 'none'; base-uri 'none'; form-action 'none'")
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="novabank-agents.csv"')
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get_all("Host") == [f"127.0.0.1:{self.server.server_port}"]

    def do_GET(self):
        if not self.valid_host():
            return self.reply("Invalid host", status=403)
        if self.path == "/":
            page = (UI / "index.html").read_text(encoding="utf-8")
            self.reply(page.replace("LAB_TOKEN", self.server.token), "text/html")
        elif self.path in ("/app.js", "/style.css"):
            mime = "text/javascript" if self.path == "/app.js" else "text/css"
            self.reply((UI / self.path[1:]).read_text(encoding="utf-8"), mime)
        elif self.path == "/report":
            with self.server.lock:
                page = self.server.lab.export(html=True)
            self.reply(page, "text/html")
        elif self.path == "/inventory.csv":
            with self.server.lock:
                data = self.server.lab.export()
            self.reply(data, "text/csv", download=True)
        elif self.path == "/state":
            with self.server.lock:
                state = self.server.lab.state()
            self.reply(json.dumps(state), "application/json")
        else:
            self.reply("Unknown route", status=404)

    def do_POST(self):
        if (not self.valid_host() or self.headers.get("Origin") != self.server.origin
                or self.headers.get("X-Lab-Token") != self.server.token):
            return self.reply("Invalid request origin or stale page", status=403)
        if self.path != "/act":
            return self.reply("Unknown route", status=404)
        if (self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers
                or len(self.headers.get_all("Content-Length", [])) != 1):
            return self.reply("Expected JSON", status=400)
        try:
            size = int(self.headers["Content-Length"])
            if not 0 < size <= 4096:
                raise ValueError
            request = json.loads(self.rfile.read(size))
            if not isinstance(request, dict) or not all(isinstance(v, str) for v in request.values()):
                raise ValueError
            with self.server.lock:
                if request == {"action": "reset"}:
                    self.server.lab = Lab()
                    response = None
                elif set(request) == {"agent", "person", "action", "goal"}:
                    response = self.server.lab.act(**request)
                else:
                    raise ValueError
                state = self.server.lab.state()
        except (ValueError, RecursionError):
            return self.reply("Invalid action. Refresh to check the latest state.", status=400)
        self.reply(json.dumps(dict(response=response, state=state)), "application/json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=0, help="Local port, automatically selected by default")
    parser.add_argument("--open", action="store_true", help="Open the browser automatically")
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 to 65535.")
    with Server(args.port) as server:
        print(f"NovaBank agents · {server.origin} · Press Ctrl+C to stop", flush=True)
        if args.open:
            webbrowser.open(server.origin)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
