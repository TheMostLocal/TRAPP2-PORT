#!/usr/bin/env python3
"""
export_port_from_supabase.py — keep data/portfolio_data.json current (z226).

Since z226 the app writes `portfolio_positions` as the signed-in owner, every
time a position changes. Nothing wrote this repo file after June (the app only
commits it on "Save to Repo"), so the repo's backup copy went months stale.

This job runs the other way: it reads portfolio_positions with the SERVICE key
and rebuilds the app's own snapshot shape (schema valuatio-portfolio/v1, the
same keys buildPortfolioData() writes), so ⤒ Import from Repo restores it.

  entry rows        -> portfolio[]   (row jsonb minus _kind; byRole split like the app)
  transaction rows  -> transactions[] (minus _kind; "txn:tx-…" ids back to the app's "tx-…")
  __cash__ / __goodglobe_index__ / __goodglobe_curve__ -> cashPosition / goodGlobeIndex / goodGlobeCurve

The file is stamped "source": "supabase-export" so sync_port_to_supabase.py never
pushes this copy back (its reconcile step could otherwise delete rows the app
added after the export). It only rewrites the file when the content changed, and
never writes an empty portfolio over a non-empty one (a failed or empty read
stops the job instead).

Env: SUPABASE_URL, SUPABASE_SERVICE_ROLE (or SUPABASE_SERVICE_KEY).
"""
import json
import os
import sys
import urllib.request
import urllib.error
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sync_port_to_supabase import URL, KEY, TABLE, DATA  # noqa: E402  (same key picker as the push)

SOURCE = "supabase-export"
def _get_rows():
    req = urllib.request.Request(
        f"{URL}/rest/v1/{TABLE}?select=id,position,updated_at&order=updated_at.asc",
        headers={"apikey": KEY, "Authorization": f"Bearer {KEY}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def build_snapshot(rows):
    portfolio, txns = [], []
    cash, gg_index, gg_curve, gen = 0, None, None, None
    for row in rows:
        p = row.get("position") if isinstance(row, dict) else None
        if not isinstance(p, dict):
            continue
        kind = p.get("_kind")
        if kind == "entry" or (kind is None and p.get("ticker")):
            portfolio.append({k: v for k, v in p.items() if k != "_kind"})
        elif kind == "transaction":
            t = {k: v for k, v in p.items() if k != "_kind"}
            # the push prefixes a local "tx-..." id with "txn:"; the app's own file
            # keeps "tx-...", and import unions by id, so give back the local id
            tid = str(t.get("id") or "")
            if tid.startswith("txn:tx-"):
                t["id"] = tid[4:]
            txns.append(t)
        elif kind == "cash":
            cash = p.get("value", 0)
        elif kind == "index":
            gg_index = p.get("value")
        elif kind == "indexCurve":
            gg_curve = p.get("value")
        ts = row.get("updated_at")
        if ts and (gen is None or ts > gen):
            gen = ts
    txns.sort(key=lambda t: str(t.get("ts") or t.get("date") or ""))
    by_role = {"holdings": [], "watching": [], "tracking": [], "avoid": [], "other": []}
    for e in portfolio:   # same split as the app's buildPortfolioData()
        pos = str(e.get("position") or "").lower()
        try:
            shares = float(e.get("shares") or 0)
        except (TypeError, ValueError):
            shares = 0
        if pos == "watching": by_role["watching"].append(e)
        elif pos == "tracking": by_role["tracking"].append(e)
        elif pos == "avoid": by_role["avoid"].append(e)
        elif pos in ("holding", "active") or shares > 0: by_role["holdings"].append(e)
        else: by_role["other"].append(e)
    return {
        "schema": "valuatio-portfolio/v1",
        "generatedAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "source": SOURCE,
        "lastChangeInSupabase": gen,
        "counts": {"portfolio": len(portfolio), "holdings": len(by_role["holdings"]),
                   "watching": len(by_role["watching"]), "tracking": len(by_role["tracking"]),
                   "avoid": len(by_role["avoid"]), "transactions": len(txns)},
        "cashPosition": cash,
        "portfolio": portfolio,
        "byRole": by_role,
        "transactions": txns,
        "goodGlobeIndex": gg_index,
        "goodGlobeCurve": gg_curve,
    }


def _content(d):
    """Compare only what matters - not the export's own timestamp."""
    return json.dumps({k: v for k, v in d.items() if k not in ("generatedAt",)}, sort_keys=True)


def main():
    if not URL or not KEY:
        print("X Missing creds. Set SUPABASE_URL and SUPABASE_SERVICE_ROLE (or SUPABASE_SERVICE_KEY).")
        return 1
    try:
        rows = _get_rows()
    except (urllib.error.URLError, ValueError) as e:
        print(f"::error::could not read {TABLE}: {e}")
        return 1
    if not isinstance(rows, list):
        print(f"::error::unexpected answer from {TABLE}")
        return 1
    snap = build_snapshot(rows)
    old = None
    if os.path.exists(DATA):
        try:
            old = json.load(open(DATA))
        except Exception:
            old = None
    if not snap["portfolio"] and not snap["transactions"]:
        if old and (old.get("portfolio") or old.get("transactions")):
            print("::warning::Supabase returned no portfolio rows - keeping the existing file")
        else:
            print("No portfolio rows in Supabase - nothing to export")
        return 0
    if isinstance(old, dict) and _content(old) == _content(snap):
        print(f"OK unchanged - {snap['counts']['portfolio']} entries, {snap['counts']['transactions']} transactions "
              f"(last change {snap['lastChangeInSupabase']})")
        return 0
    os.makedirs(os.path.dirname(DATA), exist_ok=True)
    with open(DATA, "w") as f:
        json.dump(snap, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"OK exported {snap['counts']['portfolio']} entries, {snap['counts']['transactions']} transactions, "
          f"cash {snap['cashPosition']} (last change in Supabase {snap['lastChangeInSupabase']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
