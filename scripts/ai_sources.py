"""Read-only evidence adapters. No calls to LLMs, endpoints or network appliances."""

import csv
from dataclasses import dataclass
from datetime import datetime, timezone
import re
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


FALCON_HEADERS = {
    "endpoints": ("Source", "Endpoint", "Agent Platform", "MCP Servers", "Last Activity"),
    "servers": ("Source", "Name", "Linked Agents", "Endpoint Users", "Last Activity"),
}


def crowdstrike(paths):
    """Read reduced Falcon observations from the two ISPM views, without user identities."""
    result = {}
    for path in paths:
        with path.open(encoding="utf-8-sig", newline="") as stream:
            rows = csv.DictReader(stream, strict=True)
            fields = rows.fieldnames or []
            kind = next((name for name, header in FALCON_HEADERS.items()
                         if sorted(fields) == sorted(header)), None)
            if not kind or kind in result:
                raise ValueError("Supply one reduced CrowdStrike CSV per view. Check headers and remove extra columns.")
            result[kind] = []
            seen = set()
            for row in rows:
                if (None in row or row.get("Source") != "CrowdStrike Falcon"
                        or any(value is None or value != value.strip() or not value.isprintable()
                               or len(value) > 512 for value in row.values())):
                    raise ValueError(f"Invalid CrowdStrike {kind} row {rows.line_num}.")
                activity = row["Last Activity"]
                if activity not in ("", "?"):
                    try:
                        date = datetime.fromisoformat(activity.replace("Z", "+00:00"))
                        if date.tzinfo is None or date > datetime.now(timezone.utc):
                            raise ValueError
                        activity = date.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
                    except (ValueError, OverflowError):
                        raise ValueError(f"Use a past ISO timestamp with timezone or ? on {kind} row {rows.line_num}.") from None
                if kind == "endpoints":
                    key = (row["Endpoint"], row["Agent Platform"])
                    if not ID.fullmatch(key[0]) or not key[1]:
                        raise ValueError(f"Check endpoint alias and platform on row {rows.line_num}.")
                    servers = row["MCP Servers"]
                    values = [*key, "Unknown" if servers in ("", "?") else servers.replace("|", ", ")]
                else:
                    key = row["Name"]
                    counts = [row["Linked Agents"], row["Endpoint Users"]]
                    if not key or any(not re.fullmatch(r"[0-9]{1,10}", n) for n in counts):
                        raise ValueError(f"Check server name and counts on row {rows.line_num}.")
                    values = [key, *map(int, counts)]
                if key in seen:
                    raise ValueError(f"Duplicate CrowdStrike {kind} record on row {rows.line_num}.")
                seen.add(key)
                result[kind].append([*values, "Unknown" if activity in ("", "?") else activity])
    return result


def registered(config_path):
    config = load_config(config_path)
    token, proof = request_token(config, scopes=("okta.aiAgents.read",))
    auth = ("DPoP " if proof else "Bearer ") + token["access_token"]
    return list_agents(config["okta_org"], auth, proof.call if proof else call)


def list_agents(origin, auth, request, *, name_conflicts=None):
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
            # Names can block a duplicate creation, never establish an identity binding.
            if name_conflicts is not None:
                profile = agent.get("profile")
                if not isinstance(profile, dict) or not isinstance(profile.get("name"), str):
                    raise ValueError("Missing profile name during duplicate check.")
                name_conflicts.add(profile["name"].strip().casefold())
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
