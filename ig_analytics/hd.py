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


def download(permalink: str, tmp_dir: str | Path, better_than: int) -> tuple[Path, str] | None:
    """(file, codec) for the best public copy, or None if it's no sharper than better_than."""
    import yt_dlp

    out = tempfile.mkdtemp(dir=tmp_dir)
    opts = {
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
    }
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(permalink, download=False)
        if min(info.get("width") or 0, info.get("height") or 0) <= better_than:
            return None
        ydl.process_ie_result(info, download=True)
    return next(Path(out).glob("v.*")), info.get("vcodec") or ""


class _Silent:
    """yt-dlp prints errors as well as raising them; the caller reports them once."""

    def debug(self, _msg): pass
    def warning(self, _msg): pass
    def error(self, _msg): pass


def convert(src: Path, codec: str, dest: Path) -> None:
    """Save src to dest as an H.264 mp4, then remove src."""
    if codec.startswith("avc"):
        video = ["-c:v", "copy"]
    elif sys.platform == "darwin":
        video = ["-c:v", "h264_videotoolbox", "-b:v", "6M", "-maxrate", "10M", "-pix_fmt", "yuv420p"]
    else:
        video = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    part = dest.with_suffix(".part.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(src), *video,
                    "-c:a", "copy", "-movflags", "+faststart", str(part)], check=True)
    part.rename(dest)
    src.unlink()
