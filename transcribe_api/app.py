"""FastAPI transcription service.

    POST /v1/transcribe          {"url": "...", "language": "en"}   -> {"job_id": ...}
    POST /v1/transcribe/upload   multipart file=@clip.mp4          -> {"job_id": ...}
    GET  /v1/jobs/{id}                                             -> full job record
    GET  /v1/jobs/{id}/text                                        -> plain text
    GET  /v1/jobs/{id}/srt                                         -> subtitles
    GET  /v1/jobs?limit=50                                         -> recent jobs
    GET  /healthz

Interactive docs at /docs .  Bound to 127.0.0.1 by default; set TRANSCRIBE_API_KEY
if you expose it anywhere else.
"""
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from . import store
from .config import settings
from .worker import worker_loop

_stop = threading.Event()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    store.init_db(settings.db_path)
    thread = threading.Thread(target=worker_loop, args=(_stop,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        _stop.set()


app = FastAPI(title="Transcribe API", version="1.0", lifespan=lifespan)


def require_key(x_api_key: str = Header(default="")) -> None:
    if settings.api_key and x_api_key != settings.api_key:
        raise HTTPException(status_code=401, detail="missing or invalid X-API-Key")


class UrlIn(BaseModel):
    url: str
    language: str | None = None


@app.get("/healthz")
def healthz():
    return {"ok": True, "model": settings.whisper_model, "device": settings.device}


@app.post("/v1/transcribe", status_code=202, dependencies=[Depends(require_key)])
def transcribe_url(body: UrlIn):
    jid = store.create_job(
        settings.db_path, "url", body.url, model=settings.whisper_model, language=body.language
    )
    return {"job_id": jid, "status": "queued"}


@app.post("/v1/transcribe/upload", status_code=202, dependencies=[Depends(require_key)])
async def transcribe_upload(
    file: UploadFile = File(...),
    language: str | None = Form(default=None),
):
    ext = Path(file.filename or "upload.bin").suffix or ".bin"
    dest = settings.sub("uploads") / f"{uuid.uuid4().hex}{ext}"
    with dest.open("wb") as f:
        while chunk := await file.read(1 << 20):
            f.write(chunk)
    jid = store.create_job(
        settings.db_path, "file", str(dest), model=settings.whisper_model, language=language
    )
    return {"job_id": jid, "status": "queued"}


@app.get("/v1/jobs", dependencies=[Depends(require_key)])
def jobs(limit: int = 50):
    return store.list_jobs(settings.db_path, limit)


@app.get("/v1/jobs/{jid}", dependencies=[Depends(require_key)])
def job(jid: str):
    j = store.get_job(settings.db_path, jid)
    if not j:
        raise HTTPException(404, "no such job")
    return j


@app.get("/v1/jobs/{jid}/text", response_class=PlainTextResponse, dependencies=[Depends(require_key)])
def job_text(jid: str):
    j = store.get_job(settings.db_path, jid)
    if not j:
        raise HTTPException(404, "no such job")
    if j["status"] != "done":
        raise HTTPException(409, f"job status is {j['status']}")
    return j["text"] or ""


@app.get("/v1/jobs/{jid}/srt", dependencies=[Depends(require_key)])
def job_srt(jid: str):
    p = settings.data_dir / "transcripts" / f"{jid}.srt"
    if not p.exists():
        raise HTTPException(404, "no srt for this job")
    return FileResponse(p, media_type="application/x-subrip", filename=f"{jid}.srt")
