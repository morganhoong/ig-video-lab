"""Thin client for the Instagram Graph API (graph.instagram.com)."""
import requests


class GraphError(RuntimeError):
    pass


class GraphClient:
    def __init__(self, token: str, version: str = "v21.0", base: str = "https://graph.instagram.com"):
        self.token = token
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
