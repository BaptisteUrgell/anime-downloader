from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from anime_downloader.application.cancel_job import cancel_job
from anime_downloader.domain.errors import (
    EpisodeNotFound,
    SeasonNotFound,
    SeriesNotFound,
)
from anime_downloader.domain.model import DownloadJob, Episode, JobStatus, Season, Series
from anime_downloader.domain.ports import JobCanceller, JobRepository, LibraryRepository
from anime_downloader.infrastructure.library_fs import rmtree_if_exists, unlink_if_exists
from anime_downloader.infrastructure.library_paths import season_folder_name, series_folder_name

_ACTIVE = frozenset({JobStatus.PENDING, JobStatus.RUNNING})


def delete_series(
    series_id: str,
    *,
    library: LibraryRepository,
    jobs: JobRepository,
    worker: JobCanceller,
    library_root: Path,
) -> None:
    series = library.get_series(series_id)
    if series is None:
        raise SeriesNotFound(f"Series not found: {series_id}")

    _cancel_active_jobs(jobs, worker, lambda job: job.series_id == series_id)
    rmtree_if_exists(_series_dir(library_root, series))
    library.delete_series(series_id)


def delete_season(
    season_id: str,
    *,
    library: LibraryRepository,
    jobs: JobRepository,
    worker: JobCanceller,
    library_root: Path,
) -> None:
    season = library.get_season(season_id)
    if season is None:
        raise SeasonNotFound(f"Season not found: {season_id}")
    series = library.get_series(season.series_id)
    if series is None:
        raise SeriesNotFound(f"Series not found: {season.series_id}")

    _cancel_active_jobs(jobs, worker, lambda job: job.season_id == season_id)
    for episode in library.list_episodes(season_id):
        _unlink_episode_file(episode)
    rmtree_if_exists(_season_dir(library_root, series, season))
    series_id = season.series_id
    library.delete_season(season_id)
    _cascade_empty_series(library, library_root, series_id)


def delete_episode(
    episode_id: str,
    *,
    library: LibraryRepository,
    jobs: JobRepository,
    worker: JobCanceller,
    library_root: Path,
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
    _unlink_episode_file(episode)
    season_id = episode.season_id
    series_id = season.series_id
    library.delete_episode(episode_id)
    _cascade_empty_season(library, library_root, series, season_id)
    _cascade_empty_series(library, library_root, series_id)


def _cancel_active_jobs(
    jobs: JobRepository,
    worker: JobCanceller,
    matches: Callable[[DownloadJob], bool],
) -> None:
    for job in jobs.list_jobs():
        if job.status not in _ACTIVE:
            continue
        if matches(job):
            cancel_job(job.id, jobs, worker)


def _series_dir(library_root: Path, series: Series) -> Path:
    return library_root / series_folder_name(series.title, series.release_year)


def _season_dir(library_root: Path, series: Series, season: Season) -> Path:
    return _series_dir(library_root, series) / season_folder_name(season.number)


def _unlink_episode_file(episode: Episode) -> None:
    if episode.file_path:
        unlink_if_exists(Path(episode.file_path))


def _cascade_empty_season(
    library: LibraryRepository,
    library_root: Path,
    series: Series,
    season_id: str,
) -> None:
    if library.list_episodes(season_id):
        return
    season = library.get_season(season_id)
    if season is None:
        return
    rmtree_if_exists(_season_dir(library_root, series, season))
    library.delete_season(season_id)


def _cascade_empty_series(
    library: LibraryRepository,
    library_root: Path,
    series_id: str,
) -> None:
    if library.list_seasons(series_id):
        return
    series = library.get_series(series_id)
    if series is None:
        return
    rmtree_if_exists(_series_dir(library_root, series))
    library.delete_series(series_id)