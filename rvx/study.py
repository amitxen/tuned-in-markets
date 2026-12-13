"""RVX study: what did stocks do after the signal? Reads the minute log written by rvx.engine and groups forward returns by RVOL band.

Direction is the stock's own side (up on the day = long, down = short), so a positive number means the move continued.
Rows are sampled once per 15 minutes per stock so overlapping minutes are not counted as separate evidence.
"""
import numpy as np
import pandas as pd

from . import engine

BANDS = [0, 1, 1.5, 2, 3, 1e9]
LABELS = ["under 1x", "1 to 1.5x", "1.5 to 2x", "2 to 3x", "3x and up"]
HOURS = (15, 30, 60)
CACHE = {"key": None, "out": None}


def run():
    files = sorted(engine.DATA.glob("rvx-*.csv")) if engine.DATA.exists() else []
    key = tuple((f.name, f.stat().st_size) for f in files)
    if CACHE["key"] == key and CACHE["out"]:
        return CACHE["out"]
    out = build(files)
    CACHE.update(key=key, out=out)
    return out


def build(files):
    if not files:
        return {"days": 0, "rows": [], "note": "No snapshots yet. They are written every minute while the market is open."}
    parts = []
    for f in files:
        d = pd.read_csv(f)
        d["day"] = f.stem.replace("rvx-", "")
        parts.append(d)
    df = pd.concat(parts, ignore_index=True)
    df = df[(df["ltp"] > 0) & df["rvol"].notna()].copy()
    df["side"] = np.where(df["pct"] >= 0, 1, -1)
    lookup = df[["day", "sym", "m", "ltp"]].rename(columns={"m": "mf", "ltp": "lf"}).sort_values("mf")
    base = df[df["m"] >= 15].copy()
    base["bin"] = (base["m"] // 15).astype(int)
    base = base.drop_duplicates(["day", "sym", "bin"])
    res = base
    for h in HOURS:
        left = base[["day", "sym", "m", "ltp", "side"]].copy()
        left["mt"] = left["m"] + h
        left = left[left["mt"] <= 376].sort_values("mt")
        mg = pd.merge_asof(left, lookup, left_on="mt", right_on="mf", by=["day", "sym"], direction="forward", tolerance=3)
        mg[f"f{h}"] = mg["side"] * (mg["lf"] / mg["ltp"] - 1) * 100
        res = res.merge(mg[["day", "sym", "m", f"f{h}"]], on=["day", "sym", "m"], how="left")
    res["band"] = pd.cut(res["rvol"], BANDS, labels=LABELS, right=False)
    rows = []
    for name, sub in (("all signals", res), ("score 5 or more of 7", res[res["score"] >= 5])):
        for lab in LABELS:
            g = sub[sub["band"] == lab]
            row = {"group": name, "band": lab, "n": int(len(g))}
            for h in HOURS:
                x = g[f"f{h}"].dropna()
                row[f"m{h}"] = round(float(x.mean()), 3) if len(x) else None
                row[f"h{h}"] = round(float((x > 0).mean() * 100), 1) if len(x) else None
                row[f"n{h}"] = int(len(x))
            rows.append(row)
    return {"days": int(df["day"].nunique()), "samples": int(len(base)), "rows": rows,
            "note": "Mean return after the signal in the stock's own direction (percent), and the share of cases where it continued. Small samples mean nothing: wait for weeks of data."}
