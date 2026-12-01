# Stop Button, Delete Confirm Modal & Glass Background Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Restyle Arrêter as a filled red stop icon, replace library `window.confirm` with an AlertDialog, and put `background.jpeg` behind light frosted glass UI zones.

**Architecture:** Keep existing cancel/delete API wiring. Add CSS glass tokens + shell background on `App`, restyle four zone surfaces, restyle the Jobs cancel button, add shadcn-style `alert-dialog` + `ConfirmDeleteDialog`, and drive library deletes through `pendingDelete` state.

**Tech Stack:** React 19, Vite, Tailwind v4, shadcn/radix-ui (`AlertDialog`), Lucide, TanStack Query (existing mutations)

## Global Constraints

- Spec: `docs/superpowers/specs/2026-12-01-stop-confirm-glass-ui-design.md`
- Branch: `feat/stop-confirm-glass-ui` (never commit on `main`)
- No backend / OpenAPI changes
- No confirm modal on job cancel — stop is immediate
- Delete confirm covers series, season, and episode only
- Glass density: light `rgba(255,255,255,0.42)` / dark `rgba(12,16,36,0.45)` + `10px` blur
- Background asset path: `/background.jpeg` (file already committed at `frontend/public/background.jpeg`)
- Modal copy FR as in spec; confirm label `Supprimer`; busy label `Suppression…`
- All commits on `feat/stop-confirm-glass-ui`

---

## File structure

| File | Responsibility |
|------|----------------|
| `frontend/src/index.css` | `--ad-glass`, `--ad-glass-blur`; `@theme` color |
| `frontend/src/App.tsx` | Shell background image; remove opaque full-page `bg-background` |
| `frontend/src/components/AppHeader.tsx` | Glass header surface |
| `frontend/src/components/UrlDownloadForm.tsx` | Glass form section |
| `frontend/src/components/JobsPanel.tsx` | Glass panel + icon-only filled red stop |
| `frontend/src/components/LibraryPanel.tsx` | Glass panel + `pendingDelete` → modal |
| `frontend/src/components/ui/alert-dialog.tsx` | Radix AlertDialog primitives (shadcn-style) |
| `frontend/src/components/ConfirmDeleteDialog.tsx` | Reusable confirm wrapper |

No new automated frontend test suite (project has none). Each task gates on `npm run build` and a short manual checklist.

---

### Task 1: Glass tokens + app shell background

**Files:**
- Modify: `frontend/src/index.css`
- Modify: `frontend/src/App.tsx`

**Interfaces:**
- Produces: CSS vars `--ad-glass`, `--ad-glass-blur`; Tailwind color `ad-glass` → class `bg-ad-glass`
- Produces: App root uses `/background.jpeg` as cover/fixed background

- [ ] **Step 1: Add glass tokens to `index.css`**

In `@theme inline`, after the existing `--color-ad-*` entries, add:

```css
    --color-ad-glass: var(--ad-glass);
```

In `:root`, after `--ad-track`, add:

```css
    --ad-glass: rgba(255, 255, 255, 0.42);
    --ad-glass-blur: 10px;
```

In `.dark`, after `--ad-track`, add:

```css
    --ad-glass: rgba(12, 16, 36, 0.45);
    --ad-glass-blur: 10px;
```

Add a utility class in `@layer base` (or after it) so blur is consistent:

```css
.ad-glass {
    background-color: var(--ad-glass);
    backdrop-filter: blur(var(--ad-glass-blur));
    -webkit-backdrop-filter: blur(var(--ad-glass-blur));
}
```

- [ ] **Step 2: Wire shell background in `App.tsx`**

Replace the root wrapper className so the page no longer paints opaque `bg-background` over the art:

```tsx
      <div className="min-h-screen bg-[url('/background.jpeg')] bg-cover bg-center bg-fixed text-foreground font-sans">
```

Keep `QueryClientProvider` and children unchanged.

- [ ] **Step 3: Typecheck / build**

Run: `cd frontend && npm run build`

Expected: PASS (exit 0). If Tailwind complains about `bg-[url(...)]`, keep the arbitrary value or move the background to a small CSS class `.ad-app-shell` in `index.css` with `background-image: url('/background.jpeg'); background-size: cover; background-position: center; background-attachment: fixed;` and use `className="ad-app-shell min-h-screen ..."`.

- [ ] **Step 4: Manual spot-check**

Run: `cd frontend && npm run dev`  
Open the app: you should see `background.jpeg` behind the still-opaque cards (glass not applied yet). Toggle light/dark — image still visible in gaps.

- [ ] **Step 5: Commit**

```bash
git add frontend/src/index.css frontend/src/App.tsx
git commit -m "Add glass tokens and site background image shell."
```

---

### Task 2: Apply glass to UI zones

**Files:**
- Modify: `frontend/src/components/AppHeader.tsx`
- Modify: `frontend/src/components/UrlDownloadForm.tsx`
- Modify: `frontend/src/components/JobsPanel.tsx`
- Modify: `frontend/src/components/LibraryPanel.tsx`

**Interfaces:**
- Consumes: `.ad-glass` utility from Task 1
- Produces: Primary zone surfaces use glass instead of opaque `bg-card`

- [ ] **Step 1: Restyle zone roots**

Replace `bg-card` with `ad-glass` on these exact elements only (leave nested inner `bg-card` job rows / series rows as-is for readability):

`AppHeader.tsx` header:

```tsx
    <header className="border-b border-border ad-glass">
```

`UrlDownloadForm.tsx` outer section:

```tsx
    <section className="rounded-[7px] border border-border ad-glass p-8">
```

`JobsPanel.tsx` outer section (the one wrapping the whole panel, not each job `li`):

```tsx
    <section className="rounded-[7px] border border-border ad-glass">
```

`LibraryPanel.tsx` outer section (the panel wrapper, not each series `li`):

```tsx
    <section className="rounded-[7px] border border-border ad-glass">
```

- [ ] **Step 2: Build**

Run: `cd frontend && npm run build`  
Expected: PASS

- [ ] **Step 3: Manual check light + dark**

Confirm header / form / Jobs / Library look frosted and the art shows through (~light density). Nested job cards and series rows may stay more opaque.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/AppHeader.tsx frontend/src/components/UrlDownloadForm.tsx frontend/src/components/JobsPanel.tsx frontend/src/components/LibraryPanel.tsx
git commit -m "Apply light frosted glass to primary UI zones."
```

---

### Task 3: Filled red stop icon (JobsPanel)

**Files:**
- Modify: `frontend/src/components/JobsPanel.tsx` (cancel button block ~lines 403–416)

**Interfaces:**
- Consumes: existing `cancelMutation`, `showCancel`, `dismissBusy`
- Produces: icon-only stop control; no confirm; no “Arrêter” text

- [ ] **Step 1: Replace the cancel button markup**

Replace the `{showCancel ? ( ... ) : null}` button with:

```tsx
                      {showCancel ? (
                        <Button
                          type="button"
                          variant="ghost"
                          size="icon-xs"
                          className="bg-ad-err-bg text-ad-err-fg hover:bg-ad-err-bg/80 hover:text-ad-err-fg"
                          disabled={dismissBusy}
                          aria-label="Arrêter le téléchargement"
                          onClick={() =>
                            cancelMutation.mutate({ path: { id: job.id } })
                          }
                        >
                          <Square className="size-3 fill-current" aria-hidden />
                        </Button>
                      ) : null}
```

Do not wrap in a confirm dialog. Keep `Square` import from `lucide-react`.

- [ ] **Step 2: Build**

Run: `cd frontend && npm run build`  
Expected: PASS

- [ ] **Step 3: Manual check**

With a pending/running job: control is a filled red square on soft red background, no “Arrêter” label; click cancels immediately.

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/JobsPanel.tsx
git commit -m "Restyle job cancel as filled red stop icon."
```

---

### Task 4: AlertDialog primitive + ConfirmDeleteDialog

**Files:**
- Create: `frontend/src/components/ui/alert-dialog.tsx`
- Create: `frontend/src/components/ConfirmDeleteDialog.tsx`

**Interfaces:**
- Produces `ConfirmDeleteDialog` props:

```ts
type ConfirmDeleteDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  onConfirm: () => void
  busy?: boolean
  confirmLabel?: string
}
```

- Default `confirmLabel`: `"Supprimer"`
- When `busy`: confirm disabled; label `"Suppression…"`
- Annuler uses `AlertDialogCancel`; confirm uses `AlertDialogAction` + `variant="destructive"` via `Button`/`buttonVariants`

- [ ] **Step 1: Create `frontend/src/components/ui/alert-dialog.tsx`**

Match the project’s radix-ui import style (`Popover` uses `import { Popover as PopoverPrimitive } from "radix-ui"`). Full file:

```tsx
import * as React from "react"
import { AlertDialog as AlertDialogPrimitive } from "radix-ui"

import { cn } from "cn"
import { buttonVariants } from "@/components/ui/button"

function AlertDialog({
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Root>) {
  return <AlertDialogPrimitive.Root data-slot="alert-dialog" {...props} />
}

function AlertDialogTrigger({
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Trigger>) {
  return (
    <AlertDialogPrimitive.Trigger data-slot="alert-dialog-trigger" {...props} />
  )
}

function AlertDialogPortal({
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Portal>) {
  return (
    <AlertDialogPrimitive.Portal data-slot="alert-dialog-portal" {...props} />
  )
}

function AlertDialogOverlay({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Overlay>) {
  return (
    <AlertDialogPrimitive.Overlay
      data-slot="alert-dialog-overlay"
      className={cn(
        "fixed inset-0 z-50 bg-black/50 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=open]:animate-in data-[state=open]:fade-in-0",
        className,
      )}
      {...props}
    />
  )
}

function AlertDialogContent({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Content>) {
  return (
    <AlertDialogPortal>
      <AlertDialogOverlay />
      <AlertDialogPrimitive.Content
        data-slot="alert-dialog-content"
        className={cn(
          "fixed top-[50%] left-[50%] z-50 grid w-full max-w-[calc(100%-2rem)] translate-x-[-50%] translate-y-[-50%] gap-4 rounded-lg border bg-background p-6 shadow-lg duration-200 sm:max-w-lg data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95",
          className,
        )}
        {...props}
      />
    </AlertDialogPortal>
  )
}

function AlertDialogHeader({
  className,
  ...props
}: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="alert-dialog-header"
      className={cn("flex flex-col gap-2 text-center sm:text-left", className)}
      {...props}
    />
  )
}

function AlertDialogFooter({
  className,
  ...props
}: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="alert-dialog-footer"
      className={cn(
        "flex flex-col-reverse gap-2 sm:flex-row sm:justify-end",
        className,
      )}
      {...props}
    />
  )
}

function AlertDialogTitle({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Title>) {
  return (
    <AlertDialogPrimitive.Title
      data-slot="alert-dialog-title"
      className={cn("text-lg font-semibold", className)}
      {...props}
    />
  )
}

function AlertDialogDescription({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Description>) {
  return (
    <AlertDialogPrimitive.Description
      data-slot="alert-dialog-description"
      className={cn("text-sm text-muted-foreground", className)}
      {...props}
    />
  )
}

function AlertDialogAction({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Action>) {
  return (
    <AlertDialogPrimitive.Action
      data-slot="alert-dialog-action"
      className={cn(buttonVariants(), className)}
      {...props}
    />
  )
}

function AlertDialogCancel({
  className,
  ...props
}: React.ComponentProps<typeof AlertDialogPrimitive.Cancel>) {
  return (
    <AlertDialogPrimitive.Cancel
      data-slot="alert-dialog-cancel"
      className={cn(buttonVariants({ variant: "outline" }), className)}
      {...props}
    />
  )
}

export {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogOverlay,
  AlertDialogPortal,
  AlertDialogTitle,
  AlertDialogTrigger,
}
```

If TypeScript complains that `AlertDialogPrimitive.Root` (etc.) is missing, inspect `radix-ui` exports and mirror whatever shape `Popover` uses (`PopoverPrimitive.Root`). Prefer fixing imports over inventing a second pattern.

- [ ] **Step 2: Create `frontend/src/components/ConfirmDeleteDialog.tsx`**

```tsx
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { buttonVariants } from '@/components/ui/button'
import { cn } from 'cn'

export type ConfirmDeleteDialogProps = {
  open: boolean
  onOpenChange: (open: boolean) => void
  title: string
  description: string
  onConfirm: () => void
  busy?: boolean
  confirmLabel?: string
}

export function ConfirmDeleteDialog({
  open,
  onOpenChange,
  title,
  description,
  onConfirm,
  busy = false,
  confirmLabel = 'Supprimer',
}: ConfirmDeleteDialogProps) {
  return (
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>{title}</AlertDialogTitle>
          <AlertDialogDescription>{description}</AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel disabled={busy}>Annuler</AlertDialogCancel>
          <AlertDialogAction
            className={cn(buttonVariants({ variant: 'destructive' }))}
            disabled={busy}
            onClick={(event) => {
              event.preventDefault()
              onConfirm()
            }}
          >
            {busy ? 'Suppression…' : confirmLabel}
          </AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}
```

Note: `preventDefault` on Action avoids Radix auto-close racing the async mutation; `LibraryPanel` clears `pendingDelete` in `onSuccess` / when the user dismisses. Also call `onOpenChange(false)` from the parent when appropriate, or clear state in `onOpenChange` when `open` becomes false. Prefer parent-owned close on cancel via `onOpenChange`.

- [ ] **Step 3: Build**

Run: `cd frontend && npm run build`  
Expected: PASS

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/ui/alert-dialog.tsx frontend/src/components/ConfirmDeleteDialog.tsx
git commit -m "Add AlertDialog primitive and ConfirmDeleteDialog."
```

---

### Task 5: Wire LibraryPanel deletes to the modal

**Files:**
- Modify: `frontend/src/components/LibraryPanel.tsx`

**Interfaces:**
- Consumes: `ConfirmDeleteDialog` from Task 4
- Produces: no remaining `confirm(` calls in this file
- State:

```ts
type PendingDelete =
  | null
  | {
      kind: 'series' | 'season' | 'episode'
      id: string
      title: string
      description: string
    }
```

- [ ] **Step 1: Add state + dialog + handlers**

Near other `useState` hooks in `LibraryPanel`, add:

```tsx
  const [pendingDelete, setPendingDelete] = useState<PendingDelete>(null)
```

Add the type (top of file or above the component):

```tsx
type PendingDelete =
  | null
  | {
      kind: 'series' | 'season' | 'episode'
      id: string
      title: string
      description: string
    }
```

Import `ConfirmDeleteDialog`.

Add a confirm handler inside the component:

```tsx
  const confirmPendingDelete = () => {
    if (!pendingDelete) return
    switch (pendingDelete.kind) {
      case 'series':
        deleteSeriesMut.mutate(
          { path: { id: pendingDelete.id } },
          { onSettled: () => setPendingDelete(null) },
        )
        break
      case 'season':
        deleteSeasonMut.mutate(
          { path: { id: pendingDelete.id } },
          { onSettled: () => setPendingDelete(null) },
        )
        break
      case 'episode':
        deleteEpisodeMut.mutate(
          { path: { id: pendingDelete.id } },
          { onSettled: () => setPendingDelete(null) },
        )
        break
      default: {
        const exhaustiveCheck: never = pendingDelete.kind
        return exhaustiveCheck
      }
    }
  }
```

Render once near the end of the section (before closing `</section>`):

```tsx
      <ConfirmDeleteDialog
        open={pendingDelete != null}
        onOpenChange={(open) => {
          if (!open && !deleteBusy) setPendingDelete(null)
        }}
        title={pendingDelete?.title ?? ''}
        description={pendingDelete?.description ?? ''}
        busy={deleteBusy}
        onConfirm={confirmPendingDelete}
      />
```

- [ ] **Step 2: Replace the three `confirm(...)` trash handlers**

Series trash `onClick`:

```tsx
                      onClick={(e) => {
                        e.stopPropagation()
                        setPendingDelete({
                          kind: 'series',
                          id: series.id,
                          title: 'Supprimer la série ?',
                          description: `Supprimer « ${series.title} » et tous ses fichiers ?`,
                        })
                      }}
```

Season trash `onClick`:

```tsx
                                onClick={(e) => {
                                  e.stopPropagation()
                                  setPendingDelete({
                                    kind: 'season',
                                    id: season.id,
                                    title: 'Supprimer la saison ?',
                                    description: `Supprimer la saison ${seasonLabel} et ses épisodes ?`,
                                  })
                                }}
```

Episode trash `onClick`:

```tsx
                                        onClick={(e) => {
                                          e.stopPropagation()
                                          setPendingDelete({
                                            kind: 'episode',
                                            id: ep.id,
                                            title: "Supprimer l'épisode ?",
                                            description: `Supprimer l'épisode ${ep.number} ?`,
                                          })
                                        }}
```

- [ ] **Step 3: Grep for leftover browser confirms**

Run: `rg "confirm\\(" frontend/src/components/LibraryPanel.tsx`  
Expected: no matches

- [ ] **Step 4: Build**

Run: `cd frontend && npm run build`  
Expected: PASS

- [ ] **Step 5: Manual check**

- Open delete on series / season / episode → in-app modal (not browser popup)
- Annuler / Esc → no delete
- Supprimer → mutation runs; busy shows `Suppression…`
- Errors still appear in `ErrorStrip`

- [ ] **Step 6: Commit**

```bash
git add frontend/src/components/LibraryPanel.tsx
git commit -m "Replace library delete confirms with AlertDialog modal."
```

---

### Task 6: End-to-end manual verification

**Files:** none (verification only)

- [ ] **Step 1: Run app**

`cd frontend && npm run build && npm run dev` (backend up if testing live cancel/delete)

- [ ] **Step 2: Checklist**

- [ ] Light: background art visible; four zones frosted (~42%)
- [ ] Dark: same with dark glass
- [ ] Arrêter: filled red square, icon-only, immediate cancel
- [ ] Delete série / saison / épisode: AlertDialog; Annuler/Esc safe; Supprimer works
- [ ] No `window.confirm` anywhere in library flow

- [ ] **Step 3: Final commit only if verification drove small fixes**

If fixes were needed, commit them with a message that states what was fixed. Otherwise no empty commit.

---

## Spec coverage self-check

| Spec requirement | Task |
|------------------|------|
| Stop icon-only filled red soft | Task 3 |
| No cancel confirm | Task 3 |
| AlertDialog for series/season/episode | Tasks 4–5 |
| FR copy + busy label | Tasks 4–5 |
| `background.jpeg` shell | Task 1 |
| Glass ~42% / dark translucent + 10px blur | Tasks 1–2 |
| Modal opaque/readable | Task 4 (`bg-background` content) |
| ErrorStrip unchanged | Task 5 (no change to error paths) |
| Manual light/dark verify | Tasks 1–3, 5–6 |
