"""ig_analytics command line.

    python -m ig_analytics auth --token <PASTE>     # store a token from the dashboard
    python -m ig_analytics auth --oauth             # or do the browser round-trip
    python -m ig_analytics auth                     # show who you're authenticated as
    python -m ig_analytics pull --transcribe        # walk every video, pull metrics + transcripts
    python -m ig_analytics hd                       # fetch 1080p copies where Instagram has them
    python -m ig_analytics report                   # rebuild report.html from data/out/videos.json
"""
import argparse
import sys
import time
from collections import Counter
from pathlib import Path

import requests

from . import auth, config
from . import report as report_mod


def _token() -> str:
    tok = auth.load_token().get("access_token") or config.IG_ACCESS_TOKEN
    if not tok:
        sys.exit("No token. Run:  python -m ig_analytics auth --token <PASTE>   (or --oauth)")
    return tok


def _connect(token: str = ""):
    """(client, account) for the given or stored token, whichever login it came from."""
    from .graph import GraphError, connect

    try:
        return connect(token or _token(), config.IG_GRAPH_VERSION,
                       config.IG_UNIFIED_GRAPH_VERSION, config.IG_USERNAME)
    except GraphError as e:
        sys.exit(str(e))


def _warn_if_no_insights(gc) -> None:
    """Unified Login leaves the insights permission off by default, and without it
    every video comes back with no stats and no error."""
    if not gc.unified:
        return
    perms = gc.get("me/permissions").get("data", [])
    if not any(p.get("permission") == "instagram_manage_insights" and p.get("status") == "granted"
               for p in perms):
        print("  ! This token can't read stats (reach, views, saves, watch time). Add the\n"
              "    instagram_manage_insights permission to your configuration, then generate a new token.")


def _link_code(permalink: str | None) -> str:
    """The ABC123 in instagram.com/reel/ABC123/ - the same whichever login is used."""
    return (permalink or "").rstrip("/").rsplit("/", 1)[-1]


def _clean_caption(caption: str | None) -> str:
    """The whole caption as posted, line breaks included."""
    return (caption or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def _download(url: str, dest: Path, attempts: int = 3) -> None:
    """Download to dest, verifying the whole body arrived. Instagram's CDN
    sometimes returns a 200 with a truncated stream; retry those."""
    last_err: Exception | None = None
    for i in range(attempts):
        try:
            with requests.get(url, stream=True, timeout=180) as r:
                r.raise_for_status()
                expected = int(r.headers.get("Content-Length") or 0)
                tmp = dest.with_suffix(dest.suffix + ".part")
                written = 0
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
                        written += len(chunk)
            if expected and written < expected:
                raise OSError(f"truncated: got {written} of {expected} bytes")
            tmp.rename(dest)
            return
        except (requests.RequestException, OSError) as e:
            last_err = e
            time.sleep(2 * (i + 1))
    raise last_err  # type: ignore[misc]


def _video_ok(path: Path, min_bytes: int = 100_000) -> bool:
    return path.exists() and path.stat().st_size >= min_bytes


def cmd_auth(args: argparse.Namespace) -> None:
    if args.token:
        gc, _ = _connect(args.token)           # check it before replacing the stored one
        if gc.unified:
            saved = auth.save_token({"access_token": args.token, "kind": "unified"})
        else:
            saved = auth.save_token_from_paste(args.token, config.IG_APP_SECRET or None)
        exp = saved.get("expires_in")
        print("Token stored." + (f" Expires in ~{exp // 86400} days." if exp else ""))
    elif args.oauth:
        if not (config.IG_APP_ID and config.IG_APP_SECRET):
            sys.exit("Set IG_APP_ID and IG_APP_SECRET in .env before using --oauth.")
        auth.run_oauth(config.IG_APP_ID, config.IG_APP_SECRET, config.IG_REDIRECT_URI)
        print("OAuth complete; long-lived token stored.")
    else:
        auth.maybe_refresh(config.IG_APP_SECRET or None)

    gc, me = _connect()
    print(
        f"Authenticated as @{me.get('username')} "
        f"({'Unified Login' if gc.unified else me.get('account_type')}) — media_count~{me.get('media_count')} "
        f"(Meta's counter, often low; `pull` paginates the real list)"
    )
    _warn_if_no_insights(gc)


_BASE_MEDIA_FIELDS = [
    "id", "caption", "media_type", "media_product_type", "media_url",
    "permalink", "thumbnail_url", "timestamp", "like_count", "comments_count",
]
# Extra per-media object fields; requested only if the API accepts them (probed once).
_EXTRA_MEDIA_FIELDS = ["shortcode", "username", "is_shared_to_feed", "is_comment_enabled"]


def _media_field_string(gc) -> str:
    from .graph import GraphError

    full = _BASE_MEDIA_FIELDS + _EXTRA_MEDIA_FIELDS
    try:
        gc.get(f"{gc.user}/media", fields=",".join(full), limit=1)
        return ",".join(full)
    except GraphError:
        return ",".join(_BASE_MEDIA_FIELDS)


def cmd_pull(args: argparse.Namespace) -> None:
    from .insights import fetch_insights
    from . import hook as hook_mod
    from .transcribe_client import TranscribeClient

    gc, _ = _connect()
    _warn_if_no_insights(gc)

    vids_dir = config.DATA_DIR / "videos"
    thumbs_dir = config.DATA_DIR / "thumbs"
    tr_dir = config.DATA_DIR / "transcripts"
    frames_dir = config.DATA_DIR / "frames"
    out_dir = Path(args.out).resolve() if args.out else config.DATA_DIR / "out"
    for d in (vids_dir, thumbs_dir, tr_dir, frames_dir, out_dir):
        d.mkdir(parents=True, exist_ok=True)

    do_hooks = not args.no_hooks
    if do_hooks and not hook_mod.available():
        print("  (hook OCR skipped: `pip install rapidocr-onnxruntime` to enable)")
        do_hooks = False

    tc = None
    if args.transcribe:
        tc = TranscribeClient(config.TRANSCRIBE_API_BASE, config.TRANSCRIBE_API_KEY)
        if not tc.healthy():
            sys.exit(
                f"Transcription API not reachable at {config.TRANSCRIBE_API_BASE}.\n"
                f"Start it in another terminal:  python run_transcribe_api.py"
            )

    fields = _media_field_string(gc)

    # Prior run's results, so re-runs only fill gaps instead of redoing everything.
    prior: dict[str, dict] = {}
    prev_json = out_dir / "videos.json"
    if prev_json.exists():
        import json as _json

        try:
            prior = {r["id"]: r for r in _json.loads(prev_json.read_text(encoding="utf-8"))}
        except (ValueError, KeyError):
            prior = {}

    # Start from prior rows and overwrite per id, so --limit / --since narrow what's
    # *processed* this run without dropping everything else from the report.
    merged: dict[str, dict] = {k: dict(v) for k, v in prior.items()}
    pending: list[tuple[dict, str]] = []
    known_ids = {_link_code(r.get("permalink")): k for k, r in prior.items() if r.get("permalink")}
    count = 0

    for m in gc.paginate(f"{gc.user}/media", fields=fields, limit=100):
        mt = (m.get("media_type") or "").upper()
        mpt = (m.get("media_product_type") or "").upper()
        if not (mt == "VIDEO" or mpt in ("REELS", "CLIPS")):
            continue
        if args.since and (m.get("timestamp") or "") < args.since:
            continue

        count += 1
        ins = fetch_insights(gc, m)
        # Keep the ID a video was first saved under, in case the other login numbers it differently.
        m["id"] = known_ids.get(_link_code(m.get("permalink")), m["id"])
        row = {
            "id": m["id"],
            "timestamp": m.get("timestamp"),
            "media_type": mt or None,
            "media_product_type": mpt or mt,
            "permalink": m.get("permalink"),
            "shortcode": m.get("shortcode"),
            "username": m.get("username"),
            "is_shared_to_feed": m.get("is_shared_to_feed"),
            "is_comment_enabled": m.get("is_comment_enabled"),
            "caption": _clean_caption(m.get("caption")),
        }
        # attribute every metric the API returned; watch-time keeps an _ms suffix
        _rename = {
            "ig_reels_avg_watch_time": "ig_reels_avg_watch_time_ms",
            "ig_reels_video_view_total_time": "ig_reels_video_view_total_time_ms",
        }
        for k, v in ins.items():
            row[_rename.get(k, k)] = v
        if not ins:                            # no stats came back: keep the last ones we had
            for k, v in prior.get(m["id"], {}).items():
                row.setdefault(k, v)
        row.setdefault("likes", m.get("like_count"))
        row.setdefault("comments", m.get("comments_count"))
        row.update({"video_path": "", "transcript_path": "", "transcript_chars": 0,
                    "transcript_status": "",
                    "hook_text": "", "hook_frame_path": "", "hook_status": ""})

        if m.get("thumbnail_url"):
            tp = thumbs_dir / f"{m['id']}.jpg"
            if not tp.exists():
                try:
                    _download(m["thumbnail_url"], tp)
                except (requests.RequestException, OSError) as e:
                    print(f"  ! thumb download failed for {m['id']}: {e}")

        vp = vids_dir / f"{m['id']}.mp4"
        if not args.no_download and m.get("media_url"):
            if not _video_ok(vp):
                try:
                    _download(m["media_url"], vp)
                except (requests.RequestException, OSError) as e:
                    print(f"  ! video download failed for {m['id']}: {e}")
        if _video_ok(vp):
            row["video_path"] = str(vp)

        hp = config.DATA_DIR / "videos_hd" / f"{m['id']}.mp4"
        row["video_hd_path"] = str(hp) if hp.exists() else ""

        # First-frame hook text (OCR). Idempotent: carry a prior result forward.
        if do_hooks:
            pj = prior.get(m["id"], {})
            if pj.get("hook_status") in ("ok", "no_text") and not args.rehook:
                row["hook_text"] = pj.get("hook_text", "")
                row["hook_status"] = pj["hook_status"]
                fp = frames_dir / f"{m['id']}.jpg"
                if fp.exists():
                    row["hook_frame_path"] = str(fp)
            elif row["video_path"]:
                htext, hstatus, hpath = hook_mod.extract_hook(
                    row["video_path"], frames_dir / f"{m['id']}.jpg"
                )
                row["hook_text"] = htext
                row["hook_status"] = hstatus
                row["hook_frame_path"] = hpath or ""

        # Carry any prior transcript forward, even when --transcribe isn't set this run.
        # Fall back to the .txt on disk if videos.json was truncated/lost.
        pj = prior.get(m["id"], {})
        txtp = tr_dir / f"{m['id']}.txt"
        if pj.get("transcript_status"):
            row["transcript_status"] = pj["transcript_status"]
            row["transcript_chars"] = pj.get("transcript_chars", 0)
            if txtp.exists():
                row["transcript_path"] = str(txtp)
        elif txtp.exists():
            body = txtp.read_text(encoding="utf-8").strip()
            row["transcript_status"] = "ok" if body else "no_speech"
            row["transcript_chars"] = len(body)
            row["transcript_path"] = str(txtp)
        # (Re)transcribe only the gaps, only when --transcribe is on.
        if tc and (args.retranscribe or row["transcript_status"] not in ("ok", "no_speech")):
            try:
                if row["video_path"]:
                    jid = tc.submit_file(row["video_path"], args.language)
                elif m.get("permalink"):
                    jid = tc.submit_url(m["permalink"], args.language)
                else:
                    jid = None
                if jid:
                    pending.append((row, jid))
            except requests.RequestException as e:
                print(f"  ! transcription submit failed for {m['id']}: {e}")
                row["transcript_status"] = "failed"

        merged[m["id"]] = row
        hk = f'  hook: {row["hook_text"][:48]!r}' if row.get("hook_text") else ""
        print(
            f"[{count}] {row['media_product_type']:>6}  {(row['timestamp'] or '')[:10]}"
            f"  views={row.get('views')}  reach={row.get('reach')}  likes={row.get('likes')}"
            f"  ({len(ins)} metrics){hk}"
        )
        if args.limit and count >= args.limit:
            break

    if not merged:
        sys.exit("No videos found on this account.")

    rows = sorted(merged.values(), key=lambda r: (r.get("timestamp") or ""), reverse=True)

    if pending:
        print(f"\nwaiting on {len(pending)} transcript(s)…")
    for row, jid in pending:
        try:
            j = tc.wait(jid, timeout=args.transcribe_timeout)
            text = (j.get("text") or "").strip()
            tp = tr_dir / f"{row['id']}.txt"
            tp.write_text(text, encoding="utf-8")
            row["transcript_path"] = str(tp)
            row["transcript_chars"] = len(text)
            row["transcript_status"] = "ok" if text else "no_speech"
        except Exception as e:  # noqa: BLE001
            row["transcript_status"] = "failed"
            print(f"  ! transcript failed for {row['id']}: {e}")

    report_mod.write_json(rows, out_dir / "videos.json")
    report_mod.write_csv(rows, out_dir / "videos.csv")
    report_mod.write_html(rows, out_dir / "report.html")

    if tc:
        t = Counter(r.get("transcript_status") or "none" for r in rows)
        print(f"\ntranscripts: {t['ok']} ok · {t['no_speech']} no-speech · {t['failed']} failed")
    if do_hooks:
        h = Counter(r.get("hook_status") or "none" for r in rows)
        print(f"hooks:       {h['ok']} ok · {h['no_text']} no-text · {h['failed']} failed")
    print(f"{len(rows)} videos written to {out_dir}")
    print(f"  {out_dir / 'videos.csv'}")
    print(f"  {out_dir / 'report.html'}")


def cmd_hd(args: argparse.Namespace) -> None:
    import json as _json
    import shutil
    import tempfile
    from concurrent.futures import ThreadPoolExecutor

    from . import hd

    if not shutil.which("ffmpeg"):
        sys.exit("`igvid hd` needs ffmpeg:  brew install ffmpeg   (or apt install ffmpeg)")
    out_dir = Path(args.out).resolve() if args.out else config.DATA_DIR / "out"
    src = out_dir / "videos.json"
    if not src.exists():
        sys.exit(f"{src} not found — run `pull` first.")
    rows = _json.loads(src.read_text(encoding="utf-8"))
    hd_dir = config.DATA_DIR / "videos_hd"
    hd_dir.mkdir(parents=True, exist_ok=True)

    todo = [r for r in rows if r.get("permalink") and not (hd_dir / f"{r['id']}.mp4").exists()]
    if args.limit:
        todo = todo[:args.limit]
    saved, same, failed, streak, jobs = 0, 0, [], 0, []
    with tempfile.TemporaryDirectory(dir=hd_dir) as tmp, ThreadPoolExecutor(2) as pool:
        for i, r in enumerate(todo, 1):
            have = hd.short_side(r["video_path"]) if r.get("video_path") else 0
            label = f"[{i}/{len(todo)}] {(r.get('timestamp') or '')[:10]} {r['permalink']}"
            try:
                got = hd.download(r["permalink"], tmp, have)
                streak = 0
                if got:
                    jobs.append((r, pool.submit(hd.convert, *got, hd_dir / f"{r['id']}.mp4")))
                    print(f"{label}  downloaded (had {have}p)")
                else:
                    same += 1
                    print(f"{label}  nothing sharper than {have}p")
            except Exception as e:  # noqa: BLE001 - one bad video shouldn't end the run
                streak += 1
                failed.append((r, str(e).splitlines()[0][:160]))
                print(f"{label}  ! {failed[-1][1]}")
                if streak >= 5:        # Instagram is refusing; don't keep knocking
                    print("\nStopped after 5 failures in a row. Run `igvid hd` again later to carry on.")
                    break
            if i < len(todo):
                time.sleep(args.delay)
        for r, job in jobs:
            try:
                job.result()
                saved += 1
            except Exception as e:  # noqa: BLE001
                failed.append((r, f"conversion failed: {e}"))
                print(f"  ! conversion failed for {r['permalink']}: {e}")

    for r in rows:
        hp = hd_dir / f"{r['id']}.mp4"
        r["video_hd_path"] = str(hp) if hp.exists() else ""
    report_mod.write_json(rows, src)
    report_mod.write_csv(rows, out_dir / "videos.csv")
    print(f"\n{saved} saved · {same} with nothing sharper · {len(failed)} failed")
    print(f"{sum(bool(r['video_hd_path']) for r in rows)} of {len(rows)} videos now have a sharper copy in {hd_dir}")


def cmd_report(args: argparse.Namespace) -> None:
    import json as _json

    out_dir = Path(args.out).resolve() if args.out else config.DATA_DIR / "out"
    src = out_dir / "videos.json"
    if not src.exists():
        sys.exit(f"{src} not found — run `pull` first.")
    rows = _json.loads(src.read_text(encoding="utf-8"))
    report_mod.write_csv(rows, out_dir / "videos.csv")
    report_mod.write_html(rows, out_dir / "report.html")
    print(f"Rebuilt {out_dir / 'report.html'}")


def main() -> None:
    p = argparse.ArgumentParser(prog="ig_analytics", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("auth", help="store / inspect an Instagram access token")
    a.add_argument("--token", help="paste a token from the App Dashboard")
    a.add_argument("--oauth", action="store_true", help="run the browser OAuth flow (Instagram Login apps only)")
    a.set_defaults(func=cmd_auth)

    pl = sub.add_parser("pull", help="fetch every video's metrics (+ transcripts)")
    pl.add_argument("--limit", type=int, default=0, help="stop after N videos (0 = all)")
    pl.add_argument("--since", help="only videos on/after this ISO date, e.g. 2025-01-01")
    pl.add_argument("--no-download", action="store_true", help="skip downloading the video files")
    pl.add_argument("--transcribe", action="store_true", help="send each video to the transcription API")
    pl.add_argument("--retranscribe", action="store_true",
                    help="re-transcribe even videos that already have a transcript from a prior run")
    pl.add_argument("--no-hooks", action="store_true",
                    help="skip first-frame hook-text OCR")
    pl.add_argument("--rehook", action="store_true",
                    help="re-OCR hook text even for videos done in a prior run")
    pl.add_argument("--language", help="language hint for transcription, e.g. en (default: auto)")
    pl.add_argument("--transcribe-timeout", type=int, default=3600, help="seconds to wait per transcript")
    pl.add_argument("--out", help="output directory (default: data/out)")
    pl.set_defaults(func=cmd_pull)

    h = sub.add_parser("hd", help="fetch sharper (usually 1080p) copies from each video's public page")
    h.add_argument("--limit", type=int, default=0, help="stop after N videos (0 = all)")
    h.add_argument("--delay", type=float, default=2, help="seconds to wait between videos (default: 2)")
    h.add_argument("--out", help="output directory (default: data/out)")
    h.set_defaults(func=cmd_hd)

    r = sub.add_parser("report", help="rebuild report.html/csv from data/out/videos.json")
    r.add_argument("--out", help="output directory (default: data/out)")
    r.set_defaults(func=cmd_report)

    args = p.parse_args()
    args.func(args)
