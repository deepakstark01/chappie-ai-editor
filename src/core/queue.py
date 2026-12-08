from enum import Enum
import json
import os
import threading
from typing import List, Dict, Any, Optional, Union
from pydantic import BaseModel, Field
from datetime import datetime
import uuid


class JobStatus(Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    PAUSED = "paused"


class Job(BaseModel):
    # default_factory: a fresh id / timestamp per job (plain defaults were shared by every job).
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: str
    status: JobStatus = JobStatus.PENDING
    priority: int = 0
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)
    params: Dict[str, Any] = Field(default_factory=dict)
    result: Dict[str, Any] = Field(default_factory=dict)
    error_message: str = ""
    retry_count: int = 0


class JobManager:
    """Thread-safe job store persisted to data/jobs.json."""

    def __init__(self, storage_file: str = "data/jobs.json"):
        self.storage_file = storage_file
        self.jobs: Dict[str, Job] = {}
        self.queue: List[str] = []
        self._lock = threading.RLock()
        self.load_jobs()

    def load_jobs(self):
        if not os.path.exists(self.storage_file):
            return
        try:
            with open(self.storage_file, "r", encoding="utf-8") as f:
                data = json.load(f)
            for jid, jdata in data.items():
                try:
                    self.jobs[jid] = Job(**jdata)
                except Exception:
                    continue
            self.queue = [jid for jid, j in self.jobs.items() if j.status == JobStatus.PENDING]
            self.queue.sort(key=lambda jid: self.jobs[jid].priority, reverse=True)
        except Exception:
            pass

    def save_jobs(self):
        with self._lock:
            try:
                os.makedirs(os.path.dirname(self.storage_file), exist_ok=True)
                data = {jid: job.model_dump(mode="json") for jid, job in self.jobs.items()}
                tmp = self.storage_file + ".tmp"
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=1, ensure_ascii=False)
                os.replace(tmp, self.storage_file)
            except Exception:
                pass

    def create_job(self, name: str, description: str, params: Dict[str, Any] = None, priority: int = 0) -> Job:
        with self._lock:
            job = Job(name=name, description=description, params=params or {}, priority=priority)
            self.jobs[job.id] = job
            self.queue.append(job.id)
            self.queue.sort(key=lambda jid: self.jobs[jid].priority, reverse=True)
            self.save_jobs()
            return job

    def get_job(self, job_id: str) -> Optional[Job]:
        return self.jobs.get(job_id)

    def update_status(
        self,
        job_id: str,
        status: Union[JobStatus, str],
        error_message: str = "",
        result: Optional[Dict[str, Any]] = None,
    ):
        with self._lock:
            if job_id not in self.jobs:
                return None
            job = self.jobs[job_id]
            job.status = JobStatus(status) if isinstance(status, str) else status
            job.updated_at = datetime.now()
            job.error_message = error_message
            if result is not None:
                job.result = result
            if job.status != JobStatus.PENDING and job_id in self.queue:
                self.queue.remove(job_id)
            self.save_jobs()
            return job

    def active_jobs(self) -> List[Job]:
        return [j for j in self.jobs.values() if j.status == JobStatus.IN_PROGRESS]

    def recent_jobs(self, limit: int = 5) -> List[Job]:
        return sorted(self.jobs.values(), key=lambda j: j.created_at, reverse=True)[:limit]

    def pause_job(self, job_id: str):
        return self.update_status(job_id, JobStatus.PAUSED)

    def resume_job(self, job_id: str):
        return self.update_status(job_id, JobStatus.IN_PROGRESS)

    def remove(self, job_ids: List[str]) -> int:
        with self._lock:
            gone = 0
            for jid in job_ids:
                if self.jobs.pop(jid, None) is not None:
                    gone += 1
                if jid in self.queue:
                    self.queue.remove(jid)
            if gone:
                self.save_jobs()
            return gone

    def cancel_job(self, job_id: str):
        return self.update_status(job_id, JobStatus.CANCELLED)

    def next_job(self) -> Optional[Job]:
        with self._lock:
            for job_id in list(self.queue):
                job = self.jobs[job_id]
                if job.status == JobStatus.PENDING:
                    self.update_status(job.id, JobStatus.IN_PROGRESS)
                    return job
            return None

    def complete_job(self, job_id: str, result: Optional[Dict[str, Any]] = None):
        return self.update_status(job_id, JobStatus.COMPLETED, result=result)

    def fail_job(self, job_id: str, error_message: str, retry: bool = True):
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                return None
            self.update_status(job.id, JobStatus.FAILED, error_message)
            if retry and job.retry_count < 3:
                job.retry_count += 1
                job.status = JobStatus.PENDING
                self.queue.insert(0, job.id)
                self.save_jobs()
            return job
