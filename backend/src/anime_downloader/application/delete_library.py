from __future__ import annotations

from collections.abc import Callable

from anime_downloader.application.cancel_job import cancel_job
from anime_downloader.domain.errors import (
    EpisodeNotFound,
    LibraryDeleteConflict,
    SeasonNotFound,
    SeriesNotFound,
)
from anime_downloader.domain.model import DownloadJob, Episode, JobStatus, Series
from anime_downloader.domain.ports import (
    JobCanceller,
    JobRepository,
    LibraryDisk,
    LibraryRepository,
)

_ACTIVE = frozenset({JobStatus.PENDING, JobStatus.RUNNING})
_CANCEL_WAIT_TIMEOUT = 5.0


def delete_series(
    series_id: str,
    *,
    library: LibraryRepository,
    jobs: JobRepository,
    worker: JobCanceller,
    disk: LibraryDisk,
) -> None:
    series = library.get_series(series_id)
    if series is None:
        raise SeriesNotFound(f"Series not found: {series_id}")

    _cancel_active_jobs(jobs, worker, lambda job: job.series_id == series_id)
    disk.delete_series_directory(series.title, series.release_year)
    library.delete_series(series_id)


def delete_season(
    season_id: str,
    *,
    library: LibraryRepository,
    jobs: JobRepository,
    worker: JobCanceller,
    disk: LibraryDisk,
) -> None:
    season = library.get_season(season_id)
    if season is None:
        raise SeasonNotFound(f"Season not found: {season_id}")
    series = library.get_series(season.series_id)
    if series is None:
        raise SeriesNotFound(f"Series not found: {season.series_id}")

    _cancel_active_jobs(jobs, worker, lambda job: job.season_id == season_id)
    for episode in library.list_episodes(season_id):
        _unlink_episode_file(disk, episode)
    disk.delete_season_directory(series.title, series.release_year, season.number)
    series_id = season.series_id
    library.delete_season(season_id)
    _cascade_empty_series(library, disk, series_id)


def delete_episode(
    episode_id: str,
    *,
    library: LibraryRepository,
    jobs: JobRepository,
    worker: JobCanceller,
    disk: LibraryDisk,
) -> None:
    episode = library.get_episode(episode_id)
    if episode is None:
        raise EpisodeNotFound(f"Episode not found: {episode_id}")
    season = library.get_season(episode.season_id)
    if season is None:
        raise SeasonNotFound(f"Season not found: {episode.season_id}")
    series = library.get_series(season.series_id)
    if series is None:
        raise SeriesNotFound(f"Series not found: {season.series_id}")

    _cancel_active_jobs(
        jobs, worker, lambda job: job.season_id == episode.season_id
    )
    _unlink_episode_file(disk, episode)
    season_id = episode.season_id
    series_id = season.series_id
    library.delete_episode(episode_id)
    _cascade_empty_season(library, disk, series, season_id)
    _cascade_empty_series(library, disk, series_id)


def _cancel_active_jobs(
    jobs: JobRepository,
    worker: JobCanceller,
    matches: Callable[[DownloadJob], bool],
) -> None:
    waiting: list[str] = []
    for job in jobs.list_jobs():
        if not matches(job):
            continue
        if job.status in _ACTIVE:
            cancel_job(job.id, jobs, worker)
            waiting.append(job.id)
        elif job.status == JobStatus.CANCELLED:
            # A previous attempt may have cancelled the job and then timed out
            # while the worker was still inside the download; also release queued
            # bookkeeping so wait_cancelled does not block delete.
            worker.request_cancel(job.id)
            waiting.append(job.id)
    for job_id in waiting:
        if not worker.wait_cancelled(job_id, timeout=_CANCEL_WAIT_TIMEOUT):
            raise LibraryDeleteConflict(
                f"Download for job {job_id} is still active; retry delete"
            )


def _unlink_episode_file(disk: LibraryDisk, episode: Episode) -> None:
    if episode.file_path:
        disk.delete_episode_file(episode.file_path)


def _cascade_empty_season(
    library: LibraryRepository,
    disk: LibraryDisk,
    series: Series,
    season_id: str,
) -> None:
    if library.list_episodes(season_id):
        return
    season = library.get_season(season_id)
    if season is None:
        return
    disk.delete_season_directory(series.title, series.release_year, season.number)
    library.delete_season(season_id)


def _cascade_empty_series(
    library: LibraryRepository,
    disk: LibraryDisk,
    series_id: str,
) -> None:
    if library.list_seasons(series_id):
        return
    series = library.get_series(series_id)
    if series is None:
        return
    disk.delete_series_directory(series.title, series.release_year)
    library.delete_series(series_id)