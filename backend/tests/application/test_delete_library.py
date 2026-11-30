from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from anime_downloader.application.delete_library import (
    delete_episode,
    delete_season,
    delete_series,
)
from anime_downloader.domain.errors import (
    EpisodeNotFound,
    SeasonNotFound,
    SeriesNotFound,
)
from anime_downloader.domain.model import (
    DownloadJob,
    Episode,
    EpisodeStatus,
    JobStatus,
    Season,
    Series,
)
from anime_downloader.infrastructure.db.session import (
    create_engine_for_path,
    make_session_factory,
    run_migrations,
)
from anime_downloader.infrastructure.library_disk import FsLibraryDisk
from anime_downloader.infrastructure.library_paths import (
    build_episode_path,
    season_folder_name,
    series_folder_name,
)
from anime_downloader.infrastructure.persistence.job_repository import (
    SqlAlchemyJobRepository,
)
from anime_downloader.infrastructure.persistence.library_repository import (
    SqlAlchemyLibraryRepository,
)


def _repos(tmp_path: Path) -> tuple[SqlAlchemyLibraryRepository, SqlAlchemyJobRepository]:
    db = tmp_path / "app.db"
    engine = create_engine_for_path(db)
    run_migrations(db)
    factory = make_session_factory(engine)
    return SqlAlchemyLibraryRepository(factory), SqlAlchemyJobRepository(factory)


def _episode_on_disk(
    library_root: Path,
    library: SqlAlchemyLibraryRepository,
    *,
    series_id: str,
    season_id: str,
    episode_id: str,
    title: str,
    year: int | None,
    season_number: int,
    episode_number: int,
) -> Path:
    path = build_episode_path(
        library_root, title, year, season_number, episode_number, "mkv"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"fake")
    library.upsert_episode(
        Episode(
            id=episode_id,
            season_id=season_id,
            number=episode_number,
            title=f"Ep {episode_number}",
            status=EpisodeStatus.COMPLETED,
            source_url=f"https://fake.local/{episode_number}",
            file_path=str(path),
        )
    )
    return path


def _seed_tree(
    library: SqlAlchemyLibraryRepository,
    library_root: Path,
    *,
    episodes: int = 1,
) -> tuple[str, str, list[str]]:
    series_id, season_id = "ser-1", "sea-1"
    library.upsert_series(
        Series(id=series_id, title="Naruto", release_year=2002)
    )
    library.upsert_season(
        Season(id=season_id, series_id=series_id, number=1)
    )
    ep_ids: list[str] = []
    for n in range(1, episodes + 1):
        eid = f"ep-{n}"
        ep_ids.append(eid)
        _episode_on_disk(
            library_root,
            library,
            series_id=series_id,
            season_id=season_id,
            episode_id=eid,
            title="Naruto",
            year=2002,
            season_number=1,
            episode_number=n,
        )
    return series_id, season_id, ep_ids


def test_delete_series_removes_db_and_folder_missing_file_ok(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    series_id, season_id, _ = _seed_tree(library, library_root)

    series_dir = library_root / series_folder_name("Naruto", 2002)
    assert series_dir.is_dir()

    # Episode file already on disk; also set a stale path that does not exist
    stale = library.list_episodes(season_id)[0]
    library.upsert_episode(
        Episode(
            id=stale.id,
            season_id=stale.season_id,
            number=stale.number,
            title=stale.title,
            status=stale.status,
            source_url=stale.source_url,
            file_path=str(tmp_path / "gone.mkv"),
        )
    )

    delete_series(
        series_id,
        library=library,
        jobs=jobs,
        worker=MagicMock(),
        disk=FsLibraryDisk(library_root),
    )

    assert library.list_series() == []
    assert not series_dir.exists()


def test_delete_episode_cascades_empty_season_and_series(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    series_id, season_id, ep_ids = _seed_tree(library, library_root, episodes=1)

    series_dir = library_root / series_folder_name("Naruto", 2002)
    season_dir = series_dir / season_folder_name(1)

    delete_episode(
        ep_ids[0],
        library=library,
        jobs=jobs,
        worker=MagicMock(),
        disk=FsLibraryDisk(library_root),
    )

    assert library.get_episode(ep_ids[0]) is None
    assert library.get_season(season_id) is None
    assert library.get_series(series_id) is None
    assert not series_dir.exists()
    assert not season_dir.exists()


def test_delete_season_cascades_empty_series(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    series_id, season_id, _ = _seed_tree(library, library_root, episodes=2)

    series_dir = library_root / series_folder_name("Naruto", 2002)
    season_dir = series_dir / season_folder_name(1)

    delete_season(
        season_id,
        library=library,
        jobs=jobs,
        worker=MagicMock(),
        disk=FsLibraryDisk(library_root),
    )

    assert library.list_episodes(season_id) == []
    assert library.get_season(season_id) is None
    assert library.get_series(series_id) is None
    assert not season_dir.exists()
    assert not series_dir.exists()


def test_delete_season_keeps_series_when_other_seasons_remain(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    series_id = "ser-1"
    library.upsert_series(Series(id=series_id, title="Show", release_year=2020))
    library.upsert_season(Season(id="sea-1", series_id=series_id, number=1))
    library.upsert_season(Season(id="sea-2", series_id=series_id, number=2))
    _episode_on_disk(
        library_root,
        library,
        series_id=series_id,
        season_id="sea-1",
        episode_id="ep-1",
        title="Show",
        year=2020,
        season_number=1,
        episode_number=1,
    )
    _episode_on_disk(
        library_root,
        library,
        series_id=series_id,
        season_id="sea-2",
        episode_id="ep-2",
        title="Show",
        year=2020,
        season_number=2,
        episode_number=1,
    )

    delete_season(
        "sea-1",
        library=library,
        jobs=jobs,
        worker=MagicMock(),
        disk=FsLibraryDisk(library_root),
    )

    assert library.get_series(series_id) is not None
    assert library.get_season("sea-2") is not None
    assert library.list_episodes("sea-2") != []


def test_missing_entities_raise(tmp_path: Path) -> None:
    library, jobs = _repos(tmp_path)
    worker = MagicMock()
    library_root = tmp_path / "library"
    kwargs = dict(
        library=library,
        jobs=jobs,
        worker=worker,
        disk=FsLibraryDisk(library_root),
    )

    with pytest.raises(SeriesNotFound):
        delete_series("missing", **kwargs)
    with pytest.raises(SeasonNotFound):
        delete_season("missing", **kwargs)
    with pytest.raises(EpisodeNotFound):
        delete_episode("missing", **kwargs)


def test_active_job_on_season_is_cancelled_then_deleted(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    series_id, season_id, _ = _seed_tree(library, library_root)
    worker = MagicMock()
    jobs.save(
        DownloadJob(
            id="job-active",
            source_url="https://fake.local/s",
            adapter_id="fake",
            status=JobStatus.RUNNING,
            series_id=series_id,
            season_id=season_id,
            total_episodes=5,
            completed_episodes=1,
        )
    )
    jobs.save(
        DownloadJob(
            id="job-done",
            source_url="https://fake.local/s2",
            adapter_id="fake",
            status=JobStatus.COMPLETED,
            series_id=series_id,
            season_id=season_id,
            total_episodes=5,
            completed_episodes=5,
        )
    )

    delete_season(
        season_id,
        library=library,
        jobs=jobs,
        worker=worker,
        disk=FsLibraryDisk(library_root),
    )

    assert jobs.get("job-active").status == JobStatus.CANCELLED
    worker.request_cancel.assert_called_once_with("job-active")
    assert jobs.get("job-done").status == JobStatus.COMPLETED
    assert library.get_season(season_id) is None


def test_active_job_on_series_delete_cancels_by_series_id(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    series_id, season_id, _ = _seed_tree(library, library_root)
    worker = MagicMock()
    jobs.save(
        DownloadJob(
            id="job-pending",
            source_url="https://fake.local/s",
            adapter_id="fake",
            status=JobStatus.PENDING,
            series_id=series_id,
            season_id=season_id,
        )
    )

    delete_series(
        series_id,
        library=library,
        jobs=jobs,
        worker=worker,
        disk=FsLibraryDisk(library_root),
    )

    assert jobs.get("job-pending").status == JobStatus.CANCELLED
    worker.request_cancel.assert_called_once_with("job-pending")


def test_delete_episode_cancels_jobs_on_same_season(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    _, season_id, ep_ids = _seed_tree(library, library_root, episodes=2)
    worker = MagicMock()
    jobs.save(
        DownloadJob(
            id="job-run",
            source_url="https://fake.local/s",
            adapter_id="fake",
            status=JobStatus.RUNNING,
            season_id=season_id,
        )
    )

    delete_episode(
        ep_ids[0],
        library=library,
        jobs=jobs,
        worker=worker,
        disk=FsLibraryDisk(library_root),
    )

    assert jobs.get("job-run").status == JobStatus.CANCELLED
    worker.request_cancel.assert_called_once_with("job-run")
    assert library.get_episode(ep_ids[1]) is not None