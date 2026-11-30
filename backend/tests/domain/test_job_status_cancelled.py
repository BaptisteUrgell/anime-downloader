from anime_downloader.domain.errors import (
    DownloadCancelled,
    EpisodeNotFound,
    JobCannotBeCancelled,
    SeriesNotFound,
)
from anime_downloader.domain.model import JobStatus


def test_job_status_cancelled_value() -> None:
    assert JobStatus.CANCELLED == "cancelled"
    assert JobStatus.CANCELLED.value == "cancelled"


def test_cancel_related_errors_exist() -> None:
    assert issubclass(JobCannotBeCancelled, Exception)
    assert issubclass(SeriesNotFound, Exception)
    assert issubclass(EpisodeNotFound, Exception)
    assert issubclass(DownloadCancelled, Exception)