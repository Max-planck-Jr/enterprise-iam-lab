"""Read-only evidence adapters. No calls to LLMs, endpoints or network appliances."""

from collections import Counter
import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import re
import shlex
from urllib.parse import urlsplit

from import_employee import call
from okta_token import load_config, request_token

CHANNELS = {
    "builder": "Builder platforms",
    "endpoint": "Endpoint agents",
    "mcp": "MCP servers",
    "oauth": "Browser OAuth grants",
    "custom": "Other validated agents",
    "signal": "Other AI activity",
}
AGENTS = {"builder", "endpoint", "custom"}
FIELDS = ("source", "instance", "record_id", "label", "observed_at", "state",
          "owner", "decision", "access", "allowed", "evidence", "okta_id")
ID = re.compile(r"[a-zA-Z0-9._:-]{1,120}")
REGISTRY = "/workload-principals/api/v2/ai-agents"


@dataclass(frozen=True)
class Observation:
    source: str
    instance: str
    record_id: str
    label: str
    observed_at: datetime
    state: str
    owner: str
    decision: str
    access: str
    allowed: str
    evidence: str
    okta_id: str

    @property
    def key(self):
        return self.source, self.instance, self.record_id


def rights(value):
    """Unknown differs from a verified empty set."""
    if value == "?":
        return None
    if value == "-":
        return set()
    parts = value.split("|")
    if any(not p or p.strip() != p or p in ("?", "-") for p in parts):
        raise ValueError("Invalid access list. Use | between permissions, ? for unknown or - for none.")
    return set(parts)


def inventory(path):
    records = {}
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.DictReader(stream, strict=True)
        if rows.fieldnames != list(FIELDS):
            raise ValueError("Use the Phase 6 inventory CSV header in the documented order.")
        for row in rows:
            if None in row or any(v is None or v != v.strip() or not v.isprintable()
                                  or len(v) > 1024 for v in row.values()):
                raise ValueError(f"Check CSV fields on row {rows.line_num}.")
            try:
                stamp = datetime.fromisoformat(row["observed_at"].replace("Z", "+00:00"))
                if stamp.tzinfo is None or stamp > datetime.now(timezone.utc):
                    raise ValueError
                row["observed_at"] = stamp.astimezone(timezone.utc)
            except (ValueError, OverflowError):
                raise ValueError(f"Use a non-future ISO timestamp with timezone on row {rows.line_num}.") from None
            item = Observation(**row)
            if (item.source not in CHANNELS or not item.label or item.key in records
                    or not ID.fullmatch(item.instance) or not ID.fullmatch(item.record_id)
                    or item.state not in ("active", "disabled", "unknown")
                    or item.decision not in ("approved", "denied", "pending")
                    or not ID.fullmatch(item.evidence)
                    or (item.okta_id and (item.source not in AGENTS or not ID.fullmatch(item.okta_id)))):
                raise ValueError(f"Invalid or duplicate observation on row {rows.line_num}.")
            rights(item.access)
            rights(item.allowed)
            records[item.key] = item
    return records


def fortinet(path):
    """Count FortiOS application signatures without copying raw telemetry."""
    counts = Counter()
    skipped = 0
    with path.open(encoding="utf-8-sig", newline="") as stream:
        if path.suffix.lower() == ".csv":
            rows = csv.DictReader(stream, strict=True)
            fields = rows.fieldnames or []
            if not {"appcat", "app", "action"} <= set(fields) or len(set(fields)) != len(fields):
                raise ValueError("Expected Fortinet CSV columns appcat, app and action.")
        else:
            rows = (log_fields(line) for line in stream if line.strip())
        for fields in rows:
            if None in fields:
                raise ValueError("Malformed Fortinet CSV record.")
            app = fields.get("app") or ""
            if (fields.get("appcat") != "GenAI"
                    or not re.fullmatch(r"[a-zA-Z0-9_. +()-]{1,100}", app)):
                skipped += 1
                continue
            action = (fields.get("action") or "").lower()
            outcome = {"pass": "Allowed", "accept": "Allowed", "allow": "Allowed",
                       "block": "Blocked", "blocked": "Blocked", "deny": "Blocked",
                       "drop": "Blocked"}.get(action, "Unknown")
            counts[app, outcome] += 1
    return counts, skipped


def log_fields(line):
    fields = {}
    for pair in shlex.split(line, comments=False):
        name, sep, value = pair.partition("=")
        if sep and name in ("appcat", "app", "action"):
            if name in fields:
                raise ValueError("Duplicate Fortinet field.")
            fields[name] = value
    return fields


def registered(config_path):
    config = load_config(config_path)
    token, proof = request_token(config, scopes=("okta.aiAgents.read",))
    auth = ("DPoP " if proof else "Bearer ") + token["access_token"]
    return list_agents(config["okta_org"], auth, proof.call if proof else call)


def list_agents(origin, auth, request):
    endpoint = origin + REGISTRY
    url = endpoint + "?limit=200"
    seen = set()
    result = {}
    while url:
        if (not isinstance(url, str) or not url.startswith(endpoint + "?")
                or urlsplit(url)._replace(query="").geturl() != endpoint
                or url in seen or len(seen) >= 1000):
            raise ValueError("Unexpected Okta registry continuation. Stopped before following it.")
        seen.add(url)
        headers = {}
        page = request("GET", url, authorization=auth, response_headers=headers)
        if (not isinstance(page, dict) or not isinstance(page.get("data"), list)
                or not isinstance(page.get("_links"), dict)):
            raise ValueError("Unexpected Okta v2 registry page.")
        for agent in page["data"]:
            key = agent.get("id") if isinstance(agent, dict) else None
            if not isinstance(key, str) or not ID.fullmatch(key) or key in result:
                raise ValueError("Missing or repeated Okta registration ID.")
            # Keep only the ID and lifecycle status. Never match on a display name.
            status = agent.get("status")
            if not isinstance(status, str) or not re.fullmatch(r"[A-Z_]{1,48}", status):
                raise ValueError("Unexpected Okta registration status.")
            result[key] = status
        link = headers.get("Link", "")
        matches = re.findall(r'<([^<>]+)>\s*;\s*rel\s*=\s*"?next"?\s*(?:,|$)', link, re.I)
        body_next = page["_links"].get("next")
        if (len(matches) > 1 or (not matches and re.search(r'\brel\s*=\s*"?next\b', link, re.I))
                or (body_next is not None and (not isinstance(body_next, str) or not body_next))
                or (matches and body_next and matches[0] != body_next)):
            raise ValueError("Inconsistent Okta registry pagination.")
        url = body_next or (matches[0] if matches else None)
    return result
