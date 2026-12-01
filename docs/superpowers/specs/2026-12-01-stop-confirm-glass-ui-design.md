# Stop Button, Delete Confirm Modal & Glass Background — Design Spec

**Date:** 2026-12-01  
**Status:** Approved (brainstorming)  
**Branch:** `feat/stop-confirm-glass-ui`  
**Parent:** [2026-11-30-cancel-and-library-delete-design.md](./2026-11-30-cancel-and-library-delete-design.md)

## Goals

- Make the job **Arrêter** control an icon-only filled red stop square that matches the existing error palette
- Replace `window.confirm` library deletes with an in-app **AlertDialog** confirmation modal
- Use `frontend/public/background.jpeg` as the site background, with UI panels as light frosted glass so the art shows through

## Non-goals

- Backend / OpenAPI / cancel-delete semantics changes
- Confirmation before canceling a download
- Redesign of layout, typography, or unrelated components
- Undo / recycle bin for deletes

## Decisions

| Topic | Choice |
|-------|--------|
| Cancel confirm | None — stop is immediate |
| Delete confirm | shadcn AlertDialog for series, season, and episode |
| Stop control | Icon-only; filled `Square`; soft red (`ad-err-bg` / `ad-err-fg`); no “Arrêter” label |
| Glass density | Light (~42% white + 10px blur in light mode; dark translucent equivalent) |
| Background asset | `/background.jpeg` (already in `frontend/public/`) |
| Modal surface | Standard opaque/readable dialog over dimmed overlay (not ultra-light glass) |

## Approach

Dedicated UI polish on top of the merged cancel/delete feature:

1. CSS tokens for glass + app shell background image  
2. Restyle Arrêter in `JobsPanel`  
3. Add shadcn `alert-dialog` + thin `ConfirmDeleteDialog` wrapper  
4. Wire `LibraryPanel` deletes through modal state instead of `confirm()`

## Architecture

```
frontend/public/background.jpeg
frontend/src/index.css                 # --ad-glass, --ad-glass-blur
frontend/src/App.tsx                   # shell background image
frontend/src/components/
  AppHeader.tsx                        # glass surface
  UrlDownloadForm.tsx                  # glass surface
  JobsPanel.tsx                        # glass + stop button restyle
  LibraryPanel.tsx                     # glass + pendingDelete → modal
  ConfirmDeleteDialog.tsx              # NEW reusable confirm wrapper
  ui/alert-dialog.tsx                  # NEW shadcn primitive
```

## Stop button (`JobsPanel`)

For `pending` / `running` jobs:

- `Button` `size="icon-xs"` with `aria-label="Arrêter le téléchargement"`
- Icon: Lucide `Square` with `fill-current` (filled square)
- Classes: soft error — `bg-ad-err-bg text-ad-err-fg` (+ subtle hover)
- Remove visible “Arrêter” text
- `onClick` → existing `cancelJobMutation` (unchanged); no modal

## Delete confirmation (`LibraryPanel`)

State:

```ts
pendingDelete:
  | null
  | {
      kind: 'series' | 'season' | 'episode'
      id: string
      title: string
      description: string
    }
```

Flow:

1. Trash click → set `pendingDelete` (stop event propagation as today)
2. `ConfirmDeleteDialog` open when `pendingDelete != null`
3. Annuler / Esc / overlay → clear `pendingDelete` (no API call)
4. Supprimer → corresponding `deleteSeries` / `deleteSeason` / `deleteEpisode` mutation, then clear
5. While mutation pending: confirm button disabled, label “Suppression…”

Copy:

| kind | title | description |
|------|-------|-------------|
| series | Supprimer la série ? | Supprimer « {title} » et tous ses fichiers ? |
| season | Supprimer la saison ? | Supprimer la saison {label} et ses épisodes ? |
| episode | Supprimer l’épisode ? | Supprimer l’épisode {n} ? |

`ConfirmDeleteDialog` props: `open`, `onOpenChange`, `title`, `description`, `onConfirm`, `busy?`; default confirm label “Supprimer” (destructive variant). Focus initial on Annuler.

Delete/cancel API errors remain in the existing panel `ErrorStrip` (not inside the modal).

## Background & glass

- App shell (`App` root): `min-h-screen`, `background-image: url('/background.jpeg')`, `background-size: cover`, `background-position: center`, preferably `background-attachment: fixed`; do not paint an opaque full-page `bg-background` over it
- Glass tokens:
  - Light: `--ad-glass: rgba(255, 255, 255, 0.42)`; `--ad-glass-blur: 10px`
  - Dark: `--ad-glass: rgba(12, 16, 36, 0.45)` (same blur)
  - Expose `--color-ad-glass` via `@theme inline` for Tailwind `bg-ad-glass`
- Apply glass (`background` + `backdrop-filter`) to: header, URL form section, Jobs panel root, Library panel root
- Nested inner cards may stay more opaque for readability where needed; prefer changing only the primary “zone” surfaces unless nested panels block the effect
- AlertDialog content stays high-contrast / standard shadcn overlay

## Error handling

Unchanged from cancel/delete parent feature: inline `ErrorStrip` for dismiss/cancel/delete failures.

## Testing

- No new backend tests (UI-only)
- Manual check light + dark:
  - Background art visible between and through glass zones
  - Stop control: filled red square, icon-only, cancels immediately
  - Series / season / episode delete opens modal; Annuler / Esc do not delete; Supprimer deletes
  - Modal focus trap and destructive confirm affordance

## Success criteria

1. Stop affordance reads clearly as a red stop control without relying on the word “Arrêter”
2. Library deletes never use the browser `confirm()` dialog
3. Site background image is visible with light frosted panels above it in both themes
