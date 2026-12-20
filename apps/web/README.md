# Phy-X Shielding Toolkit -- Web UI (Next.js)

A modern, component-based UI for the Phy-X Shielding Toolkit backend
(`../../src/phyx_shield`), built with **Next.js 14 (App Router) + TypeScript
+ Tailwind CSS + shadcn/ui-style components**, loosely following
**Feature-Sliced Design (FSD)** layering:

```
src/
  app/        FSD "app" layer: Next.js routes, layout, global CSS, providers.
  widgets/    One widget per tool section (①-⑧): composes entities + shared
              UI into a complete, self-contained card. Each widget also
              owns its own local form state and API calls -- for this
              project's size, folding "features" directly into each
              widget (rather than a separate features/ layer per form)
              avoids indirection without real reuse benefit. If a feature
              genuinely needs to be reused across widgets later, promote
              it into its own features/<name>/ slice.
  entities/   Cross-widget business state: `entities/workspace` holds the
              session's coatings/energy-grid/scheme list that ⑤⑥⑦ all read.
  shared/     Framework-agnostic building blocks: the typed API client
              (`shared/lib/api.ts`, one function per backend route),
              the i18n provider, the session-id hook, and the shadcn-style
              UI primitives (`shared/ui/*`).
```

**This UI performs no computation and holds no secret data** -- it is a
thin client over the FastAPI backend's REST API (`/api/*`), which is
where all physics/cost/optimisation logic and the encrypted core dataset
live. See the backend's top-level README for the security architecture.

## Setup

The easiest way to run this is the repo-level one-click launcher, which
starts the backend AND this frontend together (installing `npm`
dependencies here automatically on first run):

```bash
cd ../..
python scripts/start.py
```

To run just this frontend against a backend already running elsewhere:

```bash
npm install
npm run dev
```

By default, API routes are proxied to `http://127.0.0.1:8765` (see
`next.config.mjs` -- override with `API_PROXY_TARGET` if your backend
runs elsewhere). Then open `http://localhost:3000`.

## Known limitations of this UI (vs. the original browser prototype)

- Charts cover the ⑤ shielding comparison (shielding % and areal-density
  efficiency, both line charts via Recharts) and the ⑦.1 optimizer results
  (per-layer thickness bar chart) -- other sections are tables, not yet charted.
- No dark/light toggle wired up yet (CSS variables for both exist in
  `globals.css`; toggling the `dark` class on `<html>` is all that's
  needed -- a good first contribution).
- This code has **not been run through `npm install && npm run build`**
  in the environment that generated it (no Node.js toolchain was
  available there) -- it follows standard Next.js/TypeScript/Tailwind
  conventions carefully, but please treat the first `npm run dev` as
  the real test and report/fix anything that doesn't compile.
