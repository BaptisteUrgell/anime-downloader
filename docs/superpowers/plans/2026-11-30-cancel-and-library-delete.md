# Cancel Download & Library Delete Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Hard-cancel in-progress download jobs and delete series/season/episode from DB + on-disk library (idempotent disk, cascade empty parents, auto-cancel overlapping active jobs), with matching Jobs/Library UI.

**Architecture:** Persist `JobStatus.CANCELLED` immediately from `cancel_job`, signal `DownloadWorker.request_cancel` (cancel set + abort event). Extend `MediaDownloader.download` with `should_abort`. Library deletes live in `delete_library` use cases that cancel overlapping jobs, remove files via path helpers, then DB + cascade. Frontend: Arrêter on active jobs; collapsible seasons + trash actions.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy, yt-dlp, pytest, React/TypeScript, TanStack Query, Hey API OpenAPI client

## Global Constraints

- Spec: `docs/superpowers/specs/2026-11-30-cancel-and-library-delete-design.md`
- Branch: `feat/cancel-and-library-delete` (never commit on `main`)
- Cancel: keep completed episodes; unfinished stay `pending`; hard-abort current download; clean partials
- Delete: DB 404 if missing; disk missing = OK; cascade empty season/series; active overlap → cancel then delete
- No job hard-delete; dismiss soft-delete unchanged; `cancelled` is dismissable
- No undo / bulk multi-select / multi-worker
- French UI copy; keep existing visual patterns
- All commits on `feat/cancel-and-library-delete`

---

## File structure

| File | Responsibility |
|------|----------------|
| `backend/src/anime_downloader/domain/model.py` | `JobStatus.CANCELLED` |
| `backend/src/anime_downloader/domain/errors.py` | `JobCannotBeCancelled`, `EpisodeNotFound`, `DownloadCancelled` |
| `backend/src/anime_downloader/domain/ports.py` | `should_abort` on `MediaDownloader`; `get_series`/`get_season`/`delete_episode` on library; `JobCanceller` optional via worker only |
| `backend/src/anime_downloader/infrastructure/http_downloader.py` | Abort check in HTTP loop; Fake abort |
| `backend/src/anime_downloader/infrastructure/yt_dlp_downloader.py` | Abort via progress hook |
| `backend/src/anime_downloader/api/deps.py` | Forward `should_abort` in `DefaultMediaDownloader` |
| `backend/src/anime_downloader/application/cancel_job.py` | Cancel use case |
| `backend/src/anime_downloader/infrastructure/worker.py` | `request_cancel`, abort wiring, respect cancel in loop |
| `backend/src/anime_downloader/api/routes_jobs.py` | `POST /{id}/cancel` |
| `backend/src/anime_downloader/api/main.py` | Map `JobCannotBeCancelled` → 409; `EpisodeNotFound` → 404 |
| `backend/src/anime_downloader/infrastructure/library_fs.py` | Best-effort unlink / rmtree helpers |
| `backend/src/anime_downloader/infrastructure/persistence/library_repository.py` | `get_series`, `get_season`, `delete_episode` |
| `backend/src/anime_downloader/application/delete_library.py` | delete series/season/episode + cascade + cancel |
| `backend/src/anime_downloader/api/routes_library.py` | Three DELETE endpoints |
| `frontend/` OpenAPI client + `JobsPanel.tsx` + `LibraryPanel.tsx` | UI wiring |

---

### Task 1: Domain status + errors

**Files:**
- Modify: `backend/src/anime_downloader/domain/model.py`
- Modify: `backend/src/anime_downloader/domain/errors.py`
- Test: `backend/tests/domain/test_model.py` (append if exists; else create cancel-focused asserts in a small new test file `backend/tests/domain/test_job_status_cancelled.py`)

**Interfaces:**
- Produces: `JobStatus.CANCELLED = "cancelled"`
- Produces: `class JobCannotBeCancelled(DomainError)`
- Produces: `class SeriesNotFound(DomainError)`
- Produces: `class EpisodeNotFound(DomainError)`
- Produces: `class DownloadCancelled(Exception)` (not a `DomainError` — worker-only)

- [ ] **Step 1: Write the failing test**

Create `backend/tests/domain/test_job_status_cancelled.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/domain/test_job_status_cancelled.py -v`  
Expected: FAIL (`CANCELLED` / errors missing)

- [ ] **Step 3: Minimal implementation**

In `model.py`, add to `JobStatus`:

```python
CANCELLED = "cancelled"
```

In `errors.py`, append:

```python
class JobCannotBeCancelled(DomainError):
    pass


class SeriesNotFound(DomainError):
    pass


class EpisodeNotFound(DomainError):
    pass


class DownloadCancelled(Exception):
    """Raised when a media download is aborted by user cancel."""
```

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/domain/test_job_status_cancelled.py -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/domain/model.py \
  backend/src/anime_downloader/domain/errors.py \
  backend/tests/domain/test_job_status_cancelled.py
git commit -m "$(cat <<'EOF'
Add cancelled job status and cancel/delete domain errors.

EOF
)"
```

---

### Task 2: MediaDownloader abort hook

**Files:**
- Modify: `backend/src/anime_downloader/domain/ports.py`
- Modify: `backend/src/anime_downloader/infrastructure/http_downloader.py`
- Modify: `backend/src/anime_downloader/infrastructure/yt_dlp_downloader.py`
- Modify: `backend/src/anime_downloader/api/deps.py` (`DefaultMediaDownloader`)
- Test: `backend/tests/infrastructure/test_download_abort.py` (new)
- Modify: `backend/tests/infrastructure/test_yt_dlp_downloader.py` (update call sites if signatures break)
- Modify: any test doubles that implement `download` (API gated downloaders, worker tests) to accept `should_abort=None`

**Interfaces:**
- Consumes: `DownloadCancelled` from `domain.errors`
- Produces updated signature:

```python
AbortCheck = Callable[[], bool]

class MediaDownloader(Protocol):
    def download(
        self,
        media: MediaLocator,
        destination: str,
        *,
        on_progress: ProgressCallback | None = None,
        should_abort: AbortCheck | None = None,
    ) -> str: ...
```

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/infrastructure/test_download_abort.py`:

```python
from __future__ import annotations

from pathlib import Path

import pytest

from anime_downloader.domain.errors import DownloadCancelled
from anime_downloader.domain.model import MediaLocator
from anime_downloader.infrastructure.http_downloader import (
    FakeMediaDownloader,
    HttpMediaDownloader,
)


def test_fake_downloader_respects_should_abort(tmp_path: Path) -> None:
    dest = tmp_path / "ep.mp4"
    with pytest.raises(DownloadCancelled):
        FakeMediaDownloader().download(
            MediaLocator(url="https://example/x"),
            str(dest),
            should_abort=lambda: True,
        )
    assert not dest.exists()


def test_http_downloader_aborts_between_chunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "ep.mp4"
    chunks = [b"aaa", b"bbb", b"ccc"]

    class FakeResp:
        headers = {"Content-Length": str(sum(len(c) for c in chunks))}

        def read(self, n: int = -1) -> bytes:
            if chunks:
                return chunks.pop(0)
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

    monkeypatch.setattr(
        "anime_downloader.infrastructure.http_downloader.urlopen",
        lambda *a, **k: FakeResp(),
    )
    calls = {"n": 0}

    def should_abort() -> bool:
        calls["n"] += 1
        return calls["n"] >= 2

    with pytest.raises(DownloadCancelled):
        HttpMediaDownloader().download(
            MediaLocator(url="https://example/video.mp4"),
            str(dest),
            should_abort=should_abort,
        )
    assert not dest.exists()
    assert not dest.with_name(f".{dest.name}.part").exists()
```

Add yt-dlp abort test in the same file (or `test_yt_dlp_downloader.py`):

```python
def test_ytdlp_downloader_aborts_from_progress_hook(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from anime_downloader.infrastructure.yt_dlp_downloader import YtDlpMediaDownloader

    class FakeYDL:
        def __init__(self, options: dict) -> None:
            self.options = options

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def download(self, urls: list[str]) -> None:
            hooks = self.options.get("progress_hooks") or []
            for hook in hooks:
                hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 100})
            raise AssertionError("should have aborted via hook")

    monkeypatch.setattr(
        "anime_downloader.infrastructure.yt_dlp_downloader.yt_dlp.YoutubeDL",
        FakeYDL,
    )
    dest = tmp_path / "out.mp4"
    with pytest.raises(DownloadCancelled):
        YtDlpMediaDownloader().download(
            MediaLocator(url="https://cdn.example/ep.m3u8"),
            str(dest),
            should_abort=lambda: True,
        )
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && uv run pytest tests/infrastructure/test_download_abort.py -v`  
Expected: FAIL (unexpected keyword `should_abort` or no abort)

- [ ] **Step 3: Implement abort support**

1. Update `ports.py` with `AbortCheck` and `should_abort` parameter.
2. `FakeMediaDownloader.download`: if `should_abort and should_abort(): raise DownloadCancelled()` before write.
3. `HttpMediaDownloader.download`: in the read loop, before/after each chunk, if abort → unlink `.part`, raise `DownloadCancelled`.
4. `YtDlpMediaDownloader.download`: wrap/combine progress hooks so when `should_abort()` is true, raise `DownloadCancelled`; on that exception, clean temp globs like `DownloadError` path, re-raise.
5. `DefaultMediaDownloader.download`: accept and forward `should_abort` to http/ytdlp.
6. Update all test/local `download` methods that break Protocol (GatedDownloader in API tests, worker fakes) to `*, on_progress=None, should_abort=None`.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/infrastructure/test_download_abort.py tests/infrastructure/test_yt_dlp_downloader.py tests/infrastructure/test_download_progress.py -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/domain/ports.py \
  backend/src/anime_downloader/infrastructure/http_downloader.py \
  backend/src/anime_downloader/infrastructure/yt_dlp_downloader.py \
  backend/src/anime_downloader/api/deps.py \
  backend/tests/infrastructure/test_download_abort.py \
  backend/tests
git commit -m "$(cat <<'EOF'
Add should_abort support to media downloaders.

EOF
)"
```

---

### Task 3: `cancel_job` use case + worker `request_cancel`

**Files:**
- Create: `backend/src/anime_downloader/application/cancel_job.py`
- Modify: `backend/src/anime_downloader/infrastructure/worker.py` (add `request_cancel` + abort event map; early-exit on cancelled status at start of `_process_job`)
- Test: `backend/tests/application/test_cancel_job.py`

**Interfaces:**
- Produces:

```python
def cancel_job(
    job_id: str,
    jobs: JobRepository,
    worker: DownloadWorker,
) -> DownloadJob: ...
```

- `DownloadWorker.request_cancel(self, job_id: str) -> None` — adds id to cancel set; sets abort `Event` if one exists for that job
- Rules: 404 → `JobNotFound`; `completed`/`failed` → `JobCannotBeCancelled`; already `cancelled` → return as-is; `pending`/`running` → save `CANCELLED`, call `worker.request_cancel`

- [ ] **Step 1: Write the failing tests**

Create `backend/tests/application/test_cancel_job.py` (mirror dismiss_job tmp DB helpers):

```python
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
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && uv run pytest tests/application/test_cancel_job.py -v`  
Expected: FAIL (module missing)

- [ ] **Step 3: Implement `cancel_job` + `request_cancel` stub**

`cancel_job.py`:

```python
from __future__ import annotations

from anime_downloader.domain.errors import JobCannotBeCancelled, JobNotFound
from anime_downloader.domain.model import DownloadJob, JobStatus
from anime_downloader.domain.ports import JobRepository
from anime_downloader.infrastructure.worker import DownloadWorker

_TERMINAL_NO_CANCEL = {JobStatus.COMPLETED, JobStatus.FAILED}


def cancel_job(
    job_id: str, jobs: JobRepository, worker: DownloadWorker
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
```

In `DownloadWorker.__init__`, add:

```python
self._cancelled_ids: set[str] = set()
self._abort_events: dict[str, threading.Event] = {}
```

Add methods:

```python
def request_cancel(self, job_id: str) -> None:
    with self._lock:
        self._cancelled_ids.add(job_id)
        event = self._abort_events.get(job_id)
    if event is not None:
        event.set()

def _is_cancelled(self, job_id: str) -> bool:
    with self._lock:
        return job_id in self._cancelled_ids
```

At start of `_process_job`, after `jobs.get`:

```python
if job is None or job.status in {
    JobStatus.COMPLETED,
    JobStatus.FAILED,
    JobStatus.CANCELLED,
}:
    return
```

(Full mid-download abort wiring is Task 4.)

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/application/test_cancel_job.py -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/application/cancel_job.py \
  backend/src/anime_downloader/infrastructure/worker.py \
  backend/tests/application/test_cancel_job.py
git commit -m "$(cat <<'EOF'
Add cancel_job use case and worker request_cancel.

EOF
)"
```

---

### Task 4: Worker hard-cancel during download loop

**Files:**
- Modify: `backend/src/anime_downloader/infrastructure/worker.py`
- Test: `backend/tests/infrastructure/test_worker.py` (append cancel scenarios)

**Interfaces:**
- Consumes: `DownloadCancelled`, `should_abort`, `request_cancel` / `_is_cancelled`
- Behavior:
  - Before each episode: if cancelled → break; leave job `cancelled`; do not mark failed
  - For each download: create/clear `threading.Event` in `_abort_events[job_id]`; pass `should_abort=event.is_set`
  - On `DownloadCancelled`: reset episode to `PENDING`, clear paths/errors, best-effort delete destination partials; keep job `CANCELLED`; break loop
  - Never overwrite final status to COMPLETED/FAILED/RUNNING if cancelled
  - Clear abort event / cancel id bookkeeping in `finally` of job processing as appropriate (keep cancelled id until process ends is fine)

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/infrastructure/test_worker.py` (uses existing `env` fixture). Add `import threading` and `import time` at top if missing:

```python
def test_worker_cancel_stops_further_episodes_and_keeps_completed(env) -> None:
    jobs, library, library_root = env
    registry = AdapterRegistry([FakeSeasonAdapter(episode_count=3)])
    ids = UuidIdGenerator()
    started_ep2 = threading.Event()
    release_ep2 = threading.Event()

    class GatedDownloader:
        def download(self, media, destination, *, on_progress=None, should_abort=None):
            # episode number inferred from destination filename ...E02...
            if "E02" in Path(destination).name:
                started_ep2.set()
                release_ep2.wait(timeout=5.0)
                if should_abort and should_abort():
                    from anime_downloader.domain.errors import DownloadCancelled
                    raise DownloadCancelled()
            return FakeMediaDownloader(payload=b"ok").download(
                media, destination, on_progress=on_progress, should_abort=should_abort
            )

    job = start_season_download(
        url="https://fake.local/season/fake-show/1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )
    worker = DownloadWorker(
        jobs=jobs,
        library=library,
        registry=registry,
        downloader=GatedDownloader(),
        library_root=library_root,
        sleep=lambda _: None,
    )
    worker.start_background()
    try:
        worker.enqueue(job.id)
        assert started_ep2.wait(timeout=5.0)
        worker.request_cancel(job.id)
        # also persist cancelled as cancel_job would
        stored = jobs.get(job.id)
        assert stored is not None
        stored.status = JobStatus.CANCELLED
        jobs.save(stored)
        release_ep2.set()
        assert worker.wait_idle(timeout=5.0)
    finally:
        worker.stop()

    saved = jobs.get(job.id)
    assert saved is not None
    assert saved.status == JobStatus.CANCELLED
    assert job.season_id is not None
    episodes = {ep.number: ep for ep in library.list_episodes(job.season_id)}
    assert episodes[1].status == EpisodeStatus.COMPLETED
    assert episodes[1].file_path is not None
    assert Path(episodes[1].file_path).is_file()
    assert episodes[2].status == EpisodeStatus.PENDING
    assert episodes[2].file_path is None
    assert episodes[3].status == EpisodeStatus.PENDING
```

```python
def test_worker_cancel_aborts_first_episode_leaves_pending(env) -> None:
    jobs, library, library_root = env
    registry = AdapterRegistry([FakeSeasonAdapter(episode_count=1)])
    ids = UuidIdGenerator()
    entered = threading.Event()
    release = threading.Event()

    class SlowAbortDownloader:
        def download(self, media, destination, *, on_progress=None, should_abort=None):
            Path(destination).parent.mkdir(parents=True, exist_ok=True)
            part = Path(destination).with_suffix(Path(destination).suffix + ".part")
            part.write_bytes(b"partial")
            entered.set()
            release.wait(timeout=5.0)
            if should_abort and should_abort():
                part.unlink(missing_ok=True)
                from anime_downloader.domain.errors import DownloadCancelled
                raise DownloadCancelled()
            return FakeMediaDownloader().download(
                media, destination, on_progress=on_progress, should_abort=should_abort
            )

    job = start_season_download(
        url="https://fake.local/season/fake-show/1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )
    worker = DownloadWorker(
        jobs=jobs,
        library=library,
        registry=registry,
        downloader=SlowAbortDownloader(),
        library_root=library_root,
        sleep=lambda _: None,
    )
    worker.start_background()
    try:
        worker.enqueue(job.id)
        assert entered.wait(timeout=5.0)
        stored = jobs.get(job.id)
        assert stored is not None
        stored.status = JobStatus.CANCELLED
        jobs.save(stored)
        worker.request_cancel(job.id)
        release.set()
        assert worker.wait_idle(timeout=5.0)
    finally:
        worker.stop()

    assert jobs.get(job.id).status == JobStatus.CANCELLED
    ep = library.list_episodes(job.season_id)[0]
    assert ep.status == EpisodeStatus.PENDING
    assert ep.file_path is None
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/infrastructure/test_worker.py -k cancel -v`  
Expected: FAIL

- [ ] **Step 3: Wire abort in `_download_episode_with_retries` and loop**

Key changes inside worker:

```python
# in _process_job episode loop, before downloading:
if self._is_cancelled(job.id):
    break

# around download call:
abort_event = threading.Event()
with self._lock:
    self._abort_events[job_id] = abort_event
try:
    written_path = self._downloader.download(
        media,
        str(destination),
        on_progress=on_progress,
        should_abort=abort_event.is_set,
    )
except DownloadCancelled:
    # reset episode to PENDING, cleanup destination, return a sentinel
    ...
finally:
    with self._lock:
        self._abort_events.pop(job_id, None)
```

After loop, if `_is_cancelled(job.id)` or DB status is cancelled, save job as `CANCELLED` (preserve counts) and return — do not compute completed/failed final status.

Also update `_process_job` initial transition to RUNNING: if already cancelled before save, return immediately.

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/infrastructure/test_worker.py -v`  
Expected: PASS (full file)

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/infrastructure/worker.py \
  backend/tests/infrastructure/test_worker.py
git commit -m "$(cat <<'EOF'
Hard-cancel in-flight downloads in the worker loop.

EOF
)"
```

---

### Task 5: Cancel HTTP API + dismiss UI eligibility

**Files:**
- Modify: `backend/src/anime_downloader/api/routes_jobs.py`
- Modify: `backend/src/anime_downloader/api/main.py` (map `JobCannotBeCancelled` → 409)
- Modify: `backend/tests/api/test_jobs_api.py`
- Modify: `backend/tests/application/test_dismiss_job.py` (optional assert dismiss cancelled works — already allowed by `_ACTIVE`)

**Interfaces:**
- `POST /api/jobs/{id}/cancel` → `JobResponse`, operation_id `cancelJob`
- 404 / 409 as spec

- [ ] **Step 1: Write the failing API test**

```python
def test_cancel_job_endpoint(tmp_path: Path) -> None:
    release = threading.Event()

    class GatedDownloader:
        def download(self, media, destination, *, on_progress=None, should_abort=None):
            release.wait(timeout=5.0)
            if should_abort and should_abort():
                from anime_downloader.domain.errors import DownloadCancelled
                raise DownloadCancelled()
            return FakeMediaDownloader().download(media, destination)

    app = _app_with_fake_season(tmp_path, downloader=GatedDownloader())
    with TestClient(app) as client:
        created = client.post(
            "/api/jobs", json={"url": "https://fake.local/season/fake-show/1"}
        )
        job_id = created.json()["id"]
        _poll_until(lambda: client.get(f"/api/jobs/{job_id}").json()["status"] == "running")
        resp = client.post(f"/api/jobs/{job_id}/cancel")
        assert resp.status_code == 200
        assert resp.json()["status"] == "cancelled"
        release.set()
        # still cancelled after worker finishes cleanup
        _poll_until(lambda: client.get(f"/api/jobs/{job_id}").json()["status"] == "cancelled")


def test_cancel_completed_conflict(tmp_path: Path) -> None:
    # create + wait complete, then cancel → 409
    ...


def test_dismiss_cancelled_job(tmp_path: Path) -> None:
    # cancel then dismiss → 200, job hidden from list
    ...
```

Update OpenAPI route-presence test list in `test_jobs_api.py` if it asserts path set.

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/api/test_jobs_api.py -k cancel -v`  
Expected: FAIL (404 route)

- [ ] **Step 3: Add route + error mapping**

In `routes_jobs.py`:

```python
@router.post(
    "/{id}/cancel",
    response_model=JobResponse,
    operation_id="cancelJob",
    responses={404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}},
)
def cancel_job_endpoint(
    id: str,
    jobs: Annotated[JobRepository, Depends(get_job_repository)],
    worker: Annotated[DownloadWorker, Depends(get_worker)],
) -> JobResponse:
    job = cancel_job(id, jobs, worker)
    return _job_response(job, worker)
```

In `main.py` `_status_for_domain_error`:

```python
if isinstance(exc, (NoFailedEpisodes, JobCannotBeDismissed, JobCannotBeCancelled)):
    return status.HTTP_409_CONFLICT
if isinstance(exc, (JobNotFound, SeasonNotFound, SeriesNotFound, EpisodeNotFound)):
    return status.HTTP_404_NOT_FOUND
```

Import the new error types (`JobCannotBeCancelled`, `SeriesNotFound`, `EpisodeNotFound`).

- [ ] **Step 4: Run API tests**

Run: `cd backend && uv run pytest tests/api/test_jobs_api.py -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/api/routes_jobs.py \
  backend/src/anime_downloader/api/main.py \
  backend/tests/api/test_jobs_api.py
git commit -m "$(cat <<'EOF'
Expose POST /api/jobs/{id}/cancel.

EOF
)"
```

---

### Task 6: Library repo getters + `delete_episode` + filesystem helpers

**Files:**
- Modify: `backend/src/anime_downloader/domain/ports.py`
- Modify: `backend/src/anime_downloader/infrastructure/persistence/library_repository.py`
- Create: `backend/src/anime_downloader/infrastructure/library_fs.py`
- Test: `backend/tests/infrastructure/test_sqlalchemy_repos.py` (append)
- Test: `backend/tests/infrastructure/test_library_fs.py` (new)

**Interfaces:**
- Produces on `LibraryRepository`:

```python
def get_series(self, series_id: str) -> Series | None: ...
def get_season(self, season_id: str) -> Season | None: ...
def delete_episode(self, episode_id: str) -> None: ...
```

- Produces FS helpers:

```python
def unlink_if_exists(path: Path) -> None: ...
def rmtree_if_exists(path: Path) -> None: ...
def remove_empty_parents(path: Path, stop_at: Path) -> None: ...
```

- [ ] **Step 1: Write failing tests**

```python
# test_sqlalchemy_repos.py
def test_get_series_season_and_delete_episode(session_factory) -> None:
    repo = SqlAlchemyLibraryRepository(session_factory)
    repo.upsert_series(Series(id="s1", title="Show", release_year=2020))
    repo.upsert_season(Season(id="sea1", series_id="s1", number=1))
    repo.upsert_episode(
        Episode(
            id="e1",
            season_id="sea1",
            number=1,
            title=None,
            status=EpisodeStatus.COMPLETED,
            source_url="https://x/1",
            file_path="/tmp/a.mp4",
        )
    )
    assert repo.get_series("s1").title == "Show"
    assert repo.get_season("sea1").number == 1
    repo.delete_episode("e1")
    assert repo.list_episodes("sea1") == []
    repo.delete_episode("missing")  # no error


# test_library_fs.py
def test_unlink_and_rmtree_idempotent(tmp_path: Path) -> None:
    f = tmp_path / "a.mp4"
    f.write_text("x")
    unlink_if_exists(f)
    unlink_if_exists(f)  # idempotent
    d = tmp_path / "Show (2020)" / "Season 01"
    d.mkdir(parents=True)
    (d / "ep.mp4").write_text("x")
    rmtree_if_exists(tmp_path / "Show (2020)")
    rmtree_if_exists(tmp_path / "Show (2020)")
    assert not (tmp_path / "Show (2020)").exists()
```

- [ ] **Step 2: Run to verify fail**

Run: `cd backend && uv run pytest tests/infrastructure/test_library_fs.py tests/infrastructure/test_sqlalchemy_repos.py -k "delete_episode or get_series or unlink" -v`  
Expected: FAIL

- [ ] **Step 3: Implement**

Implement getters/`delete_episode` (delete row if present). Implement `library_fs.py` with `missing_ok` / exist checks; `remove_empty_parents` walks up until `stop_at` (library root), removing empty dirs only.

- [ ] **Step 4: Pass tests**

Run same pytest command → PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/domain/ports.py \
  backend/src/anime_downloader/infrastructure/persistence/library_repository.py \
  backend/src/anime_downloader/infrastructure/library_fs.py \
  backend/tests/infrastructure/test_library_fs.py \
  backend/tests/infrastructure/test_sqlalchemy_repos.py
git commit -m "$(cat <<'EOF'
Add library getters, delete_episode, and idempotent FS helpers.

EOF
)"
```

---

### Task 7: `delete_library` use cases

**Files:**
- Create: `backend/src/anime_downloader/application/delete_library.py`
- Test: `backend/tests/application/test_delete_library.py`

**Interfaces:**

```python
def delete_series(
    series_id: str,
    *,
    library: LibraryRepository,
    jobs: JobRepository,
    worker: DownloadWorker,
    library_root: Path,
) -> None: ...

def delete_season(... season_id ...) -> None: ...
def delete_episode(... episode_id ...) -> None: ...
```

Behavior (exact order):
1. Load entity; missing series → `SeriesNotFound`; missing season → `SeasonNotFound`; missing episode → `EpisodeNotFound`
2. Find active jobs (`pending`/`running`) overlapping per spec; `cancel_job` each
3. Delete disk (episode `file_path` and/or season/series directory via `library_paths.series_folder_name` / `season_folder_name`)
4. DB delete
5. Cascade: if season empty → delete season dir + DB season; if series empty → delete series dir + DB series

- [ ] **Step 1: Write failing tests** covering:
  - delete series removes DB + folder; missing file OK
  - delete episode cascades empty season+series
  - delete season cascades empty series
  - missing entity raises
  - active job on season is cancelled then deleted (mock worker / real repos)

Use tmp_path library root, real SQLAlchemy repos, `MagicMock` worker with `request_cancel`, and call real `cancel_job` or inject.

- [ ] **Step 2: Run fail**

Run: `cd backend && uv run pytest tests/application/test_delete_library.py -v`  
Expected: FAIL

- [ ] **Step 3: Implement `delete_library.py`**

Keep helpers private: `_cancel_active_jobs(...)`, `_series_dir(...)`, `_season_dir(...)`.

- [ ] **Step 4: Pass tests**

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/application/delete_library.py \
  backend/src/anime_downloader/domain/errors.py \
  backend/tests/application/test_delete_library.py \
  backend/src/anime_downloader/api/main.py
git commit -m "$(cat <<'EOF'
Add library delete use cases with cancel and cascade.

EOF
)"
```

---

### Task 8: Library DELETE HTTP API

**Files:**
- Modify: `backend/src/anime_downloader/api/routes_library.py`
- Modify: `backend/src/anime_downloader/api/deps.py` if need `library_root` / worker / jobs deps
- Create or modify: `backend/tests/api/test_library_api.py`

**Interfaces:**
- `DELETE /api/library/series/{id}` operation_id `deleteSeries` → 204
- `DELETE /api/library/seasons/{id}` operation_id `deleteSeason` → 204
- `DELETE /api/library/episodes/{id}` operation_id `deleteEpisode` → 204

- [ ] **Step 1: Failing API tests** — create series via job complete or direct repo through app container; DELETE; assert 204 + empty library; second DELETE → 404; disk gone.

- [ ] **Step 2: Run fail**

- [ ] **Step 3: Wire routes** with `Response(status_code=204)`, deps for library/jobs/worker/library_root from container (`request.app.state.container` pattern already used in deps).

- [ ] **Step 4: Pass + run full backend suite**

Run: `cd backend && uv run pytest -v`  
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/api/routes_library.py \
  backend/src/anime_downloader/api/deps.py \
  backend/tests/api/test_library_api.py
git commit -m "$(cat <<'EOF'
Expose library DELETE endpoints for series, season, episode.

EOF
)"
```

---

### Task 9: Regenerate OpenAPI client

**Files:**
- Modify: `frontend/openapi.json`
- Modify: generated `frontend/src/api/client/**` (Hey API output)

- [ ] **Step 1: Export + generate**

Run:

```bash
task api:sync
```

Expected: `openapi.json` contains `cancelJob`, `deleteSeries`, `deleteSeason`, `deleteEpisode`; TS client exports matching mutations.

- [ ] **Step 2: Sanity check**

```bash
rg -n "cancelJob|deleteSeries|deleteSeason|deleteEpisode" frontend/openapi.json frontend/src/api/client
```

Expected: matches present

- [ ] **Step 3: Commit**

```bash
git add frontend/openapi.json frontend/src/api/client
git commit -m "$(cat <<'EOF'
Regenerate OpenAPI client for cancel and library delete.

EOF
)"
```

---

### Task 10: Frontend Jobs panel — cancel

**Files:**
- Modify: `frontend/src/components/JobsPanel.tsx`

**Interfaces:**
- Consumes: `cancelJobMutation` from generated TanStack helpers
- UI: Arrêter on `pending`/`running`; badge Annulé; dismiss includes `cancelled`

- [ ] **Step 1: Update status handling**

Extend `jobStatusBadge` / `canDismissJob`:

```typescript
case 'cancelled':
  return { kind: 'failed', label: 'Annulé' }; // or a neutral kind if StatusBadge allows; prefer distinct label
```

If `StatusBadgeKind` has no dedicated kind, reuse a sensible existing kind with label `Annulé` (do not invent new design tokens).

`canDismissJob`: true for `completed` | `failed` | `cancelled`.

Add `canCancelJob(status)` true for `pending` | `running`.

- [ ] **Step 2: Wire mutation**

```typescript
const cancelMutation = useMutation({
  ...cancelJobMutation(),
  onSuccess: async () => {
    await queryClient.invalidateQueries({ queryKey: listJobsQueryKey() });
    await queryClient.invalidateQueries({ queryKey: listLibraryQueryKey() });
  },
  onError: (error) => { setDismissError(/* FR cancel errors */); },
});
```

Render Arrêter button when `canCancelJob(job.status)` (Square/Stop icon from lucide).

- [ ] **Step 3: Typecheck**

Run: `cd frontend && npx tsc -b --pretty false`  
Expected: no errors

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/JobsPanel.tsx
git commit -m "$(cat <<'EOF'
Add cancel control and cancelled badge to jobs UI.

EOF
)"
```

---

### Task 11: Frontend Library panel — collapsible seasons + delete

**Files:**
- Modify: `frontend/src/components/LibraryPanel.tsx`

**Interfaces:**
- Consumes: `deleteSeriesMutation`, `deleteSeasonMutation`, `deleteEpisodeMutation`
- Collapsible seasons with local state; default first season open when series opens
- Trash buttons + `confirm(...)` before mutate
- Invalidate library + jobs on success

- [ ] **Step 1: Season collapse state**

Track `openSeasonIds: Record<string, boolean>`. When toggling a series open, if no season keys yet for that series, set first season id to open.

Season header becomes a button (chevron) like series row.

- [ ] **Step 2: Delete actions**

Add Trash2 icon buttons with `e.stopPropagation()` on series/season headers and episode rows. Confirm strings:

- series: `Supprimer la série « {title} » ?`
- season: `Supprimer la saison {label} ?`
- episode: `Supprimer l'épisode {n} ?`

On confirm, call the matching mutation; show error strip on failure.

- [ ] **Step 3: Typecheck**

Run: `cd frontend && npx tsc -b --pretty false`  
Expected: no errors

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/LibraryPanel.tsx
git commit -m "$(cat <<'EOF'
Add collapsible seasons and library delete actions.

EOF
)"
```

---

### Task 12: Final verification

- [ ] **Step 1: Backend full suite**

Run: `cd backend && uv run pytest -v`  
Expected: PASS

- [ ] **Step 2: Frontend typecheck**

Run: `cd frontend && npx tsc -b --pretty false`  
Expected: PASS

- [ ] **Step 3: Spec checklist smoke (manual if stack up)**
  - Cancel running job → Annulé; completed eps kept
  - Delete episode / season / series with missing file → no error
  - Delete while downloading → cancels then removes

- [ ] **Step 4: Commit any leftover fixes** (only if needed), keep branch clean

---

## Self-review (author)

1. **Spec coverage:** Cancel hard + status + API + UI; delete 3 levels + disk idempotent + cascade + auto-cancel; collapsible seasons; OpenAPI regen; dismiss cancelled — all mapped to tasks 1–11 (+ verification 12).
2. **Placeholders:** Removed vague worker test stubs; Task 4 now has concrete `env`-based tests.
3. **Types:** `should_abort: AbortCheck | None`, `JobStatus.CANCELLED`, `SeriesNotFound`/`EpisodeNotFound`, `cancel_job` / `request_cancel`, `delete_*` names consistent across tasks.
