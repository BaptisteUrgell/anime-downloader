# Kai Season Naming Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Accept Anime-Sama `/kai/` season URLs and write files as `{Title} ({Year})/Season kai/{Title} SkaiE{NN}.{ext}` using sentinel season number `-1`.

**Architecture:** Keep `Season.number` as `int`. Define `KAI_SEASON_NUMBER = -1` in `library_paths.py`. Path helpers special-case `-1` → folder `Season kai` and tag `Skai`. Anime-Sama adapter maps URL segment `kai` to `-1`. Frontend formats `-1` / URL `kai` as label `kai` so the UI shows `Saison kai`.

**Tech Stack:** Python 3, pytest, httpx mocks, FastAPI, React/TypeScript (Vite)

## Global Constraints

- Spec: `docs/superpowers/specs/2026-11-30-kai-season-naming-design.md`
- Branch: `feat/kai-season-naming` (never commit on `main`)
- `KAI_SEASON_NUMBER = -1` defined only in `library_paths.py`; adapter imports it from there
- Numeric seasons (`saisonN`, `number >= 1`) unchanged
- Only segment `kai` supported among non-numeric Anime-Sama segments
- Series title stays oeuvre title (no `Kai` suffix)
- Season folder literal: `Season kai` (lowercase `kai`)
- Episode tag: `SkaiE{EE:02d}`
- No Alembic / schema migration
- All commits on `feat/kai-season-naming`

---

## File structure

| File | Responsibility |
|------|----------------|
| `backend/src/anime_downloader/infrastructure/library_paths.py` | `KAI_SEASON_NUMBER`; kai-aware `season_folder_name` / `episode_filename` |
| `backend/tests/infrastructure/test_library_paths.py` | Path builder kai + invalid sentinel tests |
| `backend/src/anime_downloader/infrastructure/anime_sama/adapter.py` | Parse `kai` → `-1` |
| `backend/tests/infrastructure/anime_sama/test_adapter.py` | Adapter kai / film / saison tests |
| `backend/tests/infrastructure/test_worker.py` | Worker smoke: kai path on disk |
| `frontend/src/lib/seasonLabel.ts` | `formatSeasonLabel(number)` → `"kai"` or digit string |
| `frontend/src/components/JobsPanel.tsx` | Parse `/kai/` URLs; show `Saison kai` |
| `frontend/src/components/UrlDownloadForm.tsx` | Preview label via `formatSeasonLabel` |
| `frontend/src/components/LibraryPanel.tsx` | Library season header via `formatSeasonLabel` |

---

### Task 1: Path builder Kai sentinel

**Files:**
- Modify: `backend/src/anime_downloader/infrastructure/library_paths.py`
- Test: `backend/tests/infrastructure/test_library_paths.py`

**Interfaces:**
- Produces: `KAI_SEASON_NUMBER: int` (= `-1`)
- Consumes/Produces (same signatures, kai-aware behavior):
  - `season_folder_name(season_number: int) -> str`
  - `episode_filename(series_title: str, season_number: int, episode_number: int, ext: str) -> str`
  - `build_episode_path(library_root: Path, series_title: str, release_year: int | None, season_number: int, episode_number: int, ext: str) -> Path`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/infrastructure/test_library_paths.py`:

```python
import pytest

from anime_downloader.infrastructure.library_paths import KAI_SEASON_NUMBER


def test_kai_season_folder_and_filename():
    assert KAI_SEASON_NUMBER == -1
    assert season_folder_name(KAI_SEASON_NUMBER) == "Season kai"
    assert (
        episode_filename("Naruto Shippuden", KAI_SEASON_NUMBER, 1, "mp4")
        == "Naruto Shippuden SkaiE01.mp4"
    )


def test_build_episode_path_kai(tmp_path: Path):
    path = build_episode_path(
        tmp_path,
        "Naruto Shippuden",
        2007,
        season_number=KAI_SEASON_NUMBER,
        episode_number=1,
        ext="mp4",
    )
    assert path == (
        tmp_path
        / "Naruto Shippuden (2007)"
        / "Season kai"
        / "Naruto Shippuden SkaiE01.mp4"
    )


def test_invalid_negative_season_raises():
    with pytest.raises(ValueError):
        season_folder_name(-2)
    with pytest.raises(ValueError):
        episode_filename("Show", -2, 1, "mp4")
```

Keep existing imports; add `KAI_SEASON_NUMBER` to the import from `library_paths` and add `pytest` import.

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && uv run pytest tests/infrastructure/test_library_paths.py::test_kai_season_folder_and_filename tests/infrastructure/test_library_paths.py::test_build_episode_path_kai tests/infrastructure/test_library_paths.py::test_invalid_negative_season_raises -v`

Expected: FAIL (e.g. `ImportError` for `KAI_SEASON_NUMBER`, or wrong folder name `Season -1`)

- [ ] **Step 3: Implement kai-aware path helpers**

Replace `backend/src/anime_downloader/infrastructure/library_paths.py` contents with:

```python
from __future__ import annotations

from pathlib import Path

KAI_SEASON_NUMBER = -1


def sanitize_segment(value: str) -> str:
    cleaned = value.replace("/", "_").replace("\\", "_").replace("\x00", "").strip()
    if cleaned in {"", ".", ".."}:
        return "_"
    return cleaned


def series_folder_name(series_title: str, release_year: int | None) -> str:
    year_label = str(release_year) if release_year is not None else "Unknown"
    return sanitize_segment(f"{series_title} ({year_label})")


def _season_tag(season_number: int) -> str:
    if season_number == KAI_SEASON_NUMBER:
        return "kai"
    if season_number < 1:
        raise ValueError(f"Invalid season_number: {season_number!r}")
    return f"{season_number:02d}"


def season_folder_name(season_number: int) -> str:
    return f"Season {_season_tag(season_number)}"


def episode_filename(
    series_title: str, season_number: int, episode_number: int, ext: str
) -> str:
    safe_title = sanitize_segment(series_title)
    safe_ext = sanitize_segment(ext.lstrip("."))
    return f"{safe_title} S{_season_tag(season_number)}E{episode_number:02d}.{safe_ext}"


def build_episode_path(
    library_root: Path,
    series_title: str,
    release_year: int | None,
    season_number: int,
    episode_number: int,
    ext: str,
) -> Path:
    return (
        library_root
        / series_folder_name(series_title, release_year)
        / season_folder_name(season_number)
        / episode_filename(series_title, season_number, episode_number, ext)
    )
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `cd backend && uv run pytest tests/infrastructure/test_library_paths.py -v`

Expected: PASS (all tests in file)

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/infrastructure/library_paths.py \
  backend/tests/infrastructure/test_library_paths.py
git commit -m "$(cat <<'EOF'
Add Kai sentinel path layout (Season kai / SkaiE).

EOF
)"
```

---

### Task 2: Anime-Sama adapter parses `kai`

**Files:**
- Modify: `backend/src/anime_downloader/infrastructure/anime_sama/adapter.py`
- Test: `backend/tests/infrastructure/anime_sama/test_adapter.py`

**Interfaces:**
- Consumes: `KAI_SEASON_NUMBER` from `anime_downloader.infrastructure.library_paths`
- Produces: `_parse_slug_and_season(season_url: str) -> tuple[str, int]` where segment `kai` → `KAI_SEASON_NUMBER`

- [ ] **Step 1: Write the failing tests**

Append to `backend/tests/infrastructure/anime_sama/test_adapter.py`:

```python
from anime_downloader.infrastructure.library_paths import KAI_SEASON_NUMBER

KAI_URL = "https://anime-sama.to/catalogue/naruto-shippuden/kai/vostfr/"
FILM_URL = "https://anime-sama.to/catalogue/naruto-shippuden/film/vostfr/"


def test_adapter_discover_kai_uses_sentinel_season():
    adapter, provider = _adapter(_season_html(), DREAMLAND_OEUVRE)
    discovery = adapter.discover_season(SourceUrl.parse(KAI_URL))
    assert discovery.season_number == KAI_SEASON_NUMBER
    assert discovery.series_title == "Dreamland"
    provider.close()


def test_adapter_rejects_unknown_non_numeric_segment():
    adapter, provider = _adapter(_season_html(), DREAMLAND_OEUVRE)
    with pytest.raises(ValueError, match="Cannot parse season"):
        adapter.discover_season(SourceUrl.parse(FILM_URL))
    provider.close()
```

Ensure `pytest` is already imported (it is).

- [ ] **Step 2: Run tests to verify they fail**

Run: `cd backend && uv run pytest tests/infrastructure/anime_sama/test_adapter.py::test_adapter_discover_kai_uses_sentinel_season tests/infrastructure/anime_sama/test_adapter.py::test_adapter_rejects_unknown_non_numeric_segment -v`

Expected: FAIL with `ValueError: Cannot parse season number from URL` for kai (and film)

- [ ] **Step 3: Implement kai parsing in the adapter**

Update `backend/src/anime_downloader/infrastructure/anime_sama/adapter.py`:

```python
from __future__ import annotations

import re
from urllib.parse import urlparse

from anime_downloader.domain.model import EpisodeRef, MediaLocator, SeasonDiscovery, SourceUrl
from anime_downloader.infrastructure.anime_sama.provider import AnimeSamaProvider
from anime_downloader.infrastructure.library_paths import KAI_SEASON_NUMBER

_SAISON_RE = re.compile(r"^saison(\d+)$", re.IGNORECASE)


class AnimeSamaAdapter:
    def __init__(self, provider: AnimeSamaProvider | None = None) -> None:
        self._provider = provider or AnimeSamaProvider()

    @property
    def adapter_id(self) -> str:
        return "anime-sama"

    def matches(self, url: SourceUrl) -> bool:
        return self._provider.matches(url.value)

    def discover_season(self, url: SourceUrl) -> SeasonDiscovery:
        episodes = self._provider.discover_season(url.value)
        slug, season_number = _parse_slug_and_season(url.value)
        title, year = self._provider.fetch_oeuvre_meta(_oeuvre_url(url.value, slug))
        return SeasonDiscovery(
            series_title=title,
            release_year=year,
            season_number=season_number,
            episodes=tuple(
                EpisodeRef(source_url=url.value, number=ep.number, title=ep.title)
                for ep in episodes
            ),
        )

    def resolve_media(self, episode: EpisodeRef) -> MediaLocator:
        media = self._provider.resolve_media_for_episode(
            episode.source_url, episode.number
        )
        return MediaLocator(url=media.url, headers=dict(media.headers))

    def next_episode(self, episode: EpisodeRef) -> EpisodeRef | None:
        season_url = episode.source_url
        cache = self._provider.get_cached_season(season_url)
        if cache is None:
            self._provider.discover_season(season_url)
            cache = self._provider.get_cached_season(season_url)
        if cache is None:
            return None

        for ep in cache.episodes:
            if ep.number == episode.number + 1:
                return EpisodeRef(
                    source_url=season_url,
                    number=ep.number,
                    title=ep.title,
                )
        return None


def _parse_slug_and_season(season_url: str) -> tuple[str, int]:
    parsed = urlparse(season_url)
    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 3 or parts[0].lower() != "catalogue":
        raise ValueError(f"Not an anime-sama season URL: {season_url!r}")

    slug = parts[1]
    segment = parts[2]
    season_match = _SAISON_RE.match(segment)
    if season_match is not None:
        return slug, int(season_match.group(1))
    if segment.lower() == "kai":
        return slug, KAI_SEASON_NUMBER
    raise ValueError(f"Cannot parse season number from URL: {season_url!r}")


def _oeuvre_url(season_url: str, slug: str) -> str:
    parsed = urlparse(season_url)
    return f"{parsed.scheme}://{parsed.netloc}/catalogue/{slug}/"
```

- [ ] **Step 4: Run adapter tests**

Run: `cd backend && uv run pytest tests/infrastructure/anime_sama/test_adapter.py -v`

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/src/anime_downloader/infrastructure/anime_sama/adapter.py \
  backend/tests/infrastructure/anime_sama/test_adapter.py
git commit -m "$(cat <<'EOF'
Map Anime-Sama /kai/ URLs to season sentinel -1.

EOF
)"
```

---

### Task 3: Worker smoke — Kai writes `Season kai`

**Files:**
- Test: `backend/tests/infrastructure/test_worker.py`
- No production code change expected (worker already uses `build_episode_path` + `discovery.season_number`)

**Interfaces:**
- Consumes: `FakeSeasonAdapter` with URL `https://fake.local/season/{title}/-1` (`int("-1")` → `KAI_SEASON_NUMBER`)
- Consumes: `KAI_SEASON_NUMBER` / path layout from Task 1

- [ ] **Step 1: Write the failing test**

Append to `backend/tests/infrastructure/test_worker.py` (reuse existing `env` fixture, `FakeMediaDownloader`, `start_season_download`, `DownloadWorker`, `AdapterRegistry`, `UuidIdGenerator`, `FakeSeasonAdapter` imports already in file):

```python
from anime_downloader.infrastructure.library_paths import KAI_SEASON_NUMBER


def test_worker_writes_kai_season_path(env) -> None:
    jobs, library, library_root = env
    registry = AdapterRegistry([FakeSeasonAdapter(episode_count=1)])
    ids = UuidIdGenerator()

    job = start_season_download(
        url="https://fake.local/season/Naruto Shippuden/-1",
        registry=registry,
        jobs=jobs,
        library=library,
        ids=ids,
    )

    worker = DownloadWorker(
        jobs=jobs,
        library=library,
        registry=registry,
        downloader=FakeMediaDownloader(payload=b"kai-bytes"),
        library_root=library_root,
        sleep=lambda _: None,
    )
    worker.start_background()
    try:
        worker.enqueue(job.id)
        assert worker.wait_idle(timeout=5.0)
    finally:
        worker.stop()

    expected = (
        library_root
        / "Naruto Shippuden (2020)"
        / "Season kai"
        / "Naruto Shippuden SkaiE01.mp4"
    )
    assert expected.is_file()
    assert expected.read_bytes() == b"kai-bytes"
    assert job.series_id is not None
    assert job.season_id is not None
    seasons = library.list_seasons(job.series_id)
    assert any(s.number == KAI_SEASON_NUMBER for s in seasons)
    episodes = library.list_episodes(job.season_id)
    assert episodes[0].file_path == str(expected.resolve())
```

- [ ] **Step 2: Run test**

Run: `cd backend && uv run pytest tests/infrastructure/test_worker.py::test_worker_writes_kai_season_path -v`

Expected: PASS if Tasks 1–2 are done and FakeSeasonAdapter already parses `-1`. If `int(parts[2])` fails for another reason, fix FakeSeasonAdapter only as needed (should already accept `-1`).

If the test fails because FakeSeasonAdapter rejects negative seasons, update `_parse` in `backend/tests/support/fake_season_adapter.py` only if required — it already uses `int(parts[2])`, which accepts `"-1"`.

- [ ] **Step 3: Commit**

```bash
git add backend/tests/infrastructure/test_worker.py
git commit -m "$(cat <<'EOF'
Cover Kai season download path in worker smoke test.

EOF
)"
```

---

### Task 4: Frontend season labels show `kai`

**Files:**
- Create: `frontend/src/lib/seasonLabel.ts`
- Modify: `frontend/src/components/JobsPanel.tsx`
- Modify: `frontend/src/components/UrlDownloadForm.tsx`
- Modify: `frontend/src/components/LibraryPanel.tsx`

**Interfaces:**
- Produces: `formatSeasonLabel(seasonNumber: number): string` — returns `"kai"` when `seasonNumber === -1`, otherwise `String(seasonNumber)`
- JobsPanel `parseJobSeasonLabel`: also match `/catalogue/{slug}/kai/` → `{ season: "kai" }`

No frontend unit-test runner in this repo; verify with TypeScript build.

- [ ] **Step 1: Add `formatSeasonLabel`**

Create `frontend/src/lib/seasonLabel.ts`:

```typescript
const KAI_SEASON_NUMBER = -1;

export function formatSeasonLabel(seasonNumber: number): string {
  if (seasonNumber === KAI_SEASON_NUMBER) {
    return 'kai';
  }
  return String(seasonNumber);
}
```

- [ ] **Step 2: Update JobsPanel URL parsing**

In `frontend/src/components/JobsPanel.tsx`, replace `parseJobSeasonLabel` with:

```typescript
function parseJobSeasonLabel(sourceUrl: string): { title: string; season: string | null } {
  try {
    const { pathname } = new URL(sourceUrl);
    const saisonMatch = pathname.match(/\/catalogue\/([^/]+)\/saison(\d+)/i);
    if (saisonMatch) {
      return { title: humanizeSlug(saisonMatch[1]), season: saisonMatch[2] };
    }
    const kaiMatch = pathname.match(/\/catalogue\/([^/]+)\/kai(?:\/|$)/i);
    if (kaiMatch) {
      return { title: humanizeSlug(kaiMatch[1]), season: 'kai' };
    }
  } catch {
    // fall through
  }
  return { title: sourceUrl, season: null };
}
```

Existing render `Saison {season}` then shows `Saison kai`.

- [ ] **Step 3: Wire preview + library panels**

In `frontend/src/components/UrlDownloadForm.tsx`, add import:

```typescript
import { formatSeasonLabel } from '@/lib/seasonLabel';
```

Change the success strip to:

```tsx
« {previewState.preview.episode_count} épisodes seront téléchargés » —{' '}
{previewState.preview.series_title} (Saison{' '}
{formatSeasonLabel(previewState.preview.season_number)})
```

In `frontend/src/components/LibraryPanel.tsx`, add the same import and change:

```tsx
Saison {formatSeasonLabel(season.number)}
```

- [ ] **Step 4: Typecheck**

Run: `cd frontend && npm run build`

Expected: exit 0 (tsc + vite build succeed)

- [ ] **Step 5: Commit**

```bash
git add frontend/src/lib/seasonLabel.ts \
  frontend/src/components/JobsPanel.tsx \
  frontend/src/components/UrlDownloadForm.tsx \
  frontend/src/components/LibraryPanel.tsx
git commit -m "$(cat <<'EOF'
Show Saison kai in jobs, preview, and library UI.

EOF
)"
```

---

### Task 5: Full backend regression

**Files:** none (verification only)

- [ ] **Step 1: Run full backend suite**

Run: `cd backend && uv run pytest -v`

Expected: PASS

- [ ] **Step 2: Commit only if Step 1 forced fixes**

If fixes were needed, commit them on `feat/kai-season-naming` with a focused message. Otherwise no commit.

---

## Spec coverage checklist

| Spec requirement | Task |
|------------------|------|
| `KAI_SEASON_NUMBER = -1` in `library_paths.py` | 1 |
| `Season kai` / `SkaiE{NN}` paths | 1 |
| Reject other negative season numbers in path builder | 1 |
| Anime-Sama `/kai/` → `-1` | 2 |
| Other non-numeric segments still fail | 2 |
| Same series title (no Kai suffix) | 2 (unchanged oeuvre fetch) |
| Worker writes kai path | 3 |
| UI shows `Saison kai`, never `-1` | 4 |
| No Alembic migration | (none) |
| Commits on feature branch | all commit steps |
