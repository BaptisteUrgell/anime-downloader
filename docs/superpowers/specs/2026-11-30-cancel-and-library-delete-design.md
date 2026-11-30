# Cancel Download & Library Delete — Design Spec

**Date:** 2026-11-30  
**Status:** Approved  
**Branch:** `feat/cancel-and-library-delete`  
**Parent:** [2026-11-17-anime-downloader-design.md](./2026-11-17-anime-downloader-design.md)

## Goals

- Stop an in-progress (or queued) download job with a hard interrupt
- Keep already-completed episode files; leave remaining episodes as `pending` so the user can resume later
- Delete a series, season, or episode from the database **and** on-disk library
- Disk deletes are idempotent: missing files/folders are not errors
- When deleting a library entity that an active job still targets, automatically cancel that job first, then delete
- Cascade empty parents after episode/season delete (empty season → delete season; empty series → delete series)
- Library UI: collapsible seasons (same pattern as series); delete actions at series / season / episode level
- Jobs UI: cancel action on active jobs; `cancelled` status badge; dismiss remains for terminal jobs including cancelled

## Non-goals

- Hard-delete of jobs (soft dismiss via `dismissed_at` unchanged)
- Undo / trash / recycle bin
- Multi-select bulk delete
- Multi-worker / Redis / Celery
- Soft cancel only (finish current episode without aborting yt-dlp)
- Redesign of the overall UI / design system

## Decisions

| Topic | Choice |
|-------|--------|
| Cancel semantics | Keep completed files; job → `cancelled`; unfinished episodes stay `pending` |
| Cancel interrupt | Hard: abort yt-dlp mid-episode; clean partial output; episode → `pending` |
| Delete levels | Series, season, and episode |
| Active job + delete | Auto-cancel overlapping active jobs, then delete |
| Empty parents | Cascade delete empty season, then empty series |
| Missing disk paths | Success (idempotent); no error |
| Missing DB entity | 404 |
| Cancel vs terminal job | 409 if job is `completed` or `failed` (use dismiss); idempotent if already `cancelled` |
| UI confirm | Lightweight confirm before delete |
| Approach | Dedicated cancel endpoint + delete endpoints that orchestrate cancel |

## Architecture

Same FastAPI monolith + in-process worker. Two use-case families:

1. **Cancel job** — mark cancelled, signal worker, abort current download
2. **Delete library** — cancel overlapping active jobs if needed, remove disk + DB, cascade empty parents

```
application/
  cancel_job.py
  delete_library.py   # delete_series / delete_season / delete_episode entrypoints
domain/
  model.py          # JobStatus.CANCELLED
  ports.py          # MediaDownloader abort hook; library get/delete helpers as needed
infrastructure/
  worker.py         # per-job cancel set; check between episodes + during download
  yt_dlp_downloader.py  # cooperative abort + partial cleanup
  library_paths.py / filesystem helpers  # best-effort unlink / rmtree
api/
  routes_jobs.py    # POST /api/jobs/{id}/cancel
  routes_library.py # DELETE series / seasons / episodes
frontend/
  JobsPanel.tsx     # Arrêter + badge Annulé
  LibraryPanel.tsx  # collapsible seasons + delete actions
```

OpenAPI client regenerated after backend route changes.

## Job cancel

### Status

- Add `JobStatus.CANCELLED = "cancelled"`
- Cancelled jobs are dismissable (same soft-delete path as `completed` / `failed`)
- `list_jobs` continues to hide dismissed jobs; cancelled jobs remain visible until dismissed

### Worker behavior

- Thread-safe set (or map) of cancelled job IDs
- Application `cancel_job` **persists `JobStatus.CANCELLED` immediately** in the DB, registers the id with the worker, and requests abort of any in-flight download for that job. The HTTP response reflects `cancelled` without waiting for the worker loop to finish cleanup.
- Between episodes: if job id is in the cancel set (or DB status is cancelled), stop the loop; do not start further downloads; do not overwrite status back to `running`/`completed`/`failed`
- During download: downloader aborts; treat abort as cancellation (not failure): set current episode back to `pending`, clear `file_path` / `error_message`, best-effort delete partial files; leave job status as `cancelled`
- If the job was only queued (not yet dequeued), cancel still persists `cancelled` and removes/skips it so it never runs
- Completed episodes untouched
- Worker shutdown (`stop`) remains separate from per-job cancel
- Also update `dismiss_job` / frontend `canDismissJob` so `cancelled` is dismissable (backend already treats only `pending`/`running` as non-dismissable)

### MediaDownloader

- Extend `download(...)` with an abort signal (e.g. `threading.Event` or `is_cancelled: Callable[[], bool]` checked from yt-dlp progress hook / interrupt path)
- On abort: raise a dedicated controlled error (e.g. `DownloadCancelled`); clean partial/temp outputs with `missing_ok`
- Port change stays minimal; HTTP/test fakes updated accordingly

### API

| Endpoint | Behavior |
|----------|----------|
| `POST /api/jobs/{id}/cancel` | Cancel `pending` / `running`. Returns `JobResponse` with `status: cancelled`. 404 unknown. Idempotent if already `cancelled`. 409 if `completed` / `failed`. |

`JobResponse.status` union includes `cancelled`.

## Library delete

### API

| Endpoint | Behavior |
|----------|----------|
| `DELETE /api/library/series/{id}` | Cancel overlapping active jobs → delete series folder + DB cascade. **204**. |
| `DELETE /api/library/seasons/{id}` | Same for season; cascade empty series. **204**. |
| `DELETE /api/library/episodes/{id}` | Same for episode; cascade empty season/series. **204**. |

### Overlap rules (active = `pending` / `running`)

- **Series delete:** cancel jobs with matching `series_id`
- **Season delete:** cancel jobs with matching `season_id`
- **Episode delete:** cancel active jobs with the episode’s `season_id` (broad but safe; current episode returns to `pending` then may be deleted)

### Disk

- Resolve paths from library root + series title/year + season folder + episode files (reuse `library_paths`)
- Prefer deleting known `file_path` values for episodes; for series/season also remove the corresponding directory tree
- Missing path → ignore
- After file deletes, remove empty parent directories best-effort

### DB

- Reuse / extend `LibraryRepository.delete_series` / `delete_season`; add `delete_episode` (+ getters if missing)
- Cascade: if season has zero episodes after episode delete → delete season (and its folder); if series has zero seasons → delete series (and its folder)
- Jobs that referenced deleted season/series keep historical `series_id` / `season_id` as-is (nullable FKs today are soft references in the job row; no hard FK cleanup required beyond cancel). Do not fail delete because of job history.

### Failure policy

- If auto-cancel fails unexpectedly, do not silently half-delete: propagate the error (no DB wipe without attempting cancel of overlapping actives first)
- Unexpected filesystem permission errors → 500

## UI

### Jobs panel

- **Arrêter** control on `pending` / `running` jobs
- Status badge **Annulé** for `cancelled`
- Dismiss (X) available for `completed` / `failed` / `cancelled`
- French error copy consistent with existing dismiss/retry strips (409 / 404)

### Library panel

- **Collapsible seasons** inside an expanded series (chevron; local open/closed state). Default: when a series is opened, its first season starts expanded
- Delete controls (trash icon + clear `aria-label`):
  - series header
  - season header
  - episode row
- Confirm before delete (browser `confirm` is acceptable; no new design-system dialog required)
- On success: invalidate `listLibrary` and `listJobs` query keys
- On error: alert strip mirroring Jobs panel patterns

Stay within existing visual patterns (no new card language / redesign).

## Testing

Minimum coverage:

- **Cancel use case:** pending → cancelled; running with mock abort; idempotent cancelled; 409 on terminal statuses
- **Worker:** cancel flag stops the episode loop; in-flight episode → `pending`; completed preserved; partial file cleanup
- **Downloader:** abort raises controlled error and cleans partials
- **Delete use cases:** series / season / episode remove DB + disk; missing disk OK; cascade empty parents; active job → cancel then delete
- **API:** smoke tests for cancel + three DELETE routes
- Frontend: no mandatory browser E2E for this change set

## Success criteria

1. User can stop a running/queued job; completed episodes remain on disk and in the library; job shows as cancelled
2. Hard abort stops the current yt-dlp download without leaving a corrupt partial as `completed`
3. User can delete series, season, or episode; DB and disk stay consistent; missing disk paths do not error
4. Deleting while a related job is active cancels first, then deletes
5. Empty seasons/series disappear via cascade
6. Library seasons expand/collapse like series; delete actions available at all three levels
7. OpenAPI client regenerated; backend tests green

## Implementation notes

- Ship on branch `feat/cancel-and-library-delete` from `main`
- Prefer small application use cases over bloating routes
- YAGNI: no undo, no bulk multi-select, no job hard-delete
