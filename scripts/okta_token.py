"""Obtain an Okta Management API token using the NovaBank API Services app."""

import argparse
import getpass
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import urlsplit
from uuid import uuid4

from import_employee import ApiError, ImportError, call

DEFAULT_CONFIG = Path("secrets/okta.json")
SCOPES = ("okta.users.read", "okta.users.manage", "okta.groups.read", "okta.groups.manage")


def okta_origin(url):
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.netloc != parsed.hostname
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ImportError("Use the HTTPS origin of your Okta demo org.")
    return f"https://{parsed.hostname}"


def load_config(path):
    path = Path(path)
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except json.JSONDecodeError as error:
        raise ImportError(f"Invalid JSON in {path} (line {error.lineno}).") from None
    if not isinstance(config, dict):
        raise ImportError("The Okta configuration must be a JSON object.")
    for name in ("okta_org", "client_id", "key_id", "private_key_file"):
        value = config.get(name)
        if not isinstance(value, str) or not value.strip():
            raise ImportError(f"Set {name} in the Okta configuration.")
        config[name] = value.strip()
    config["okta_org"] = okta_origin(config["okta_org"])
    config["private_key_file"] = path.parent / config["private_key_file"]
    return config


def sign_assertion(config, token_url):
    try:
        from jwt import encode
        from cryptography.exceptions import UnsupportedAlgorithm
        from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey
        from cryptography.hazmat.primitives.serialization import load_pem_private_key
    except ModuleNotFoundError:
        raise ImportError("Install the Okta dependencies with python -m pip install -r requirements-okta.txt.") from None

    pem = config["private_key_file"].read_bytes()
    try:
        try:
            private_key = load_pem_private_key(pem, password=None)
        except TypeError:
            password = os.environ.get("NOVABANK_OKTA_KEY_PASSWORD")
            if password is None and not sys.stdin.isatty():
                raise ImportError("Set NOVABANK_OKTA_KEY_PASSWORD for the encrypted private key.")
            password = password if password is not None else getpass.getpass("Okta PEM passphrase: ")
            private_key = load_pem_private_key(pem, password=password.encode())
    except (TypeError, ValueError, UnsupportedAlgorithm):
        raise ImportError("Could not read the private PEM. Check the key file and its passphrase.") from None
    if not isinstance(private_key, RSAPrivateKey) or private_key.key_size < 2048:
        raise ImportError("Use the RSA private PEM matching the app's public key (at least 2048 bits).")

    client = config["client_id"]
    claims = {"iss": client, "sub": client, "aud": token_url, "exp": int(time.time()) + 300,
              "jti": uuid4().hex}
    return encode(claims, private_key, algorithm="RS256", headers={"kid": config["key_id"]})


def request_token(config):
    token_url = config["okta_org"] + "/oauth2/v1/token"
    assertion = sign_assertion(config, token_url)
    try:
        response = call("POST", token_url, form={
            "grant_type": "client_credentials",
            "scope": " ".join(SCOPES),
            "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
            "client_assertion": assertion,
        }, oauth_errors=True)
    except ApiError as error:
        if error.status in (400, 401, 403):
            checks = {
                "invalid_client": "Check the API Services client ID, registered public-key ID, and matching private PEM.",
                "invalid_scope": "In the app’s Okta API Scopes tab, verify grants for " + ", ".join(SCOPES) + ".",
                "unauthorized_client": "Check that the app is enabled and supports Client Credentials with Public key/Private key.",
                "unsupported_grant_type": "Use the API Services app and the Okta org authorization server.",
                "invalid_grant": "Check the org URL, signing key, and workstation clock.",
                "invalid_request": "Check the org URL and the API Services app’s client authentication method.",
                "invalid_dpop_proof": "This app requires DPoP proof. The lab currently uses bearer tokens.",
                "use_dpop_nonce": "Okta requires a DPoP proof with a server nonce. The lab currently uses bearer tokens.",
                "access_denied": "Check whether the org permits token requests from this API Services app.",
            }
            code = error.oauth_error
            request_id = error.request_id
            context = []
            if isinstance(code, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,47}|E[0-9]{7}", code):
                context.append(f"error {code}")
            else:
                code = None
                response_type = error.response_type
                if not response_type or not re.fullmatch(r"JSON|[a-z]+/[a-z0-9.+-]+", response_type):
                    response_type = "unknown format"
                context.append(f"no OAuth error code in the response ({response_type})")
            if isinstance(request_id, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,80}", request_id):
                context.append(f"Okta request ID {request_id}")
            hint = checks.get(code, "Check the base Okta org URL and look up this request in the Okta System Log.")
            raise ImportError(f"{error}. {'; '.join(context)}. {hint}") from None
        raise

    if not isinstance(response, dict) or str(response.get("token_type")).lower() != "bearer":
        raise ImportError("Okta did not return a bearer token.")
    token = response.get("access_token")
    if not isinstance(token, str) or not token or any(char.isspace() for char in token):
        raise ImportError("Okta returned an invalid access token.")
    granted = response.get("scope")
    if granted is not None:
        if not isinstance(granted, str) or not set(SCOPES).issubset(granted.split()):
            raise ImportError("Okta returned fewer scopes than requested. Check the app’s scope grants.")
    return response


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--okta-config", type=Path, default=DEFAULT_CONFIG,
                        help="OAuth settings JSON (default: secrets/okta.json)")
    parser.add_argument("--print-token", action="store_true", help="Write the bearer token to stdout for a local consumer")
    args = parser.parse_args()
    response = request_token(load_config(args.okta_config))
    if args.print_token:
        print(response["access_token"])
    else:
        lifetime = response.get("expires_in")
        expiry = f" ({lifetime}s)" if isinstance(lifetime, int) else ""
        print(f"OKTA_TOKEN_OK{expiry}")
        print("SCOPES " + " ".join(SCOPES))


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, ValueError) as error:
        sys.exit(f"Token request stopped: {error}")
