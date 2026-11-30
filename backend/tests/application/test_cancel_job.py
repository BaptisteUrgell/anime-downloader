from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from anime_downloader.application.cancel_job import cancel_job
from anime_downloader.domain.errors import JobCannotBeCancelled, JobNotFound
from anime_downloader.domain.model import DownloadJob, JobStatus
from anime_downloader.infrastructure.db.session import (
    create_engine_for_path,
    make_session_factory,
    run_migrations,
)
from anime_downloader.infrastructure.persistence.job_repository import (
    SqlAlchemyJobRepository,
)


def _repo(tmp_path: Path) -> SqlAlchemyJobRepository:
    db = tmp_path / "app.db"
    engine = create_engine_for_path(db)
    run_migrations(db)
    return SqlAlchemyJobRepository(make_session_factory(engine))


def _job(**kwargs) -> DownloadJob:
    base = dict(
        id="job-1",
        source_url="https://fake.local/season/show/1",
        adapter_id="fake",
        status=JobStatus.RUNNING,
        total_episodes=3,
        completed_episodes=1,
    )
    base.update(kwargs)
    return DownloadJob(**base)


def test_cancel_running_persists_cancelled_and_notifies_worker(tmp_path: Path) -> None:
    jobs = _repo(tmp_path)
    jobs.save(_job())
    worker = MagicMock()

    out = cancel_job("job-1", jobs, worker)

    assert out.status == JobStatus.CANCELLED
    assert jobs.get("job-1").status == JobStatus.CANCELLED
    worker.request_cancel.assert_called_once_with("job-1")


def test_cancel_pending_works(tmp_path: Path) -> None:
    jobs = _repo(tmp_path)
    jobs.save(_job(status=JobStatus.PENDING, completed_episodes=0))
    worker = MagicMock()
    out = cancel_job("job-1", jobs, worker)
    assert out.status == JobStatus.CANCELLED
    worker.request_cancel.assert_called_once_with("job-1")


def test_cancel_idempotent_when_already_cancelled(tmp_path: Path) -> None:
    jobs = _repo(tmp_path)
    jobs.save(_job(status=JobStatus.CANCELLED))
    worker = MagicMock()
    out = cancel_job("job-1", jobs, worker)
    assert out.status == JobStatus.CANCELLED
    worker.request_cancel.assert_not_called()


def test_cancel_rejects_completed_and_failed(tmp_path: Path) -> None:
    jobs = _repo(tmp_path)
    worker = MagicMock()
    jobs.save(_job(id="c", status=JobStatus.COMPLETED, completed_episodes=3))
    with pytest.raises(JobCannotBeCancelled):
        cancel_job("c", jobs, worker)
    jobs.save(_job(id="f", status=JobStatus.FAILED, failed_episodes=1))
    with pytest.raises(JobCannotBeCancelled):
        cancel_job("f", jobs, worker)


def test_cancel_missing_raises(tmp_path: Path) -> None:
    with pytest.raises(JobNotFound):
        cancel_job("missing", _repo(tmp_path), MagicMock())