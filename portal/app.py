"""NovaBank employee portal using Okta OIDC and explicit group authorization."""

from datetime import timedelta
import os
from secrets import compare_digest, token_hex
import time
from urllib.parse import urlsplit

from authlib.integrations.base_client import OAuthError
from authlib.integrations.flask_client import OAuth
from flask import Flask, abort, redirect, render_template, request, session, url_for
from joserfc.errors import JoseError
from requests.exceptions import RequestException

BASELINE = "NOVABANK-WORKFORCE-BASELINE"
FINANCE = "NOVABANK-FINANCE-REPORTING"
CALLBACK = "http://localhost:8082/oidc/callback"
SESSION_SECONDS = 600


def create_app():
    issuer = os.environ.get("PORTAL_OKTA_ORG", "").strip().rstrip("/")
    client_id = os.environ.get("PORTAL_OKTA_CLIENT_ID", "").strip()
    client_secret = os.environ.get("PORTAL_OKTA_CLIENT_SECRET", "").strip()
    groups_claim = os.environ.get("PORTAL_OKTA_GROUPS_CLAIM", "").strip() or "groups"
    scope = "openid profile groups" if groups_claim == "groups" else "openid profile"
    org = urlsplit(issuer)
    if (org.scheme != "https" or not org.hostname or org.netloc != org.hostname
            or org.path or org.query or org.fragment or not client_id or not client_secret):
        raise RuntimeError("Set the Okta HTTPS org URL, web client ID, and client secret in secrets/portal.env.")

    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=token_hex(32),
        TRUSTED_HOSTS=["localhost"],
        SESSION_COOKIE_NAME="novabank_portal",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        PERMANENT_SESSION_LIFETIME=timedelta(seconds=SESSION_SECONDS),
        SESSION_REFRESH_EACH_REQUEST=False,
    )
    oauth = OAuth(app)
    okta = oauth.register(
        "okta", client_id=client_id, client_secret=client_secret,
        server_metadata_url=issuer + "/.well-known/openid-configuration",
        client_kwargs={"scope": scope, "code_challenge_method": "S256",
                       "token_endpoint_auth_method": "client_secret_basic", "default_timeout": 10},
    )

    @app.after_request
    def headers(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'; "
            "form-action 'self'"
        )
        return response

    def identity():
        person = session.get("person")
        if person and person["expires"] > time.time():
            return person
        if person:
            session.clear()
        return None

    @app.get("/healthz")
    def health():
        return "ok"

    @app.get("/")
    def home():
        return render_template("portal.html", person=identity())

    @app.get("/login")
    def login():
        session.clear()
        try:
            return okta.authorize_redirect(CALLBACK)
        except (OAuthError, RequestException):
            return render_template("portal.html", message="Okta sign-in is unavailable."), 502

    @app.get("/oidc/callback")
    def callback():
        try:
            tokens = okta.authorize_access_token(
                claims_options={"iss": {"essential": True, "values": [issuer]}}, leeway=30,
            )
        except (OAuthError, JoseError, RequestException):
            session.clear()
            return render_template("portal.html", message="Okta sign-in could not be verified."), 400
        claims = tokens.get("userinfo")
        session.clear()
        if not tokens.get("id_token") or not claims:
            return render_template("portal.html", message="Okta did not return a verified identity."), 400
        groups = claims.get(groups_claim)
        if not isinstance(groups, list) or BASELINE not in groups:
            return render_template("portal.html", message="Workforce Baseline access is required."), 403

        session.permanent = True
        session["person"] = {
            "name": claims.get("name") or claims["sub"],
            "finance": FINANCE in groups,
            "expires": min(claims["exp"], int(time.time()) + SESSION_SECONDS),
        }
        session["logout_token"] = token_hex(24)
        return redirect(url_for("home"))

    @app.get("/finance")
    def finance():
        person = identity()
        if not person:
            return redirect(url_for("login"))
        if not person["finance"]:
            return render_template("portal.html", person=person,
                                   message="Finance Reporting access is required."), 403
        return render_template("portal.html", person=person, report=True)

    @app.post("/logout")
    def logout():
        supplied = request.form.get("csrf", "").encode()
        expected = session.get("logout_token", "").encode()
        if not expected or not compare_digest(supplied, expected):
            abort(400)
        session.clear()
        return redirect(url_for("home"))

    return app
