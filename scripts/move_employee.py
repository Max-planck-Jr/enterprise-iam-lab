"""Preview or remove Finance access when an employee moves out of Finance."""

import argparse
import base64
from datetime import date
import getpass
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote
from uuid import UUID

from finance_requests import FINANCE_OID, as_list, eligible_job, finance_cases, local_name
from import_employee import ImportError, call, find_user, local_settings
from okta_token import DEFAULT_CONFIG, load_config, request_token
from provision_okta import (
    BASELINE_OID, FINANCE_GROUP, LIFECYCLE_LOCK, find_okta_user, valid_group_ids, verify_groups,
)
from sync_employees import DEFAULT_STATE, lock_state, refresh_hr_token


def confirm_destination(orange_url, token, employee, destination):
    url = f"{orange_url}/api/v2/pim/employees/{employee}"
    auth = f"Bearer {token}"
    record = call("GET", url, authorization=auth).get("data")
    if not isinstance(record, dict) or record.get("empNumber") != employee or "terminationId" not in record:
        raise ImportError("OrangeHRM did not confirm the requested employee and employment status.")
    if record["terminationId"] is not None:
        raise ImportError("A termination record requires the leaver workflow.")
    job = call("GET", url + "/job-details", authorization=auth).get("data")
    result = eligible_job(job, employee, destination, date.today())
    if result != "ELIGIBLE":
        raise ImportError(f"OrangeHRM did not confirm the active destination subunit ({result}).")


def member_ref(ref, role):
    return ref.get("oid") == role and local_name(ref.get("relation", "default")) == "default"


def membership(person, role):
    return any(member_ref(ref, role) for ref in as_list(person.get("roleMembershipRef")))


def finance_assignments(person):
    return [
        assignment for assignment in as_list(person.get("assignment"))
        if member_ref(assignment.get("targetRef") or {}, FINANCE_OID)
    ]


def require_baseline(person):
    if not person or (person.get("activation") or {}).get("effectiveStatus") != "enabled":
        raise ImportError("The mover requires an enabled midPoint identity.")
    if not membership(person, BASELINE_OID):
        raise ImportError("Workforce Baseline was not verified in midPoint.")


def remove_midpoint_finance(users_url, auth, person, apply):
    require_baseline(person)
    oid = str(UUID(person["oid"]))
    if any(local_name(case.get("state")) == "open"
           for case in finance_cases(users_url.rsplit("/", 1)[0], auth, oid)):
        raise ImportError("Resolve the open Finance approval case in midPoint before applying the move.")
    assignments = finance_assignments(person)
    if not assignments:
        if membership(person, FINANCE_OID):
            raise ImportError("Finance is granted indirectly. Review the assignment path in midPoint.")
        print("MIDPOINT_FINANCE_ABSENT", flush=True)
        return
    ids = [assignment.get("@id") for assignment in assignments]
    if any(type(value) is not int or value < 1 for value in ids):
        raise ImportError("midPoint did not provide the Finance assignment IDs.")
    if not apply:
        print("WOULD_REMOVE_MIDPOINT_FINANCE", flush=True)
        return
    delta = {"path": "assignment", "modificationType": "delete",
             "value": [{"@type": "c:AssignmentType", "@id": value} for value in ids]}
    call("PATCH", f"{users_url}/{oid}", authorization=auth,
         payload={"objectModification": {"itemDelta": delta}}, expected=(202, 204, 303))
    current = find_user(users_url, auth, person["employeeNumber"])
    require_baseline(current)
    if current["oid"] != person["oid"] or finance_assignments(current) or membership(current, FINANCE_OID):
        raise ImportError("midPoint Finance removal was not verified. Review the assignment path and retry.")
    print("MIDPOINT_FINANCE_REMOVED", flush=True)


def remove_okta_finance(api, auth, user, baseline_id, finance_id, apply, request):
    if user.get("status") != "ACTIVE":
        raise ImportError("The mover requires an active Okta identity.")
    user_id = quote(user["id"], safe="")
    group_url = f"{api}/users/{user_id}/groups"
    groups = {group["id"] for group in request("GET", group_url, authorization=auth)}
    if baseline_id not in groups:
        raise ImportError("Workforce Baseline membership was not verified in Okta.")
    if finance_id not in groups:
        print("OKTA_FINANCE_ABSENT", flush=True)
        return
    if not apply:
        print(f"WOULD_REMOVE {FINANCE_GROUP}", flush=True)
        return
    request("DELETE", f"{api}/groups/{finance_id}/users/{user_id}",
            authorization=auth, expected=(204, 404))
    current = {group["id"] for group in request("GET", group_url, authorization=auth)}
    if finance_id in current or baseline_id not in current:
        raise ImportError("Okta Finance removal and baseline retention were not both verified. Review and retry.")
    print("OKTA_FINANCE_REMOVED", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employee", type=int, required=True, help="OrangeHRM internal employee number")
    parser.add_argument("--finance-subunit-id", type=int, required=True)
    parser.add_argument("--destination-subunit-id", type=int, required=True)
    parser.add_argument("--state", default=DEFAULT_STATE, type=Path)
    parser.add_argument("--okta-config", default=DEFAULT_CONFIG, type=Path)
    parser.add_argument("--midpoint-user", default="finance-mover.service")
    parser.add_argument("--apply", action="store_true", help="Remove Finance access. Default is preview.")
    args = parser.parse_args()
    if min(args.employee, args.finance_subunit_id, args.destination_subunit_id) < 1:
        parser.error("Provide positive employee and subunit IDs.")
    if args.finance_subunit_id == args.destination_subunit_id:
        parser.error("The destination must be a different subunit from Finance.")
    if args.midpoint_user.casefold() == "administrator":
        parser.error("Use a dedicated midPoint mover account.")

    orange_url, users_url, _ = local_settings()
    state_path = args.state.expanduser().resolve()
    key = f"orangehrm-local:{args.employee}"
    with lock_state(state_path):
        if not state_path.is_file():
            raise ImportError("Authorize HR sync before running a move.")
        state = json.loads(state_path.read_text(encoding="utf-8"))
        if state["orange_url"] != orange_url or state["users_url"] != users_url:
            raise ImportError("The local ports have changed. Authorize HR sync again.")
        hr_token = refresh_hr_token(state_path, state, orange_url)
        confirm_destination(orange_url, hr_token, args.employee, args.destination_subunit_id)
        print(f"HR_DESTINATION_CONFIRMED {key} {args.destination_subunit_id}", flush=True)

        config = load_config(args.okta_config)
        baseline, finance = config.get("baseline_group_id"), config.get("finance_group_id")
        if not valid_group_ids(baseline, finance):
            raise ImportError("Set distinct baseline and Finance group IDs in the Okta configuration.")
        password = os.environ.get("NOVABANK_MOVER_PASSWORD") or getpass.getpass("midPoint mover password: ")
        auth = "Basic " + base64.b64encode(f"{args.midpoint_user}:{password}".encode()).decode()
        person = find_user(users_url, auth, key)
        require_baseline(person)
        login = person.get("emailAddress")
        if not isinstance(login, str) or not login.strip():
            raise ImportError("The midPoint work email is missing. Review the Okta correlation.")

        response, dpop = request_token(config)
        api = config["okta_org"] + "/api/v1"
        request = dpop.call if dpop else call
        okta_auth = f"{'DPoP' if dpop else 'Bearer'} {response['access_token']}"
        verify_groups(api, okta_auth, baseline, finance, request)
        user = find_okta_user(api, okta_auth, {"employeeNumber": key, "login": login.strip()}, request)
        if not user:
            raise ImportError("No matching Okta account was visible. Verify the account and employee number.")
        if args.apply:
            confirm_destination(orange_url, hr_token, args.employee, args.destination_subunit_id)
        remove_midpoint_finance(users_url, auth, person, args.apply)
        remove_okta_finance(api, okta_auth, user, baseline, finance, args.apply, request)


if __name__ == "__main__":
    try:
        with lock_state(LIFECYCLE_LOCK):
            main()
    except (ImportError, OSError, ValueError, KeyError) as error:
        sys.exit(f"Move stopped: {error}")
