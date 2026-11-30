# Supported Sites Help & Public Assets Cleanup — Design Spec

**Date:** 2026-12-01  
**Status:** Approved  
**Branch:** `feat/supported-sites-help-and-favicon`

## Goals

- Give users a permanent, in-UI reference of supported download sources (adapters) with an example URL each
- Surface that help next to the download form title via a circled `?` control and a lightweight popover
- Clean `frontend/public` of unused Vite leftovers and ship the new app favicon already prepared in the working tree

## Non-goals

- Backend `GET /adapters` (or any API) for adapter metadata
- Clickable external links to source sites
- Separate host / URL-type fields in the popover (name + example only)
- Modal / dialog, footer section, or dedicated “about” page
- Playwright / e2e suite for this UI affordance

## Context

The app is a single-page French UI: header, `UrlDownloadForm` (“Ajouter une saison”), then jobs + library. Only Anime-Sama is supported today (`anime-sama.to`, season page URL). The root README documents adapters; the UI only hints via the input placeholder.

`frontend/public` currently holds:

- `favicon.svg` — replaced by the user (already in git diff); `index.html` already points at `/favicon.svg`
- `icons.svg` — unused Vite template sprite (Bluesky/Discord/etc.); not referenced by `index.html` or `src/`

## Approach

Popover anchored on a help button next to the form title, fed by a static frontend list. Same branch also deletes unused public assets and keeps the new favicon.

## Interaction

In `UrlDownloadForm`, place a circled help icon (`CircleHelp` from Lucide, or equivalent) beside the `h1` “Ajouter une saison”:

- Accessible control: `aria-label` such as « Sites supportés »
- Click / Enter / Space opens a popover anchored to the icon
- Escape, outside click, or toggling the control again closes it
- Opening/closing must not reset the URL field, preview state, or submit flow

## Popover content

Panel title: **Sites supportés**.

For each supported adapter, show only:

| Field | Example |
|-------|---------|
| Name | Anime-Sama |
| Example URL | `https://anime-sama.to/catalogue/hells-paradise/saison1/vostfr/` (monospace, plain text, not a link) |

No host row, no “URL type” row, no external `<a href>`.

## Components & data

- Static list, e.g. `supportedAdapters: { id, name, exampleUrl }[]`, kept in sync manually with README / backend registry (single entry today: `anime-sama`)
- New component (e.g. `SupportedSitesHelp`) owns the trigger + popover; composed next to the form `h1`
- Prefer adding a shadcn/Radix **Popover** UI primitive under `frontend/src/components/ui/` (none exists yet; only `button`, `card`, `input`). Style consistent with existing card/border tokens
- No new OpenAPI surface or TanStack Query usage

## Public assets

- Keep the user-provided `frontend/public/favicon.svg` (working-tree replacement)
- Delete unused `frontend/public/icons.svg`
- Leave `index.html` favicon link as-is unless the new asset requires a different type/path (current: `image/svg+xml` → `/favicon.svg`)

## Testing

- Manual: open/close popover (click, Escape, outside); content shows Anime-Sama name + example; light/dark; narrow viewport; favicon loads in the browser tab; `icons.svg` gone and unreferenced
- Automated: none required for this change

## Acceptance

- `?` control visible next to « Ajouter une saison »
- Popover lists each static adapter with name + non-clickable example URL
- `frontend/public` contains only assets still needed (`favicon.svg` at minimum); `icons.svg` removed
- New favicon appears as the tab icon

## Out of scope later (optional follow-ups)

- Drive the list from a backend adapters endpoint when multiple sources are added often
- Richer metadata (host, season-only constraint) if product copy needs it again
