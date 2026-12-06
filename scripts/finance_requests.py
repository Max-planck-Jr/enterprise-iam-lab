"""Submit Finance Reporting requests through midPoint's native approval policy."""

from datetime import date
import time
from uuid import UUID

from import_employee import ImportError, call, find_user

FINANCE_OID = "0a3899b1-bb32-431f-8c11-88c66f2e9ace"
APPROVAL_RULE = "novabank-finance-reporting-owner-approval"


def as_list(value):
    return value if isinstance(value, list) else [value] if value else []


def local_name(value):
    return str(value).rsplit("#", 1)[-1].rsplit(":", 1)[-1]


def verify_finance_policy(rest, auth):
    role = call("GET", f"{rest}/roles/{FINANCE_OID}", authorization=auth)["role"]
    for assignment in as_list(role.get("assignment")):
        rule = assignment.get("policyRule") or {}
        if rule.get("name") != APPROVAL_RULE:
            continue
        constraint = (rule.get("policyConstraints") or {}).get("assignment")
        approval = (rule.get("policyActions") or {}).get("approval")
        for action in as_list(approval):
            stages = as_list((action.get("approvalSchema") or {}).get("stage"))
            if len(stages) == 1 and any(
                "add" in as_list(item.get("operation")) for item in as_list(constraint)
            ):
                stage = stages[0]
                if (list(map(local_name, as_list(stage.get("approverRelation")))) == ["owner"]
                        and stage.get("evaluationStrategy") == "allMustApprove"
                        and stage.get("outcomeIfNoApprovers") == "reject"):
                    return
    raise ImportError("The expected Finance owner approval policy is missing or changed.")


def eligible_job(job, number, subunit_id, today):
    if not isinstance(job, dict) or job.get("empNumber") != number:
        raise ImportError("OrangeHRM returned unexpected employee job details.")
    subunit = job.get("subunit") or {}
    if not isinstance(subunit, dict) or subunit.get("id") != subunit_id:
        return "UNMAPPED"
    if "employeeTerminationRecord" not in job:
        return "HR_STATUS_UNKNOWN"
    termination = job["employeeTerminationRecord"]
    if termination is not None and (not isinstance(termination, dict)
                                    or "id" not in termination or termination["id"] is not None):
        return "TERMINATION_OR_UNKNOWN"
    try:
        start = date.fromisoformat(job.get("joinedDate"))
    except (TypeError, ValueError):
        return "START_DATE_UNKNOWN"
    return "ELIGIBLE" if start <= today else "FUTURE_START"


def finance_cases(rest, auth, oid):
    query = f'objectRef matches (oid = "{oid}") AND targetRef matches (oid = "{FINANCE_OID}")'
    result = call("POST", f"{rest}/cases/search", authorization=auth,
                  payload={"query": {"filter": {"text": query}}})
    objects = result.get("object")
    if not isinstance(objects, dict) or "ObjectListType" not in objects.get("@type", ""):
        raise ImportError("midPoint returned an unexpected case search response.")
    return as_list(objects.get("object"))


def existing_decision(cases):
    if not cases:
        return None
    if any(local_name(case.get("state")) == "open" for case in cases):
        return "PENDING"
    if any(local_name(case.get("outcome")) == "reject" for case in cases):
        return "REJECTED"
    return "CASE_HISTORY"


def request_finance(rest, auth, key, apply):
    users_url = f"{rest}/users"
    person = find_user(users_url, auth, key)
    if person is None:
        return "NOT_IMPORTED"
    if (person.get("activation") or {}).get("effectiveStatus") != "enabled":
        return "NOT_ACTIVE"
    if any(ref.get("oid") == FINANCE_OID and local_name(ref.get("relation", "default")) == "default"
           for ref in as_list(person.get("roleMembershipRef"))):
        return "ALREADY_ASSIGNED"
    oid = str(UUID(person["oid"]))
    decision = existing_decision(finance_cases(rest, auth, oid))
    if decision:
        return decision
    if not apply:
        return "WOULD_REQUEST"

    call("PATCH", f"{users_url}/{oid}", authorization=auth,
         payload={"objectModification": {"itemDelta": {
             "path": "assignment", "modificationType": "add",
             "value": {"@type": "c:AssignmentType",
                       "targetRef": {"oid": FINANCE_OID, "type": "c:RoleType"}},
         }}}, expected=(202, 204, 303))
    for _ in range(10):
        decision = existing_decision(finance_cases(rest, auth, oid))
        if decision:
            return "REQUESTED" if decision == "PENDING" else decision
        time.sleep(0.5)
    raise ImportError("No approval case was confirmed. Review the Finance policy and case history before retrying.")


def process_finance(orange_url, token, records, rest, auth, subunit_id, apply):
    verify_finance_policy(rest, auth)
    today = date.today()
    for number, record in records:
        key = f"orangehrm-local:{number}"
        if "terminationId" not in record or record["terminationId"] is not None:
            print(f"TERMINATION_OR_UNKNOWN {key}", flush=True)
            continue
        job = call("GET", f"{orange_url}/api/v2/pim/employees/{number}/job-details",
                   authorization=f"Bearer {token}").get("data")
        decision = eligible_job(job, number, subunit_id, today)
        if decision == "ELIGIBLE":
            decision = request_finance(rest, auth, key, apply)
        print(f"{decision} {key}", flush=True)
