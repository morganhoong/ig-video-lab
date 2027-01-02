#!/usr/bin/env python3
"""Update the whole video library in one go. Extra arguments are passed to `igvid pull`.

Exit codes: 0 done, 1 something went wrong, 2 not set up, 3 the token needs renewing.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
PY = ROOT / ".venv" / "bin" / "python"


def main() -> int:
    if not PY.exists() or not (ROOT / ".env").exists():
        print(f"{ROOT} isn't set up yet. Follow the Quick start in its README.md.")
        return 2
    os.chdir(ROOT)                             # .env and data/ are found from here
    if Path(sys.prefix).resolve() != (ROOT / ".venv").resolve():
        os.execv(PY, [str(PY), str(Path(__file__).resolve()), *sys.argv[1:]])
    sys.stdout.reconfigure(line_buffering=True)

    auth = subprocess.run([PY, "-m", "ig_analytics", "auth"], capture_output=True, text=True)
    said = auth.stdout + auth.stderr
    if "Meta rejected" in said or "No token" in said or "can't read stats" in said:
        print(said.strip() + "\n\nThe token needs renewing before the library can be updated.")
        return 3
    if auth.returncode:
        print(said.strip()[-1500:] + "\n\nCouldn't reach Instagram.")
        return 1
    print(auth.stdout.strip())

    from ig_analytics import config
    from ig_analytics.transcribe_client import TranscribeClient

    out = config.DATA_DIR / "out"
    before = load(out / "videos.json")
    if before:
        previous = config.DATA_DIR / "backups" / "previous"
        shutil.rmtree(previous, ignore_errors=True)
        shutil.copytree(out, previous)

    client = TranscribeClient(config.TRANSCRIBE_API_BASE, config.TRANSCRIBE_API_KEY)
    service = None
    if not client.healthy():
        log = open(config.DATA_DIR / "transcribe.log", "w")
        service = subprocess.Popen([PY, "-m", "transcribe_api"], stdout=log, stderr=log)
        for _ in range(60):
            if client.healthy():
                break
            if service.poll() is not None:
                print(f"The transcription service didn't start. See {log.name}")
                return 1
            time.sleep(1)
    try:
        pull = [PY, "-u", "-m", "ig_analytics", "pull", "--transcribe", *sys.argv[1:]]
        if shutil.which("caffeinate"):         # macOS: don't fall asleep halfway
            pull = ["caffeinate", "-i", *pull]
        code = subprocess.run(pull).returncode
    finally:
        if service:
            service.terminate()
            service.wait(20)
    if code:
        print("\nThe update stopped early. The last complete report is unchanged.")
        return 1
    summarize(before, load(out / "videos.json"), out)
    return 0


def load(path: Path) -> dict[str, dict]:
    return {r["id"]: r for r in json.loads(path.read_text(encoding="utf-8"))} if path.exists() else {}


def summarize(before: dict, after: dict, out: Path) -> None:
    new = [r for i, r in after.items() if i not in before]
    print(f"\n=== Summary ===\n{len(after)} videos in the library, {len(new)} new")
    for r in new:
        print(f"  {r['timestamp'][:10]}  {r.get('views') or 0:>10,} views  {r.get('likes') or 0:>8,} likes"
              f"  {(r.get('hook_text') or r.get('caption') or '')[:50]!r}  {r['permalink']}")
    grew = [((r.get("views") or 0) - (before[i].get("views") or 0), r)
            for i, r in after.items() if i in before]
    grew = [(n, r) for n, r in sorted(grew, key=lambda x: -x[0])[:3] if n > 0]
    if grew:
        print("Older videos that grew most since the last update:")
        for n, r in grew:
            print(f"  +{n:,} views  {(r.get('hook_text') or '')[:50]!r}  {r['permalink']}")
    check = []
    for i, r in after.items():
        was = before.get(i, {})
        for field, label in (("views", "stats"), ("video_path", "video file"), ("transcript_path", "transcript")):
            if was.get(field) and not r.get(field):
                check.append(f"lost its {label}: {r['permalink']}")
        if r in new:
            if r.get("views") is None:
                check.append(f"no stats: {r['permalink']}")
            if not r.get("video_path"):
                check.append(f"no video file: {r['permalink']}")
            if r.get("transcript_status") == "failed":
                check.append(f"no transcript: {r['permalink']}")
            if r.get("hd_status") == "failed":
                check.append(f"1080p copy will be retried next time: {r['permalink']}")
    if check:
        print("Worth checking:")
        for line in check:
            print(f"  {line}")
    print(f"Report:      {out / 'report.html'}\nSpreadsheet: {out / 'videos.csv'}")


if __name__ == "__main__":
    sys.exit(main())
