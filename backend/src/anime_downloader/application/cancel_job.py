from __future__ import annotations

from anime_downloader.domain.errors import JobCannotBeCancelled, JobNotFound
from anime_downloader.domain.model import DownloadJob, JobStatus
from anime_downloader.domain.ports import JobCanceller, JobRepository

_TERMINAL_NO_CANCEL = {JobStatus.COMPLETED, JobStatus.FAILED}


def cancel_job(
    job_id: str, jobs: JobRepository, worker: JobCanceller
) -> DownloadJob:
    job = jobs.get(job_id)
    if job is None:
        raise JobNotFound(f"Job not found: {job_id}")
    if job.status == JobStatus.CANCELLED:
        return job
    if job.status in _TERMINAL_NO_CANCEL:
        raise JobCannotBeCancelled(
            f"Cannot cancel job in status {job.status.value}: {job_id}"
        )
    job.status = JobStatus.CANCELLED
    job.error_message = None
    saved = jobs.save(job)
    worker.request_cancel(job_id)
    return saved