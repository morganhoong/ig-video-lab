import os
from dataclasses import dataclass, field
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


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(os.environ.get("DATA_DIR", "./data")).resolve())
    whisper_model: str = os.environ.get("WHISPER_MODEL", "small")
    compute_type: str = os.environ.get("WHISPER_COMPUTE_TYPE", "int8")
    device: str = os.environ.get("WHISPER_DEVICE", "cpu")
    host: str = os.environ.get("TRANSCRIBE_API_HOST", "127.0.0.1")
    port: int = int(os.environ.get("TRANSCRIBE_API_PORT", "8756"))
    api_key: str = os.environ.get("TRANSCRIBE_API_KEY", "")
    cookies: str = os.environ.get("YTDLP_COOKIES", "")

    @property
    def db_path(self) -> str:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        return str(self.data_dir / "jobs.db")

    def sub(self, *parts: str) -> Path:
        d = self.data_dir.joinpath(*parts)
        d.mkdir(parents=True, exist_ok=True)
        return d


settings = Settings()
