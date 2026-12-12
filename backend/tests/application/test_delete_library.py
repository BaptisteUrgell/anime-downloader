from __future__ import annotations

from pathlib import Path
import threading
import time
from unittest.mock import MagicMock

import pytest

from anime_downloader.application.delete_library import (
    delete_episode,
    delete_season,
    delete_series,
)
from anime_downloader.application.start_season_download import start_season_download
from anime_downloader.domain.errors import (
    DownloadCancelled,
    EpisodeNotFound,
    LibraryDeleteConflict,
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
from anime_downloader.infrastructure.adapter_registry import AdapterRegistry
from anime_downloader.infrastructure.db.session import (
    create_engine_for_path,
    make_session_factory,
    run_migrations,
)
from anime_downloader.infrastructure.http_downloader import FakeMediaDownloader
from anime_downloader.infrastructure.ids import UuidIdGenerator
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
from anime_downloader.infrastructure.worker import DownloadWorker
from tests.support.fake_season_adapter import FakeSeasonAdapter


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
    assert library.get_season(season_id) is None
    assert library.list_seasons(series_id) == []
    assert library.list_episodes(season_id) == []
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


class _StillDownloading:
    def request_cancel(self, job_id: str) -> None:
        _ = job_id

    def wait_cancelled(self, job_id: str, timeout: float = 5.0) -> bool:
        _ = job_id, timeout
        return False


@pytest.mark.parametrize("target", ["series", "season", "episode"])
def test_delete_conflicts_when_download_stays_active(
    tmp_path: Path, target: str
) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    series_id, season_id, ep_ids = _seed_tree(library, library_root)
    episode_path = build_episode_path(library_root, "Naruto", 2002, 1, 1, "mkv")
    assert episode_path.is_file()
    jobs.save(
        DownloadJob(
            id="job-active",
            source_url="https://fake.local/s",
            adapter_id="fake",
            status=JobStatus.RUNNING,
            series_id=series_id,
            season_id=season_id,
        )
    )
    worker = _StillDownloading()
    kwargs = dict(
        library=library,
        jobs=jobs,
        worker=worker,
        disk=FsLibraryDisk(library_root),
    )

    def _delete() -> None:
        if target == "series":
            delete_series(series_id, **kwargs)
        elif target == "season":
            delete_season(season_id, **kwargs)
        elif target == "episode":
            delete_episode(ep_ids[0], **kwargs)
        else:
            raise AssertionError(target)

    with pytest.raises(LibraryDeleteConflict):
        _delete()
    assert jobs.get("job-active").status == JobStatus.CANCELLED
    assert episode_path.is_file()
    assert library.get_series(series_id) is not None
    assert library.get_season(season_id) is not None
    assert library.get_episode(ep_ids[0]) is not None

    with pytest.raises(LibraryDeleteConflict):
        _delete()
    assert episode_path.is_file()
    assert library.get_series(series_id) is not None
    assert library.get_episode(ep_ids[0]) is not None


def test_delete_series_waits_for_inflight_download(tmp_path: Path) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    registry = AdapterRegistry([FakeSeasonAdapter(episode_count=1)])
    ids = UuidIdGenerator()
    entered = threading.Event()
    wrote_late = threading.Event()

    class _LateWriteDownloader:
        def __init__(self) -> None:
            self._gate_open = True

        def download(
            self,
            media,
            destination,
            *,
            on_progress=None,
            should_abort=None,
        ):
            if self._gate_open:
                self._gate_open = False
                entered.set()
                deadline = time.monotonic() + 5
                while not (should_abort and should_abort()):
                    if time.monotonic() >= deadline:
                        raise TimeoutError("cancel was not signaled")
                    time.sleep(0.01)
                time.sleep(0.25)
                path = Path(destination)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"late-write")
                wrote_late.set()
                raise DownloadCancelled()
            return FakeMediaDownloader(payload=b"second").download(
                media,
                destination,
                on_progress=on_progress,
                should_abort=should_abort,
            )

    job = start_season_download(
        url="https://fake.local/season/gated-show/1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )
    assert job.series_id is not None
    assert job.season_id is not None
    series_id = job.series_id
    season_id = job.season_id
    worker = DownloadWorker(
        jobs=jobs,
        library=library,
        registry=registry,
        downloader=_LateWriteDownloader(),
        library_root=library_root,
        sleep=lambda _: None,
    )
    worker.start_background()
    try:
        worker.enqueue(job.id)
        assert entered.wait(timeout=5)
        assert worker._thread is not None and worker._thread.is_alive()

        delete_series(
            series_id,
            library=library,
            jobs=jobs,
            worker=worker,
            disk=FsLibraryDisk(library_root),
        )

        assert wrote_late.is_set()
        assert worker.wait_idle(timeout=2)
        assert library.get_series(series_id) is None
        assert library.list_seasons(series_id) == []
        assert library.list_episodes(season_id) == []
        series_dir = library_root / series_folder_name("gated-show", 2020)
        assert not series_dir.exists()
        assert worker._thread is not None and worker._thread.is_alive()

        job2 = start_season_download(
            url="https://fake.local/season/other-show/1",
            registry=registry,
            jobs=jobs,
            library=library,
            ids=ids,
        )
        worker.enqueue(job2.id)
        assert worker.wait_idle(timeout=5)
        saved = jobs.get(job2.id)
        assert saved is not None
        assert saved.status == JobStatus.COMPLETED
        assert library.get_series(series_id) is None
        assert library.list_episodes(season_id) == []
        assert not series_dir.exists()
        assert job2.series_id is not None
        assert library.get_series(job2.series_id) is not None
        assert worker._thread is not None and worker._thread.is_alive()
    finally:
        worker.stop()


def test_delete_series_with_cancelled_job_queued_behind_running_job(
    tmp_path: Path,
) -> None:
    library_root = tmp_path / "library"
    library, jobs = _repos(tmp_path)
    registry = AdapterRegistry([FakeSeasonAdapter(episode_count=1)])
    ids = UuidIdGenerator()
    job_a_entered = threading.Event()
    job_a_release = threading.Event()

    class _GateDownloader:
        def download(
            self,
            media,
            destination,
            *,
            on_progress=None,
            should_abort=None,
        ):
            _ = media, on_progress
            job_a_entered.set()
            assert job_a_release.wait(timeout=5.0)
            if should_abort and should_abort():
                raise DownloadCancelled()
            path = Path(destination)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"ok")
            return str(path)

    job_a = start_season_download(
        url="https://fake.local/season/psyren/1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )
    job_b = start_season_download(
        url="https://fake.local/season/fool-night/1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )
    assert job_a.series_id is not None
    assert job_b.series_id is not None
    series_b_id = job_b.series_id

    worker = DownloadWorker(
        jobs=jobs,
        library=library,
        registry=registry,
        downloader=_GateDownloader(),
        library_root=library_root,
        sleep=lambda _: None,
    )
    worker.start_background()
    try:
        worker.enqueue(job_a.id)
        worker.enqueue(job_b.id)
        assert job_a_entered.wait(timeout=5.0)

        stored_b = jobs.get(job_b.id)
        assert stored_b is not None
        stored_b.status = JobStatus.CANCELLED
        stored_b.dismissed_at = "2026-12-12T00:00:00+00:00"
        jobs.save(stored_b)
        worker.request_cancel(job_b.id)

        delete_series(
            series_b_id,
            library=library,
            jobs=jobs,
            worker=worker,
            disk=FsLibraryDisk(library_root),
        )

        assert library.get_series(series_b_id) is None
        assert jobs.get(job_b.id) is not None
        assert jobs.get(job_b.id).status == JobStatus.CANCELLED

        job_a_release.set()
        assert worker.wait_idle(timeout=5.0)
        assert jobs.get(job_a.id) is not None
        assert jobs.get(job_a.id).status == JobStatus.COMPLETED
    finally:
        worker.stop()