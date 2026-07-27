"""paper2plain web app.

Paste an arXiv link + a GitHub repo URL -> a background job runs the pipeline
(ingest -> select -> align -> explain -> diagram + quiz) -> an interactive page.

    pip install -r requirements.txt
    export ANTHROPIC_API_KEY=...
    uvicorn server:app --reload
    # open http://127.0.0.1:8000
"""

from __future__ import annotations

import threading
import traceback
import uuid
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

import pipeline
import render

app = FastAPI(title="paper2plain")
STATIC = Path(__file__).parent / "static"

# In-memory job store. Fine for a single-process dev server; swap for Redis/DB
# when this goes multi-worker.
JOBS: dict[str, dict] = {}
_LOCK = threading.Lock()


class JobRequest(BaseModel):
    arxiv: str
    repo: str
    subdir: str | None = None
    k: int = 6


def _run(job_id: str, req: JobRequest) -> None:
    job = JOBS[job_id]

    def progress(msg: str) -> None:
        with _LOCK:
            job["log"].append(msg)

    try:
        job["status"] = "running"
        doc = pipeline.build_from_sources(
            req.arxiv, req.repo, subdir=req.subdir, k=req.k, progress=progress
        )
        with _LOCK:
            job["result"] = doc
            job["status"] = "done"
    except Exception as e:  # surface the failure to the UI instead of dying silently
        with _LOCK:
            job["error"] = f"{type(e).__name__}: {e}"
            job["log"].append("ERROR: " + job["error"])
            job["status"] = "error"
        traceback.print_exc()


@app.get("/", response_class=HTMLResponse)
def index() -> str:
    return (STATIC / "index.html").read_text()


@app.post("/api/jobs")
def create_job(req: JobRequest) -> dict:
    job_id = uuid.uuid4().hex[:12]
    JOBS[job_id] = {"status": "queued", "log": [], "result": None, "error": None}
    threading.Thread(target=_run, args=(job_id, req), daemon=True).start()
    return {"job_id": job_id}


@app.get("/api/jobs/{job_id}")
def job_status(job_id: str) -> JSONResponse:
    job = JOBS.get(job_id)
    if job is None:
        raise HTTPException(404, "no such job")
    with _LOCK:
        return JSONResponse({
            "status": job["status"],
            "log": list(job["log"]),
            "error": job["error"],
            "sections": len(job["result"]["sections"]) if job["result"] else 0,
        })


@app.get("/api/jobs/{job_id}/view", response_class=HTMLResponse)
def job_view(job_id: str) -> str:
    job = JOBS.get(job_id)
    if job is None or not job.get("result"):
        raise HTTPException(404, "result not ready")
    return render.render(job["result"])
