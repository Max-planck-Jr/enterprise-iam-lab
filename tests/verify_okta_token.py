"""Verify the Okta assertion and provisioning handoff with synthetic credentials."""

from base64 import urlsafe_b64encode
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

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

    def token_endpoint(method, url, *, form, oauth_errors, request_headers=None):
        assert (method, url) == ("POST", endpoint) and oauth_errors and request_headers is None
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

    with patch.object(okta_token, "call", return_value={**response, "scope": "okta.groups.read"}) as issue:
        read_token, proof = okta_token.request_token({**sample, "okta_org": org}, signing_key=key,
                                                     scopes=("okta.groups.read",))
        assert not proof and read_token["scope"] == "okta.groups.read"
        assert issue.call_args.kwargs["form"]["scope"] == "okta.groups.read"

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
        headers = {"Content-Type": "application/json", "X-Okta-Request-Id": "fixture-consent"}
        body = b'{"error":"consent_required","error_description":"private-fixture"}'
        failure = HTTPError(endpoint, 400, "Bad Request", headers, io.BytesIO(body))
        with patch.object(HTTP, "open", side_effect=failure) as request:
            try:
                okta_token.request_token(okta_token.load_config(config_path), scopes=("okta.aiAgents.read",))
            except ImportError as error:
                message = str(error)
                for text in ("consent_required", "fixture-consent", "Okta API Scopes", "okta.aiAgents.read",
                             "Super Admin", "ending in client"):
                    assert text in message
                for text in ("okta.aiAgents.manage", "okta.users", "private-fixture", "test-client", "base Okta org URL"):
                    assert text not in message
                request.assert_called_once()
            else:
                raise AssertionError("A missing service app grant was accepted.")
        verify_dpop(config_path, key, org, sample, scopes)
    print("Okta OAuth checks passed for RSA signing, scope validation and provisioning handoff.")


def verify_dpop(config_path, signing_key, org, sample, scopes):
    token = "fixture-bound-access-token"
    proofs = set()
    assertion_ids = set()
    paths = []
    public_jwk = None
    token_attempts = 0

    def success(body, headers=None):
        response = io.BytesIO(json.dumps(body).encode())
        response.status = 200
        response.headers = headers or {}
        return response

    def failure(request, status, code, headers=None):
        body = io.BytesIO(json.dumps({"error": code} if code else {}).encode())
        return HTTPError(request.full_url, status, "Challenge", headers or {}, body)

    def verify_proof(request):
        nonlocal public_jwk
        proof = request.get_header("Dpop")
        header = jwt.get_unverified_header(proof)
        assert header["typ"] == "dpop+jwt" and header["alg"] == "RS256"
        jwk = header["jwk"]
        assert jwk["kty"] == "RSA" and "d" not in jwk
        assert jwt.algorithms.RSAAlgorithm.from_jwk(jwk).public_numbers() != signing_key.public_key().public_numbers()
        if public_jwk is None:
            public_jwk = jwk
        assert public_jwk == jwk
        claims = jwt.decode(proof, jwt.algorithms.RSAAlgorithm.from_jwk(jwk), algorithms=["RS256"])
        assert claims["htm"] == request.get_method()
        assert claims["htu"] == request.full_url.partition("?")[0]
        assert abs(time.time() - claims["iat"]) < 5
        assert claims["jti"] and claims["jti"] not in proofs
        proofs.add(claims["jti"])
        return claims

    def okta(request, *, timeout):
        nonlocal token_attempts
        path = urlsplit(request.full_url).path
        if path == "/oauth2/v1/token":
            token_attempts += 1
            form = parse_qs(request.data.decode())
            assert form["scope"] == [scopes]
            claims = jwt.decode(form["client_assertion"][0], signing_key.public_key(),
                                algorithms=["RS256"], audience=org + path, subject=sample["client_id"])
            assert claims["jti"] not in assertion_ids
            assertion_ids.add(claims["jti"])
            if token_attempts == 1:
                assert request.get_header("Dpop") is None
                raise failure(request, 400, "invalid_dpop_proof")
            proof = verify_proof(request)
            assert "ath" not in proof
            if token_attempts == 2:
                assert "nonce" not in proof
                raise failure(request, 400, "use_dpop_nonce", {"DPoP-Nonce": "token-nonce"})
            assert proof["nonce"] == "token-nonce"
            return success({"token_type": "DPoP", "access_token": token, "scope": scopes})
        proof = verify_proof(request)
        assert request.get_header("Authorization") == "DPoP " + token
        assert proof["ath"] == urlsafe_b64encode(sha256(token.encode()).digest()).decode().rstrip("=")
        paths.append(path)
        if len(paths) == 1:
            assert "nonce" not in proof
            raise failure(request, 401, None, {"DPoP-Nonce": "api-nonce",
                                               "WWW-Authenticate": 'DPoP error="use_dpop_nonce"'})
        if len(paths) == 2:
            assert proof["nonce"] == "api-nonce"
            return success({"type": "OKTA_GROUP", "profile": {"name": provision_okta.BASELINE_GROUP}},
                           {"dpop-nonce": "rotated-api-nonce"})
        assert proof["nonce"] == "rotated-api-nonce"
        if path.endswith("/groups/" + sample["finance_group_id"]):
            return success({"type": "OKTA_GROUP", "profile": {"name": provision_okta.FINANCE_GROUP}})
        if path == "/api/v1/users":
            criteria = parse_qs(urlsplit(request.full_url).query)["search"]
            assert criteria == ['profile.employeeNumber eq "orangehrm-local:7" or profile.login eq "alex@example.test"']
            return success([])
        raise failure(request, 400, None)

    args = ["provision_okta.py", "--employee", "7", "--okta-config", str(config_path)]
    person = {"activation": {"effectiveStatus": "enabled"},
              "roleMembershipRef": {"oid": provision_okta.BASELINE_OID},
              "givenName": "Alex", "familyName": "Demo", "emailAddress": "alex@example.test"}
    with patch.object(HTTP, "open", side_effect=okta), patch.object(sys, "argv", args), \
            patch.dict(provision_okta.os.environ, {"NOVABANK_OKTA_EXPORT_PASSWORD": "fake"}), \
            patch.object(provision_okta, "local_settings", return_value=(None, "midpoint", None)), \
            patch.object(provision_okta, "find_user", return_value=person), redirect_stdout(io.StringIO()) as output:
        provision_okta.main()
    assert output.getvalue().splitlines() == ["WOULD_STAGE orangehrm-local:7",
                                             "WOULD_ADD " + provision_okta.BASELINE_GROUP]
    assert token_attempts == 3 and len(paths) == 4 and len(proofs) == 6
    assert paths[0] == paths[1]
    print("Okta DPoP preview passed with distinct signing keys, fresh proofs, and token/API nonce retries.")


if __name__ == "__main__":
    main()
