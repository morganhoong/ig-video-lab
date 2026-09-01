"""Client for the local transcription API (see ../transcribe_api)."""
import time

import requests


class TranscribeClient:
    def __init__(self, base: str, api_key: str = ""):
        self.base = base.rstrip("/")
        self.headers = {"X-API-Key": api_key} if api_key else {}

    def healthy(self) -> bool:
        try:
            r = requests.get(f"{self.base}/healthz", headers=self.headers, timeout=5)
            return r.ok
        except requests.RequestException:
            return False

    def submit_url(self, url: str, language: str | None = None) -> str:
        r = requests.post(
            f"{self.base}/v1/transcribe",
            json={"url": url, "language": language},
            headers=self.headers,
            timeout=60,
        )
        r.raise_for_status()
        return r.json()["job_id"]

    def submit_file(self, path: str, language: str | None = None) -> str:
        with open(path, "rb") as f:
            r = requests.post(
                f"{self.base}/v1/transcribe/upload",
                files={"file": f},
                data={"language": language} if language else {},
                headers=self.headers,
                timeout=600,
            )
        r.raise_for_status()
        return r.json()["job_id"]

    def wait(self, job_id: str, timeout: int = 3600, poll: float = 5.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            r = requests.get(
                f"{self.base}/v1/jobs/{job_id}", headers=self.headers, timeout=60
            )
            r.raise_for_status()
            j = r.json()
            if j["status"] == "done":
                return j
            if j["status"] == "error":
                raise RuntimeError((j.get("error") or "transcription failed").splitlines()[0])
            time.sleep(poll)
        raise TimeoutError(f"transcription job {job_id} not finished after {timeout}s")
