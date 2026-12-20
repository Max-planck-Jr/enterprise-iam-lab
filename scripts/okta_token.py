"""Obtain an Okta Management API token using the NovaBank API Services app."""

import argparse
from base64 import urlsafe_b64encode
import getpass
from hashlib import sha256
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


def load_signing_key(config):
    try:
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

    return private_key


def sign_assertion(config, token_url, private_key):
    from jwt import encode

    client = config["client_id"]
    claims = {"iss": client, "sub": client, "aud": token_url, "exp": int(time.time()) + 300,
              "jti": uuid4().hex}
    return encode(claims, private_key, algorithm="RS256", headers={"kid": config["key_id"]})


class DPoP:
    """Keep the per-run proof key and the Okta API nonce in memory."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric.rsa import generate_private_key
        from jwt.algorithms import RSAAlgorithm

        self.key = generate_private_key(public_exponent=65537, key_size=2048)
        self.public_jwk = RSAAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        self.api_nonce = None

    def headers(self, method, url, *, nonce=None, token=None):
        from jwt import encode

        uri = urlsplit(url)._replace(query="", fragment="").geturl()
        claims = {"htm": method, "htu": uri, "iat": int(time.time()), "jti": uuid4().hex}
        if nonce:
            claims["nonce"] = nonce
        if token is not None:
            claims["ath"] = urlsafe_b64encode(sha256(token.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        proof = encode(claims, self.key, algorithm="RS256", headers={"typ": "dpop+jwt", "jwk": self.public_jwk})
        return {"DPoP": proof}

    def call(self, method, url, *, authorization, response_headers=None, **kwargs):
        token = authorization.removeprefix("DPoP ")
        headers = {}
        for attempt in range(2):
            try:
                result = call(method, url, authorization=authorization, oauth_errors=True,
                              request_headers=self.headers(method, url, nonce=self.api_nonce, token=token),
                              response_headers=headers, **kwargs)
            except ApiError as error:
                if attempt or error.status != 401 or error.oauth_error != "use_dpop_nonce" or not error.dpop_nonce:
                    raise
                self.api_nonce = error.dpop_nonce
            else:
                self.api_nonce = next(
                    (value for name, value in headers.items() if name.lower() == "dpop-nonce"),
                    self.api_nonce,
                )
                if response_headers is not None:
                    response_headers.update(headers)
                return result


def raise_token_error(error, scopes=SCOPES, *, client_id=""):
    checks = {
        "consent_required": (
            "Ask a Super Admin to check the matching API Services app under Okta API Scopes "
            "and grant the missing requested scope(s): " + ", ".join(scopes) + "."
        ),
        "invalid_client": "Check the API Services client ID, registered public-key ID, and matching private PEM.",
        "invalid_scope": "In the app’s Okta API Scopes tab, verify grants for " + ", ".join(scopes) + ".",
        "unauthorized_client": "Check that the app is enabled and supports Client Credentials with Public key/Private key.",
        "unsupported_grant_type": "Use the API Services app and the Okta org authorization server.",
        "invalid_grant": "Check the org URL, signing key, and workstation clock.",
        "invalid_request": "Check the org URL and the API Services app’s client authentication method.",
        "invalid_dpop_proof": "Okta rejected the DPoP proof. Check the tenant URL and workstation clock.",
        "use_dpop_nonce": "Okta did not accept the nonce retry. Check the tenant URL and workstation clock.",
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
    if code == "consent_required" and re.fullmatch(r"[a-zA-Z0-9_-]{9,128}", client_id):
        context.append(f"API Services client ID ending in {client_id[-6:]}")
    details = ". ".join(context)
    raise ImportError(f"{error}. {details}. {hint}") from None


def request_token(config, *, signing_key=None, scopes=SCOPES):
    token_url = config["okta_org"] + "/oauth2/v1/token"
    if signing_key is None:
        signing_key = load_signing_key(config)
    dpop = None
    nonce = None
    for attempt in range(3):
        try:
            headers = dpop.headers("POST", token_url, nonce=nonce) if dpop else None
            response = call("POST", token_url, form={
                "grant_type": "client_credentials",
                "scope": " ".join(scopes),
                "client_assertion_type": "urn:ietf:params:oauth:client-assertion-type:jwt-bearer",
                "client_assertion": sign_assertion(config, token_url, signing_key),
            }, oauth_errors=True, request_headers=headers)
        except ApiError as error:
            if attempt < 2 and error.status in (400, 401):
                if dpop is None and error.oauth_error == "invalid_dpop_proof":
                    dpop = DPoP()
                    continue
                if error.oauth_error == "use_dpop_nonce" and error.dpop_nonce and nonce is None:
                    dpop = dpop or DPoP()
                    nonce = error.dpop_nonce
                    continue
            if error.status in (400, 401, 403):
                raise_token_error(error, scopes, client_id=config["client_id"])
            raise
        else:
            break

    expected_type = "DPoP" if dpop else "Bearer"
    if not isinstance(response, dict) or str(response.get("token_type")).lower() != expected_type.lower():
        raise ImportError(f"Okta did not return the expected {expected_type} token.")
    token = response.get("access_token")
    if not isinstance(token, str) or not token or not token.isascii() or any(char.isspace() for char in token):
        raise ImportError("Okta returned an invalid access token.")
    granted = response.get("scope")
    if granted is not None:
        if not isinstance(granted, str) or not set(scopes).issubset(granted.split()):
            raise ImportError("Okta returned fewer scopes than requested. Check the app’s scope grants.")
    return response, dpop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--okta-config", type=Path, default=DEFAULT_CONFIG,
                        help="OAuth settings JSON (default: secrets/okta.json)")
    parser.add_argument("--print-token", action="store_true", help="Write the bearer token to stdout for a local consumer")
    args = parser.parse_args()
    response, dpop = request_token(load_config(args.okta_config))
    if args.print_token:
        if dpop:
            raise ImportError("Use provision_okta.py for DPoP. The token requires its in-process proof key.")
        print(response["access_token"])
    else:
        lifetime = response.get("expires_in")
        mode = " DPoP" if dpop else ""
        expiry = f" ({lifetime}s)" if isinstance(lifetime, int) else ""
        print(f"OKTA_TOKEN_OK{mode}{expiry}")
        print("SCOPES " + " ".join(SCOPES))


if __name__ == "__main__":
    try:
        main()
    except (ImportError, OSError, ValueError) as error:
        sys.exit(f"Token request stopped: {error}")
