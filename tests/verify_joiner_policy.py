"""Exercise the midPoint joiner roles in the disposable Compose smoke test."""

import base64
import os
from pathlib import Path
import secrets
import sys
import time
from urllib.request import Request
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from import_employee import HTTP, call, find_identity

REST = "http://127.0.0.1:8080/midpoint/ws/rest"
POLICY = ROOT / "infrastructure/midpoint/joiner"
APPROVER = "00000000-0000-0000-0000-00000000000a"
OWNER_OID = "7ba4868f-aa55-43e9-9ace-88f7ec787ec5"
OWNER_NAME = "smoke-test-finance-owner"
CREATE = (201, 202, 204, 303)
UPDATE = (202, 204, 303)


def authorization(username, password):
    return "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()


def as_list(value):
    return value if isinstance(value, list) else [value] if value else []


def add_role(filename, auth):
    path = POLICY / filename
    request = Request(f"{REST}/roles", data=path.read_bytes(), method="POST",
                      headers={"Content-Type": "application/xml", "Authorization": auth})
    with HTTP.open(request, timeout=20) as response:
        assert response.status in CREATE
    return ElementTree.parse(path).getroot().attrib["oid"]


def role_assignment(oid, relation=None):
    target = {"oid": oid, "type": "c:RoleType"}
    if relation:
        target["relation"] = f"org:{relation}"
    return {"@type": "c:AssignmentType", "targetRef": target}


def patch_user(oid, items, auth):
    call("PATCH", f"{REST}/users/{oid}", authorization=auth,
         payload={"objectModification": {"itemDelta": items}}, expected=UPDATE)


def search_cases(oid, finance, auth):
    query = f'objectRef matches (oid = "{oid}") AND targetRef matches (oid = "{finance}")'
    result = call("POST", f"{REST}/cases/search", authorization=auth,
                  payload={"query": {"filter": {"text": query}}})
    return as_list(result["object"].get("object"))


def read_user(oid, auth):
    return call("GET", f"{REST}/users/{oid}", authorization=auth)["user"]


def assigned(oid, role, auth):
    user = read_user(oid, auth)
    return any(a.get("targetRef", {}).get("oid") == role for a in as_list(user.get("assignment")))


def wait_until(read, detail):
    for _ in range(20):
        result = read()
        if result:
            return result
        time.sleep(0.5)
    raise AssertionError(detail)


def owner_work_item(oid, finance, admin):
    def locate():
        for case in search_cases(oid, finance, admin):
            for item in as_list(case.get("workItem")):
                assignees = {u["oid"] for u in as_list(item.get("assigneeRef"))}
                if OWNER_OID in assignees and not item.get("closeTimestamp") and not item.get("output"):
                    return case["oid"], item["@id"]
        return None

    return wait_until(locate, "The expected Finance owner did not receive an open work item")


def main():
    admin = authorization("administrator", os.environ["MIDPOINT_ADMIN_PASSWORD"])
    baseline = add_role("workforce-baseline.xml", admin)
    finance = add_role("finance-reporting.xml", admin)
    person = find_identity(f"{REST}/users", admin, "orangehrm-local:7")
    assert person and read_user(person, admin)["activation"]["administrativeStatus"] == "disabled"
    patch_user(person, [
        {"modificationType": "replace", "path": "activation/administrativeStatus", "value": "enabled"},
        {"modificationType": "add", "path": "assignment", "value": role_assignment(baseline)},
    ], admin)
    assert assigned(person, baseline, admin), "Baseline assignment did not take effect immediately."

    finance_delta = [{"modificationType": "add", "path": "assignment", "value": role_assignment(finance)}]
    patch_user(person, finance_delta, admin)
    assert not assigned(person, finance, admin), "Finance assignment with no role owner was granted."
    print("Workforce baseline is immediate. Finance fails closed without an owner.", flush=True)

    rest_role = "53214b4f-9f48-4e16-a79c-38c1120ce29a"
    call("POST", f"{REST}/roles", authorization=admin, payload={"role": {
        "oid": rest_role,
        "name": "smoke-test-approval-rest",
        "authorization": {"action": "http://midpoint.evolveum.com/xml/ns/public/security/authorization-rest-3#completeWorkItem"},
    }}, expected=CREATE)
    password = "Aa7" + secrets.token_hex(18)
    call("POST", f"{REST}/users", authorization=admin, payload={"user": {
        "oid": OWNER_OID, "name": OWNER_NAME,
        "credentials": {"password": {"value": {"clearValue": password}}},
        "assignment": [role_assignment(APPROVER), role_assignment(rest_role),
                       role_assignment(finance, "owner")],
    }}, expected=CREATE)
    owner = authorization(OWNER_NAME, password)

    for decision in ("reject", "approve"):
        patch_user(person, finance_delta, admin)
        case, item = owner_work_item(person, finance, admin)
        assert not assigned(person, finance, admin), "Finance was granted before the owner's decision."
        call("POST", f"{REST}/cases/{case}/workItems/{item}/complete", authorization=owner,
             payload={"output": {"@type": "c:AbstractWorkItemOutputType",
                                 "outcome": f"http://midpoint.evolveum.com/xml/ns/public/model/approval/outcome#{decision}"}},
             expected=UPDATE)
        wait_until(lambda: any(c["oid"] == case and str(c.get("state")).endswith("closed")
                               for c in search_cases(person, finance, admin)),
                   f"Finance case did not close after {decision}")
        if decision == "reject":
            assert not assigned(person, finance, admin), "Rejected Finance role was granted."
        else:
            wait_until(lambda: assigned(person, finance, admin), "Approved Finance role was not assigned.")
    assert assigned(person, baseline, admin)
    print("The Finance role owner rejected and approved separate cases. Only the approved case granted the role.")


if __name__ == "__main__":
    main()
