"""Smoke-test the CLI with a synthetic OrangeHRM server and live midPoint."""

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/import_employee.py"
PREFIX = "/web/index.php"
request_state = {}


class Fixture(BaseHTTPRequestHandler):
    def send_json(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_GET(self):
        path = urlsplit(self.path)
        if path.path == f"{PREFIX}/oauth2/authorize":
            query = {key: values[0] for key, values in parse_qs(path.query).items()}
            assert query["client_id"] == "smoke-test"
            assert query["code_challenge_method"] == "S256"
            request_state.update(query)
            self.send_response(302)
            self.send_header("Location", query["redirect_uri"] + "?" + urlencode({
                "code": "fixture-code", "state": query["state"],
            }))
            self.end_headers()
        elif path.path in (f"{PREFIX}/api/v2/pim/employees/7", f"{PREFIX}/api/v2/pim/employees/8"):
            if self.headers.get("Authorization") != "Bearer fixture-token":
                self.send_json(401, {})
                return
            number = int(path.path.rsplit("/", 1)[1])
            self.send_json(200, {"data": {
                "empNumber": number, "firstName": "Maya", "lastName": "Laurent",
                "terminationId": 4 if number == 8 else None,
            }})
        else:
            self.send_json(404, {})

    def do_POST(self):
        if self.path != f"{PREFIX}/oauth2/token":
            self.send_json(404, {})
            return
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        actual_challenge = base64.urlsafe_b64encode(
            hashlib.sha256(form["code_verifier"][0].encode()).digest()
        ).decode().rstrip("=")
        assert form["code"] == ["fixture-code"]
        assert form["client_id"] == ["smoke-test"]
        assert form["grant_type"] == ["authorization_code"]
        assert form["redirect_uri"] == [request_state["redirect_uri"]]
        assert actual_challenge == request_state["code_challenge"]
        self.send_json(200, {"access_token": "fixture-token"})

    def log_message(self, *_):
        pass


def run_import(env, *args, check=True):
    result = subprocess.run([sys.executable, str(SCRIPT), *args], env=env,
                            text=True, capture_output=True, timeout=60)
    if check and result.returncode:
        raise AssertionError(result.stderr)
    return result


def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            env = dict(os.environ, ORANGEHRM_PORT=str(server.server_port),
                       ORANGEHRM_ACCESS_TOKEN="fixture-token")
            preview = run_import(env, "--employee", "7")
            assert preview.stdout.strip() == "WOULD_CREATE orangehrm-local:7", preview.stdout
            denied = run_import(env, "--employee", "8", "--apply", check=False)
            assert denied.returncode == 1 and "termination record" in denied.stderr
            del env["ORANGEHRM_ACCESS_TOKEN"]
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                callback_port = sock.getsockname()[1]
            command = [sys.executable, str(SCRIPT), "--employee", "7", "--apply",
                       "--verify-repeat", "--client-id", "smoke-test",
                       "--callback-port", str(callback_port)]
            with subprocess.Popen(command, env=env, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, text=True) as process:
                try:
                    assert "Open this URL" in process.stdout.readline()
                    authorize_url = process.stdout.readline().strip()
                    with urlopen(authorize_url, timeout=10) as callback:
                        assert callback.status == 200
                    output, errors = process.communicate(timeout=90)
                    assert process.returncode == 0, errors
                finally:
                    if process.poll() is None:
                        process.kill()
            confirmed, exists = output.splitlines()
            assert confirmed.startswith("CONFIRMED orangehrm-local:7 oid="), output
            assert exists == confirmed.replace("CONFIRMED ", "EXISTS ", 1), output
            print("Preview, termination guard, OAuth PKCE and midPoint create/repeat passed.")
        finally:
            server.shutdown()
            thread.join()


if __name__ == "__main__":
    main()
