"""Download the audio track of a TikTok / Instagram / YouTube / etc. link with yt-dlp."""
from pathlib import Path

import yt_dlp


def fetch_media(url: str, dest_dir: str | Path, cookies: str | None = None) -> tuple[str, dict]:
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    opts = {
        "outtmpl": str(dest_dir / "%(extractor)s-%(id)s.%(ext)s"),
        "format": "bestaudio/best",
        "noplaylist": True,
        "restrictfilenames": True,
        "quiet": True,
        "no_warnings": True,
        "retries": 3,
        "fragment_retries": 3,
    }
    if cookies:
        opts["cookiefile"] = cookies

    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=True)

    path = None
    for d in info.get("requested_downloads") or []:
        if d.get("filepath"):
            path = Path(d["filepath"])
            break
    if path is None or not path.exists():
        with yt_dlp.YoutubeDL(opts) as ydl:
            path = Path(ydl.prepare_filename(info))
    if not path.exists():
        cands = sorted(dest_dir.glob(f"*{info.get('id', '')}*"))
        if not cands:
            raise FileNotFoundError(f"yt-dlp reported success but no file found for {url}")
        path = cands[-1]

    meta = {
        "title": info.get("title") or info.get("id"),
        "duration": info.get("duration"),
        "webpage_url": info.get("webpage_url", url),
        "extractor": info.get("extractor"),
        "uploader": info.get("uploader"),
    }
    return str(path), meta
