"""RVX study: what did stocks do after the signal? Reads the minute log written by rvx.engine.

Three things keep the numbers honest:
  1. One event per stock per day. A stock counts the first time it meets the signal, not every minute it keeps meeting it.
  2. Returns are measured against Nifty over the same window (a stock "beat the market" only if it moved more than Nifty did),
     in the stock's own direction: up on the day = long, down = short. Positive means the move continued.
  3. A cost per round trip is taken off, so a tiny average edge does not look like a result.
A baseline (every liquid stock, every 15 minutes, no signal) is shown so you can see what "nothing" looks like.
"""
import numpy as np
import pandas as pd

from . import engine

HOURS = (15, 30, 60)
MIN_N = 30                                    # below this many events a cell is greyed out as too few to mean anything
SIGNALS = [
    ("RVOL 1.5x or more", lambda d: d["rvol"] >= 1.5),
    ("RVOL 2x or more", lambda d: d["rvol"] >= 2),
    ("RVOL 3x or more", lambda d: d["rvol"] >= 3),
    ("Grade C or better (4+ of 7)", lambda d: d["score"] >= 4),
    ("Grade B or better (5+ of 7)", lambda d: d["score"] >= 5),
    ("Grade A (6+ of 7)", lambda d: d["score"] >= 6),
]
PARTS = [("15 to 75 min in (9:30 to 10:30)", 15, 75), ("75 to 195 min in (10:30 to 12:30)", 75, 195),
         ("195 to 315 min in (12:30 to 2:30)", 195, 315), ("315 min and later (2:30 on)", 315, 376)]
CACHE = {"key": None, "out": None}


def run(floor=30.0, cost=0.10):
    files = sorted(engine.DATA.glob("rvx-*.csv")) if engine.DATA.exists() else []
    liq = {r["sym"]: r.get("avg_val_cr") or 0 for r in list(engine.STATE.get("rows") or [])}
    key = (tuple((f.name, f.stat().st_size) for f in files), floor, cost, len(liq))
    if CACHE["key"] == key and CACHE["out"]:
        return CACHE["out"]
    out = build(files, floor, cost, liq)
    CACHE.update(key=key, out=out)
    return out


def load(files):
    parts = []
    for f in files:
        d = pd.read_csv(f)
        d["day"] = f.stem.replace("rvx-", "")
        parts.append(d)
    df = pd.concat(parts, ignore_index=True)
    df = df[(df["ltp"] > 0) & df["rvol"].notna()].copy()
    df["side"] = np.where(df["pct"] >= 0, 1, -1)
    df["nifty"] = df["pct"] - df["rs"]                      # Nifty's day change at that minute (a stock's change minus its change against Nifty)
    return df


def forward(ev, df):
    """Add x15 / x30 / x60: the stock's move minus Nifty's over the same window, in the stock's direction, percent."""
    lookup = df[["day", "sym", "m", "ltp"]].rename(columns={"m": "mf", "ltp": "lf"}).sort_values("mf")
    nm = (df.groupby(["day", "m"])["nifty"].median().reset_index().rename(columns={"m": "mn", "nifty": "n2"})).sort_values("mn")
    ev = ev.copy()
    for h in HOURS:
        left = ev[["day", "sym", "m", "ltp", "side", "nifty"]].copy()
        left["mt"] = left["m"] + h
        left = left[left["mt"] <= 376].sort_values("mt")
        mg = pd.merge_asof(left, lookup, left_on="mt", right_on="mf", by=["day", "sym"], direction="forward", tolerance=3)
        mg = pd.merge_asof(mg.sort_values("mt"), nm, left_on="mt", right_on="mn", by="day", direction="forward", tolerance=3)
        stock = mg["lf"] / mg["ltp"] - 1
        mkt = (1 + mg["n2"] / 100) / (1 + mg["nifty"] / 100) - 1
        mg[f"x{h}"] = mg["side"] * (stock - mkt) * 100
        ev = ev.merge(mg[["day", "sym", "m", f"x{h}"]], on=["day", "sym", "m"], how="left")
    return ev


def cell(x, cost):
    x = x.dropna()
    if not len(x):
        return {"n": 0, "net": None, "gross": None, "hit": None}
    return {"n": int(len(x)), "gross": round(float(x.mean()), 3), "net": round(float(x.mean() - cost), 3), "hit": round(float((x > cost).mean() * 100), 1)}


def row(label, ev, cost):
    r = {"label": label, "n": int(len(ev)), "days": int(ev["day"].nunique()) if len(ev) else 0}
    for h in HOURS:
        r[f"h{h}"] = cell(ev[f"x{h}"], cost)
    return r


def sides(ev, name, cost):
    return [row(f"{name}: both sides", ev, cost), row("   long", ev[ev["side"] > 0], cost), row("   short", ev[ev["side"] < 0], cost)]


def build(files, floor, cost, liq):
    if not files:
        return {"days": 0, "tables": [], "note": "No snapshots yet. They are written every minute while the market is open."}
    df = load(files)
    n_days = int(df["day"].nunique())
    base = df[(df["m"] >= 15) & df["score"].notna()].copy()
    filtered = bool(liq)
    if filtered:
        base = base[base["sym"].map(liq).fillna(0) >= floor]
    base = base.sort_values(["day", "sym", "m"])
    sig_rows = []
    for name, cond in SIGNALS:
        ev = base[cond(base)].drop_duplicates(["day", "sym"])     # first time each stock met it that day
        sig_rows += sides(forward(ev, df), name, cost)
    bl = base.copy()
    bl["bin"] = (bl["m"] // 15).astype(int)
    bl = bl.drop_duplicates(["day", "sym", "bin"])
    base_rows = sides(forward(bl, df), "Baseline: any stock, every 15 min", cost)
    ev2 = base[SIGNALS[1][1](base)].drop_duplicates(["day", "sym"])
    ev2 = forward(ev2, df)
    part_rows = [row(lab, ev2[(ev2["m"] >= lo) & (ev2["m"] < hi)], cost) for lab, lo, hi in PARTS]
    return {
        "days": n_days, "cost": cost, "floor": floor, "min_n": MIN_N,
        "tables": [
            {"title": "Each signal, counted once per stock per day", "rows": sig_rows},
            {"title": "RVOL 2x or more, by time of day it first happened", "rows": part_rows},
            {"title": "Baseline: what any stock does with no signal", "rows": base_rows},
        ],
        "note": (f"Each cell is the average move after the signal, minus Nifty's move over the same window, minus {cost:g}% for costs, in the stock's own direction. "
                 "The % is how often it was still ahead after costs. Grey means fewer than " f"{MIN_N} events, too few to mean anything. "
                 + (f"Only stocks trading {floor:g} cr or more a day are included. " if filtered else "The liquidity filter could not be applied. ")
                 + "Events inside one day all share that day's market, so the number of days matters more than the number of events."),
    }
