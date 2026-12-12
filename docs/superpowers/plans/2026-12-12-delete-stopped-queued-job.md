# Delete Blocked by Cancelled Queued Job — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Allow library delete while a related job is already `cancelled` but still waiting in the worker queue behind another active download, by releasing queued-only ids from worker bookkeeping on cancel.

**Architecture:** Track `_processing_job_id` in `DownloadWorker`; extend `request_cancel` to remove non-processing ids from `_queued_or_active` and wake `wait_cancelled`. In `delete_library._cancel_active_jobs`, call idempotent `request_cancel` before waiting on jobs already `cancelled` in the DB. No queue drain; dequeued cancelled jobs still no-op in `_process_job`.

**Tech Stack:** Python 3, FastAPI, SQLAlchemy, pytest (`uv run pytest`), in-process `DownloadWorker`

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-12-delete-stopped-queued-job-design.md`
- Branch: `fix/delete-stopped-job-still-active` (do not commit on `main`)
- Do not drain `queue.Queue`; do not filter delete by `dismissed_at`
- In-flight cancel safety unchanged: job inside `_process_job` stays in `_queued_or_active` until run-loop `finally`; `wait_cancelled` timeout remains 5s
- No frontend / OpenAPI changes
- Non-goals: multi-worker, longer delete timeout UX, auto-dismiss

---

## File structure

| File | Responsibility |
|------|----------------|
| `backend/src/anime_downloader/infrastructure/worker.py` | `_processing_job_id`; queued-only release in `request_cancel`; set/clear marker in `_run_loop` |
| `backend/src/anime_downloader/application/delete_library.py` | `request_cancel` before wait for `JobStatus.CANCELLED` jobs |
| `backend/tests/infrastructure/test_worker.py` | Queued cancel while another job runs; regression for processing cancel |
| `backend/tests/application/test_delete_library.py` | Delete series whose cancelled job is queued behind a running job on another series |
| `docs/superpowers/specs/2026-12-12-delete-stopped-queued-job-design.md` | Mark spec **Approved** after implementation passes |

---

### Task 1: Worker — release queued-only cancel from `_queued_or_active`

**Files:**
- Modify: `backend/src/anime_downloader/infrastructure/worker.py` (`__init__`, `request_cancel`, `_run_loop`)
- Test: `backend/tests/infrastructure/test_worker.py` (append)

**Interfaces:**
- Produces: `DownloadWorker._processing_job_id: str | None` (instance attribute, lock-protected)
- Produces: `request_cancel(job_id: str) -> None` — also discards `job_id` from `_queued_or_active` when `job_id != _processing_job_id`, then `self._job_idle.notify_all()`
- Consumes: existing `_queued_or_active`, `_cancelled_ids`, `_job_idle`, `_process_job`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/infrastructure/test_worker.py`:

```python
def test_request_cancel_releases_queued_job_while_another_runs(env) -> None:
    jobs, library, library_root = env
    registry = AdapterRegistry([FakeSeasonAdapter(episode_count=1)])
    ids = UuidIdGenerator()
    job_a_entered = threading.Event()
    job_a_release = threading.Event()

    class _GateDownloader:
        def download(
            self,
            media: MediaLocator,
            destination: str,
            *,
            on_progress=None,
            should_abort=None,
        ) -> str:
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
        url="https://fake.local/season/show-a/1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )
    job_b = start_season_download(
        url="https://fake.local/season/show-b/1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )
    assert job_a.season_id is not None
    assert job_b.season_id is not None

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

        worker.request_cancel(job_b.id)
        stored_b = jobs.get(job_b.id)
        assert stored_b is not None
        stored_b.status = JobStatus.CANCELLED
        jobs.save(stored_b)

        assert worker.wait_cancelled(job_b.id, timeout=0.2) is True

        with worker._lock:
            assert job_b.id not in worker._queued_or_active
            assert job_a.id in worker._queued_or_active
            assert worker._processing_job_id == job_a.id

        job_a_release.set()
        assert worker.wait_idle(timeout=5.0)

        ep_b = library.list_episodes(job_b.season_id)
        assert ep_b
        assert all(ep.status == EpisodeStatus.PENDING for ep in ep_b)
        assert all(ep.file_path is None for ep in ep_b)
    finally:
        worker.stop()
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/infrastructure/test_worker.py::test_request_cancel_releases_queued_job_while_another_runs -v`  
Expected: **FAIL** — `wait_cancelled(job_b)` returns `False` (timeout) or `AttributeError: _processing_job_id`

- [ ] **Step 3: Minimal implementation**

In `backend/src/anime_downloader/infrastructure/worker.py`:

1. In `DownloadWorker.__init__`, after `self._abort_events: dict[str, threading.Event] = {}`, add:

```python
        self._processing_job_id: str | None = None
```

2. Replace `request_cancel` with:

```python
    def request_cancel(self, job_id: str) -> None:
        with self._lock:
            self._cancelled_ids.add(job_id)
            event = self._abort_events.get(job_id)
            if job_id != self._processing_job_id:
                self._queued_or_active.discard(job_id)
                self._job_idle.notify_all()
        if event is not None:
            event.set()
```

3. In `_run_loop`, wrap `_process_job` so the processing marker is set before work and cleared in `finally`:

```python
            try:
                with self._lock:
                    self._processing_job_id = item
                self._process_job(item)
            finally:
                self._clear_download_progress(item)
                with self._lock:
                    self._processing_job_id = None
                    self._queued_or_active.discard(item)
                    self._cancelled_ids.discard(item)
                    self._abort_events.pop(item, None)
                    if not self._queued_or_active:
                        self._idle_event.set()
                    self._job_idle.notify_all()
                self._queue.task_done()
```

(Remove duplicate `discard` / `notify` from the old `finally` body — only one `finally` block.)

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/infrastructure/test_worker.py::test_request_cancel_releases_queued_job_while_another_runs -v`  
Expected: **PASS**

- [ ] **Step 5: Regression worker tests**

Run: `cd backend && uv run pytest tests/infrastructure/test_worker.py -v`  
Expected: all **PASS** (including `test_wait_cancelled_false_while_active_then_clears_bookkeeping`)

- [ ] **Step 6: Commit**

```bash
git add backend/src/anime_downloader/infrastructure/worker.py \
  backend/tests/infrastructure/test_worker.py
git commit -m "$(cat <<'EOF'
fix(worker): release queued-only jobs on cancel

Drop cancelled ids from _queued_or_active when they are not the job
currently inside _process_job so wait_cancelled does not block on
unrelated queue depth.
EOF
)"
```

---

### Task 2: `delete_library` — `request_cancel` before wait on already-cancelled jobs

**Files:**
- Modify: `backend/src/anime_downloader/application/delete_library.py` (`_cancel_active_jobs`)
- Test: `backend/tests/application/test_delete_library.py` (append)

**Interfaces:**
- Consumes: `JobCanceller.request_cancel(job_id: str) -> None` (implemented by `DownloadWorker`)
- Consumes: `cancel_job` for `pending` / `running` (unchanged)
- Produces: `_cancel_active_jobs` calls `worker.request_cancel(job.id)` for each matching `JobStatus.CANCELLED` job before `wait_cancelled`

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/application/test_delete_library.py`:

```python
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
```

- [ ] **Step 2: Run test to verify it fails**

Run: `cd backend && uv run pytest tests/application/test_delete_library.py::test_delete_series_with_cancelled_job_queued_behind_running_job -v`  
Expected: **FAIL** with `LibraryDeleteConflict` (current code waits 5s on `job_b` if `request_cancel` in delete path is missing and/or worker fix not applied). After Task 1 only: may still fail if delete path does not call `request_cancel` for cancelled rows — expected until Step 3.

- [ ] **Step 3: Minimal implementation**

In `backend/src/anime_downloader/application/delete_library.py`, inside `_cancel_active_jobs`, extend the branch for cancelled jobs:

```python
        elif job.status == JobStatus.CANCELLED:
            worker.request_cancel(job.id)
            waiting.append(job.id)
```

(No change to the `pending`/`running` branch.)

- [ ] **Step 4: Run test to verify it passes**

Run: `cd backend && uv run pytest tests/application/test_delete_library.py::test_delete_series_with_cancelled_job_queued_behind_running_job -v`  
Expected: **PASS**

- [ ] **Step 5: Regression delete tests**

Run: `cd backend && uv run pytest tests/application/test_delete_library.py -v`  
Expected: all **PASS** (including `test_delete_conflicts_when_download_stays_active`, `test_delete_series_waits_for_inflight_download`)

- [ ] **Step 6: Commit**

```bash
git add backend/src/anime_downloader/application/delete_library.py \
  backend/tests/application/test_delete_library.py
git commit -m "$(cat <<'EOF'
fix(delete): release cancelled jobs before wait_cancelled

Call request_cancel for already-cancelled overlapping jobs so library
delete is not blocked by queued bookkeeping behind another download.
EOF
)"
```

---

### Task 3: Full backend verification + spec status

**Files:**
- Modify: `docs/superpowers/specs/2026-12-12-delete-stopped-queued-job-design.md` (Status line only)

- [ ] **Step 1: Run full backend test suite**

Run: `cd backend && uv run pytest -v`  
Expected: all **PASS**

- [ ] **Step 2: Update spec status**

In `docs/superpowers/specs/2026-12-12-delete-stopped-queued-job-design.md`, change:

```markdown
**Status:** Draft (pending user review)
```

to:

```markdown
**Status:** Approved
```

- [ ] **Step 3: Commit**

```bash
git add docs/superpowers/specs/2026-12-12-delete-stopped-queued-job-design.md
git commit -m "$(cat <<'EOF'
docs: mark delete queued-cancel spec approved

After tests pass for worker release and delete_library coordination.
EOF
)"
```

---

## Plan self-review (completed)

| Spec requirement | Task |
|------------------|------|
| `_processing_job_id` in run loop | Task 1 Step 3 |
| `request_cancel` drops queued-only ids | Task 1 Step 3 |
| No queue drain; `_process_job` no-op | Task 1 test asserts pending episodes |
| `delete_library` calls `request_cancel` for `CANCELLED` | Task 2 Step 3 |
| Dismissed jobs still considered | Task 2 test sets `dismissed_at` |
| In-flight abort unchanged | Task 1 Step 5 + Task 2 Step 5 regressions |
| No frontend changes | Global constraints |
| Success criteria user scenario | Task 2 integration test |

Placeholder scan: no TBD / “implement later” steps.

---

## Execution handoff

Plan complete and saved to `docs/superpowers/plans/2026-12-12-delete-stopped-queued-job.md`.

**Two execution options:**

1. **Subagent-Driven (recommended)** — fresh subagent per task, review between tasks  
2. **Inline Execution** — implement tasks in this session with executing-plans checkpoints

Which approach?