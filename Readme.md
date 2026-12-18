# TRAPP2-PORT — Portfolio Backend Repo

Durable, cross-device store for the **Valuatio portfolio**: holdings, watchlists, the full transaction ledger, cash position, and the GoodGlobe Index. This is the portfolio counterpart to the trading-bot repo (TRAPP2-BOT) — it keeps your portfolio data safe outside the browser so it survives a cleared cache or a move to a new device.

## Why this repo exists

Valuatio stores your portfolio in the browser's `localStorage`. That's fast, but it's per-device and can be wiped by clearing site data. This repo is the **source of truth**: you export a single JSON snapshot from the app, commit it here, and import it on any device to restore everything.

## How data flows (since z226, 2026-12-18)

1. **The app writes Supabase.** Signed in under Data Sources → Portfolio sign-in, the app upserts every change to `portfolio_positions` (PORT + ANALYTICS project). That table is owner-only: anon and other accounts can't read or change it.
2. **Supabase → this repo, hourly.** `Export Supabase → portfolio_data.json` (`pipeline/export_port_from_supabase.py`, :50 every hour) rebuilds `data/portfolio_data.json` from the table in the app's own snapshot shape and commits it when something changed (`[skip ci]`). The file is stamped `"source": "supabase-export"`.
3. **This repo → Supabase, only on purpose.** `Push PORT → Supabase` pushes the file when the app's **Save to Repo** (or a hand edit) commits it. Scheduled runs skip a file older than 36 h, and never push back a `supabase-export` copy (its reconcile step could delete rows the app added since). `PORT_SYNC_FORCE=1` overrides.
4. **Restore:** ⤒ **Import from Repo** in the app reads:
```
https://raw.githubusercontent.com/TheMostLocal/TRAPP2-PORT/main/data/portfolio_data.json
```

## What's in `data/portfolio_data.json`

A single JSON file (schema `valuatio-portfolio/v1`):

| Key | What it is |
|---|---|
| `generatedAt` | ISO timestamp of the export |
| `counts` | quick tallies (portfolio / holdings / watching / tracking / avoid / transactions) |
| `cashPosition` | running cash balance |
| `portfolio` | the full position list — **authoritative** for re-import |
| `byRole` | the same positions split into `holdings` / `watching` / `tracking` / `avoid` / `other` for easy reading |
| `transactions` | the immutable buy/sell ledger (unioned by `id` on import, so nothing is ever lost) |
| `goodGlobeIndex` | GoodGlobe Index members + levels |
| `goodGlobeCurve` | the index value curve over time |

## Import behavior (how restore works)

- **`portfolio`** is a full snapshot — importing **replaces** the local position list with the repo's.
- **`transactions`** are **unioned by `id`** — any trade in the repo OR locally is kept, so re-importing never drops a transaction you recorded on another device.
- **`cashPosition`**, **`goodGlobeIndex`**, and **`goodGlobeCurve`** are restored from the snapshot.

Because of the transaction union, the safe workflow across devices is: export → commit from device A, then import on device B before making new trades there.

## Folder layout

```
TRAPP2-PORT/
  README.md
  data/
    portfolio_data.json        ← the snapshot (committed from the app's export)
  .github/workflows/
    validate.yml               ← sanity-checks the JSON on every commit
```

## Notes

- This repo is **for portfolio data only** — it's separate from TRAPP2-BOT (trading-bot trades) and the data pipelines (TRAPP2 / TRAPP2-1 / etc.).
- Each export is a full snapshot, so committing a new one replaces the old; git history keeps prior snapshots if you ever want to look back.
- The file is trade metadata only — no API keys or secrets — so a public repo is fine.
