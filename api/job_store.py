"""
api/job_store.py
In-memory store for pipeline job state.
Keyed by job_id (UUID string). A module-level dict is safe here because
FastAPI runs sync background tasks in a thread pool and the GIL protects
simple dict mutations at this demo scale.
"""

from datetime import datetime
from typing import Optional

# ── Internal state ────────────────────────────────────────────────────────────

_jobs: dict[str, dict] = {}
_active_job_id: Optional[str] = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def create_job(job_id: str, company_id: str) -> dict:
    job = {
        "job_id": job_id,
        "status": "queued",
        "current_stage": "Queued — waiting to start",
        "progress_pct": 0,
        "stages": {
            "agent1": {"status": "pending", "duration_seconds": None},
            "agent2": {"status": "pending", "duration_seconds": None},
            "agent3": {"status": "pending", "duration_seconds": None},
        },
        "agent1_result": None,
        "agent1_output_full": None,   # full agent1_output dict; not exposed in JobStatusResponse
        "agent2_records": [],
        "agent3_records": [],
        "error": None,
        "company_id": company_id,
        "created_at": datetime.now().isoformat(),
        "completed_at": None,
    }
    _jobs[job_id] = job
    return job


def get_job(job_id: str) -> Optional[dict]:
    return _jobs.get(job_id)


def update_job(job_id: str, **kwargs) -> None:
    """
    Merge kwargs into the job dict.

    Special keys handled separately:
      stages_agent1_done=<float>  → marks agent1 stage done with duration
      stages_agent2_done=<float>  → marks agent2 stage done with duration
      stages_agent3_done=<float>  → marks agent3 stage done with duration

    For status transitions that imply a stage is now running, the
    corresponding stage.status is also updated automatically.
    """
    job = _jobs.get(job_id)
    if job is None:
        return

    # Handle stage completion markers
    for agent_key in ("agent1", "agent2", "agent3"):
        done_key = f"stages_{agent_key}_done"
        if done_key in kwargs:
            job["stages"][agent_key]["status"] = "done"
            job["stages"][agent_key]["duration_seconds"] = round(kwargs.pop(done_key), 2)

    # Update remaining fields
    for key, value in kwargs.items():
        if key == "status":
            job["status"] = value
            # Sync stage running/error status
            if value in ("agent1_stage1_running", "agent1_stage2_running"):
                job["stages"]["agent1"]["status"] = "running"
            elif value == "agent2_running":
                job["stages"]["agent1"]["status"] = "done"
                job["stages"]["agent2"]["status"] = "running"
            elif value == "agent3_running":
                job["stages"]["agent2"]["status"] = "done"
                job["stages"]["agent3"]["status"] = "running"
            elif value == "completed":
                job["stages"]["agent3"]["status"] = "done"
            elif value == "failed":
                # Mark the currently running stage as error
                for s in ("agent1", "agent2", "agent3"):
                    if job["stages"][s]["status"] == "running":
                        job["stages"][s]["status"] = "error"
        else:
            job[key] = value


def append_agent2_record(job_id: str, record: dict) -> None:
    job = _jobs.get(job_id)
    if job is not None:
        job["agent2_records"].append(record)


def append_agent3_record(job_id: str, record: dict) -> None:
    job = _jobs.get(job_id)
    if job is not None:
        job["agent3_records"].append(record)


def set_agent2_records(job_id: str, records: list[dict]) -> None:
    """Replace the full agent2_records list (used when user submits edited content)."""
    job = _jobs.get(job_id)
    if job is not None:
        job["agent2_records"] = records


def clear_agent3_records(job_id: str) -> None:
    """Clear agent3 results and reset its stage status to pending (before re-run)."""
    job = _jobs.get(job_id)
    if job is not None:
        job["agent3_records"] = []
        job["stages"]["agent3"] = {"status": "pending", "duration_seconds": None}


def list_jobs(limit: int = 10) -> list[dict]:
    """Return the most recent `limit` jobs (summary fields only)."""
    all_jobs = sorted(_jobs.values(), key=lambda j: j["created_at"], reverse=True)
    return [
        {
            "job_id": j["job_id"],
            "status": j["status"],
            "company_id": j["company_id"],
            "created_at": j["created_at"],
            "completed_at": j["completed_at"],
        }
        for j in all_jobs[:limit]
    ]


def is_any_job_running() -> bool:
    return _active_job_id is not None


def set_active_job(job_id: Optional[str]) -> None:
    global _active_job_id
    _active_job_id = job_id
