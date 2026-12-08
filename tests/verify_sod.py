"""Verify midPoint rejects conflicting Finance roles through normal model operations."""

import json
import os
import secrets
from urllib.error import HTTPError
from urllib.request import Request

from verify_joiner_policy import (
    APPROVER, CREATE, HTTP, REST, ROOT, UPDATE, as_list, assigned, authorization, import_role,
    owner_work_item, patch_user, read_user, role_assignment, search_cases, wait_until,
)
from provision_okta import BASELINE_OID, FINANCE_OID
from import_employee import call, find_identity


OWNER_OID = "09f05367-f065-43d2-a484-c40192069c57"
APPROVAL_REST = "53214b4f-9f48-4e16-a79c-38c1120ce29a"


def addition(role_oid):
    return {"modificationType": "add", "path": "assignment", "value": role_assignment(role_oid)}


def verify_conflict(user, existing, requested, admin):
    before = len(search_cases(user, requested, admin))
    request = Request(f"{REST}/users/{user}", method="PATCH",
                      data=json.dumps({"objectModification": {"itemDelta": [addition(requested)]}}).encode(),
                      headers={"Content-Type": "application/json", "Accept": "application/json", "Authorization": admin})
    try:
        with HTTP.open(request, timeout=20) as response:
            raise AssertionError(f"Conflicting role request returned HTTP {response.status}")
    except HTTPError as error:
        with error:
            body = error.read().decode().lower()
        assert 400 <= error.code < 500 and ("exclu" in body or "policyviolation" in body), (error.code, body)
    assert assigned(user, BASELINE_OID, admin)
    assert assigned(user, existing, admin)
    assert not assigned(user, requested, admin)
    assert len(search_cases(user, requested, admin)) == before, "A prohibited request reached the approval queue."


def main():
    admin = authorization("administrator", os.environ["MIDPOINT_ADMIN_PASSWORD"])
    release = import_role(ROOT / "infrastructure/midpoint/sod/payment-release.xml", admin)
    finance_user = find_identity(f"{REST}/users", admin, "orangehrm-local:86")
    assert assigned(finance_user, FINANCE_OID, admin)
    patch_user(finance_user, [addition(BASELINE_OID)], admin)
    verify_conflict(finance_user, FINANCE_OID, release, admin)

    username = "smoke-test-payment-release-owner"
    password = "Aa7" + secrets.token_hex(18)
    call("POST", f"{REST}/users", authorization=admin, payload={"user": {
        "oid": OWNER_OID, "name": username,
        "credentials": {"password": {"value": {"clearValue": password}}},
        "assignment": [role_assignment(APPROVER), role_assignment(APPROVAL_REST), role_assignment(release, "owner")],
    }}, expected=CREATE)
    owner = authorization(username, password)

    old_role = next(a for a in as_list(read_user(finance_user, admin).get("assignment"))
                    if a.get("targetRef", {}).get("oid") == FINANCE_OID)
    patch_user(finance_user, [{"modificationType": "delete", "path": "assignment",
                              "value": {"@type": "c:AssignmentType", "@id": old_role["@id"]}}], admin)
    assert not assigned(finance_user, FINANCE_OID, admin)

    patch_user(finance_user, [addition(release)], admin)
    case, item = owner_work_item(finance_user, release, admin, OWNER_OID)
    assert not assigned(finance_user, release, admin), "Payment Release bypassed its owner's approval."
    call("POST", f"{REST}/cases/{case}/workItems/{item}/complete", authorization=owner,
         payload={"output": {"@type": "c:AbstractWorkItemOutputType",
                             "outcome": "http://midpoint.evolveum.com/xml/ns/public/model/approval/outcome#approve"}},
         expected=UPDATE)
    wait_until(lambda: assigned(finance_user, release, admin),
               "The approved replacement role was not granted")
    verify_conflict(finance_user, release, FINANCE_OID, admin)
    print("Live midPoint blocked both role orders and granted Payment Release after removal and owner approval.")


if __name__ == "__main__":
    main()
