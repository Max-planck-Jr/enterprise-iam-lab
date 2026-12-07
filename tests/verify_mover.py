"""Verify the Finance mover contract and its dedicated midPoint authorization."""

from contextlib import redirect_stdout
import io
import os
import secrets
import sys
from unittest.mock import patch
from urllib.request import Request

from verify_joiner_policy import CREATE, HTTP, REST, ROOT, authorization, patch_user, role_assignment
from import_employee import ApiError, ImportError, call, find_user
from move_employee import (
    BASELINE_OID, FINANCE_OID, confirm_destination, finance_assignments, membership,
    remove_midpoint_finance, remove_okta_finance,
)


def verify_contract():
    hr = {"empNumber": 7, "terminationId": None}
    job = {"empNumber": 7, "subunit": {"id": 9}, "employeeTerminationRecord": {"id": None},
           "joinedDate": "2020-01-01"}
    with patch("move_employee.call", side_effect=[{"data": hr}, {"data": job}]):
        confirm_destination("http://hr.example", "token", 7, 9)
    with patch("move_employee.call", side_effect=[{"data": hr}, {"data": job}]):
        try:
            confirm_destination("http://hr.example", "token", 7, 8)
        except ImportError as error:
            assert "UNMAPPED" in str(error)
        else:
            raise AssertionError("A different HR subunit was accepted.")

    oid = "8d1480d5-0d25-48cf-9644-c8e0cb1abc72"
    baseline_ref = {"oid": BASELINE_OID}
    finance_ref = {"oid": FINANCE_OID}
    owner_ref = {"oid": FINANCE_OID, "relation": "org:owner"}
    person = {
        "oid": oid, "employeeNumber": "orangehrm-local:7", "activation": {"effectiveStatus": "enabled"},
        "assignment": [{"@id": 1, "targetRef": baseline_ref}, {"@id": 2, "targetRef": finance_ref},
                       {"@id": 3, "targetRef": owner_ref}],
        "roleMembershipRef": [baseline_ref, finance_ref, owner_ref],
    }
    current = {**person, "assignment": [person["assignment"][0], person["assignment"][2]],
               "roleMembershipRef": [baseline_ref, owner_ref]}
    with patch("move_employee.finance_cases", return_value=[{"state": "open"}]), \
            patch("move_employee.call") as midpoint_write:
        try:
            remove_midpoint_finance("http://midpoint.example/users", "fixture", person, True)
        except ImportError as error:
            assert "open Finance approval" in str(error)
        else:
            raise AssertionError("The mover accepted an open Finance case.")
        midpoint_write.assert_not_called()
    with patch("move_employee.finance_cases", return_value=[]), \
            patch("move_employee.find_user", return_value=current), \
            patch("move_employee.call") as midpoint_write, redirect_stdout(io.StringIO()):
        remove_midpoint_finance("http://midpoint.example/users", "fixture", person, True)
        delta = midpoint_write.call_args.kwargs["payload"]["objectModification"]["itemDelta"]
        assert delta["modificationType"] == "delete"
        assert delta["value"] == [{"@type": "c:AssignmentType", "@id": 2}]

    memberships = {"baseline", "finance", "outside-lab"}
    writes = []

    def fixture(method, url, *, authorization, **kwargs):
        if method == "GET":
            assert url.endswith("/users/synthetic/groups")
            return [{"id": name} for name in memberships]
        assert method == "DELETE" and url.endswith("/groups/finance/users/synthetic")
        writes.append(url)
        memberships.remove("finance")

    user = {"id": "synthetic", "status": "ACTIVE"}
    with redirect_stdout(io.StringIO()) as output:
        remove_okta_finance("https://okta.example/api/v1", "fixture", user, "baseline", "finance", False, fixture)
        assert not writes
        remove_okta_finance("https://okta.example/api/v1", "fixture", user, "baseline", "finance", True, fixture)
        remove_okta_finance("https://okta.example/api/v1", "fixture", user, "baseline", "finance", True, fixture)
    assert len(writes) == 1 and memberships == {"baseline", "outside-lab"}
    assert output.getvalue().splitlines() == [
        "WOULD_REMOVE NOVABANK-FINANCE-REPORTING", "OKTA_FINANCE_REMOVED", "OKTA_FINANCE_ABSENT"
    ]
    print("Mover contract passed for destination validation, preview, scoped removal and retry.")


def verify_midpoint():
    role = ROOT / "infrastructure/midpoint/mover/finance-mover-role.xml"
    role_oid = "47ea7afd-615e-4ab8-b886-8af75642ab0f"
    admin = authorization("administrator", os.environ["MIDPOINT_ADMIN_PASSWORD"])
    req = Request(f"{REST}/roles", data=role.read_bytes(), method="POST",
                  headers={"Content-Type": "application/xml", "Authorization": admin})
    with HTTP.open(req, timeout=20) as response:
        assert response.status in CREATE
    username = "smoke-test-finance-mover"
    password = "Aa7" + secrets.token_hex(18)
    users = f"{REST}/users"
    call("POST", users, authorization=admin, payload={"user": {
        "name": username,
        "credentials": {"password": {"value": {"clearValue": password}}},
        "assignment": role_assignment(role_oid),
    }}, expected=CREATE)
    service = authorization(username, password)
    key = "orangehrm-local:7"  # Approved Finance test user from the joiner workflow.
    person = find_user(users, service, key)
    assert membership(person, BASELINE_OID) and membership(person, FINANCE_OID)
    assert len(finance_assignments(person)) == 1

    baseline = next(assignment for assignment in person["assignment"]
                    if assignment.get("targetRef", {}).get("oid") == BASELINE_OID)
    unauthorized = (
        {"path": "assignment", "modificationType": "delete",
         "value": {"@type": "c:AssignmentType", "@id": baseline["@id"]}},
        {"path": "assignment", "modificationType": "add", "value": role_assignment(FINANCE_OID, "owner")},
    )
    for delta in unauthorized:
        try:
            patch_user(person["oid"], [delta], service)
        except ApiError as error:
            assert error.status == 403
        else:
            raise AssertionError("Mover service exceeded its granted permissions.")
    remove_midpoint_finance(users, service, person, False)
    assert membership(find_user(users, service, key), FINANCE_OID)
    remove_midpoint_finance(users, service, person, True)
    current = find_user(users, service, key)
    assert membership(current, BASELINE_OID) and not membership(current, FINANCE_OID)
    remove_midpoint_finance(users, service, current, True)
    print("Live midPoint verified scoped Finance removal and baseline retention.")


if __name__ == "__main__":
    verify_contract()
    if "--midpoint" in sys.argv[1:]:
        verify_midpoint()
