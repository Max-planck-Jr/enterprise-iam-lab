"""Import one OrangeHRM identity into midPoint without granting access."""

import argparse
import base64
import getpass
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import re
from pathlib import Path
import secrets
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class ImportError(RuntimeError):
    """The import could not be completed safely."""


class ApiError(ImportError):
    def __init__(self, method, url, status, *, oauth_error=None, request_id=None, response_type=None, dpop_nonce=None):
        self.status = status
        self.oauth_error = oauth_error
        self.request_id = request_id
        self.response_type = response_type
        self.dpop_nonce = dpop_nonce
        super().__init__(f"{method} {urlsplit(url).path}: HTTP {status}")


class DoNotRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


HTTP = build_opener(ProxyHandler({}), DoNotRedirect())


def call(method, url, *, authorization=None, payload=None, form=None, expected=(200,),
         oauth_errors=False, request_headers=None, response_headers=None, decode_json=True, decode_created=False):
    headers = {"Accept": "application/json", **(request_headers or {})}
    if authorization:
        headers["Authorization"] = authorization
    body = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        body = json.dumps(payload).encode()
    if form is not None:
        headers["Content-Type"] = "application/x-www-form-urlencoded"
        body = urlencode(form).encode()
    request = Request(url, data=body, headers=headers, method=method)
    try:
        with HTTP.open(request, timeout=20) as response:
            if response.status not in expected:
                raise ApiError(method, url, response.status)
            if response_headers is not None:
                links = []
                for name, value in response.headers.items():
                    if name.lower() == "link":
                        links.append(value)
                    else:
                        response_headers[name] = value
                if links:
                    response_headers["Link"] = ", ".join(links)
            if decode_json and (response.status == 200 or (response.status == 201 and decode_created)):
                return json.load(response)
    except HTTPError as error:
        with error:
            if error.code not in expected:
                if not oauth_errors:
                    raise ApiError(method, url, error.code) from None
                headers = error.headers or {}
                response_type = headers.get("Content-Type", "").partition(";")[0].strip().lower()
                try:
                    result = json.loads(error.read(8192))
                except (ValueError, OSError):
                    result = None
                oauth_error = None
                if isinstance(result, dict):
                    response_type = "JSON"
                    oauth_error = result.get("error") or result.get("errorCode")
                nonce = headers.get("DPoP-Nonce")
                if nonce and re.search(r'\berror="use_dpop_nonce"', headers.get("WWW-Authenticate", "")):
                    oauth_error = "use_dpop_nonce"
                raise ApiError(
                    method, url, error.code, oauth_error=oauth_error,
                    request_id=headers.get("X-Okta-Request-Id"), response_type=response_type, dpop_nonce=nonce,
                ) from None
    except (TimeoutError, URLError) as error:
        raise ImportError(f"{method} {urlsplit(url).path}: connection failed") from error


def orangehrm_authorize(base_url, client_id, callback_port):
    redirect = f"http://127.0.0.1:{callback_port}/callback"
    verifier = secrets.token_urlsafe(48)
    state = secrets.token_urlsafe(32)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
    callback = {}

    class CallbackHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            path = urlsplit(self.path)
            params = parse_qs(path.query)
            returned_state = params.get("state", [])
            valid = (
                path.path == "/callback"
                and len(returned_state) == 1
                and secrets.compare_digest(returned_state[0].encode(), state.encode())
                and (len(params.get("code", [])) == 1 or "error" in params)
            )
            if valid:
                callback.update(params)
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(b"Return to the terminal." if valid else b"Invalid callback.")

        def log_message(self, *_):
            pass

    query = urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": redirect,
        "state": state,
        "code_challenge_method": "S256",
        "code_challenge": challenge.decode().rstrip("="),
    })
    with HTTPServer(("127.0.0.1", callback_port), CallbackHandler) as server:
        server.timeout = 1
        print("Open this URL in the browser on this machine and choose Allow Access:", flush=True)
        print(f"{base_url}/oauth2/authorize?{query}", flush=True)
        deadline = time.monotonic() + 180
        while not callback and time.monotonic() < deadline:
            server.handle_request()
    if not callback:
        raise ImportError("No matching OrangeHRM OAuth callback arrived within 3 minutes.")
    if "error" in callback:
        raise ImportError("OrangeHRM authorization was declined or failed.")
    return call("POST", f"{base_url}/oauth2/token", form={
        "grant_type": "authorization_code",
        "client_id": client_id,
        "redirect_uri": redirect,
        "code": callback["code"][0],
        "code_verifier": verifier,
    })


def orangehrm_token(base_url, client_id, callback_port):
    token = orangehrm_authorize(base_url, client_id, callback_port).get("access_token")
    if not isinstance(token, str) or not token:
        raise ImportError("OrangeHRM did not return an access token.")
    return token


def orangehrm_employee(base_url, token, number):
    response = call("GET", f"{base_url}/api/v2/pim/employees/{number}",
                    authorization=f"Bearer {token}")
    return employee_payload(response.get("data"), number)


def employee_payload(employee, number):
    if not isinstance(employee, dict) or employee.get("empNumber") != number:
        raise ImportError("OrangeHRM returned an unexpected employee record.")
    if "terminationId" not in employee:
        raise ImportError("OrangeHRM returned no termination field. Review the record before importing.")
    if employee["terminationId"] is not None:
        raise ImportError("The employee has a termination record. This import only handles new joiners.")
    first, last = employee.get("firstName"), employee.get("lastName")
    if not isinstance(first, str) or not isinstance(last, str) or not first.strip() or not last.strip():
        raise ImportError("The employee requires a first name and a last name.")
    return {
        "name": f"hr-orangehrm-local-{number}",
        "employeeNumber": f"orangehrm-local:{number}",
        "givenName": first.strip(),
        "familyName": last.strip(),
        "fullName": f"{first.strip()} {last.strip()}",
        "activation": {"administrativeStatus": "disabled"},
    }


def find_user(users_url, auth, employee_number):
    body = {"query": {"filter": {"text": f'employeeNumber = "{employee_number}"'}}}
    response = call("POST", f"{users_url}/search", authorization=auth, payload=body)
    container = response.get("object")
    if not isinstance(container, dict) or "ObjectListType" not in container.get("@type", ""):
        raise ImportError("midPoint returned an unexpected search response.")
    matches = container.get("object", [])
    if isinstance(matches, dict):
        matches = [matches]
    if not isinstance(matches, list):
        raise ImportError("midPoint returned an invalid object list.")
    if len(matches) > 1:
        raise ImportError("Multiple midPoint users have this employee number. Resolve the duplicate manually.")
    if not matches:
        return None
    match = matches[0]
    oid = match.get("oid")
    if match.get("employeeNumber") != employee_number or not isinstance(oid, str) or not oid:
        raise ImportError("midPoint returned an invalid correlation result.")
    return match


def find_identity(users_url, auth, employee_number):
    user = find_user(users_url, auth, employee_number)
    return user["oid"] if user else None


def import_identity(users_url, auth, employee, apply):
    key = employee["employeeNumber"]
    oid = find_identity(users_url, auth, key)
    if oid:
        return f"EXISTS {key} oid={oid}"
    if not apply:
        return f"WOULD_CREATE {key}"
    call("POST", users_url, authorization=auth, payload={"user": employee},
         expected=(201, 202, 204, 303, 409))
    oid = find_identity(users_url, auth, key)
    if not oid:
        raise ImportError("Creation could not be confirmed. Review the midPoint operation before retrying.")
    return f"CONFIRMED {key} oid={oid}"



def local_settings():
    dotenv = Path(__file__).resolve().parents[1] / ".env"
    options = dict(
        line.strip().split("=", 1)
        for line in dotenv.read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    ) if dotenv.exists() else {}
    orange_port = int(os.environ.get("ORANGEHRM_PORT") or options.get("ORANGEHRM_PORT") or 8081)
    midpoint_port = int(os.environ.get("MIDPOINT_PORT") or options.get("MIDPOINT_PORT") or 8080)
    orange_url = f"http://127.0.0.1:{orange_port}/web/index.php"
    users_url = f"http://127.0.0.1:{midpoint_port}/midpoint/ws/rest/users"
    return orange_url, users_url, options

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employee", required=True, type=int, help="OrangeHRM internal empNumber")
    parser.add_argument("--client-id", help="OrangeHRM OAuth Client ID")
    parser.add_argument("--callback-port", type=int, default=8765)
    parser.add_argument("--apply", action="store_true", help="Create the identity. Default is preview.")
    parser.add_argument("--verify-repeat", action="store_true", help="Run the same import again in this session.")
    parser.add_argument("--prompt-midpoint-password", action="store_true")
    args = parser.parse_args()
    if args.employee < 1:
        parser.error("--employee must be a positive internal employee number")
    if not 1 <= args.callback_port <= 65535:
        parser.error("--callback-port must be between 1 and 65535")
    if args.verify_repeat and not args.apply:
        parser.error("--verify-repeat requires --apply")
    token = os.environ.get("ORANGEHRM_ACCESS_TOKEN")
    if not token and not args.client_id:
        parser.error("provide --client-id or set ORANGEHRM_ACCESS_TOKEN")

    orange_url, users_url, options = local_settings()
    password = os.environ.get("MIDPOINT_PASSWORD") or options.get("MIDPOINT_ADMIN_PASSWORD")
    if args.prompt_midpoint_password or not password:
        password = getpass.getpass("midPoint password: ")
    username = os.environ.get("MIDPOINT_USERNAME") or "administrator"
    auth = "Basic " + base64.b64encode(f"{username}:{password}".encode()).decode()

    token = token or orangehrm_token(orange_url, args.client_id, args.callback_port)
    employee = orangehrm_employee(orange_url, token, args.employee)
    result = import_identity(users_url, auth, employee, args.apply)
    print(result)
    if args.verify_repeat:
        employee = orangehrm_employee(orange_url, token, args.employee)
        repeated = import_identity(users_url, auth, employee, apply=True)
        if repeated != "EXISTS " + result.split(" ", 1)[1]:
            raise ImportError("Repeat verification did not find the same identity.")
        print(repeated)


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, ValueError) as error:
        sys.exit(f"Import stopped: {error}")
