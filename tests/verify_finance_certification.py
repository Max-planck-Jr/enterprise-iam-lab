"""Start the Finance certification against the disposable Compose midPoint."""

import os
from urllib.request import Request

from verify_joiner_policy import (
    CREATE, HTTP, OWNER_OID, REST, ROOT, as_list, authorization, import_role, patch_user,
    role_assignment, wait_until,
)
from import_employee import call, find_identity
from provision_okta import FINANCE_OID


def main():
    admin = authorization("administrator", os.environ["MIDPOINT_ADMIN_PASSWORD"])
    fixtures = ROOT / "infrastructure/midpoint/certification"
    reviewer_role = import_role(fixtures / "finance-access-reviewer.xml", admin)
    patch_user(OWNER_OID, [{"modificationType": "add", "path": "assignment",
                           "value": role_assignment(reviewer_role)}], admin)

    definition = "fdc608ef-2a56-4bd3-9cb6-d440fc807736"
    request = Request(f"{REST}/accessCertificationDefinitions",
                      data=(fixtures / "finance-access-review.xml").read_bytes(), method="POST",
                      headers={"Content-Type": "application/xml", "Authorization": admin})
    with HTTP.open(request, timeout=20) as response:
        assert response.status in CREATE

    task = {
        "name": "Smoke test Finance certification launch",
        "ownerRef": {"oid": "00000000-0000-0000-0000-000000000002", "type": "c:UserType"},
        "executionStatus": "runnable",
        "handlerUri": "http://midpoint.evolveum.com/xml/ns/public/certification/task/campaign-creation/handler-3",
        "objectRef": {"oid": definition, "type": "c:AccessCertificationDefinitionType"},
        "schedule": {"recurrence": "single"},
    }
    call("POST", f"{REST}/tasks", authorization=admin, payload={"task": task}, expected=CREATE)
    campaigns = f"{REST}/accessCertificationCampaigns"

    def open_campaign():
        data = call("POST", f"{campaigns}/search", authorization=admin, payload={"query": {
            "filter": {"text": f'definitionRef matches (oid = "{definition}")'},
        }})
        matches = as_list(data["object"].get("object"))
        assert len(matches) <= 1, matches
        if matches and matches[0].get("state") == "inReviewStage":
            return matches[0]["oid"]
        return None

    campaign = wait_until(open_campaign, "The Finance campaign did not reach its review stage.")
    data = call("GET", f"{campaigns}/{campaign}?include=case", authorization=admin)["accessCertificationCampaign"]
    cases = as_list(data.get("case"))
    users = f"{REST}/users"
    expected = {find_identity(users, admin, f"orangehrm-local:{number}") for number in (7, 86)}
    assert len(cases) == len(expected) and {case["objectRef"]["oid"] for case in cases} == expected, cases
    for case in cases:
        assert case["targetRef"]["oid"] == FINANCE_OID
        work_items = as_list(case.get("workItem"))
        assert len(work_items) == 1, case
        assert {ref["oid"] for ref in as_list(work_items[0].get("assigneeRef"))} == {OWNER_OID}, case
    print("Live campaign contained only the approved Finance members and routed both items to the Finance owner.")


if __name__ == "__main__":
    main()
