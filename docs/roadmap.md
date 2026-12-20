# Roadmap / known scope limits

## Done

- (2026-12-19, round 2) Fixed duplicated section-title numbering across
  every widget (the number was baked into both the locale string and the
  JSX); titles are now one size larger (`text-lg`) and carry no number.
- Comparison widget's second chart changed from areal-density efficiency
  to (mu/rho)eff vs. energy per the user's request, and both comparison
  charts got a real bugfix: the Y axis's `unit` prop was producing garbled
  tick labels (recharts does not handle long unit suffixes combined with
  tight margins well) -- replaced with `tickFormatter` and increased chart
  margins/height so the legend no longer sits flush against the border.
- Cost module extended with a shipping fee (per kg of scheme weight) and
  a labor fee (flat per batch), both included in the total; cost-result
  table headers are now localized (zh/en) with units in the label instead
  of hardcoded English.
- Added a cost-breakdown stacked-bar chart (raw material / processing /
  aux / shipping / labor / fixed, per scheme) and a lead-equivalent
  prediction bar chart (Pb per scheme/condition with a 1-sigma error bar).
- Confirmed the cost module (and its ⑦.1 solvers) was already positioned
  before the export module in `page.tsx` -- no reordering was needed.

- Target-shielding back-calculation, single/multi-energy layer-thickness
  optimisation (exact bounded-LP vertex enumeration, verified against
  brute-force grid search in `tests/test_optimize.py`), each with a
  per-layer thickness bar chart in the UI.
- Auto-generated narrative "analysis conclusions" (`models/narrative.py`,
  tested in `tests/test_narrative.py`), included as a sheet in the
  exported Excel report.
- Native Excel charts on the shielding-comparison sheet: shielding % vs.
  energy (line) and areal-density efficiency vs. energy (line, replacing
  an earlier grouped-bar chart per user feedback).
- Cost module rewritten (2026-12-19) around automatic, single-source
  inputs: total weight per scheme is derived from the same layer
  thicknesses/areal densities shown in ⑤, not re-entered; raw-material
  price rows auto-fill from each coating's parsed composition; a
  multi-layer scheme's cost is the sum of each layer costed
  independently; auxiliary materials are exactly name/price/unit. See
  `tests/test_cost.py`.
- Fixed a real bug where confirming a measured-data import crashed
  immediately afterward (the CSV-import code built a `MeasuredPoint`
  with mismatched/missing field names -- `layers` vs `layers_text`,
  and `areal_density_gm2`/`thickness_mm` were never parsed at all).
- Fixed duplicated section numbering (e.g. "① ①") caused by the number
  being baked into both the locale string and the widget's JSX.
- Removed the old no-build HTML/JS frontend (`src/phyx_shield/server/
  static/`) -- `apps/web` (Next.js) is now the only frontend this repo
  ships. If you relied on the no-build fallback, a previous git tag/
  commit still has it; it is not maintained going forward.
- One-click start for both backend and frontend: `python scripts/start.py`
  (or `scripts/run.sh` / `scripts/run.bat`), which also runs `npm install`
  in `apps/web` on first use.
- Rewrote both READMEs with full installation/usage/API/troubleshooting
  sections.

## Not yet ported (tracked here, not silently dropped)

- [ ] Three.js-based photon-path visualizer.
- [ ] Multi-tenant session isolation / authentication (current `Session`
      store is in-process, unauthenticated -- fine for a single trusted
      user locally/on an intranet, not for a public multi-user deployment).
- [ ] Charts beyond ⑤ (shielding comparison) and the optimizer's
      per-layer thickness chart -- cost breakdown and lead-equivalent
      results are tables only so far.
- [ ] Dark/light theme toggle in the Next.js UI (CSS variables for both
      exist in `apps/web/src/app/globals.css`; wiring a toggle is a good
      first contribution).
- [ ] Automated frontend tests (Vitest/Playwright) -- the backend has a
      pytest suite; the frontend does not yet.
- [ ] The optimisers operate on raw-material cost only (fixed/overhead
      fees and auxiliary materials don't change *where* the optimum is,
      so they're intentionally excluded from the optimisation objective
      -- but are included in the full quotation from `/api/cost/compute`).

Contributions implementing any of the above are very welcome -- please open
an issue describing the approach before a large PR.
