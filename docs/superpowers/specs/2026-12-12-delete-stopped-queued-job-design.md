# Library Delete Blocked by Cancelled Queued Job — Design Spec

**Date:** 2026-12-12  
**Status:** Draft (pending user review)  
**Branch:** `fix/delete-stopped-job-still-active`  
**Parent:** [2026-11-30-cancel-and-library-delete-design.md](./2026-11-30-cancel-and-library-delete-design.md)

## Problem

User stops a season download **before it starts** while another job is **running**. The stopped job shows as cancelled and can be **dismissed** from Tasks (hidden from `list_jobs` via `dismissed_at`). Deleting the series from the library returns **409** with:

`Download for job <uuid> is still active; retry delete`

Root cause: a single in-process worker processes jobs sequentially. `enqueue` keeps the job id in `_queued_or_active` until the run loop finishes that queue item. `cancel_job` persists `cancelled` and calls `request_cancel`, but **does not** remove a **queued-only** id from `_queued_or_active`. `delete_library` waits up to 5s per related job (`wait_cancelled`), including jobs already `cancelled` in the DB, so deletion fails while the cancelled job still waits behind the running job.

Dismiss explains why the job disappears from Tasks; it is not the root cause—the worker bookkeeping is.

## Goals

- Align worker cancel with the parent spec: a job cancelled while **only queued** is released from active worker bookkeeping without waiting for ahead-of-queue jobs to finish.
- Allow **immediate** library delete for a series whose related jobs are cancelled and not actively downloading.
- Preserve safety: do not delete while a job is **inside** `_process_job` and still aborting an in-flight episode.

## Non-goals

- Multi-worker / queue redesign (Redis, etc.)
- Removing cancelled job rows from the DB on library delete
- Filtering `delete_library` by `dismissed_at` without worker coordination
- Frontend/API contract changes beyond fixing the 409 regression
- Longer delete timeouts or “retry delete” UX as the primary fix
- Auto-dismiss cancelled jobs

## Decisions

| Topic | Choice |
|-------|--------|
| Primary fix | Worker: on `request_cancel`, drop queued-only ids from `_queued_or_active` and wake `wait_cancelled` waiters |
| Processing marker | `_processing_job_id` set for the job currently running `_process_job` in the run loop |
| Queue contents | Do not drain `queue.Queue`; cancelled ids dequeue later and `_process_job` no-ops |
| Delete orchestration | Before `wait_cancelled` on already-`cancelled` jobs, call idempotent `request_cancel` |
| Active abort | Unchanged: job being processed stays in `_queued_or_active` until run loop `finally`; 5s `wait_cancelled` timeout still applies |
| UI | No required changes |

## Architecture

```
infrastructure/worker.py
  - _processing_job_id: str | None
  - request_cancel: release queued-only bookkeeping
  - _run_loop: set/clear _processing_job_id around _process_job

application/delete_library.py
  - _cancel_active_jobs: request_cancel before wait for CANCELLED jobs

tests/infrastructure/test_worker.py
  - queued cancel while another job holds the worker

tests/application/test_delete_library.py (and/or API smoke)
  - delete series with cancelled job still behind running job
```

## Worker behavior

### `_processing_job_id`

- Set to the dequeued `job_id` immediately after `queue.get()` returns a non-`None` item, before `_process_job`.
- Cleared in the same `finally` block that today discards the id from `_queued_or_active` (end of run-loop iteration).
- Read and updated only under the existing worker lock (same lock as `_queued_or_active` / `_job_idle`).

### `request_cancel(job_id)`

1. Add `job_id` to `_cancelled_ids` (unchanged).
2. Signal `_abort_events[job_id]` if present (unchanged).
3. Under lock: if `job_id != _processing_job_id`, **discard** `job_id` from `_queued_or_active` and `notify_all` on `_job_idle`.

Interpretation: `wait_cancelled` becomes false for “queued-only” cancellations immediately, while in-flight jobs remain tracked until the loop iteration completes.

### Dequeued cancelled jobs

When the run loop later processes a cancelled queued id:

- `_process_job` already returns early when DB status is `cancelled` or `_is_cancelled(job_id)`.
- No downloads, no library mutation beyond existing no-op paths.

### `wait_cancelled`

Semantics unchanged: returns `True` when `job_id` ∉ `_queued_or_active`.

## Library delete (`delete_library`)

Keep overlap rules from parent spec (`pending` / `running` → `cancel_job` then wait).

For jobs with `status == cancelled` already:

1. Call `worker.request_cancel(job.id)` (idempotent; applies release for stuck bookkeeping).
2. Call `worker.wait_cancelled(job.id, timeout=5.0)` as today.
3. On timeout → `LibraryDeleteConflict` (unchanged message).

Do **not** skip jobs with `dismissed_at` set.

## Error handling

| Situation | Behavior |
|-----------|----------|
| Cancelled, queued-only | Delete proceeds without 409 |
| Running / aborting same series | Cancel + wait; 409 if abort > 5s |
| Disk/DB errors unrelated | Unchanged |

## Testing

Minimum new coverage:

1. **Worker:** Job A processing (blocked downloader); job B enqueued; `request_cancel(B)` → `wait_cancelled(B)` true while A still active; after A finishes, B dequeued with no download side effects.
2. **Worker:** Cancel on `_processing_job_id` → id remains in `_queued_or_active` until iteration ends (existing abort tests remain valid).
3. **Delete use case or API:** Series with job B `cancelled` in DB and still logically queued while job A runs on another series → `DELETE` series for B’s series succeeds (204) without waiting for A’s full completion.

Regression: existing `test_delete_conflicts_when_download_stays_active` and running-job cancel paths stay green.

## Success criteria

1. Reproduce user scenario: stop queued job during another download, dismiss task, delete series → **success**, no “still active” error.
2. Stopping a **running** job on the same entity still blocks delete until abort completes (≤ 5s) or returns 409.
3. Parent spec line honored: cancelled-only-in-queue does not block other operations via `_queued_or_active`.

## Implementation note

After user approval of this spec, use the **writing-plans** skill to produce the implementation plan; no code until then.