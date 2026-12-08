"""Verify the Okta API contract locally and the read-only export against Compose."""

from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
import secrets
import sys
from threading import Thread
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

from verify_joiner_policy import (
    CREATE, HTTP, REST, ROOT, authorization, call, patch_user, role_assignment,
)
from import_employee import ApiError, ImportError, find_identity, find_user
from provision_okta import BASELINE_GROUP, BASELINE_OID, FINANCE_GROUP, FINANCE_OID, person_profile, provision
from reconcile_okta import compare, midpoint_people


def verify_okta():
    group_names = {"baseline": BASELINE_GROUP, "finance": FINANCE_GROUP}
    memberships = set()
    writes = []
    user = {}
    key = "orangehrm-local:91"
    baseline = {"oid": BASELINE_OID, "relation": "org:default"}
    person = {
        "activation": {"effectiveStatus": "enabled"},
        "givenName": {"orig": "Alex"}, "familyName": "Demo", "emailAddress": "alex@example.test",
        "roleMembershipRef": [baseline, {"oid": FINANCE_OID, "relation": "org:owner"}],
    }
    profile, finance = person_profile(person, key)
    assert profile["login"] == "alex@example.test" and profile["employeeNumber"] == key
    assert not finance
    assert person_profile({**person, "roleMembershipRef": []}, key) == (None, False)
    assert person_profile({**person, "activation": {"effectiveStatus": "disabled"}}, key) == (None, False)
    _, approved = person_profile({**person, "roleMembershipRef": [baseline, {"oid": FINANCE_OID}]}, key)
    assert approved

    class Okta(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self, status, body=None):
            self.send_response(status)
            if body is not None:
                self.send_header("Content-Type", "application/json")
            self.end_headers()
            if body is not None:
                self.wfile.write(json.dumps(body).encode())

        def do_GET(self):
            path = urlsplit(self.path)
            if path.path.startswith("/api/v1/groups/"):
                group = path.path.rsplit("/", 1)[-1]
                self.respond(200, {"type": "OKTA_GROUP", "profile": {"name": group_names[group]}})
            elif path.path == "/api/v1/users":
                assert parse_qs(path.query)["search"] == [
                    f'profile.employeeNumber eq "{key}" or profile.login eq "alex@example.test"'
                ]
                found = user and (user["profile"]["employeeNumber"] == key
                                  or user["profile"]["login"] == "alex@example.test")
                self.respond(200, [user] if found else [])
            elif path.path == "/api/v1/users/synthetic":
                self.respond(200, user) if user else self.respond(404)
            elif "%40" in path.path:
                self.respond(400)
            elif path.path == "/api/v1/users/synthetic/groups":
                self.respond(200, [{"id": group} for group in memberships])
            else:
                self.respond(404)

        def do_POST(self):
            assert self.path == "/api/v1/users?activate=false"
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert body == {"profile": profile}
            writes.append("stage")
            user.update(id="synthetic", status="STAGED", profile=body["profile"])
            self.respond(200, user)

        def do_PUT(self):
            _, _, _, _, group, _, user_id = self.path.split("/")
            assert user_id == "synthetic" and group in group_names
            writes.append(group)
            memberships.add(group)
            self.respond(204)

    with ThreadingHTTPServer(("127.0.0.1", 0), Okta) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        api = f"http://127.0.0.1:{server.server_port}/api/v1"

        def run(finance, apply):
            with redirect_stdout(io.StringIO()) as output:
                provision(api, "Bearer fixture", profile, finance, "baseline", "finance", apply)
            return output.getvalue().splitlines()

        def expect_error(finance, message):
            try:
                run(finance, True)
            except ImportError as error:
                assert message in str(error), error
            else:
                raise AssertionError(f"Expected {message}")

        try:
            assert run(finance, False) == [f"WOULD_STAGE {key}", f"WOULD_ADD {BASELINE_GROUP}"]
            assert writes == []
            assert run(finance, True) == [f"CREATE_STAGED {key}", f"ADDED {BASELINE_GROUP}"]
            assert run(finance, True) == [f"ALREADY_MEMBER {BASELINE_GROUP}"]
            assert run(approved, False) == [f"ALREADY_MEMBER {BASELINE_GROUP}", f"WOULD_ADD {FINANCE_GROUP}"]
            assert run(approved, True) == [f"ALREADY_MEMBER {BASELINE_GROUP}", f"ADDED {FINANCE_GROUP}"]
            expect_error(False, "Finance membership exists without a Finance entitlement")
            user["profile"] = {**profile, "employeeNumber": "orangehrm-local:999"}
            expect_error(True, "different or unmanaged identity")
            user["profile"] = {**profile, "login": "another@example.test"}
            expect_error(True, "different login in Okta")
            assert writes == ["stage", "baseline", "finance"]
        finally:
            server.shutdown()
            thread.join()
    print("Okta contract checks passed for preview, staging, approval gating, retries and correlation.")


def verify_midpoint():
    admin = authorization("administrator", os.environ["MIDPOINT_ADMIN_PASSWORD"])
    role = ROOT / "infrastructure/midpoint/okta/export-role.xml"
    request = Request(f"{REST}/roles", data=role.read_bytes(), method="POST",
                      headers={"Content-Type": "application/xml", "Authorization": admin})
    with HTTP.open(request, timeout=20) as response:
        assert response.status in CREATE
    username = "smoke-test-okta-export"
    password = "Aa7" + secrets.token_hex(18)
    call("POST", f"{REST}/users", authorization=admin, payload={"user": {
        "name": username,
        "credentials": {"password": {"value": {"clearValue": password}}},
        "assignment": role_assignment("e141bac6-0dfe-4fd0-b981-772126000d98"),
    }}, expected=CREATE)
    auth = authorization(username, password)
    users = f"{REST}/users"
    key = "orangehrm-local:7"  # Approved baseline and Finance fixture from the joiner test.
    oid = find_identity(users, admin, key)
    patch_user(oid, [
        {"modificationType": "replace", "path": name, "value": value}
        for name, value in (("givenName", "Alex"), ("familyName", "Demo"), ("emailAddress", "alex@example.test"))
    ], admin)
    user = find_user(users, auth, key)
    profile, finance = person_profile(user, key)
    assert profile["login"] == "alex@example.test" and finance
    assert "assignment" not in user
    people = midpoint_people(users, auth, page_size=2)
    assert len(people) > 2 and people[key][0]["oid"] == oid
    assert all("assignment" not in person for records in people.values() for person in records)
    roster = {"synthetic": {"employeeNumber": key, "login": profile["login"]}}
    matches, differences = compare(people, {BASELINE_GROUP: roster, FINANCE_GROUP: {}})
    assert ("Missing membership", key, FINANCE_GROUP) in differences
    updated_matches, updated_differences = compare(people, {BASELINE_GROUP: roster, FINANCE_GROUP: roster})
    assert updated_matches == matches + 1 and not any(item[1] == key for item in updated_differences)
    try:
        patch_user(oid, [{"modificationType": "replace", "path": "emailAddress", "value": "blocked@example.test"}], auth)
    except ApiError as error:
        assert error.status == 403, error
    else:
        raise AssertionError("The export service could modify the HR identity.")
    print("Live midPoint export returned the approved entitlements and rejected profile writes.")


if __name__ == "__main__":
    verify_okta()
    if "--midpoint" in sys.argv[1:]:
        verify_midpoint()
