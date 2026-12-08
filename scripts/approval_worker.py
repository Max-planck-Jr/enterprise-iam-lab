"""Watch one NovaBank Finance approval and verify its Okta grant in a browser."""

import argparse
import base64
from datetime import datetime
import getpass
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
import sys
from threading import Event, Thread
from urllib.parse import quote

from import_employee import ImportError, call, find_user, local_settings
from okta_token import DEFAULT_CONFIG, load_config, load_signing_key, request_token
from provision_okta import LIFECYCLE_LOCK, find_okta_user, person_profile, valid_group_ids, verify_groups
from sync_employees import lock_state


WAITING = "Waiting for Finance role"
INELIGIBLE = "Waiting for an eligible workforce identity"
VERIFIED = "Finance access verified in Okta"
RETRY = "Verification incomplete. Retrying"
CHECKING = "Checking midPoint"


def reconcile(key, read_identity, connect_okta, baseline, finance_group):
    person = read_identity(key)
    profile, finance = person_profile(person, key)
    if profile is None:
        return INELIGIBLE
    if not finance:
        return WAITING

    api, auth, request = connect_okta()
    verify_groups(api, auth, baseline, finance_group, request)
    user = find_okta_user(api, auth, profile, request)
    if not user or user.get("status") != "ACTIVE":
        raise ImportError("Prepare an active Okta workforce account before running this demo.")
    user_id = quote(user["id"], safe="")
    groups_url = f"{api}/users/{user_id}/groups"
    groups = {group["id"] for group in request("GET", groups_url, authorization=auth)}
    if baseline not in groups:
        raise ImportError("The Okta account needs the Workforce Baseline group before this demo.")

    current = read_identity(key)
    current_profile, current_finance = person_profile(current, key)
    if current_profile is None:
        return INELIGIBLE
    if not current_finance:
        return WAITING
    if current_profile != profile or current.get("oid") != person.get("oid"):
        raise ImportError("The midPoint identity changed during verification.")

    if finance_group not in groups:
        request("PUT", f"{api}/groups/{finance_group}/users/{user_id}", authorization=auth, expected=(204,))
        groups = {group["id"] for group in request("GET", groups_url, authorization=auth)}
    if not {baseline, finance_group} <= groups:
        raise ImportError("Okta has yet to confirm both group memberships.")
    return VERIFIED


def status_handler(key, read_status):
    class StatusHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            port = self.server.server_port
            if self.headers.get("Host") not in {f"127.0.0.1:{port}", f"localhost:{port}"}:
                self.send_error(400)
                return
            if self.path != "/":
                self.send_error(404)
                return
            state, checked = read_status()
            refresh = '' if state == VERIFIED else '<meta http-equiv="refresh" content="5">'
            body = f"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
{refresh}
<title>NovaBank Finance access</title>
<style>
body {{ font: 1.15rem/1.5 system-ui, sans-serif; color: #172f49; background: #edf2f7; margin: 0; }}
main {{ max-width: 42rem; margin: 12vh auto 0; padding: 2rem; background: white; }}
.status {{ font-weight: 650; border-left: .3rem solid #216760; padding-left: 1rem; }}
</style>
<main>
<h1>NovaBank Finance access</h1>
<p>Employee reference <code>{escape(key)}</code></p>
<p class="status">{escape(state)}</p>
<p>Last check <time>{escape(checked)}</time></p>
</main>
</html>""".encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format, *args):
            pass

    return StatusHandler


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employee", type=int, required=True, help="Synthetic OrangeHRM internal employee number")
    parser.add_argument("--okta-config", default=DEFAULT_CONFIG)
    parser.add_argument("--interval", type=int, default=15, help="Seconds between checks (minimum 5)")
    parser.add_argument("--port", type=int, default=8083)
    args = parser.parse_args()
    if args.employee < 1:
        parser.error("--employee must be positive")
    if args.interval < 5 or not 1 <= args.port <= 65535:
        parser.error("Use an interval of at least five seconds and a valid TCP port.")

    config = load_config(args.okta_config)
    baseline = config.get("baseline_group_id")
    finance_group = config.get("finance_group_id")
    if not valid_group_ids(baseline, finance_group):
        parser.error("Configure two distinct Okta group IDs.")
    _, users_url, _ = local_settings()
    signing_key = load_signing_key(config)
    password = os.environ.get("NOVABANK_OKTA_EXPORT_PASSWORD") or getpass.getpass("midPoint export password: ")
    mid_auth = "Basic " + base64.b64encode(f"okta-export.service:{password}".encode()).decode()
    key = f"orangehrm-local:{args.employee}"
    stop = Event()
    status = (CHECKING, "Awaiting first check")

    def read_identity(employee_key):
        return find_user(users_url, mid_auth, employee_key)

    def connect_okta():
        response, dpop = request_token(config, signing_key=signing_key)
        token = response["access_token"]
        return config["okta_org"] + "/api/v1", f"{'DPoP' if dpop else 'Bearer'} {token}", dpop.call if dpop else call

    def watch():
        nonlocal status
        while not stop.is_set():
            try:
                with lock_state(LIFECYCLE_LOCK):
                    state = reconcile(key, read_identity, connect_okta, baseline, finance_group)
            except (ImportError, OSError) as error:
                print(f"{key}: {error}", file=sys.stderr, flush=True)
                state = RETRY
            except (AttributeError, KeyError, TypeError, ValueError):
                print(f"{key}: Unexpected response from midPoint or Okta.", file=sys.stderr, flush=True)
                state = RETRY
            status = (state, datetime.now().astimezone().isoformat(timespec="seconds"))
            if state == VERIFIED:
                return
            stop.wait(args.interval)

    with ThreadingHTTPServer(("127.0.0.1", args.port), status_handler(key, lambda: status)) as server:
        Thread(target=watch, daemon=True).start()
        print(f"Finance approval status for {key} at http://127.0.0.1:{args.port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, ValueError) as error:
        sys.exit(f"Approval worker stopped: {error}")
