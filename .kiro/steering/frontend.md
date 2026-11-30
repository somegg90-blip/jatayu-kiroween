---
inclusion: fileMatch
fileMatchPattern: "apps/web/src/**"
---

# Frontend Rules (Death Certificate UI)

## Data

- All backend calls go through `src/api/client.ts`. Components never call axios directly.
- `src/types.ts` mirrors `jatayu/src/types.py`. Add new fields as optional (`?`) so older certificates render.
- Poll job progress with one query (`useRepoStatus`). Do not add a second poller for the same job.
- Map errors with `formatApiError()` in `utils.ts`. Add a case there for any new HTTP status the backend returns.

## Honesty in the UI

- Show `NOT VERIFIED` or `NOT MEASURED` when `measured === false` or `buildStatus === 'unknown'`. Never show a green "VERIFIED" badge that the data does not support.
- Show how the time of death was found (`describeTimeOfDeath()`), including when it was a fallback.
- Do not hard-code demo data. Example repositories in `App.tsx` are suggestions the user clicks, not fake results.

## Components

- One component per file in `src/components/`, re-exported from `index.ts`. Files that export components export only components (react-refresh rule); shared helpers go in `utils.ts`.
- Wrap list items in `memo` and derived arrays in `useMemo`. Lists over 100 items render in pages ("Show N more").
- Union switches end in `assertNever()` so a new backend value fails the typecheck.

## Accessibility and layout

- Interactive elements are `<button>` or `<a>`, never a clickable `<div>`. Touch targets are at least 44 px tall on mobile (`min-h-[44px]`).
- Colour is never the only signal: severity and phase also appear as text.
- Charts have a text alternative (`role="img"` with `aria-label`, or `<title>` in SVG).
- Text colour is `text-slate-400` or brighter on the dark background. `text-slate-500` and `text-slate-600` fail contrast.
- Tailwind custom classes live in `src/index.css` under `@layer`. Selectors have no space after the dot (`.panel`, not `. panel`): a stray space silently dropped all panel styling once.
