"""Thin client for the Instagram Graph API.

Meta has two kinds of token that matter here, and they are not interchangeable:

  * Instagram Login  ->  graph.instagram.com, and /me is the Instagram account
  * Unified Login    ->  graph.facebook.com, and /me is a system user, so every
                         call has to name the Instagram account by its ID

connect() works out which kind it was given.
"""
import requests

INSTAGRAM_HOST = "https://graph.instagram.com"
UNIFIED_HOST = "https://graph.facebook.com"


class GraphError(RuntimeError):
    pass


class GraphClient:
    def __init__(self, token: str, version: str = "v21.0", base: str = INSTAGRAM_HOST,
                 user: str = "me"):
        self.token = token
        self.user = user                       # path prefix for the Instagram account
        self.unified = base == UNIFIED_HOST
        self.base = f"{base}/{version}" if version else base
        self._s = requests.Session()

    def _check(self, resp: requests.Response) -> dict:
        try:
            data = resp.json()
        except ValueError:
            raise GraphError(f"HTTP {resp.status_code}: {resp.text[:300]}")
        if resp.status_code >= 400 or (isinstance(data, dict) and "error" in data):
            err = data.get("error", {}) if isinstance(data, dict) else {}
            raise GraphError(err.get("message", f"HTTP {resp.status_code}: {resp.text[:300]}"))
        return data

    def get(self, path: str, **params) -> dict:
        params["access_token"] = self.token
        url = path if path.startswith("http") else f"{self.base}/{path.lstrip('/')}"
        return self._check(self._s.get(url, params=params, timeout=60))

    def _get_raw(self, url: str) -> dict:
        # `paging.next` is already a fully-formed URL with the token in it.
        return self._check(self._s.get(url, timeout=60))

    def paginate(self, path: str, **params):
        data = self.get(path, **params)
        while True:
            for item in data.get("data", []):
                yield item
            nxt = data.get("paging", {}).get("next")
            if not nxt:
                return
            data = self._get_raw(nxt)


def connect(token: str, version: str, unified_version: str, username: str = "") -> tuple[GraphClient, dict]:
    """Return (client, account) for either kind of token. Raises GraphError if
    neither login accepts it."""
    gc = GraphClient(token, version)
    try:
        return gc, gc.get("me", fields="user_id,username,account_type,media_count")
    except GraphError as e:
        ig_err = e

    gc = GraphClient(token, unified_version, base=UNIFIED_HOST)
    try:
        accounts = gc.get("me/assigned_instagram_accounts", fields="id,username").get("data", [])
    except GraphError as e:
        raise GraphError(
            "Meta rejected this token.\n"
            f"  as an Instagram Login token: {ig_err}\n"
            f"  as a Unified Login token:    {e}"
        ) from None

    if len(accounts) > 1 and username:
        accounts = [a for a in accounts if a.get("username") == username.lstrip("@")]
    if not accounts:
        raise GraphError("This Unified Login token doesn't cover the Instagram account. "
                         "Generate it again and select the account during login.")
    if len(accounts) > 1:
        names = ", ".join(f"@{a.get('username')}" for a in accounts)
        raise GraphError(f"This token covers several accounts ({names}). Set IG_USERNAME in .env to pick one.")
    gc.user = accounts[0]["id"]
    return gc, gc.get(gc.user, fields="username,media_count")
