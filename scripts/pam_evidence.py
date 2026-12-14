"""Exercise a short-lived OpenBao policy and test sanitized events in Wazuh."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import subprocess
import tempfile
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
BAO = "openbao/openbao:2.7.3@sha256:ba4b133eb9586630024e71a617e66f37f29cc3534cdd46a6233e098ceded8dc9"
WAZUH = "wazuh/wazuh-manager:4.14.2@sha256:c5b9d21e82c26494ec48505fdc033cdd79eb76cf5b230de736c7dcbe42f1b01a"
RUN = ["docker", "run", "--rm", "--network", "none", "--log-driver", "none"]
POLICY = "settlement-writer"


def evidence(lines):
    """Keep only correlated audit metadata. Never persist raw request/response data."""
    pending = {}
    seen = set()
    events = []
    for line in lines:
        record = json.loads(line)
        if POLICY not in (record.get("auth") or {}).get("policies", []):
            continue
        request = record["request"]
        identifier = str(UUID(request["id"]))
        operation = (request["operation"], request["path"])
        if record["type"] == "request" and identifier not in seen:
            pending[identifier] = operation
            seen.add(identifier)
            continue
        if record["type"] != "response" or pending.pop(identifier, None) != operation:
            raise ValueError("Unmatched audit event")
        error = record.get("error")
        if error and "permission denied" not in error:
            raise ValueError("Unexpected audit error")
        data = (record.get("response") or {}).get("data") or {}
        events.append({
            "nb_source": "novabank.openbao", "nb_policy": POLICY,
            "nb_time": datetime.fromisoformat(record["time"].replace("Z", "+00:00")).isoformat(),
            "nb_request": identifier, "nb_action": operation[0], "nb_path": operation[1],
            "nb_result": "denied" if error else "allowed", "nb_version": data.get("version"),
        })
    if pending or [(e["nb_action"], e["nb_path"], e["nb_result"], e["nb_version"]) for e in events] != [
        ("create", "training/data/ops01", "allowed", 1),
        ("update", "training/data/ops01", "allowed", 2),
        ("create", "training/data/outside", "denied", None),
    ]:
        raise ValueError("Expected two writes and a denied out-of-scope write")
    return events


def verify_rules(report):
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        for name in ("novabank_rules.xml", "check.sh"):
            (folder / name).write_bytes((ROOT / "infrastructure/wazuh" / name).read_bytes())
        (folder / "events.jsonl").write_text(report, encoding="utf-8")
        subprocess.run(RUN + ["--volume", f"{folder}:/lab:ro", "--entrypoint", "/bin/bash",
                              WAZUH, "/lab/check.sh"], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wazuh", action="store_true", help="Also test the rules in a disposable Wazuh manager")
    args = parser.parse_args()
    script = (ROOT / "infrastructure/pam/credential.sh").read_bytes()
    result = subprocess.run(RUN + ["-i", "--tmpfs", "/tmp:mode=1777", "--entrypoint", "sh", BAO, "-s"],
                            input=script, stdout=subprocess.PIPE, check=True)
    events = evidence(result.stdout.splitlines())
    report = "".join(json.dumps(event) + "\n" for event in events)
    folder = ROOT / "secrets/pam"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = folder / (events[0]["nb_request"] + ".jsonl")
    with path.open("x", encoding="utf-8", newline="\n") as output:
        output.write(report)
    print(f"Verified two training versions and one denied write. Evidence: {path}", flush=True)
    if args.wazuh:
        verify_rules(report)


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"PAM exercise stopped ({type(error).__name__}). Check Docker and the preceding step.") from None
