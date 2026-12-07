"""Exercise the portal with signed Okta-style ID tokens and no external tenant."""

import os
from pathlib import Path
import sys
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit

from authlib.integrations.flask_client import FlaskOAuth2App
from joserfc import jwt
from joserfc.jwk import RSAKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "portal"))
from app import BASELINE, CALLBACK, FINANCE, create_app

ISSUER = "https://demo.okta.example"
CLIENT = "portal-test-client"
ORIGIN = "http://localhost:8082"


def main():
    key = RSAKey.generate_key(2048, parameters={"kid": "id-token-key"})
    metadata = {
        "issuer": ISSUER,
        "authorization_endpoint": ISSUER + "/oauth2/v1/authorize",
        "token_endpoint": ISSUER + "/oauth2/v1/token",
        "id_token_signing_alg_values_supported": ["RS256"],
    }
    environment = {"PORTAL_OKTA_ORG": ISSUER, "PORTAL_OKTA_CLIENT_ID": CLIENT,
                   "PORTAL_OKTA_CLIENT_SECRET": "test-client-secret", "PORTAL_OKTA_GROUPS_CLAIM": "groups"}
    with patch.dict(os.environ, environment):
        app = create_app()
    app.testing = True

    def sign_in(client, groups, claims_override=None, wrong_state=False, groups_claim="groups"):
        with patch.object(FlaskOAuth2App, "load_server_metadata", return_value=metadata):
            location = client.get("/login", base_url=ORIGIN).location
            params = parse_qs(urlsplit(location).query)
            assert params["scope"] == ["openid profile groups" if groups_claim == "groups" else "openid profile"]
            assert params["code_challenge_method"] == ["S256"]
            assert params["redirect_uri"] == [CALLBACK]
            now = int(time.time())
            claims = {"iss": ISSUER, "aud": CLIENT, "sub": "synthetic-person",
                      "nonce": params["nonce"][0], "iat": now, "exp": now + 600,
                      groups_claim: groups, "name": "Demo Employee", **(claims_override or {})}
            signed = jwt.encode({"alg": "RS256", "kid": "id-token-key"}, claims, key)
            token = {"id_token": signed, "access_token": "fixture-token", "token_type": "Bearer"}
            public_keys = {"keys": [key.as_dict(private=False)]}
            query = urlencode({"code": "fixture-code", "state": "wrong" if wrong_state else params["state"][0]})
            with patch.object(FlaskOAuth2App, "fetch_jwk_set", return_value=public_keys), \
                    patch.object(FlaskOAuth2App, "fetch_access_token", return_value=token) as exchange:
                response = client.get("/oidc/callback?" + query, base_url=ORIGIN)
                if wrong_state:
                    exchange.assert_not_called()
                else:
                    assert exchange.call_args.kwargs["code_verifier"]
                return response

    def finance(client):
        return client.get("/finance", base_url=ORIGIN)

    assert finance(app.test_client()).status_code == 302
    for groups in ([], [FINANCE], f"{BASELINE} {FINANCE}"):
        assert sign_in(app.test_client(), groups).status_code == 403
    for wrong in ({"nonce": "wrong"}, {"iss": "https://wrong.example"}, {"aud": "wrong"},
                  {"exp": int(time.time()) - 90}):
        assert sign_in(app.test_client(), [BASELINE, FINANCE], wrong).status_code == 400
    assert sign_in(app.test_client(), [BASELINE, FINANCE], wrong_state=True).status_code == 400

    client = app.test_client()
    assert sign_in(client, [BASELINE]).status_code == 302
    assert b"Welcome, Demo Employee" in client.get("/", base_url=ORIGIN).data
    denied = finance(client)
    assert denied.status_code == 403 and b"Reports reviewed" not in denied.data

    assert sign_in(client, [BASELINE, FINANCE]).status_code == 302
    allowed = finance(client)
    assert allowed.status_code == 200 and b"Reports reviewed" in allowed.data
    assert allowed.headers["Cache-Control"] == "no-store"
    with client.session_transaction(base_url=ORIGIN) as session:
        assert set(session) == {"_permanent", "person", "logout_token"}
        csrf = session["logout_token"]
    assert client.post("/logout", base_url=ORIGIN).status_code == 400
    assert client.post("/logout", data={"csrf": csrf}, base_url=ORIGIN).status_code == 302
    assert finance(client).status_code == 302

    assert sign_in(client, [BASELINE, FINANCE]).status_code == 302
    with client.session_transaction(base_url=ORIGIN) as session:
        session["person"] = {**session["person"], "expires": int(time.time()) - 1}
    assert finance(client).status_code == 302
    with patch.dict(os.environ, {**environment, "PORTAL_OKTA_GROUPS_CLAIM": "novabank_groups"}):
        custom_client = create_app().test_client()
    assert sign_in(custom_client, [], {"groups": [BASELINE, FINANCE]},
                   groups_claim="novabank_groups").status_code == 403
    assert sign_in(custom_client, [BASELINE], {"groups": [BASELINE, FINANCE]},
                   groups_claim="novabank_groups").status_code == 302
    assert finance(custom_client).status_code == 403
    assert sign_in(custom_client, [BASELINE, FINANCE], groups_claim="novabank_groups").status_code == 302
    assert finance(custom_client).status_code == 200
    print("Portal checks passed for OIDC validation, baseline and Finance access, and session expiry.")


if __name__ == "__main__":
    main()
