"""Instagram Login (a.k.a. Business Login for Instagram) token handling.

Two ways to get a token:
  * paste one from the App Dashboard  ->  save_token_from_paste()
  * browser OAuth round-trip          ->  run_oauth()

Both end with a 60-day long-lived token stored at ~/.ig-video-lab/token.json .
"""
import http.server
import json
import ssl
import subprocess
import threading
import time
import urllib.parse
import webbrowser
from pathlib import Path

import requests

STORE = Path.home() / ".ig-video-lab" / "token.json"
SCOPES = "instagram_business_basic,instagram_business_manage_insights"

AUTHORIZE_URL = "https://www.instagram.com/oauth/authorize"
TOKEN_URL = "https://api.instagram.com/oauth/access_token"
LONG_LIVED_URL = "https://graph.instagram.com/access_token"
REFRESH_URL = "https://graph.instagram.com/refresh_access_token"


def load_token() -> dict:
    if STORE.exists():
        return json.loads(STORE.read_text())
    return {}


def save_token(d: dict) -> dict:
    STORE.parent.mkdir(parents=True, exist_ok=True)
    d = dict(d)
    d["saved_at"] = time.time()
    STORE.write_text(json.dumps(d, indent=2))
    STORE.chmod(0o600)
    return d


def exchange_long_lived(app_secret: str, short_token: str) -> dict:
    r = requests.get(
        LONG_LIVED_URL,
        params={
            "grant_type": "ig_exchange_token",
            "client_secret": app_secret,
            "access_token": short_token,
        },
        timeout=60,
    )
    r.raise_for_status()
    return r.json()  # {access_token, token_type, expires_in}


def refresh_long_lived(long_token: str) -> dict:
    r = requests.get(
        REFRESH_URL,
        params={"grant_type": "ig_refresh_token", "access_token": long_token},
        timeout=60,
    )
    r.raise_for_status()
    return r.json()


def save_token_from_paste(token: str, app_secret: str | None) -> dict:
    # A short-lived token can be exchanged for a 60-day one. A token generated in
    # the App Dashboard is already long-lived, so the exchange 400s - that's fine,
    # we just store it and let refresh handle it once it's 24h+ old.
    if app_secret:
        try:
            res = exchange_long_lived(app_secret, token)
            return save_token(
                {
                    "access_token": res["access_token"],
                    "expires_in": res.get("expires_in"),
                    "kind": "long_lived",
                }
            )
        except Exception:  # noqa: BLE001 - almost always "already long-lived"
            pass
    return save_token({"access_token": token, "kind": "ig_login"})


def maybe_refresh(_app_secret: str | None = None) -> dict:
    """Extend the token if it's an Instagram-Login token old enough to refresh.
    Instagram requires the token be 24h+ old before ig_refresh_token works, and
    the refresh both returns a fresh 60-day window and confirms it's still valid."""
    tok = load_token()
    if not tok or tok.get("kind") not in ("long_lived", "ig_login"):
        return tok
    age = time.time() - tok.get("saved_at", 0)
    if age < 24 * 3600 or age > 55 * 86400:
        return tok  # too new to refresh, or so old it's probably dead - leave it
    try:
        res = refresh_long_lived(tok["access_token"])
        tok = save_token(
            {
                "access_token": res["access_token"],
                "expires_in": res.get("expires_in"),
                "kind": "long_lived",
            }
        )
        days = (res.get("expires_in") or 0) // 86400
        print(f"  refreshed token (valid ~{days} more days)")
    except Exception:  # noqa: BLE001 - not fatal; the stored token may still work
        pass
    return tok


def _ensure_self_signed_cert() -> tuple[str, str]:
    d = Path.home() / ".ig-video-lab"
    d.mkdir(parents=True, exist_ok=True)
    cert, key = d / "localhost.crt", d / "localhost.key"
    if not (cert.exists() and key.exists()):
        subprocess.run(
            [
                "openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                "-keyout", str(key), "-out", str(cert), "-days", "825",
                "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost",
            ],
            check=True,
        )
    return str(cert), str(key)


def run_oauth(app_id: str, app_secret: str, redirect_uri: str) -> dict:
    parsed = urllib.parse.urlparse(redirect_uri)
    port = parsed.port or 8443
    holder: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def do_GET(self):  # noqa: N802
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in q:
                holder["code"] = q["code"][0].split("#")[0]
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"Authorized. Close this tab and return to the terminal.")
            elif "error" in q:
                holder["error"] = q.get("error_description", q["error"])[0]
                self.send_response(400)
                self.end_headers()
                self.wfile.write(b"Authorization failed; see terminal.")
            else:
                self.send_response(404)
                self.end_headers()

    httpd = http.server.HTTPServer(("localhost", port), Handler)
    cert, key = _ensure_self_signed_cert()
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    httpd.socket = ctx.wrap_socket(httpd.socket, server_side=True)

    auth_url = AUTHORIZE_URL + "?" + urllib.parse.urlencode(
        {
            "client_id": app_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": SCOPES,
        }
    )
    print("Opening browser to authorize Instagram access…")
    print(f"If nothing opens, paste this into your browser:\n  {auth_url}\n")
    print("(localhost uses a self-signed certificate — accept the browser warning.)")
    webbrowser.open(auth_url)

    deadline = time.time() + 300
    while "code" not in holder and "error" not in holder and time.time() < deadline:
        httpd.timeout = 5
        httpd.handle_request()
    httpd.server_close()

    if "error" in holder:
        raise RuntimeError(f"Instagram authorization error: {holder['error']}")
    if "code" not in holder:
        raise TimeoutError("no authorization code received within 5 minutes")

    r = requests.post(
        TOKEN_URL,
        data={
            "client_id": app_id,
            "client_secret": app_secret,
            "grant_type": "authorization_code",
            "redirect_uri": redirect_uri,
            "code": holder["code"],
        },
        timeout=60,
    )
    r.raise_for_status()
    short = r.json()  # {access_token, user_id, permissions}
    longlived = exchange_long_lived(app_secret, short["access_token"])
    return save_token(
        {
            "access_token": longlived["access_token"],
            "user_id": short.get("user_id"),
            "expires_in": longlived.get("expires_in"),
            "kind": "long_lived",
        }
    )
