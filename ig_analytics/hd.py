"""Fetch the sharpest copy Instagram shows on a video's public page.

The official API only hands out one version of each video, usually 720p. The
public page often has a 1080p one, which yt-dlp can read without logging in.
Those files are VP9, which QuickTime can't open, so they're converted to H.264.
"""
import subprocess
import sys
import tempfile
from pathlib import Path


def short_side(path: str | Path) -> int:
    """720 for a 720x1280 video; 0 if it can't be read."""
    import cv2

    cap = cv2.VideoCapture(str(path))
    try:
        return int(min(cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)))
    finally:
        cap.release()


def _downloader(out: str = "."):
    import yt_dlp

    return yt_dlp.YoutubeDL({
        "outtmpl": str(Path(out) / "v.%(ext)s"),
        "format": "bv*+ba/b",
        "format_sort": ["res", "br"],
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "retries": 2,
        "logger": _Silent(),
    })


def look(permalink: str) -> dict:
    """What the public page offers, without downloading it. Raises if it can't be seen."""
    with _downloader() as ydl:
        return ydl.extract_info(permalink, download=False)


def side(info: dict | None) -> int:
    """Like short_side(), for the best copy look() found."""
    return min(info.get("width") or 0, info.get("height") or 0) if info else 0


def save(info: dict, dest: Path) -> None:
    """Download the copy look() found to dest, replacing any file already there."""
    with tempfile.TemporaryDirectory(dir=dest.parent) as out:
        with _downloader(out) as ydl:
            ydl.process_ie_result(info, download=True)
        _convert(next(Path(out).glob("v.*")), info.get("vcodec") or "", dest)


class _Silent:
    """yt-dlp prints errors as well as raising them; the caller reports them once."""

    def debug(self, _msg): pass
    def warning(self, _msg): pass
    def error(self, _msg): pass


def _convert(src: Path, codec: str, dest: Path) -> None:
    """Save src to dest as an H.264 mp4."""
    if codec.startswith("avc"):
        video = ["-c:v", "copy"]
    elif sys.platform == "darwin":
        video = ["-c:v", "h264_videotoolbox", "-b:v", "6M", "-maxrate", "10M", "-pix_fmt", "yuv420p"]
    else:
        video = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    part = src.with_name("converted.mp4")      # dest only ever gets a finished file
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), *video,
                    "-c:a", "copy", "-movflags", "+faststart", str(part)], check=True)
    part.rename(dest)
