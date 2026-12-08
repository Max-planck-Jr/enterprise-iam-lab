"""Report differences between midPoint roles and the two NovaBank Okta groups."""

import argparse
from base64 import b64encode
from collections import defaultdict
from datetime import datetime
import getpass
from html import escape
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

from import_employee import ImportError, call, local_settings
from okta_token import DEFAULT_CONFIG, load_config, request_token
from provision_okta import BASELINE_GROUP, BASELINE_OID, FINANCE_GROUP, FINANCE_OID, member_roles, valid_group_ids, verify_groups


PAGE_SIZE = 200
DEFAULT_OUTPUT = Path("secrets/okta-reconciliation.html")
READ_SCOPES = ("okta.groups.read",)
EMPLOYEE_KEY = re.compile(r"orangehrm-local:[1-9][0-9]*")
OKTA_ID = re.compile(r"[A-Za-z0-9]+")


def midpoint_people(users_url, auth, *, request=call, page_size=PAGE_SIZE):
    people = defaultdict(list)
    seen_oids = set()
    offset = 0
    while True:
        response = request("POST", f"{users_url}/search", authorization=auth, payload={"query": {
            "filter": {"text": 'employeeNumber startsWith "orangehrm-local:"'},
            "paging": {"offset": offset, "maxSize": page_size, "orderBy": "name"},
        }})
        container = response.get("object")
        if not isinstance(container, dict) or "ObjectListType" not in container.get("@type", ""):
            raise ImportError("Unexpected midPoint search result.")
        page = container.get("object", [])
        if isinstance(page, dict):
            page = [page]
        if not isinstance(page, list) or len(page) > page_size:
            raise ImportError("Unexpected midPoint search page.")
        if not page:
            return people
        for person in page:
            key = person.get("employeeNumber")
            oid = person.get("oid")
            if not isinstance(key, str) or not EMPLOYEE_KEY.fullmatch(key):
                raise ImportError("Unexpected employee number in midPoint search.")
            if not isinstance(oid, str) or not oid or oid in seen_oids:
                raise ImportError("midPoint paging repeated an identity or the object ID is missing.")
            seen_oids.add(oid)
            people[key].append(person)
        offset += len(page)


def group_members(api, auth, group_id, request):
    endpoint = f"{api}/groups/{group_id}/users"
    expected = urlsplit(endpoint)
    url = f"{endpoint}?limit={PAGE_SIZE}"
    seen_pages = set()
    members = {}
    while url:
        actual = urlsplit(url)
        if (actual.scheme, actual.netloc, actual.path) != (expected.scheme, expected.netloc, expected.path) or actual.fragment:
            raise ImportError("Okta returned a continuation outside the configured group endpoint.")
        if url in seen_pages:
            raise ImportError("Okta repeated a continuation link.")
        seen_pages.add(url)
        headers = {}
        page = request("GET", url, authorization=auth, response_headers=headers)
        if not isinstance(page, list):
            raise ImportError("Unexpected Okta group member list.")
        for user in page:
            user_id = user.get("id")
            if not isinstance(user_id, str) or not OKTA_ID.fullmatch(user_id) or user_id in members:
                raise ImportError("An Okta roster repeated a user or returned an invalid user ID.")
            members[user_id] = user.get("profile") or {}
        link = next((value for name, value in headers.items() if name.lower() == "link"), "")
        next_links = re.findall(r'<([^<>]+)>\s*;\s*rel\s*=\s*"next"\s*(?:,|$)', link, re.IGNORECASE)
        if len(next_links) > 1 or (not next_links and re.search(r'\brel\s*=\s*"?next\b', link, re.IGNORECASE)):
            raise ImportError("Unexpected Okta pagination header.")
        url = next_links[0] if next_links else None
    return members


def expected_groups(person):
    status = (person.get("activation") or {}).get("effectiveStatus")
    if status in {"disabled", "archived"}:
        return set()
    if status != "enabled":
        return None
    roles = member_roles(person)
    if BASELINE_OID not in roles:
        return set()
    groups = {BASELINE_GROUP}
    if FINANCE_OID in roles:
        groups.add(FINANCE_GROUP)
    return groups


def compare(people, rosters):
    targets = defaultdict(dict)
    findings = []
    matches = 0
    for group, members in rosters.items():
        for user_id, profile in members.items():
            key = profile.get("employeeNumber")
            if not isinstance(key, str) or not EMPLOYEE_KEY.fullmatch(key) or key not in people:
                findings.append(("Unlinked Okta member", user_id, group))
                continue
            targets[key].setdefault(user_id, {})[group] = profile.get("login")

    for key, records in people.items():
        accounts = targets[key]
        if len(records) != 1 or len(accounts) > 1:
            findings.append(("Ambiguous identity", key, "Review duplicate employee numbers."))
            continue
        person = records[0]
        desired = expected_groups(person)
        if desired is None:
            findings.append(("Unknown midPoint status", key, "Review the identity's effective status."))
            continue
        memberships = next(iter(accounts.values()), {})
        email = person.get("emailAddress")
        if memberships and (not isinstance(email, str) or not email.strip() or any(
            not isinstance(login, str) or login.casefold() != email.strip().casefold()
            for login in memberships.values()
        )):
            findings.append(("Login mismatch", key, "Review the midPoint work email and the Okta login."))
            continue
        if desired == memberships.keys():
            matches += 1
        for group in desired - memberships.keys():
            findings.append(("Missing membership", key, group))
        for group in memberships.keys() - desired:
            findings.append(("Unexpected membership", key, group))
    return matches, sorted(findings)


def render_report(people, matches, findings):
    cells = "".join(
        "<tr>" + "".join(f"<td>{escape(value)}</td>" for value in (finding, identity, detail)) + "</tr>"
        for finding, identity, detail in findings
    )
    if not cells:
        cells = '<tr><td colspan="3">No differences found in the two managed groups.</td></tr>'
    stamp = datetime.now().astimezone().isoformat(timespec="seconds")
    return f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>NovaBank access reconciliation</title>
<style>
body {{ font: 1rem/1.5 system-ui, sans-serif; color: #172f49; background: #edf2f7; margin: 0; }}
main {{ max-width: 62rem; margin: 4vh auto; padding: 2rem; background: white; }}
table {{ border-collapse: collapse; width: 100%; }}
th, td {{ border-bottom: 1px solid #bfd0dd; padding: .7rem; text-align: left; overflow-wrap: anywhere; }}
th {{ background: #e5eef7; }}
</style>
<main>
<h1>NovaBank access reconciliation</h1>
<p>Workforce Baseline and Finance Reporting groups in Okta</p>
<p>Snapshot <time>{stamp}</time></p>
<p>{len(people)} midPoint employee references · {matches} matched · {len(findings)} findings</p>
<table>
<thead><tr><th scope="col">Finding</th><th scope="col">Identity reference</th><th scope="col">Group or detail</th></tr></thead>
<tbody>{cells}</tbody>
</table>
</main>
</html>
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--okta-config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Path for a new HTML report")
    args = parser.parse_args()
    if args.output.suffix.lower() != ".html":
        parser.error("--output must end in .html")
    config = load_config(args.okta_config)
    baseline = config.get("baseline_group_id")
    finance = config.get("finance_group_id")
    if not valid_group_ids(baseline, finance):
        parser.error("Configure two distinct Okta group IDs.")

    _, users_url, _ = local_settings()
    password = os.environ.get("NOVABANK_OKTA_EXPORT_PASSWORD") or getpass.getpass("midPoint export password: ")
    mid_auth = "Basic " + b64encode(f"okta-export.service:{password}".encode()).decode()
    people = midpoint_people(users_url, mid_auth)

    response, proof = request_token(config, scopes=READ_SCOPES)
    auth = f"{'DPoP' if proof else 'Bearer'} {response['access_token']}"
    request = proof.call if proof else call
    api = config["okta_org"] + "/api/v1"
    verify_groups(api, auth, baseline, finance, request)
    rosters = {
        BASELINE_GROUP: group_members(api, auth, baseline, request),
        FINANCE_GROUP: group_members(api, auth, finance, request),
    }
    matches, findings = compare(people, rosters)
    with args.output.open("x", encoding="utf-8") as file:
        file.write(render_report(people, matches, findings))
    print(f"RECONCILED {len(people)} employee references, {matches} matched, {len(findings)} findings")
    print(f"Report {args.output}")
    return 2 if findings else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError) as error:
        sys.exit(f"Reconciliation incomplete: {error}")
