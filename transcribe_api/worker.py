"""Background worker: one thread, FIFO over the SQLite queue.

Kept deliberately simple - a personal service transcribing a handful of clips at a
time doesn't need Celery. The Whisper model is loaded once and reused."""
import json
import threading
import traceback
from pathlib import Path

from . import store
from .config import settings
from .download import fetch_media

_model = None
_model_lock = threading.Lock()


def get_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel

            _model = WhisperModel(
                settings.whisper_model,
                device=settings.device,
                compute_type=settings.compute_type,
            )
    return _model


def _srt_ts(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = int(t % 60)
    ms = int(round((t - int(t)) * 1000))
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


# Whisper, large-v3-turbo especially, often returns fast speech with no punctuation or capitals.
# Starting it off with punctuated text brings them back.
_STYLE_HINT = "Okay, so here's what happened. You know what I mean?"


def _unpunctuated(text: str) -> bool:
    words = len(text.split())
    return words > 25 and sum(text.count(c) for c in ".?!") < words / 60


def _run_model(path: str, language: str | None, hint: str | None = None):
    segments, info = get_model().transcribe(
        path, language=language or None, vad_filter=True, initial_prompt=hint
    )
    segs = [
        {"start": round(s.start, 3), "end": round(s.end, 3), "text": s.text.strip()}
        for s in segments
    ]
    return " ".join(x["text"] for x in segs).strip(), segs, info


def transcribe_file(path: str, language: str | None):
    text, segs, info = _run_model(path, language)
    if info.language == "en" and _unpunctuated(text):
        again, segs2, _ = _run_model(path, "en", _STYLE_HINT)
        if not _unpunctuated(again) and len(again) > 0.8 * len(text):   # and nothing went missing
            text, segs = again, segs2
    return text, segs, info.language, info.duration


def _write_outputs(job_id: str, text: str, segs: list[dict]) -> None:
    out = settings.sub("transcripts")
    (out / f"{job_id}.txt").write_text(text, encoding="utf-8")
    (out / f"{job_id}.json").write_text(
        json.dumps({"text": text, "segments": segs}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    lines = []
    for i, s in enumerate(segs, 1):
        lines.append(f"{i}\n{_srt_ts(s['start'])} --> {_srt_ts(s['end'])}\n{s['text']}\n")
    (out / f"{job_id}.srt").write_text("\n".join(lines), encoding="utf-8")


def process_job(job: dict) -> None:
    jid = job["id"]
    db = settings.db_path
    try:
        if job["source_type"] == "url":
            store.update_job(db, jid, status="downloading")
            media_path, meta = fetch_media(
                job["source"], settings.sub("downloads"), settings.cookies or None
            )
            store.update_job(db, jid, title=meta.get("title"), duration=meta.get("duration"))
        else:
            media_path = job["source"]
            if not Path(media_path).exists():
                raise FileNotFoundError(f"uploaded file missing: {media_path}")

        store.update_job(db, jid, status="transcribing")
        text, segs, lang, dur = transcribe_file(media_path, job.get("language"))
        _write_outputs(jid, text, segs)
        store.update_job(
            db, jid, status="done", text=text, detected_language=lang, duration=dur, error=None
        )
    except Exception as e:  # noqa: BLE001 - surface everything to the job record
        store.update_job(
            db, jid, status="error", error=f"{type(e).__name__}: {e}\n{traceback.format_exc()}"
        )
    if job["source_type"] == "file":            # our own copy of the upload; no longer needed
        Path(job["source"]).unlink(missing_ok=True)


def worker_loop(stop_event: threading.Event) -> None:
    store.init_db(settings.db_path)
    store.reset_stuck(settings.db_path)
    while not stop_event.is_set():
        job = store.next_queued(settings.db_path)
        if not job:
            stop_event.wait(2.0)
            continue
        store.update_job(settings.db_path, job["id"], status="processing")
        process_job(job)
