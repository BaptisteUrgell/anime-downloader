# Anime-Sama Kai Season Naming — Design Spec

**Date:** 2026-11-30  
**Status:** Approved  
**Parent:** [2026-11-19-jellyfin-library-naming-design.md](./2026-11-19-jellyfin-library-naming-design.md)

## Goals

- Accept Anime-Sama Kai season URLs (`…/catalogue/{slug}/kai/{lang}/`) that have no numeric season
- Keep Kai under the same series folder (oeuvre title + year) as regular seasons
- On disk: folder `Season kai`, episode tag `SkaiE{NN}`
- Represent Kai in the domain/DB as sentinel season number `-1` (no schema migration)

## Non-goals

- Support for other non-numeric segments (`film`, `oav`, `hors-serie`, …)
- Separate series title (e.g. `Naruto Shippuden Kai`)
- Jellyfin/TMDB/AniDB metadata quality for Kai cuts
- Migrating existing library files (none are Kai yet)

## Decisions

| Topic | Choice |
|-------|--------|
| Approach | Sentinel `season_number = -1` |
| Series folder | Unchanged oeuvre title + year |
| Season folder | `Season kai` (literal lowercase `kai`) |
| Episode filename | `{Title} SkaiE{EE}.{ext}` |
| Scope | `kai` only |
| Schema | No Alembic change; `seasons.number` stays `int` |

## Target layout

```text
library/Naruto Shippuden (2007)/
├── Season 01/
│   └── Naruto Shippuden S01E01.mp4
└── Season kai/
    └── Naruto Shippuden SkaiE01.mp4
```

## Architecture

### Shared constant

```text
KAI_SEASON_NUMBER = -1
```

Defined in `library_paths.py` (single source of truth). Imported by the Anime-Sama adapter and any UI/helpers that format season labels. Only `-1` is a valid non-positive season number.

### Path builder (`library_paths.py`)

- `season_number >= 1` → existing behavior: `Season {NN:02d}`, `S{NN:02d}E{EE:02d}`
- `season_number == KAI_SEASON_NUMBER` → `Season kai`, `SkaiE{EE:02d}`
- Any other `season_number < 1` → raise `ValueError` (internal bug, not user input)

`build_episode_path` keeps the same signature (`season_number: int`); callers pass `-1` for Kai.

### Domain / DB

- `SeasonDiscovery.season_number: int` and `Season.number: int` accept `-1`
- Unique constraint `(series_id, number)` already allows one Kai row per series
- Upsert / job wiring unchanged: match on `discovery.season_number`

### Anime-Sama adapter

Given a season URL:

1. Parse path parts under `/catalogue/{slug}/{segment}/{lang}/`
2. If `segment` matches `saison(\d+)` → `season_number = int`
3. If `segment` equals `kai` (case-insensitive) → `season_number = KAI_SEASON_NUMBER`
4. Else → `ValueError` (unsupported segment)
5. Fetch oeuvre title + year as today (no “Kai” suffix on title)
6. Return `SeasonDiscovery` with that `season_number` and discovered episodes

Provider discovery of episode lists for Kai pages is unchanged (same season-page flow).

### Preview / jobs UI

When rendering a season label from URL or discovery:

- Numeric → `Saison {N}` (existing)
- Kai (`-1` or URL segment `kai`) → `Saison kai` (never `-1`)

## Data flow

```text
Source URL …/kai/vostfr/
  → Adapter.discover_season
      → season_number = -1, series_title from oeuvre, episodes…
  → Upsert Series (title + year) / Season(number=-1) / Episodes
  → Path builder → …/Season kai/{Title} SkaiE{NN}.{ext}
  → Download
```

## Error handling

| Case | Behavior |
|------|----------|
| URL segment `kai` | Discover with `season_number = -1` |
| Unknown non-numeric segment | Fail discovery (`ValueError` / adapter error) |
| Path builder `season_number < 1` and not `-1` | Raise `ValueError` |
| Re-download same Kai episode | Same path, overwrite (existing behavior) |

## Testing

- Adapter: `…/kai/vostfr/` → `season_number == -1`; `…/saison1/…` unchanged; `…/film/…` → error
- Path builder: `-1` → `Season kai` + `SkaiE01`; `1` → current layout; `-2` → error
- Worker smoke: Kai job writes under `Season kai` with `SkaiE01` filename
- UI: `/kai/` URL shows Kai label, not `-1`

## Success criteria

- Pasting `https://anime-sama.to/catalogue/naruto-shippuden/kai/vostfr/` previews and downloads successfully
- Files land under `{Title} ({Year})/Season kai/{Title} SkaiE{NN}.{ext}`
- Regular `saisonN` downloads unchanged
- No DB migration required
