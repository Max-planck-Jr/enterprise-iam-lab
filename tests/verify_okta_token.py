"""Verify the Okta assertion and provisioning handoff with synthetic credentials."""

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.error import HTTPError

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import okta_token
import provision_okta
from import_employee import HTTP, ImportError


def main():
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    scopes = " ".join(okta_token.SCOPES)
    org = "https://demo.okta.example"
    endpoint = org + "/oauth2/v1/token"
    sample = {
        "okta_org": org + "/",
        "client_id": "test-client",
        "key_id": "registered-key",
        "private_key_file": "private.pem",
        "baseline_group_id": "samplebaseline",
        "finance_group_id": "samplefinance",
    }
    received_ids = set()
    response = {"token_type": "Bearer", "access_token": "fixture-token", "expires_in": 3600, "scope": scopes}

    def token_endpoint(method, url, *, form, oauth_errors):
        assert (method, url) == ("POST", endpoint) and oauth_errors
        assert form["grant_type"] == "client_credentials"
        assert form["scope"] == scopes
        assert form["client_assertion_type"] == "urn:ietf:params:oauth:client-assertion-type:jwt-bearer"
        assertion = form["client_assertion"]
        assert jwt.get_unverified_header(assertion)["kid"] == sample["key_id"]
        claims = jwt.decode(assertion, key.public_key(), algorithms=["RS256"], audience=endpoint,
                            issuer=sample["client_id"], subject=sample["client_id"])
        assert 0 < claims["exp"] - time.time() <= 300
        assert claims["jti"] and claims["jti"] not in received_ids
        received_ids.add(claims["jti"])
        return response

    with TemporaryDirectory() as directory:
        config_path = Path(directory, "okta.json")
        config_path.write_text(json.dumps(sample))
        Path(directory, "private.pem").write_bytes(
            key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        )
        with patch.object(okta_token, "call", side_effect=token_endpoint):
            with patch.object(sys, "argv", ["okta_token.py", "--okta-config", str(config_path)]):
                with redirect_stdout(io.StringIO()) as output:
                    okta_token.main()
                assert output.getvalue().splitlines() == ["OKTA_TOKEN_OK (3600s)", f"SCOPES {scopes}"]

            args = ["provision_okta.py", "--employee", "7"]
            person = {"activation": {"effectiveStatus": "enabled"},
                      "roleMembershipRef": {"oid": provision_okta.BASELINE_OID},
                      "givenName": "Alex", "familyName": "Demo", "emailAddress": "alex@example.test"}
            with patch.object(sys, "argv", args), \
                    patch.object(provision_okta, "DEFAULT_CONFIG", config_path), \
                    patch.dict(provision_okta.os.environ, {"NOVABANK_OKTA_EXPORT_PASSWORD": "fake"}), \
                    patch.object(provision_okta, "local_settings", return_value=(None, "midpoint", None)), \
                    patch.object(provision_okta, "find_user", return_value=person), \
                    patch.object(provision_okta, "provision") as provision:
                provision_okta.main()
                api, auth, profile, finance, baseline, finance_group, apply = provision.call_args.args
                assert (api, auth) == (org + "/api/v1", "Bearer fixture-token")
                assert profile["employeeNumber"] == "orangehrm-local:7"
                assert (finance, baseline, finance_group, apply) == (False, "samplebaseline", "samplefinance", False)

            response["scope"] = "okta.users.read"
            try:
                okta_token.request_token(okta_token.load_config(config_path))
            except ImportError as error:
                assert "fewer scopes" in str(error)
            else:
                raise AssertionError("A partial token scope was accepted.")
        assert len(received_ids) == 3
        failures = (
            ({"error": "invalid_scope"}, "error invalid_scope"),
            ({"error": "invalid_client"}, "error invalid_client"),
            ({"error": "invalid_dpop_proof"}, "This app requires DPoP"),
            ({"errorCode": "E0000001"}, "error E0000001"),
            ({"error": ["unknown"]}, "no OAuth error code in the response (JSON)"),
            (None, "no OAuth error code in the response (text/html)"),
        )
        for payload, expected in failures:
            if payload is None:
                body = b"<html>private-fixture</html>"
                response_type = "text/html"
            else:
                body = json.dumps({**payload, "error_description": "private-fixture"}).encode()
                response_type = "application/json"
            headers = {"Content-Type": response_type, "X-Okta-Request-Id": "fixture-request-123"}
            failure = HTTPError(endpoint, 400, "Bad Request", headers, io.BytesIO(body))
            with patch.object(HTTP, "open", side_effect=failure):
                try:
                    okta_token.request_token(okta_token.load_config(config_path))
                except ImportError as error:
                    assert expected in str(error) and "private-fixture" not in str(error)
                    assert "Okta request ID fixture-request-123" in str(error)
                else:
                    raise AssertionError("A failed token request was accepted.")
    print("Okta OAuth checks passed for RSA signing, scope validation and provisioning handoff.")


if __name__ == "__main__":
    main()
