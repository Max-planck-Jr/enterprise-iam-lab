"""Build a local, read-only NovaBank AI discovery and access review."""

import argparse
import csv
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import webbrowser

from ai_sources import AGENTS, CHANNELS, fortinet, inventory, registered, rights
from import_employee import ImportError as LabError

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "infrastructure/ispm"


def assess(item):
    if item.source == "signal":
        return "Investigate", "Trace the activity to a workload or person before classifying it."
    actual, approved = rights(item.access), rights(item.allowed)
    if item.decision == "denied":
        if item.state == "disabled" and actual == set():
            if item.owner:
                return "Contained", "Keep evidence of disablement and withdrawal of all access."
            return "Missing owner", "Record the team accountable for containment."
        if item.source in AGENTS and item.state == "active":
            return "Shadow agent", "Escalate to security. Disable the workload and withdraw grants under change control."
        return "Verify removal", "Confirm disablement and verify that no access remains."
    if item.decision == "pending":
        if item.source in AGENTS:
            return "Potential shadow", "Validate the owner, business purpose and approval record."
        if item.source == "oauth":
            return "Review consent", "Check the consenting account, app and scopes. Revoke unjustified consent."
        return "Review server", "Identify the tools exposed and the agents using this server."
    if not item.owner:
        return "Missing owner", "Assign an accountable team and confirm approval."
    if actual is None or approved is None or item.state == "unknown":
        return "Incomplete", "Confirm state, effective access and the approved permission list."
    if actual - approved:
        return "Excess access", "Remove unapproved permissions: " + ", ".join(sorted(actual - approved))
    if item.state == "disabled" and actual:
        return "Residual access", "Review remaining rights on the disabled identity."
    return "Within policy", "Retain the decision and schedule the next review."


def review(records, prior, registry):
    rows = []
    for key in sorted(set(records) | set(prior)):
        old = prior.get(key)
        item = records.get(key)
        if item is None:
            item = old
            status, action = "Missing evidence", "Absent from recheck. Confirm the outcome at the source."
        else:
            status, action = assess(item)
            if old and (item.observed_at <= old.observed_at or item.evidence == old.evidence):
                status, action = "Repeat check", "Supply newer evidence with a distinct reference."
        match = "No link supplied"
        if item.okta_id:
            match = "Unchecked" if registry is None else registry.get(item.okta_id, "ID absent")
            if match == "ACTIVE" and status == "Contained":
                status, action = "Check registration", "The linked Okta agent remains active. Verify containment across both systems."
        if old and status == "Within policy" and (old.allowed != item.allowed or old.decision != item.decision):
            status, action = "Policy changed", "Validate the new approval independently before closing this case."
        rows.append(dict(channel=CHANNELS[item.source], agent=item.source in AGENTS,
                         key=" / ".join(key[1:]), label=item.label, status=status, action=action,
                         previous=assess(old)[0] if old else "", state=item.state,
                         owner=item.owner or "Unassigned", decision=item.decision,
                         access=item.access, allowed=item.allowed, evidence=item.evidence,
                         observed=item.observed_at.isoformat(), registration=match,
                         attention=status not in {"Within policy", "Contained"}))
    return sorted(rows, key=lambda row: (not row["attention"], row["status"] != "Shadow agent"))


def snapshot(title, records, prior, registry, network):
    linked = {item.okta_id for item in records.values() if item.okta_id}
    counts = {name: sum(item.source == source for item in records.values())
              for source, name in CHANNELS.items()}
    return dict(title=title, coverage=counts, rows=review(records, prior, registry),
                registrations=None if registry is None else [
                    [key, status, "Linked" if key in linked else "Needs mapping"]
                    for key, status in sorted(registry.items())],
                skipped=None if network is None else network[1],
                network=[] if network is None else [
                    [app, action, count] for (app, action), count in sorted(network[0].items())])


def collect(args):
    if args.mode == "demo":
        first, second = inventory(DEMO / "before.csv"), inventory(DEMO / "after.csv")
        net = fortinet(DEMO / "fortinet.log")
        registry = {"wlpDemo1": "ACTIVE", "wlpDemo9": "STAGED"}
        return [snapshot("Initial review", first, {}, registry, net),
                snapshot("After remediation", second, first, registry, net)]
    if not (args.inventory or args.fortinet or args.okta) or (args.previous and not args.inventory):
        raise ValueError("Provide --inventory, --fortinet or --okta. A recheck requires --inventory.")
    records = inventory(args.inventory) if args.inventory else {}
    previous = inventory(args.previous) if args.previous else {}
    network = fortinet(args.fortinet) if args.fortinet else None
    registry = registered(args.okta) if args.okta else None
    return [snapshot("Evidence review", records, previous, registry, network)]


def render(pages, demo):
    data = json.dumps({"demo": demo, "pages": pages, "generated": datetime.now(timezone.utc).isoformat()})
    template = (DEMO / "review.html").read_text(encoding="utf-8")
    return template.replace("REPORT_DATA", data.replace("<", r"\u003c"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--open", action="store_true", help="Open the report in your browser")
    modes.add_parser("demo", parents=[common])
    command = modes.add_parser("review", parents=[common])
    command.add_argument("--inventory", type=Path, help="Normalized ISPM / other evidence CSV")
    command.add_argument("--previous", type=Path, help="Earlier inventory CSV for comparison")
    command.add_argument("--fortinet", type=Path, help="FortiOS key=value log or .csv")
    command.add_argument("--okta", type=Path, help="Optional read-only Okta registry client JSON")
    args = parser.parse_args()
    output = ROOT / "secrets" / f"ai-{args.mode}.html"
    try:
        pages = collect(args)
        html = render(pages, args.mode == "demo")
        output.parent.mkdir(mode=0o700, exist_ok=True)
        output.write_text(html, encoding="utf-8")
    except (LabError, ValueError, OSError, csv.Error) as error:
        message = str(error) if isinstance(error, LabError) or type(error) is ValueError else "Check input format, encoding and file permissions."
        sys.exit(f"Review stopped. {message} Disregard any earlier report.")
    print("SYNTHETIC DEMO" if args.mode == "demo" else "EVIDENCE REVIEW", output)
    if args.open:
        webbrowser.open(output.as_uri())


if __name__ == "__main__":
    main()
