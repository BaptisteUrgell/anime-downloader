# Supported Sites Help & Public Assets Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a `?` popover next to « Ajouter une saison » listing supported adapters (name + example URL), and clean `frontend/public` (new favicon, delete unused `icons.svg`).

**Architecture:** Static `supportedAdapters` list in the frontend. A `SupportedSitesHelp` component wraps shadcn/Radix Popover + `CircleHelp` trigger and is composed beside the form `h1`. No backend changes.

**Tech Stack:** React 19, Vite, TypeScript, Tailwind v4, shadcn (new-york) + `radix-ui`, Lucide, oxlint

**Spec:** `docs/superpowers/specs/2026-12-01-supported-sites-help-design.md`

## Global Constraints

- Branch: `feat/supported-sites-help-and-favicon` (already created; never commit on `main`)
- French UI copy; English code/docs
- Popover content: **name + example URL only** (no host row, no URL-type row)
- Example URLs are plain text (monospace), **not** clickable `<a href>`
- No `GET /adapters` or other API
- No automated frontend tests required; verify with `npm run build` + manual UI checks
- No inline imports
- Keep user-provided `frontend/public/favicon.svg` from the working tree (already modified)
- Delete unused `frontend/public/icons.svg`

## File structure

| File | Responsibility |
|------|----------------|
| `frontend/public/favicon.svg` | New app favicon (user-provided replacement) |
| `frontend/public/icons.svg` | **Delete** — unused Vite template sprite |
| `frontend/src/components/ui/popover.tsx` | shadcn Popover primitive (`radix-ui`) |
| `frontend/src/lib/supportedAdapters.ts` | Static `{ id, name, exampleUrl }[]` |
| `frontend/src/components/SupportedSitesHelp.tsx` | `?` trigger + popover listing adapters |
| `frontend/src/components/UrlDownloadForm.tsx` | Place help control next to « Ajouter une saison » |

---

### Task 1: Clean public assets (favicon + remove icons.svg)

**Files:**
- Modify: `frontend/public/favicon.svg` (keep working-tree version; stage it)
- Delete: `frontend/public/icons.svg`

**Interfaces:**
- Consumes: none
- Produces: `frontend/public/` contains only assets still needed (`favicon.svg` at minimum); `index.html` continues to reference `/favicon.svg`

- [ ] **Step 1: Confirm favicon is the intended replacement**

```bash
git status frontend/public/
ls -la frontend/public/
```

Expected: `favicon.svg` modified (user replacement), `icons.svg` still present.

- [ ] **Step 2: Delete unused sprite**

```bash
rm frontend/public/icons.svg
```

Verify nothing references it:

```bash
rg 'icons\.svg' frontend/
```

Expected: no matches.

- [ ] **Step 3: Commit**

```bash
git add frontend/public/favicon.svg
git add -u frontend/public/icons.svg
git commit -m "$(cat <<'EOF'
Replace favicon and remove unused public icons sprite.

EOF
)"
```

---

### Task 2: Add Popover UI primitive

**Files:**
- Create: `frontend/src/components/ui/popover.tsx`

**Interfaces:**
- Consumes: `radix-ui` `Popover`, `cn` from `"cn"`
- Produces: `Popover`, `PopoverTrigger`, `PopoverContent`, `PopoverAnchor`, `PopoverHeader`, `PopoverTitle`, `PopoverDescription` (shadcn new-york API)

- [ ] **Step 1: Generate the shadcn popover component**

From `frontend/`:

```bash
npx shadcn add popover --yes
```

Expected: creates `src/components/ui/popover.tsx` using the existing `radix-ui` dependency (no new package required beyond what dry-run showed).

- [ ] **Step 2: Sanity-check the generated file matches project conventions**

Open `frontend/src/components/ui/popover.tsx` and confirm:

- Imports use `Popover as PopoverPrimitive` from `"radix-ui"` (or equivalent namespace import already used by other UI primitives)
- `cn` import matches siblings (`from "cn"` or `from "@/lib/utils"` re-export — both OK if consistent with generated shadcn output and `utils.ts`)
- No `"use client"` directive needed (Vite SPA)
- Exports include at least `Popover`, `PopoverTrigger`, `PopoverContent`

If `npx shadcn add` fails, create `frontend/src/components/ui/popover.tsx` with this content:

```tsx
import * as React from "react"
import { Popover as PopoverPrimitive } from "radix-ui"

import { cn } from "cn"

function Popover({
  ...props
}: React.ComponentProps<typeof PopoverPrimitive.Root>) {
  return <PopoverPrimitive.Root data-slot="popover" {...props} />
}

function PopoverTrigger({
  ...props
}: React.ComponentProps<typeof PopoverPrimitive.Trigger>) {
  return <PopoverPrimitive.Trigger data-slot="popover-trigger" {...props} />
}

function PopoverContent({
  className,
  align = "center",
  sideOffset = 4,
  ...props
}: React.ComponentProps<typeof PopoverPrimitive.Content>) {
  return (
    <PopoverPrimitive.Portal>
      <PopoverPrimitive.Content
        data-slot="popover-content"
        align={align}
        sideOffset={sideOffset}
        className={cn(
          "z-50 w-72 origin-(--radix-popover-content-transform-origin) rounded-md border bg-popover p-4 text-popover-foreground shadow-md outline-hidden data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2 data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2 data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95 data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95",
          className
        )}
        {...props}
      />
    </PopoverPrimitive.Portal>
  )
}

function PopoverAnchor({
  ...props
}: React.ComponentProps<typeof PopoverPrimitive.Anchor>) {
  return <PopoverPrimitive.Anchor data-slot="popover-anchor" {...props} />
}

function PopoverHeader({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="popover-header"
      className={cn("flex flex-col gap-1 text-sm", className)}
      {...props}
    />
  )
}

function PopoverTitle({ className, ...props }: React.ComponentProps<"div">) {
  return (
    <div
      data-slot="popover-title"
      className={cn("font-medium", className)}
      {...props}
    />
  )
}

function PopoverDescription({
  className,
  ...props
}: React.ComponentProps<"p">) {
  return (
    <p
      data-slot="popover-description"
      className={cn("text-muted-foreground", className)}
      {...props}
    />
  )
}

export {
  Popover,
  PopoverTrigger,
  PopoverContent,
  PopoverAnchor,
  PopoverHeader,
  PopoverTitle,
  PopoverDescription,
}
```

- [ ] **Step 3: Typecheck**

```bash
cd frontend && npm run build
```

Expected: TypeScript build succeeds (or only fails on unrelated pre-existing issues — popover itself must typecheck).

- [ ] **Step 4: Commit**

```bash
git add frontend/src/components/ui/popover.tsx frontend/package.json frontend/package-lock.json
git commit -m "$(cat <<'EOF'
Add shadcn Popover UI primitive.

EOF
)"
```

Only stage `package.json` / lockfile if `shadcn add` actually changed them.

---

### Task 3: Supported adapters data + help popover + wire into form

**Files:**
- Create: `frontend/src/lib/supportedAdapters.ts`
- Create: `frontend/src/components/SupportedSitesHelp.tsx`
- Modify: `frontend/src/components/UrlDownloadForm.tsx`

**Interfaces:**
- Consumes: `Popover*` from `@/components/ui/popover`, `Button` from `@/components/ui/button`, `CircleHelp` from `lucide-react`
- Produces:
  - `export type SupportedAdapter = { id: string; name: string; exampleUrl: string }`
  - `export const supportedAdapters: SupportedAdapter[]`
  - `export function SupportedSitesHelp(): JSX.Element`

- [ ] **Step 1: Add static adapter list**

Create `frontend/src/lib/supportedAdapters.ts`:

```ts
export type SupportedAdapter = {
  id: string;
  name: string;
  exampleUrl: string;
};

/** Keep in sync with README / backend AdapterRegistry. */
export const supportedAdapters: SupportedAdapter[] = [
  {
    id: 'anime-sama',
    name: 'Anime-Sama',
    exampleUrl:
      'https://anime-sama.to/catalogue/hells-paradise/saison1/vostfr/',
  },
];
```

- [ ] **Step 2: Implement `SupportedSitesHelp`**

Create `frontend/src/components/SupportedSitesHelp.tsx`:

```tsx
import { CircleHelp } from 'lucide-react';

import { Button } from '@/components/ui/button';
import {
  Popover,
  PopoverContent,
  PopoverHeader,
  PopoverTitle,
  PopoverTrigger,
} from '@/components/ui/popover';
import { supportedAdapters } from '@/lib/supportedAdapters';

export function SupportedSitesHelp() {
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className="size-8 rounded-full text-muted-foreground hover:text-foreground"
          aria-label="Sites supportés"
        >
          <CircleHelp className="size-5" aria-hidden />
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-80">
        <PopoverHeader>
          <PopoverTitle>Sites supportés</PopoverTitle>
        </PopoverHeader>
        <ul className="mt-3 space-y-3">
          {supportedAdapters.map((adapter) => (
            <li key={adapter.id} className="space-y-1">
              <p className="text-sm font-medium text-foreground">{adapter.name}</p>
              <p className="break-all font-mono text-xs text-muted-foreground">
                {adapter.exampleUrl}
              </p>
            </li>
          ))}
        </ul>
      </PopoverContent>
    </Popover>
  );
}
```

Important: `exampleUrl` must be rendered as text inside `<p>` / `<span>`, never as `<a href={...}>`.

If `Button` does not support `asChild` the same way after shadcn updates, wrap with `PopoverTrigger` without `asChild` and style the trigger as a ghost icon button instead — keep `aria-label="Sites supportés"`.

- [ ] **Step 3: Wire into `UrlDownloadForm`**

In `frontend/src/components/UrlDownloadForm.tsx`:

1. Add import:

```tsx
import { SupportedSitesHelp } from '@/components/SupportedSitesHelp';
```

2. Replace the standalone `h1` block so the title and help sit on one row. Current:

```tsx
      <h1 className="mt-2 font-display text-[32px] font-normal tracking-tight text-foreground">
        Ajouter une saison
      </h1>
```

Change to:

```tsx
      <div className="mt-2 flex items-center gap-2">
        <h1 className="font-display text-[32px] font-normal tracking-tight text-foreground">
          Ajouter une saison
        </h1>
        <SupportedSitesHelp />
      </div>
```

Do not move `mt-2` onto the `h1` alone in a way that breaks spacing with the eyebrow above; keep vertical rhythm with the wrapper.

- [ ] **Step 4: Build + lint**

```bash
cd frontend && npm run build && npm run lint
```

Expected: both succeed.

- [ ] **Step 5: Manual UI check**

```bash
cd frontend && npm run dev
```

Open the UI and verify:

1. Circled `?` appears beside « Ajouter une saison »
2. Click opens popover titled « Sites supportés » with Anime-Sama + example URL (not a link)
3. Escape / outside click / second click closes popover
4. Opening the popover does not clear the URL field or preview state
5. Browser tab shows the new favicon
6. Light and dark themes both look fine

- [ ] **Step 6: Commit**

```bash
git add frontend/src/lib/supportedAdapters.ts \
  frontend/src/components/SupportedSitesHelp.tsx \
  frontend/src/components/UrlDownloadForm.tsx
git commit -m "$(cat <<'EOF'
Add supported sites help popover next to download title.

EOF
)"
```

---

## Spec coverage checklist

| Spec requirement | Task |
|------------------|------|
| `?` next to « Ajouter une saison » | Task 3 |
| Popover open/close (click, Escape, outside) | Task 2 + 3 (Radix Popover behavior) |
| Name + example URL only, non-clickable | Task 3 |
| Static list, no API | Task 3 |
| Keep new favicon | Task 1 |
| Delete `icons.svg` | Task 1 |
| Manual verification; no e2e suite | Task 3 Step 5 |
