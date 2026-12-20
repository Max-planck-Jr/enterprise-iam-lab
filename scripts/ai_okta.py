"""Bind only the two approved NovaBank assistants to the existing Workforce org."""

import argparse
import json
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit

from ai_sources import REGISTRY, list_agents
from import_employee import ApiError, ImportError as LabError, call
from okta_token import load_config, load_signing_key, request_token

PRIVATE = Path(__file__).resolve().parents[1] / "secrets"
NAMES = {"finance": "NovaBank Finance Assistant", "hr": "NovaBank HR Assistant"}
READ = ("okta.aiAgents.read",)
MANAGE = ("okta.aiAgents.manage",)
VALID_ID = re.compile(r"[a-zA-Z0-9_-]{3,100}")


def config(root=PRIVATE, writer=False):
    base = root / "okta.json"
    if not base.is_file():
        raise LabError("Missing secrets/okta.json. Run on the workstation configured for NovaBank provisioning.")
    workforce = load_config(base)
    dedicated = root / ("ai-registrar.json" if writer else "ai-okta.json")
    if writer and not dedicated.exists():
        raise LabError("Use a separate secrets/ai-registrar.json for staging or link a manually registered ID.")
    client = load_config(dedicated) if dedicated.exists() else workforce
    client["settings_file"] = dedicated.name if client is not workforce else base.name
    if client["okta_org"] != workforce["okta_org"]:
        raise LabError("Agent client and Workforce provisioning must use the same Okta org.")
    if writer and client["client_id"] in (workforce["client_id"], config(root)["client_id"]):
        raise LabError("Use a distinct registrar client. Keep management access out of the running lab.")
    return client


def binding_path(root, key):
    if key not in NAMES:
        raise LabError("Only Finance and HR are eligible.")
    return root / ("agent-" + key + ".json")


def bindings(root, origin):
    linked = {}
    for key in NAMES:
        path = binding_path(root, key)
        if path.exists():
            entry = json.loads(path.read_text(encoding="utf-8-sig"))
            if (not isinstance(entry, dict) or entry.get("okta_org") != origin or entry.get("agent") != key
                    or not isinstance(entry.get("id"), str) or not VALID_ID.fullmatch(entry["id"])
                    or entry["id"] in linked.values()):
                raise LabError("Invalid, duplicated or cross-org agent mapping. Check the private binding files.")
            linked[key] = entry["id"]
    return linked


def validate(record, key, expected=None):
    if (not isinstance(record, dict) or not isinstance(record.get("id"), str)
            or not VALID_ID.fullmatch(record["id"]) or (expected and record["id"] != expected)
            or not isinstance(record.get("profile"), dict) or record["profile"].get("name") != NAMES[key]
            or record.get("status") not in ("ACTIVE", "INACTIVE", "STAGED")):
        raise LabError("Unexpected Okta agent ID, name or lifecycle status. Check Directory > AI Agents.")
    return record["status"]


class Registry:
    """One reader token in memory. Every protected read checks current status by ID."""

    def __init__(self, root=PRIVATE):
        self.root = root
        self.client = config(root)
        self.origin = self.client["okta_org"]
        self.ids = bindings(root, self.origin)
        self.status = {key: "UNCHECKED" if key in self.ids else "UNLINKED" for key in NAMES}
        self.signer = load_signing_key(self.client)
        self.expiry = 0

    def session(self):
        if time.monotonic() >= self.expiry:
            response, proof = request_token(self.client, signing_key=self.signer, scopes=READ)
            self.request = proof.call if proof else call
            self.auth = ("DPoP " if proof else "Bearer ") + response["access_token"]
            self.expiry = time.monotonic() + max(0, min(3600, int(response.get("expires_in", 0))) - 60)
        return self.request, self.auth

    def lookup(self, key, agent_id):
        if key not in NAMES or not VALID_ID.fullmatch(agent_id):
            raise LabError("Invalid binding.")
        request, auth = self.session()
        obj = request("GET", self.origin + REGISTRY + "/" + agent_id, authorization=auth)
        return validate(obj, key, agent_id)

    def verify(self, key):
        if key not in self.ids:
            return "UNLINKED"
        try:
            self.status[key] = self.lookup(key, self.ids[key])
        except (LabError, ValueError, OSError, TypeError):
            self.expiry = 0
            self.status[key] = "UNAVAILABLE"
        return self.status[key]

    def names(self):
        request, auth = self.session()
        names = set()
        list_agents(self.origin, auth, request, name_conflicts=names)
        return names

    def link(self, key, agent_id):
        path = binding_path(self.root, key)
        status = self.lookup(key, agent_id)
        if key in self.ids:
            if self.ids[key] != agent_id:
                raise LabError("Refusing to overwrite an existing binding.")
        else:
            if agent_id in self.ids.values():
                raise LabError("Agent ID already linked.")
            with path.open("x", encoding="utf-8") as target:
                json.dump({"okta_org": self.origin, "agent": key, "id": agent_id}, target)
            self.ids[key] = agent_id
        path.with_suffix(".pending").unlink(missing_ok=True)
        self.status[key] = status
        return status

    def stage(self, key, apply=False):
        path = binding_path(self.root, key)
        if key in self.ids:
            return "ALREADY_LINKED " + self.lookup(key, self.ids[key])
        if path.with_suffix(".pending").exists():
            raise LabError("Previous creation unconfirmed. Verify in Directory > AI Agents and link the ID.")
        if NAMES[key].casefold() in self.names():
            raise LabError("Name already present. Check the registration in Okta and link its exact ID.")
        if not apply:
            return "WOULD_STAGE"
        writer = config(self.root, writer=True)
        token, proof = request_token(writer, scopes=MANAGE)
        request = proof.call if proof else call
        auth = ("DPoP " if proof else "Bearer ") + token["access_token"]
        # Persist an intent first. Never retry an ambiguous create on the next run.
        with path.with_suffix(".pending").open("x", encoding="utf-8") as marker:
            marker.write("Check Directory > AI Agents before retrying creation.")
        payload = {"profile": {"name": NAMES[key], "description": "NovaBank lab | synthetic data only"}}
        record = request("POST", self.origin + REGISTRY, authorization=auth,
                         payload=payload, expected=(201,), decode_created=True)
        validate(record, key)
        return "CREATED " + self.link(key, record["id"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="action", required=True)
    modes.add_parser("check", help="Read-only entitlement and binding check")
    stage = modes.add_parser("stage", help="Preview one registration. Use --apply to create.")
    stage.add_argument("key", choices=NAMES)
    stage.add_argument("--apply", action="store_true")
    link = modes.add_parser("link", help="Verify an existing registration and save its ID locally")
    link.add_argument("key", choices=NAMES)
    link.add_argument("agent_id")
    args = parser.parse_args()
    try:
        reader = Registry()
        print("WORKFORCE_ORG", urlsplit(reader.origin).hostname)
        if args.action == "check":
            print("READER_CONFIG", "secrets/" + reader.client["settings_file"])
            names = reader.names()
            print("REGISTRY_READ_OK")
            for key, name in NAMES.items():
                status = reader.lookup(key, reader.ids[key]) if key in reader.ids else (
                    "VERIFY_ID" if name.casefold() in names else "UNLINKED")
                print(key, status)
            print("ISPM delivery requires a separate event check.")
        elif args.action == "link":
            print(args.key, "LINKED", reader.link(args.key, args.agent_id))
        else:
            print(args.key, reader.stage(args.key, args.apply))
    except ApiError as error:
        sys.exit(f"Okta registry stopped (HTTP {error.status}). Check the API entitlement, scope and AI Agent Admin role.")
    except LabError as error:
        sys.exit(f"Okta registry stopped. {error}")
    except (OSError, ValueError, TypeError):
        sys.exit("Okta registry stopped. Check local files and the documented v2 response format.")


if __name__ == "__main__":
    main()
