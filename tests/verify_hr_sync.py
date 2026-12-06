"""Exercise scheduled intake and its permissions against a real lab midPoint."""

import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from import_employee import ApiError, HTTP, call, employee_payload, find_identity
from hr_profile import profile_changes

REST = "http://127.0.0.1:8080/midpoint/ws/rest"
ROLE = "a9a43640-afd1-4890-9c70-1a294c8312e6"
SERVICE = "smoke-test-hr-intake"
RECORDS = [
    {"empNumber": number, "firstName": "Test", "lastName": str(number), "terminationId": marker}
    for number, marker in ((11, None), (12, 4), (13, None))
]


def authorization(username, password):
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


class Fixture(BaseHTTPRequestHandler):
    refresh_count = 0

    def send_json(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        cls = type(self)
        if self.path != "/web/index.php/oauth2/token" or form != {
            "grant_type": ["refresh_token"], "client_id": ["fixture"],
            "refresh_token": [f"refresh-{cls.refresh_count}"],
        }:
            self.send_json(400, {})
            return
        cls.refresh_count += 1
        self.send_json(200, {"access_token": f"token-{cls.refresh_count}",
                             "refresh_token": f"refresh-{cls.refresh_count}"})

    def do_GET(self):
        path = urlsplit(self.path)
        params = parse_qs(path.query)
        if path.path.endswith("/contact-details"):
            self.send_json(200, {"data": {
                "workEmail": "employee@example.test", "mobile": "+32470123456", "city": "Leuven",
            }})
            return
        if path.path.endswith("/job-details"):
            number = int(path.path.split("/")[-2])
            self.send_json(200, {"data": {
                "empNumber": number, "subunit": {"id": 5, "name": "Finance"},
                "location": {"id": 3, "name": "Brussels Office"},
                "empStatus": {"id": 2, "name": "Full-Time Permanent"},
            }})
            return
        if (path.path != "/web/index.php/api/v2/pim/employees"
                or self.headers.get("Authorization") != f"Bearer token-{self.refresh_count}"
                or params["sortField"] != ["employee.empNumber"]
                or params["includeEmployees"] != ["onlyCurrent"]):
            self.send_json(400, {})
            return
        offset, limit = int(params["offset"][0]), int(params["limit"][0])
        self.send_json(200, {"data": RECORDS[offset:offset + limit], "meta": {"total": len(RECORDS)}})

    def log_message(self, *_):
        pass


def denied(method, url, auth, payload=None):
    try:
        call(method, url, authorization=auth, payload=payload, expected=(201, 202, 204, 303))
    except ApiError as error:
        assert error.status == 403, error
    else:
        raise AssertionError(f"Unexpected permission for {method} {url}")


def main():
    admin = authorization("administrator", os.environ["MIDPOINT_ADMIN_PASSWORD"])
    role = ROOT / "infrastructure/midpoint/hr-sync/import-service-role.xml"
    request = Request(f"{REST}/roles", data=role.read_bytes(), method="POST",
                      headers={"Content-Type": "application/xml", "Authorization": admin})
    with HTTP.open(request, timeout=20) as response:
        assert response.status == 201
    password = "Aa7" + secrets.token_hex(18)
    call("POST", f"{REST}/users", authorization=admin, payload={"user": {
        "name": SERVICE,
        "credentials": {"password": {"value": {"clearValue": password}}},
        "assignment": {"targetRef": {"oid": ROLE, "type": "c:RoleType"}},
    }}, expected=(201,))
    service_auth = authorization(SERVICE, password)
    with ThreadingHTTPServer(("127.0.0.1", 0), Fixture) as server, tempfile.TemporaryDirectory() as work:
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        try:
            path = Path(work) / "state.json"
            path.write_text(json.dumps({
                "orange_url": f"http://127.0.0.1:{server.server_port}/web/index.php",
                "users_url": f"{REST}/users", "client_id": "fixture",
                "username": SERVICE, "password": password, "refresh_token": "refresh-0",
            }), encoding="utf-8")
            env = dict(os.environ, ORANGEHRM_PORT=str(server.server_port), MIDPOINT_PORT="8080")
            command = [sys.executable, str(ROOT / "scripts/sync_employees.py"), "--state", str(path),
                       "--page-size", "2", "run"]
            for args, summary in (
                ([], "CONFIRMED=0 EXISTS=0 WOULD_CREATE=2 SKIP_TERMINATION=1"),
                (["--apply"], "CONFIRMED=2 EXISTS=0 WOULD_CREATE=0 SKIP_TERMINATION=1"),
                (["--apply"], "CONFIRMED=0 EXISTS=2 WOULD_CREATE=0 SKIP_TERMINATION=1"),
            ):
                run = subprocess.run(command + args, env=env, text=True, capture_output=True, timeout=90)
                assert run.returncode == 0, run.stderr
                assert run.stdout.splitlines()[-1] == summary, run.stdout
            assert json.loads(path.read_text(encoding="utf-8"))["refresh_token"] == "refresh-3"
            existing_oid = find_identity(f"{REST}/users", admin, "orangehrm-local:11")
            baseline = "db6c4769-ad49-4078-af88-aad583408936"
            call("PATCH", f"{REST}/users/{existing_oid}", authorization=admin,
                 payload={"objectModification": {"itemDelta": [
                     {"modificationType": "replace", "path": "activation/administrativeStatus",
                      "value": "enabled"},
                     {"modificationType": "add", "path": "assignment", "value": {
                         "@type": "c:AssignmentType",
                         "targetRef": {"oid": baseline, "type": "c:RoleType"},
                     }},
                 ]}}, expected=(204,))
            RECORDS.append({"empNumber": 14, "firstName": "Test", "lastName": "New",
                            "terminationId": None})
            for args, summary in (
                ([], "CONFIRMED=0 EXISTS=0 WOULD_CREATE=1 SKIP_TERMINATION=1 UPDATED=0 WOULD_UPDATE=2"),
                (["--apply"], "CONFIRMED=1 EXISTS=0 WOULD_CREATE=0 SKIP_TERMINATION=1 UPDATED=2 WOULD_UPDATE=0"),
                (["--apply"], "CONFIRMED=0 EXISTS=3 WOULD_CREATE=0 SKIP_TERMINATION=1 UPDATED=0 WOULD_UPDATE=0"),
            ):
                run = subprocess.run(command + ["--profiles"] + args, env=env, text=True,
                                     capture_output=True, timeout=90)
                assert run.returncode == 0, (run.stdout, run.stderr)
                assert run.stdout.splitlines()[-1] == summary, run.stdout
            assert json.loads(path.read_text(encoding="utf-8"))["refresh_token"] == "refresh-6"
        finally:
            server.shutdown()
            thread.join()
    oid = find_identity(f"{REST}/users", admin, "orangehrm-local:11")
    user = call("GET", f"{REST}/users/{oid}", authorization=admin)["user"]
    assert oid == existing_oid and user["activation"]["administrativeStatus"] == "enabled"
    assignment = user["assignment"]
    assignments = assignment if isinstance(assignment, list) else [assignment]
    assert any(item.get("targetRef", {}).get("oid") == baseline for item in assignments)
    new_oid = find_identity(f"{REST}/users", admin, "orangehrm-local:14")
    new_user = call("GET", f"{REST}/users/{new_oid}", authorization=admin)["user"]
    assert new_user["activation"]["administrativeStatus"] == "disabled"
    assert not new_user.get("assignment") and not new_user.get("credentials")
    profile = {
        "emailAddress": "employee@example.test", "telephoneNumber": "+32470123456",
        "organizationalUnit": "Finance", "extension/hrSubunitId": 5,
        "extension/hrWorkLocationId": 3, "extension/hrWorkLocation": "Brussels Office",
        "extension/hrEmploymentStatusId": 2,
        "extension/hrEmploymentStatus": "Full-Time Permanent", "extension/hrContactCity": "Leuven",
    }
    assert not profile_changes(user, profile) and not profile_changes(new_user, profile)
    assert find_identity(f"{REST}/users", service_auth, "outside-scope:11") is None
    denied("PATCH", f"{REST}/users/{new_oid}", service_auth, {"objectModification": {
        "itemDelta": {"modificationType": "replace", "path": "activation/administrativeStatus",
                      "value": "enabled"},
    }})
    for change in (
        {"activation": {"administrativeStatus": "enabled"}},
        {"employeeNumber": "outside-scope:99"},
        {"assignment": {"targetRef": {"oid": "db6c4769-ad49-4078-af88-aad583408936", "type": "c:RoleType"}}},
    ):
        candidate = employee_payload({"empNumber": 99, "firstName": "Test", "lastName": "Boundaries",
                                      "terminationId": None}, 99)
        denied("POST", f"{REST}/users", service_auth, {"user": {**candidate, **change}})
    print("Pagination, rotated OAuth tokens, repeat import, and intake permission boundaries passed.")


if __name__ == "__main__":
    main()
