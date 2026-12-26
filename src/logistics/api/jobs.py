"""Long tasks: new plans (planner) and retraining (admin). One at a time, in a separate process.

The status is kept in memory, so the API must run as one process and forgets jobs when restarted.
"""
import subprocess
import sys
import threading
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from logistics.api.deps import Admin, Planner, User
from logistics.config import ROOT

router = APIRouter(prefix="/api/jobs", tags=["Jobs"])
STEPS = {"plan": ["logistics.plan.live"], "retrain": ["logistics.ml.finalize", "logistics.plan.live"]}
LIMIT = 1800                    # seconds per step


class Job(BaseModel):
    kind: Literal["plan", "retrain"]
    status: Literal["running", "done", "failed"]
    started_by: str
    started_at: datetime
    finished_at: datetime | None = None
    message: str = "Working..."


_lock, _latest = threading.Lock(), None


def _run(job: Job) -> None:
    status, message = "done", ""
    try:
        for module in STEPS[job.kind]:
            r = subprocess.run([sys.executable, "-m", module], cwd=ROOT, capture_output=True, text=True, timeout=LIMIT)
            if r.returncode:
                print(f"Job {job.kind} failed in {module}:\n{r.stderr}", file=sys.stderr, flush=True)      # details stay on the server
                status, message = "failed", f"{module} stopped with an error. Earlier results were kept. See the server log."
                break
            message = (r.stdout.strip().splitlines() or ["Finished."])[-1]
    except subprocess.TimeoutExpired:
        status, message = "failed", "The job took too long and was stopped."
    except Exception as e:                                  # never leave a job "running" for ever
        status, message = "failed", f"The job could not run ({type(e).__name__})."
    with _lock:
        job.status, job.message, job.finished_at = status, message, datetime.now(timezone.utc)


def _start(kind: str, user: dict) -> Job:
    global _latest
    with _lock:
        if _latest and _latest.status == "running":
            raise HTTPException(409, f"A {_latest.kind} job is already running.")
        job = _latest = Job(kind=kind, status="running", started_by=user["email"], started_at=datetime.now(timezone.utc))
        copy = job.model_copy()
    threading.Thread(target=_run, args=(job,), daemon=True).start()
    return copy


@router.post("/plan", status_code=202)
def new_plans(planner: Planner) -> Job:
    """Recalculate risks, plans and recommendations. Open ones are replaced; decided ones are kept."""
    return _start("plan", planner)


@router.post("/retrain", status_code=202)
def retrain(admin: Admin) -> Job:
    """Train the live demand model again on all data, then make new plans. Takes longer."""
    return _start("retrain", admin)


@router.get("/latest")
def latest(user: User) -> Job | None:
    with _lock:
        return _latest.model_copy() if _latest else None
