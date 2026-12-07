"""Preview or revoke one employee's NovaBank access after effective HR termination."""

import argparse
import base64
from datetime import date
import getpass
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote

from import_employee import ImportError, call, find_user, local_settings
from okta_token import DEFAULT_CONFIG, load_config, request_token
from provision_okta import BASELINE_GROUP, FINANCE_GROUP, LIFECYCLE_LOCK, find_okta_user, valid_group_ids, verify_groups
from sync_employees import DEFAULT_STATE, lock_state, refresh_hr_token


def termination_date(orange_url, token, employee):
    url = f"{orange_url}/api/v2/pim/employees/{employee}"
    auth = f"Bearer {token}"
    person = call("GET", url, authorization=auth).get("data")
    if not isinstance(person, dict) or person.get("empNumber") != employee or "terminationId" not in person:
        raise ImportError("OrangeHRM did not confirm the requested employee and termination status.")
    record_id = person["terminationId"]
    if record_id is None:
        return None
    if type(record_id) is not int or record_id < 1:
        raise ImportError("OrangeHRM returned an invalid termination ID.")
    record = call("GET", f"{url}/terminations/{record_id}", authorization=auth).get("data")
    if not isinstance(record, dict) or record.get("id") != record_id or not isinstance(record.get("date"), str):
        raise ImportError("OrangeHRM did not confirm the termination record and effective date.")
    try:
        effective = date.fromisoformat(record["date"])
    except ValueError:
        raise ImportError("OrangeHRM returned an invalid termination date.") from None
    if effective.isoformat() != record["date"]:
        raise ImportError("OrangeHRM returned an unexpected termination date format.")
    return effective


def disable_midpoint(users_url, auth, person, apply):
    activation = person.get("activation") or {}
    if activation.get("administrativeStatus") == "disabled" and activation.get("effectiveStatus") == "disabled":
        print("MIDPOINT_ALREADY_DISABLED", flush=True)
        return
    if not apply:
        print("WOULD_DISABLE_MIDPOINT", flush=True)
        return
    oid = quote(person["oid"], safe="")
    delta = {"modificationType": "replace", "path": "activation/administrativeStatus", "value": "disabled"}
    call("PATCH", f"{users_url}/{oid}", authorization=auth,
         payload={"objectModification": {"itemDelta": [delta]}}, expected=(204,))
    current = find_user(users_url, auth, person["employeeNumber"]) or {}
    status = current.get("activation") or {}
    if (current.get("oid") != person["oid"] or status.get("administrativeStatus") != "disabled"
            or status.get("effectiveStatus") != "disabled"):
        raise ImportError("Could not verify midPoint disablement. Correct the issue and rerun.")
    print("MIDPOINT_DISABLED", flush=True)


def revoke_okta(api, auth, profile, baseline, finance, apply, request):
    verify_groups(api, auth, baseline, finance, request)
    user = find_okta_user(api, auth, profile, request)
    if not user:
        raise ImportError("No matching Okta account was visible. Verify the account and employee number in Okta.")
    user_id = quote(user["id"], safe="")
    url = f"{api}/users/{user_id}"
    status = user.get("status")
    if status not in {"ACTIVE", "SUSPENDED", "STAGED", "DEPROVISIONED"}:
        raise ImportError("The Okta account lifecycle state needs operator review before revocation.")
    managed = {baseline: BASELINE_GROUP, finance: FINANCE_GROUP}
    if status == "ACTIVE":
        if apply:
            request("POST", f"{url}/lifecycle/suspend", authorization=auth, decode_json=False)
            status = request("GET", url, authorization=auth).get("status")
            if status != "SUSPENDED":
                raise ImportError("Okta suspension is unconfirmed. Verify the status and rerun.")
        else:
            print("WOULD_SUSPEND_OKTA", flush=True)
    if status != "ACTIVE":
        print(f"OKTA_STATUS {status}", flush=True)

    if status in {"ACTIVE", "SUSPENDED"}:
        if apply:
            request("DELETE", f"{url}/sessions?oauthTokens=true&forgetDevices=false",
                    authorization=auth, expected=(204,))
            print("OKTA_SESSIONS_REVOKED", flush=True)
        else:
            print("WOULD_REVOKE_OKTA_SESSIONS", flush=True)

    memberships = {group["id"] for group in request("GET", f"{url}/groups", authorization=auth)}
    for group_id, name in managed.items():
        if group_id not in memberships:
            continue
        if not apply:
            print(f"WOULD_REMOVE {name}", flush=True)
            continue
        request("DELETE", f"{api}/groups/{group_id}/users/{user_id}",
                authorization=auth, expected=(204, 404))
        print(f"REMOVE_REQUESTED {name}", flush=True)
    if apply:
        remaining = {group["id"] for group in request("GET", f"{url}/groups", authorization=auth)}
        if remaining.intersection(managed):
            raise ImportError("Okta still reports managed groups. Verify the account and rerun.")
        print("OKTA_MANAGED_GROUPS_ABSENT", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employee", required=True, type=int, help="OrangeHRM internal employee number")
    parser.add_argument("--state", default=DEFAULT_STATE, type=Path, help="Authorized HR sync credential file")
    parser.add_argument("--okta-config", default=DEFAULT_CONFIG, type=Path)
    parser.add_argument("--midpoint-user", default="leaver.service")
    parser.add_argument("--apply", action="store_true", help="Revoke access. Default is preview.")
    args = parser.parse_args()
    if args.employee < 1:
        parser.error("--employee must be positive")
    if args.midpoint_user.casefold() == "administrator":
        parser.error("Use a dedicated midPoint leaver account.")
    orange_url, users_url, _ = local_settings()
    state_path = args.state.expanduser().resolve()
    key = f"orangehrm-local:{args.employee}"
    with lock_state(state_path):
        if not state_path.is_file():
            raise ImportError("Authorize HR sync before running revocation.")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state["orange_url"] != orange_url or state["users_url"] != users_url:
            raise ImportError("The local ports have changed. Authorize HR sync again.")
        hr_token = refresh_hr_token(state_path, state, orange_url)
        effective = termination_date(orange_url, hr_token, args.employee)
        if effective is None or effective > date.today():
            print(f"TERMINATION_NOT_EFFECTIVE {key} {effective or 'no-record'}")
            return
        print(f"HR_TERMINATION_CONFIRMED {key} {effective}", flush=True)
        config = load_config(args.okta_config)
        baseline, finance = config.get("baseline_group_id"), config.get("finance_group_id")
        if not valid_group_ids(baseline, finance):
            raise ImportError("Set distinct baseline and Finance group IDs in the Okta configuration.")
        password = os.environ.get("NOVABANK_LEAVER_PASSWORD") or getpass.getpass("midPoint leaver password: ")
        auth = "Basic " + base64.b64encode(f"{args.midpoint_user}:{password}".encode()).decode()
        person = find_user(users_url, auth, key)
        if not person:
            raise ImportError("No corresponding midPoint identity was found. Review the employee number.")
        if args.apply and termination_date(orange_url, hr_token, args.employee) != effective:
            raise ImportError("The HR termination changed during this run. Preview again.")
        disable_midpoint(users_url, auth, person, args.apply)

        login = person.get("emailAddress")
        if not isinstance(login, str) or not login.strip():
            raise ImportError("The midPoint work email is missing. Review the Okta correlation.")
        response, dpop = request_token(config)
        scheme = "DPoP" if dpop else "Bearer"
        revoke_okta(config["okta_org"] + "/api/v1", f"{scheme} {response['access_token']}",
                    {"employeeNumber": key, "login": login.strip()}, baseline, finance,
                    args.apply, dpop.call if dpop else call)


if __name__ == "__main__":
    try:
        with lock_state(LIFECYCLE_LOCK):
            main()
    except (ImportError, OSError, ValueError, KeyError) as error:
        sys.exit(f"Revocation stopped: {error}")
