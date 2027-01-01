import os
from pathlib import Path


def _strip_inline_comment(v: str) -> str:
    v = v.strip()
    if v[:1] in ("'", '"'):                       # quoted value: return what's inside the quotes
        end = v.find(v[0], 1)
        return v[1:end] if end != -1 else v[1:]
    for i, ch in enumerate(v):                    # unquoted: ` #` (whitespace + hash) starts a comment
        if ch == "#" and (i == 0 or v[i - 1] in " \t"):
            return v[:i].strip()
    return v


def _load_dotenv() -> None:
    p = Path(".env")
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        k, v = s.split("=", 1)
        os.environ.setdefault(k.strip(), _strip_inline_comment(v))


_load_dotenv()

DATA_DIR = Path(os.environ.get("DATA_DIR", "./data")).resolve()

IG_APP_ID = os.environ.get("IG_APP_ID", "")
IG_APP_SECRET = os.environ.get("IG_APP_SECRET", "")
IG_ACCESS_TOKEN = os.environ.get("IG_ACCESS_TOKEN", "")
IG_REDIRECT_URI = os.environ.get("IG_REDIRECT_URI", "https://localhost:8443/callback")
IG_GRAPH_VERSION = os.environ.get("IG_GRAPH_VERSION", "v21.0")
# Unified Login tokens use graph.facebook.com, which is versioned separately.
IG_UNIFIED_GRAPH_VERSION = os.environ.get("IG_UNIFIED_GRAPH_VERSION") or "v27.0"
IG_USERNAME = os.environ.get("IG_USERNAME", "")   # only needed if a token covers several accounts

_host = os.environ.get("TRANSCRIBE_API_HOST", "127.0.0.1")
_port = os.environ.get("TRANSCRIBE_API_PORT", "8756")
TRANSCRIBE_API_BASE = os.environ.get("TRANSCRIBE_API_BASE") or f"http://{_host}:{_port}"
TRANSCRIBE_API_KEY = os.environ.get("TRANSCRIBE_API_KEY", "")
