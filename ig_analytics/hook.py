"""First-frames OCR: read the on-screen text (title card / opening captions) from
the start of a reel.

- OpenCV grabs the frames. It bundles its own ffmpeg, so no system ffmpeg is needed.
- RapidOCR (ONNX) reads them. No PyTorch; it reuses the onnxruntime already
  installed for transcription (~15 MB of extra model files).

This module deliberately never imports `av`: OpenCV and PyAV ship conflicting
bundled ffmpeg dylibs and must not be loaded in the same process. Transcription
(which uses PyAV via faster-whisper) runs in the separate transcribe_api process.
"""
import re

_ocr = None
_SAMPLE_SECONDS = (0.6, 1.5, 2.5)


def available() -> bool:
    try:
        import cv2  # noqa: F401
        import rapidocr_onnxruntime  # noqa: F401
    except ImportError:
        return False
    return True


def _engine():
    global _ocr
    if _ocr is None:
        from rapidocr_onnxruntime import RapidOCR

        _ocr = RapidOCR()
    return _ocr


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\n", " ")).strip()


def extract_hook(video_path, frame_out=None):
    """Return (hook_text, status, saved_frame_path).

    status: 'ok' (text found) | 'no_text' (frames read, nothing legible) | 'failed'
    Samples a few early frames and keeps whichever yields the most text - a title
    card that animates in is caught by the later samples.
    """
    try:
        import cv2
    except ImportError:
        return "", "failed", None

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return "", "failed", None
    try:
        dur_ms = 0.0
        fps = cap.get(cv2.CAP_PROP_FPS) or 0
        nframes = cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0
        if fps > 0 and nframes > 0:
            dur_ms = nframes / fps * 1000.0

        ocr = _engine()
        best_text, best_frame = "", None
        for t in _SAMPLE_SECONDS:
            if dur_ms and t * 1000.0 > dur_ms:
                continue
            cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000.0)
            ok, frame = cap.read()
            if not ok or frame is None:
                continue
            result, _ = ocr(frame)
            lines = [r[1].strip() for r in (result or []) if r[1] and r[1].strip()]
            text = _clean(" ".join(lines))
            if len(text) > len(best_text):
                best_text, best_frame = text, frame

        if best_frame is None:  # nothing sampled; grab the opening frame for the record
            cap.set(cv2.CAP_PROP_POS_MSEC, 0)
            ok, frame = cap.read()
            if ok and frame is not None:
                best_frame = frame

        saved = None
        if frame_out is not None and best_frame is not None:
            cv2.imwrite(str(frame_out), best_frame)
            saved = str(frame_out)

        return best_text, ("ok" if best_text else "no_text"), saved
    except Exception:  # noqa: BLE001 - OCR/codec issues shouldn't sink the whole pull
        return "", "failed", None
    finally:
        cap.release()
