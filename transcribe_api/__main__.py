"""Entry point for the transcription service:

    python -m transcribe_api          # or:  igvid-transcribe-api
"""
import uvicorn

from .config import settings


def main() -> None:
    print(f"Transcribe API on http://{settings.host}:{settings.port}  (docs at /docs)")
    print(f"Whisper model: {settings.whisper_model} ({settings.compute_type}, {settings.device})")
    uvicorn.run("transcribe_api.app:app", host=settings.host, port=settings.port, reload=False)


if __name__ == "__main__":
    main()
