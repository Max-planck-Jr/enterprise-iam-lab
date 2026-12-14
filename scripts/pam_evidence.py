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
        subprocess.run(RUN + ["--ulimit", "nofile=458752:458752", "--volume", f"{folder}:/lab:ro", "--entrypoint", "/bin/bash",
                              WAZUH, "/lab/check.sh"], check=True)


def presentation(events, checked):
    """Render the validated, synthetic evidence locally without remote assets."""
    rows = []
    labels = ["Create training credential", "Replace training credential", "Write outside approved scope"]
    for event, label in zip(events, labels):
        denied = event["nb_result"] == "denied"
        rule = ("100512 · Level 7" if denied else "100511 · Level 3") if checked else "Not run"
        result = "Blocked" if denied else f"Allowed · version {event['nb_version']}"
        rows.append(f"""<article>
            <div><h2>{label}</h2><code>{event['nb_path']}</code></div>
            <strong class="{event['nb_result']}">{result}</strong>
            <div>Wazuh rule<br><b>{rule}</b></div>
            <details><summary>Audit reference</summary>
            <code>{event['nb_time']} · {event['nb_request']}</code></details>
        </article>""")
    return """<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>NovaBank | Credential review</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f0f4f7;color:#132e46;font:16px/1.5 system-ui}
main{max-width:970px;margin:auto;padding:4vw}header{background:#102e47;color:white;padding:2rem;border-radius:16px}
small{letter-spacing:.13em;color:#9be2d2;font-weight:700}h1{font-size:clamp(23px,4vw,36px);line-height:1.2}
article{background:white;border-radius:12px;padding:1.3rem;margin:1rem 0;display:grid;
grid-template-columns:2fr 1.25fr 1fr;gap:1rem;align-items:center}h2{font-size:17px;margin:0}
strong{justify-self:start;border-radius:6px;padding:.4rem .7rem;font-size:14px}
.allowed{color:#075743;background:#dcf6ec}.denied{color:#893a10;background:#ffeacd}
details{grid-column:1/-1;color:#40586b;font-size:14px}summary{cursor:pointer}code{overflow-wrap:anywhere}
footer{color:#40586b;font-size:14px}@media(max-width:680px){article{grid-template-columns:1fr}}
</style><main><header><small>NOVABANK &nbsp; / &nbsp; PRIVILEGED ACCESS</small>
<h1>Credential access stayed within scope</h1>
The settlement writer could change one training credential. OpenBao blocked a write to another location.
</header>""" + "".join(rows) + """
<footer>Isolated exercise · Policy <code>settlement-writer</code> · Synthetic data
<br>Rule matches refer to offline tests. No production credentials were changed.</footer></main></html>"""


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
    page = path.with_suffix(".html")
    page.write_text(presentation(events, args.wazuh), encoding="utf-8")
    print(f"Open in your browser: {page}")


if __name__ == "__main__":
    try:
        main()
    except (OSError, KeyError, ValueError, TypeError, subprocess.CalledProcessError) as error:
        raise SystemExit(f"PAM exercise stopped ({type(error).__name__}). Check Docker and the preceding step.") from None
