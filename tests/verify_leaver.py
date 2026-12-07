"""Verify the HR gate, Okta revocation, and scoped midPoint writes."""

from contextlib import redirect_stdout
from datetime import date, timedelta
import io
import json
import os
from pathlib import Path
import secrets
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.request import Request

from verify_joiner_policy import CREATE, HTTP, REST, ROOT, authorization, call, patch_user, role_assignment
from import_employee import ApiError, ImportError, find_user
from provision_okta import BASELINE_GROUP, FINANCE_GROUP
import revoke_employee as leaver

KEY = "orangehrm-local:73"
PROFILE = {"employeeNumber": KEY, "login": "leaver@example.test"}


def verify_workflow():
    hr = "http://hr.example"
    users = "http://midpoint.example/users"
    origin = "https://demo.okta.example"
    active_date = date.today().isoformat()
    state = {"orange_url": hr, "users_url": users}
    person = {"oid": "managed-identity", "employeeNumber": KEY, "emailAddress": PROFILE["login"],
              "activation": {"administrativeStatus": "enabled", "effectiveStatus": "enabled"}}
    okta = {"id": "test-user", "status": "ACTIVE", "profile": PROFILE}
    group_names = {"baseline": BASELINE_GROUP, "finance": FINANCE_GROUP}
    memberships = set(group_names) | {"outside-lab"}
    writes = []
    termination_id = 17
    effective = active_date
    session_denied = False

    def request(method, url, *, authorization, **kwargs):
        path = urlsplit(url).path
        if url == f"{hr}/api/v2/pim/employees/73":
            assert method == "GET"
            return {"data": {"empNumber": 73, "terminationId": termination_id}}
        if url == f"{hr}/api/v2/pim/employees/73/terminations/17":
            return {"data": {"id": 17, "date": effective}}
        if url == f"{users}/managed-identity":
            assert method == "PATCH"
            assert kwargs["payload"]["objectModification"]["itemDelta"] == [
                {"modificationType": "replace", "path": "activation/administrativeStatus", "value": "disabled"}
            ]
            person["activation"] = {"administrativeStatus": "disabled", "effectiveStatus": "disabled"}
            writes.append("disable")
            return None
        if path in {"/api/v1/groups/baseline", "/api/v1/groups/finance"}:
            return {"type": "OKTA_GROUP", "profile": {"name": group_names[path.split("/")[-1]]}}
        if path == "/api/v1/users":
            return [okta]
        if path == "/api/v1/users/test-user":
            return okta
        if path == "/api/v1/users/test-user/lifecycle/suspend":
            assert method == "POST" and kwargs["decode_json"] is False
            okta["status"] = "SUSPENDED"
            writes.append("suspend")
            return None
        if path == "/api/v1/users/test-user/sessions":
            assert method == "DELETE" and "oauthTokens=true" in url
            if session_denied:
                raise ApiError(method, url, 403)
            writes.append("sessions")
            return None
        if path == "/api/v1/users/test-user/groups":
            return [{"id": group} for group in memberships]
        assert method == "DELETE" and path.endswith("/users/test-user"), (method, url)
        group_id = path.split("/")[4]
        memberships.remove(group_id)
        writes.append(group_id)
        return None

    with TemporaryDirectory() as directory:
        state_path = Path(directory) / "hr-sync.json"
        state_path.write_text(json.dumps(state), encoding="utf-8")
        args = ["revoke_employee.py", "--employee", "73", "--state", str(state_path)]
        config = {"okta_org": origin, "baseline_group_id": "baseline", "finance_group_id": "finance"}

        def run(*extra):
            with patch.object(sys, "argv", [*args, *extra]), redirect_stdout(io.StringIO()) as output:
                leaver.main()
            return output.getvalue()

        with patch.object(leaver, "local_settings", return_value=(hr, users, {})), \
                patch.object(leaver, "refresh_hr_token", return_value="hr-token"), \
                patch.object(leaver, "load_config", return_value=config), \
                patch.object(leaver, "find_user", return_value=person), \
                patch.object(leaver, "request_token", return_value=({"access_token": "fixture"}, None)), \
                patch.object(leaver, "call", side_effect=request), \
                patch.dict(os.environ, {"NOVABANK_LEAVER_PASSWORD": "fake"}):
            termination_id = None
            assert "no-record" in run("--apply") and writes == []
            termination_id = 17
            effective = (date.today() + timedelta(days=1)).isoformat()
            assert "TERMINATION_NOT_EFFECTIVE" in run("--apply") and writes == []
            effective = "invalid"
            try:
                run("--apply")
            except ImportError as error:
                assert "invalid termination date" in str(error) and writes == []
            else:
                raise AssertionError("Invalid HR date passed the revocation gate.")
            effective = active_date
            preview = run()
            assert "WOULD_DISABLE_MIDPOINT" in preview and "WOULD_SUSPEND_OKTA" in preview
            assert "WOULD_REMOVE " + FINANCE_GROUP in preview and writes == []

            session_denied = True
            try:
                run("--apply")
            except ApiError as error:
                assert error.status == 403 and writes == ["disable", "suspend"]
            else:
                raise AssertionError("A failed session revocation was reported as complete.")
            session_denied = False
            assert "OKTA_MANAGED_GROUPS_ABSENT" in run("--apply")
            assert writes == ["disable", "suspend", "sessions", "baseline", "finance"]
            assert memberships == {"outside-lab"}
            assert "MIDPOINT_ALREADY_DISABLED" in run("--apply")
            assert writes[-1] == "sessions" and len(writes) == 6

            okta["status"] = "STAGED"
            memberships.add("baseline")
            assert "OKTA_STATUS STAGED" in run("--apply")
            assert writes[-1] == "baseline" and len(writes) == 7
    print("Leaver checks passed for the HR date gate, preview, scoped removal and recovery.")


def verify_midpoint():
    role = ROOT / "infrastructure/midpoint/leaver/leaver-role.xml"
    role_oid = "eb527e11-e1d6-44c9-8687-c3004d664830"
    admin = authorization("administrator", os.environ["MIDPOINT_ADMIN_PASSWORD"])
    req = Request(f"{REST}/roles", data=role.read_bytes(), method="POST",
                  headers={"Content-Type": "application/xml", "Authorization": admin})
    with HTTP.open(req, timeout=20) as response:
        assert response.status in CREATE
    username = "smoke-test-leaver"
    password = "Aa7" + secrets.token_hex(18)
    users = f"{REST}/users"
    call("POST", users, authorization=admin, payload={"user": {
        "name": username,
        "credentials": {"password": {"value": {"clearValue": password}}},
        "assignment": role_assignment(role_oid),
    }}, expected=CREATE)
    call("POST", users, authorization=admin, payload={"user": {
        "name": "hr-orangehrm-local-73", "employeeNumber": KEY, "emailAddress": PROFILE["login"],
        "activation": {"administrativeStatus": "enabled"},
    }}, expected=CREATE)
    service = authorization(username, password)
    person = find_user(users, service, KEY)
    assert person["activation"]["effectiveStatus"] == "enabled"
    leaver.disable_midpoint(users, service, person, True)
    try:
        patch_user(person["oid"], [{"modificationType": "replace", "path": "emailAddress",
                                    "value": "blocked@example.test"}], service)
    except ApiError as error:
        assert error.status == 403
    else:
        raise AssertionError("The leaver service could alter the HR email.")
    print("Live midPoint leaver service disabled an HR identity and rejected a profile change.")


if __name__ == "__main__":
    verify_workflow()
    if "--midpoint" in sys.argv[1:]:
        verify_midpoint()
