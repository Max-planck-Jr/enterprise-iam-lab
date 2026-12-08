"""Preview or stage one governed midPoint identity in the NovaBank Okta demo org."""

import argparse
import base64
import getpass
import json
import os
import re
import sys
from urllib.parse import quote, urlencode

from finance_requests import FINANCE_OID, as_list, local_name
from import_employee import ImportError, call, find_user, local_settings
from okta_token import DEFAULT_CONFIG, load_config, okta_origin, request_token
from sync_employees import DEFAULT_STATE, lock_state

LIFECYCLE_LOCK = DEFAULT_STATE.with_name("okta-lifecycle")

BASELINE_OID = "db6c4769-ad49-4078-af88-aad583408936"
BASELINE_GROUP = "NOVABANK-WORKFORCE-BASELINE"
FINANCE_GROUP = "NOVABANK-FINANCE-REPORTING"


def member_roles(person):
    return {
        ref.get("oid") for ref in as_list(person.get("roleMembershipRef"))
        if local_name(ref.get("relation", "default")) == "default"
    }


def person_profile(person, key):
    if not person or (person.get("activation") or {}).get("effectiveStatus") != "enabled":
        return None, False
    roles = member_roles(person)
    if BASELINE_OID not in roles:
        return None, False
    first, last, email = (person.get(field) for field in ("givenName", "familyName", "emailAddress"))
    first = first.get("orig") if isinstance(first, dict) else first
    last = last.get("orig") if isinstance(last, dict) else last
    if not all(isinstance(value, str) and value.strip() for value in (first, last, email)):
        raise ImportError("Sync the user's given name, family name, and work email first.")
    email = email.strip()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ImportError("The user's work email is not a valid login.")
    return {"firstName": first.strip(), "lastName": last.strip(), "email": email,
            "login": email, "employeeNumber": key}, FINANCE_OID in roles


def find_okta_user(api, auth, profile, request):
    employee_number = profile["employeeNumber"]
    login = profile["login"]
    search = f"profile.employeeNumber eq {json.dumps(employee_number)} or profile.login eq {json.dumps(login)}"
    query = urlencode({"search": search, "limit": 2})
    matches = request("GET", f"{api}/users?{query}", authorization=auth)
    if not isinstance(matches, list) or len(matches) > 1:
        raise ImportError("Unexpected Okta correlation results. Review the employee number and login.")
    if not matches:
        return None

    user_id = quote(matches[0]["id"], safe="")
    user = request("GET", f"{api}/users/{user_id}", authorization=auth)
    current = user.get("profile") or {}
    if current.get("employeeNumber") != employee_number:
        raise ImportError("The Okta login already belongs to a different or unmanaged identity.")
    current_login = current.get("login")
    if not isinstance(current_login, str) or current_login.casefold() != login.casefold():
        raise ImportError("The employee number is associated with a different login in Okta.")
    return user


def verify_groups(api, auth, baseline_group, finance_group, request):
    for group_id, name in ((baseline_group, BASELINE_GROUP), (finance_group, FINANCE_GROUP)):
        group = request("GET", f"{api}/groups/{group_id}", authorization=auth)
        if group.get("type") != "OKTA_GROUP" or group.get("profile", {}).get("name") != name:
            raise ImportError(f"The configured group ID is not the expected Okta group {name}.")


def provision(api, auth, profile, finance, baseline_group, finance_group, apply, *, dpop=None):
    request = dpop.call if dpop else call
    verify_groups(api, auth, baseline_group, finance_group, request)

    key = profile["employeeNumber"]
    user = find_okta_user(api, auth, profile, request)
    if not user:
        print(f"{'CREATE_STAGED' if apply else 'WOULD_STAGE'} {key}", flush=True)
        if not apply:
            print("WOULD_ADD " + BASELINE_GROUP)
            if finance:
                print("WOULD_ADD " + FINANCE_GROUP)
            return
        user = request("POST", f"{api}/users?activate=false", authorization=auth, payload={"profile": profile})
        if user.get("status") != "STAGED" or user.get("profile", {}).get("employeeNumber") != key:
            raise ImportError("Okta did not return the expected staged user. Review the account.")
    if user.get("status") not in {"STAGED", "ACTIVE"}:
        raise ImportError("Okta user is outside the supported STAGED or ACTIVE lifecycle states.")
    user_id = quote(user["id"], safe="")
    groups = request("GET", f"{api}/users/{user_id}/groups", authorization=auth)
    membership_ids = {group["id"] for group in groups}
    if not finance and finance_group in membership_ids:
        raise ImportError("Okta Finance membership exists without a Finance entitlement in midPoint. Review the drift.")
    desired = [(baseline_group, BASELINE_GROUP)]
    if finance:
        desired.append((finance_group, FINANCE_GROUP))
    for group_id, name in desired:
        if group_id in membership_ids:
            print(f"ALREADY_MEMBER {name}")
        elif apply:
            request("PUT", f"{api}/groups/{group_id}/users/{user_id}", authorization=auth, expected=(204,))
            print(f"ADDED {name}")
        else:
            print(f"WOULD_ADD {name}")
    if apply:
        final = request("GET", f"{api}/users/{user_id}/groups", authorization=auth)
        if not {group_id for group_id, _ in desired} <= {group["id"] for group in final}:
            raise ImportError("Okta group membership is still unconfirmed. Verify or retry the same employee.")


def valid_group_ids(baseline, finance):
    return baseline != finance and all(
        isinstance(group, str) and re.fullmatch(r"[A-Za-z0-9]+", group) for group in (baseline, finance)
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employee", type=int, required=True, help="OrangeHRM internal employee number")
    parser.add_argument("--okta-config", help="OAuth and group settings JSON (default: secrets/okta.json)")
    parser.add_argument("--okta-org", help="HTTPS origin of the Okta demo org")
    parser.add_argument("--baseline-group", help="NOVABANK-WORKFORCE-BASELINE group ID")
    parser.add_argument("--finance-group", help="NOVABANK-FINANCE-REPORTING group ID")
    parser.add_argument("--midpoint-user", default="okta-export.service")
    parser.add_argument("--apply", action="store_true", help="Write to Okta. Default is preview.")
    args = parser.parse_args()
    if args.employee < 1:
        parser.error("--employee must be positive")
    config = None
    manual_settings = any((args.okta_org, args.baseline_group, args.finance_group))
    if args.okta_config or not manual_settings:
        if manual_settings:
            parser.error("--okta-config already supplies the Okta org and groups")
        config = load_config(args.okta_config or DEFAULT_CONFIG)
        origin = config["okta_org"]
        baseline = config.get("baseline_group_id")
        finance_group = config.get("finance_group_id")
    else:
        if not args.okta_org:
            parser.error("Provide --okta-config or --okta-org with both group IDs")
        origin = okta_origin(args.okta_org)
        baseline, finance_group = args.baseline_group, args.finance_group
    if not valid_group_ids(baseline, finance_group):
        parser.error("Provide two distinct Okta group IDs")
    _, users_url, _ = local_settings()
    password = os.environ.get("NOVABANK_OKTA_EXPORT_PASSWORD") or getpass.getpass("midPoint export password: ")
    mid_auth = "Basic " + base64.b64encode(f"{args.midpoint_user}:{password}".encode()).decode()
    key = f"orangehrm-local:{args.employee}"
    profile, finance = person_profile(find_user(users_url, mid_auth, key), key)
    if profile is None:
        print(f"NOT_ELIGIBLE {key} (requires an enabled identity and Workforce Baseline)")
        return
    dpop = None
    if config is not None:
        response, dpop = request_token(config)
        token = response["access_token"]
    else:
        token = os.environ.get("NOVABANK_OKTA_ACCESS_TOKEN") or getpass.getpass("Okta OAuth access token: ")
    if not token.strip():
        parser.error("Provide an Okta OAuth access token")
    scheme = "DPoP" if dpop else "Bearer"
    provision(origin + "/api/v1", f"{scheme} {token.strip()}", profile, finance, baseline,
              finance_group, args.apply, dpop=dpop)


if __name__ == "__main__":
    try:
        with lock_state(LIFECYCLE_LOCK):
            main()
    except (ImportError, OSError, ValueError, KeyError) as error:
        sys.exit(f"Provisioning stopped: {error}")
