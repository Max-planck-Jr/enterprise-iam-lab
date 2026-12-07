"""Run one paginated OrangeHRM intake pass with optional profile updates."""

import argparse
import base64
from contextlib import contextmanager
import getpass
import json
import os
from pathlib import Path
import sys
import tempfile
from urllib.parse import urlencode

from import_employee import (
    ApiError, ImportError, call, employee_payload, find_user, import_identity, local_settings,
    orangehrm_authorize,
)

from finance_requests import process_finance
from hr_profile import add_profile, employee_profile, patch_profile, profile_changes

DEFAULT_STATE = Path.home() / ".enterprise-iam-lab" / "hr-sync.json"


@contextmanager
def lock_state(path):
    """Use an OS lock that is released even when the process exits unexpectedly."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    descriptor = os.open(path.with_suffix(path.suffix + ".lock"), os.O_CREAT | os.O_RDWR, 0o600)
    with os.fdopen(descriptor, "r+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise ImportError(f"Another process holds the {path.name} lock.") from error
        yield


def write_state(path, state):
    descriptor, temporary = tempfile.mkstemp(prefix=".hr-sync-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as file:
            json.dump(state, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save_tokens(path, state, response):
    if not isinstance(response, dict) or any(
        not isinstance(response.get(key), str) or not response[key]
        for key in ("access_token", "refresh_token")
    ):
        raise ImportError("OrangeHRM did not return both OAuth tokens.")
    # Save the newly rotated refresh token before retrieving any employee data.
    state["refresh_token"] = response["refresh_token"]
    write_state(path, state)
    return response["access_token"]


def refresh_hr_token(path, state, orange_url):
    try:
        response = call("POST", f"{orange_url}/oauth2/token", form={
            "grant_type": "refresh_token", "client_id": state["client_id"],
            "refresh_token": state["refresh_token"],
        })
    except ApiError as error:
        if error.status in (400, 401):
            raise ImportError("OrangeHRM rejected the refresh token. Run authorize again.") from None
        raise
    return save_tokens(path, state, response)


def employees(orange_url, token, page_size):
    offset = 0
    last_number = 0
    while True:
        params = urlencode({"includeEmployees": "onlyCurrent", "sortField": "employee.empNumber",
                            "limit": page_size, "offset": offset})
        page = call("GET", f"{orange_url}/api/v2/pim/employees?{params}",
                    authorization=f"Bearer {token}")
        records = page.get("data")
        total = page.get("meta", {}).get("total")
        if not isinstance(records, list) or type(total) is not int or total < 0:
            raise ImportError("OrangeHRM did not return a valid employee page.")
        for record in records:
            number = record.get("empNumber") if isinstance(record, dict) else None
            if type(number) is not int or number <= last_number:
                raise ImportError("The OrangeHRM employee list did not advance in employee-number order.")
            last_number = number
            yield number, record
        offset += len(records)
        if offset >= total:
            return
        if not records:
            raise ImportError("OrangeHRM pagination ended before its reported employee count.")


def sync_profile(users_url, auth, payload, profile, apply):
    key = payload["employeeNumber"]
    person = find_user(users_url, auth, key)
    if not person:
        add_profile(payload, profile)
        result = import_identity(users_url, auth, payload, apply)
        if result.startswith("WOULD_CREATE "):
            return result
        person = find_user(users_url, auth, key)
        if person is None:
            raise ImportError("Could not verify the new HR profile in midPoint.")
        if result.startswith("CONFIRMED ") and not profile_changes(person, profile):
            return result
    changes = profile_changes(person, profile)
    if not changes:
        return f"EXISTS {key} oid={person['oid']}"
    fields = ",".join(changes)
    if not apply:
        return f"WOULD_UPDATE {key} fields={fields}"
    patch_profile(users_url, auth, person["oid"], changes)
    updated = find_user(users_url, auth, key)
    if updated is None or updated["oid"] != person["oid"] or profile_changes(updated, profile):
        raise ImportError("Could not verify the updated HR profile in midPoint.")
    return f"UPDATED {key} fields={fields}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE, help="Local credential file")
    parser.add_argument("--page-size", type=int, default=50)
    commands = parser.add_subparsers(dest="command", required=True)
    authorize = commands.add_parser("authorize", help="Configure credentials and authorize OrangeHRM")
    authorize.add_argument("--client-id", required=True)
    authorize.add_argument("--midpoint-user", required=True)
    authorize.add_argument("--callback-port", type=int, default=8765)
    run = commands.add_parser("run", help="Import a single batch")
    run.add_argument("--apply", action="store_true", help="Create identities. Default is preview.")
    run.add_argument("--profiles", action="store_true", help="Sync HR contact and job fields")
    finance = commands.add_parser("request-finance", help="Request Finance Reporting for eligible joiners")
    finance.add_argument("--subunit-id", type=int, required=True, help="OrangeHRM internal Finance subunit ID")
    finance.add_argument("--midpoint-user", required=True, help="Dedicated midPoint Finance requester")
    finance.add_argument("--apply", action="store_true", help="Submit requests. Default is preview.")
    args = parser.parse_args()
    if args.command == "request-finance" and args.subunit_id < 1:
        parser.error("--subunit-id must be positive")
    if not 1 <= args.page_size <= 50:
        parser.error("--page-size must be between 1 and 50")
    orange_url, users_url, _ = local_settings()
    path = args.state.expanduser().resolve()
    with lock_state(path):
        if args.command == "authorize":
            if not 1 <= args.callback_port <= 65535:
                parser.error("--callback-port must be between 1 and 65535")
            if args.midpoint_user.casefold() == "administrator":
                parser.error("Use a dedicated midPoint HR intake account.")
            password = getpass.getpass("midPoint HR intake account password: ")
            if not password:
                parser.error("A midPoint password is required.")
            state = {"orange_url": orange_url, "users_url": users_url, "client_id": args.client_id,
                     "username": args.midpoint_user, "password": password}
            response = orangehrm_authorize(orange_url, args.client_id, args.callback_port)
            save_tokens(path, state, response)
            print("HR intake credentials saved for this workstation.")
            return

        if not path.is_file():
            raise ImportError("Authorize the HR sync once before running it.")
        state = json.loads(path.read_text(encoding="utf-8"))
        if state["orange_url"] != orange_url or state["users_url"] != users_url:
            raise ImportError("The configured local ports have changed. Authorize this instance again.")
        auth = "Basic " + base64.b64encode(f'{state["username"]}:{state["password"]}'.encode()).decode()
        requester = None
        if args.command == "request-finance":
            if args.midpoint_user.casefold() in {"administrator", state["username"].casefold()}:
                parser.error("Use a dedicated midPoint Finance requester account.")
            password = os.environ.get("NOVABANK_REQUESTER_PASSWORD") or getpass.getpass(
                "midPoint Finance requester password: ")
            requester = "Basic " + base64.b64encode(f"{args.midpoint_user}:{password}".encode()).decode()
        token = refresh_hr_token(path, state, orange_url)
        if args.command == "request-finance":
            process_finance(orange_url, token, employees(orange_url, token, args.page_size),
                            users_url.rsplit("/", 1)[0], requester, args.subunit_id, args.apply)
            return
        counts = {"CONFIRMED": 0, "EXISTS": 0, "WOULD_CREATE": 0, "SKIP_TERMINATION": 0}
        if args.profiles:
            counts.update({"UPDATED": 0, "WOULD_UPDATE": 0})
        for number, record in employees(orange_url, token, args.page_size):
            if record.get("terminationId") is not None:
                counts["SKIP_TERMINATION"] += 1
                continue
            payload = employee_payload(record, number)
            if args.profiles:
                profile = employee_profile(orange_url, token, number)
                result = sync_profile(users_url, auth, payload, profile, args.apply)
            else:
                result = import_identity(users_url, auth, payload, args.apply)
            counts[result.split()[0]] += 1
            if not result.startswith("EXISTS "):
                print(result, flush=True)
        print(" ".join(f"{key}={value}" for key, value in counts.items()))


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, ValueError, KeyError) as error:
        sys.exit(f"Sync stopped: {error}")
