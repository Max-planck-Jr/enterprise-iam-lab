"""Receive Okta ISPM issue notifications on an isolated loopback port behind HTTPS."""

from collections import OrderedDict
from datetime import datetime, timezone
from hmac import compare_digest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
from secrets import token_urlsafe
from threading import Lock
from urllib.parse import urlsplit

from ai_okta import PRIVATE

ROUTE = "/hooks/ispm"
HEADER = "X-NovaBank-ISPM"


def secret(root=PRIVATE):
    path = root / "ispm-hook.key"
    if not path.exists():
        with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as out:
            out.write(token_urlsafe(32))
    key = path.read_text(encoding="ascii").strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{40,128}", key):
        raise ValueError("Check the webhook key.")
    return key


class Inbox:
    """Retain a bounded, redacted event summary. Incoming findings never grant access."""

    def __init__(self, origin, bindings):
        self.hostname = urlsplit(origin).hostname
        self.by_id = {value: key for key, value in bindings.items()}
        self.events = OrderedDict()
        self.lock = Lock()
        self.received = False

    def accept(self, payload):
        if (not isinstance(payload, dict) or payload.get("source") != "Okta ISPM"
                or payload.get("type") != "issue.created"):
            raise ValueError
        event_id = payload.get("id")
        data = payload.get("eventData")
        if (not isinstance(event_id, str) or not 1 <= len(event_id) <= 200 or not isinstance(data, dict)
                or not isinstance(data.get("affectedEntity"), dict)):
            raise ValueError
        entity = data["affectedEntity"]
        kind = entity.get("type")
        match = None
        if kind == "Account":
            if (entity.get("sourceProductName") != "Okta"
                    or entity.get("sourceProductTenant") != self.hostname):
                # ISPM's Test connection payload can refer to a sample org.
                kind = None
            else:
                identifier = entity.get("idInService") or entity.get("identifierInService")
                if isinstance(identifier, str):
                    match = self.by_id.get(identifier)
        elif kind == "AggregatedOAuthGrantAccount":
            additional = entity.get("additionalData")
            if not isinstance(additional, dict) or not all(
                    isinstance(additional.get(k), dict) and additional[k].get("id")
                    for k in ("clientApp", "resourceApp")):
                raise ValueError
            # ISPM client and resource references are not Okta workload principal IDs.
            kind = "OAuth grant · source unverified"
        else:
            kind = None
        severity = data.get("severity")
        if severity not in ("Critical", "High", "Medium", "Low", "Informational"):
            severity = "Unspecified"
        with self.lock:
            self.received = True
            if kind and event_id not in self.events:
                self.events[event_id] = dict(kind=kind, severity=severity, agent=match,
                                             received=datetime.now(timezone.utc).isoformat(timespec="seconds"))
                if len(self.events) > 50:
                    self.events.popitem(last=False)

    def state(self):
        with self.lock:
            return dict(received=self.received, issues=list(reversed(self.events.values())))


class Receiver(ThreadingHTTPServer):
    def __init__(self, port, inbox, key):
        super().__init__(("127.0.0.1", port), Handler)
        self.inbox = inbox
        self.key = key


class Handler(BaseHTTPRequestHandler):
    timeout = 5
    server_version = "NovaBank"
    sys_version = ""

    def log_message(self, *args):
        pass

    def respond(self, status):
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_POST(self):
        if self.path != ROUTE:
            return self.respond(404)
        keys = self.headers.get_all(HEADER, [])
        if len(keys) != 1 or not keys[0].isascii() or not compare_digest(keys[0], self.server.key):
            return self.respond(403)
        if (self.headers.get_content_type() != "application/json" or "Transfer-Encoding" in self.headers
                or len(self.headers.get_all("Content-Length", [])) != 1):
            return self.respond(400)
        try:
            n = int(self.headers["Content-Length"])
            if not 0 < n <= 131072:
                return self.respond(413)
            self.server.inbox.accept(json.loads(self.rfile.read(n)))
        except (ValueError, RecursionError):
            return self.respond(400)
        self.respond(200)
