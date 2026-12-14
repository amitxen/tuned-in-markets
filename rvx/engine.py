"""RVX engine: time-adjusted RVOL, traded-value RVOL, price confirmation, and a snapshot log to measure what works.

Self-contained: it reads NSE (one call a minute while the market is open) and Yahoo 5-minute history (once a day). It does not use
the Smart Money tape's state, so the SMC tab and this tab can be installed or removed independently.

Time-adjusted RVOL: today's cumulative volume right now, divided by the average cumulative volume at the same minute of the
last 20 completed sessions. (A plain "today / full-day average" reads low in the morning and high at the close.)
"""
import bisect
import csv
import pickle
import threading
import time
import urllib.parse
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from sm import market as M

BK, NB, SESS = 5, 75, 375                 # 5-minute buckets, 75 of them, 375 minutes from 09:15 to 15:30
DAYS, MIN_DAYS = 20, 8                    # sessions averaged, and the fewest we accept
DATA = M.DATA / "rvx"
NSE = "https://www.nseindia.com/api/NextApi/apiClient/marketWatchApi?functionName=getIndicesData&symbol="
YH = "https://query1.finance.yahoo.com/v8/finance/chart/{}.NS?interval=5m&range=1mo"
OPEN_FROM = 5                               # from this minute to minute 15 a shorter "opening" grade is given
LOG_T = 1.5                              # thresholds used for the score written to the snapshot log

UNIVERSE = "NIFTY 500"                    # NSE index whose stocks are scored (one call returns all of them with volume and value)
STATE = {"rows": [], "time": None, "m": None, "live": False, "nifty": None, "data_date": None, "expiry": False, "err": "",
         "hist": {"n": 0, "total": 0, "done": False}}
HIST, BASE, RING, NAMES = {}, {}, {}, {}
LOCK = threading.Lock()


# ---------- history: what a normal session looks like for each stock ----------
def hist_one(sym):
    d = M.get_json(YH.format(urllib.parse.quote(sym)), 25)["chart"]["result"][0]
    o = d["indicators"]["quote"][0]
    df = pd.DataFrame({k: o[k] for k in ("high", "low", "close", "volume")}, index=pd.to_datetime(d["timestamp"], unit="s", utc=True)).dropna(subset=["close"])
    lt = df.index.tz_convert(M.IST)
    df["b"] = ((lt.hour - 9) * 60 + lt.minute - 15) // BK
    df["d"] = lt.date
    df = df[(df["b"] >= 0) & (df["b"] < NB)]
    out = {}
    for day, g in df.groupby("d"):
        vol, val = np.zeros(NB), np.zeros(NB)
        v = g["volume"].fillna(0).values.astype(float)
        np.add.at(vol, g["b"].values.astype(int), v)
        np.add.at(val, g["b"].values.astype(int), v * (g["high"] + g["low"] + g["close"]).values / 3)
        out[day] = {"vol": vol, "val": val, "hi": float(g["high"].max()), "lo": float(g["low"].min()), "cl": float(g["close"].iloc[-1]),
                    "full": int(g["b"].max()) >= NB - 4 and float(vol.sum()) > 0}
    return out


def load_hist(syms, log):
    """Fetch each stock's 5-minute history once a day. Completed sessions do not change during the day, so they are cached on disk and a
    restart later the same day reads them back instead of fetching ~500 stocks again."""
    today = M.now_ist().date()
    cache = DATA / f"hist-{today.isoformat()}.pkl"
    STATE["hist"] = {"n": 0, "total": len(syms), "done": False}
    HIST.clear()                              # a new day: yesterday's in-memory copy is stale
    try:
        if cache.exists():
            with open(cache, "rb") as fh:
                HIST.update(pickle.load(fh))
    except Exception:
        pass
    todo = [s for s in syms if s not in HIST]
    STATE["hist"]["n"] = len(syms) - len(todo)
    for i, s in enumerate(todo):
        try:
            HIST[s] = hist_one(s)
        except Exception:
            pass
        STATE["hist"]["n"] += 1
        if i % 50 == 0:
            log(f"rvx history {i}/{len(todo)}")
        time.sleep(0.2)
    if todo:
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            for old in DATA.glob("hist-*.pkl"):
                old.unlink()
            with open(cache, "wb") as fh:
                pickle.dump({s: {d: v for d, v in days.items() if d < today} for s, days in HIST.items()}, fh)
        except Exception:
            pass
    STATE["hist"]["done"] = True
    BASE.clear()


def base_for(sym, data_date):
    """Average cumulative volume and value by 5-minute bucket over the sessions before `data_date`, plus a few daily facts."""
    b = BASE.get(sym)
    if b and b["d"] == data_date:
        return b
    days = [d for d in sorted(HIST.get(sym, {})) if d < data_date and HIST[sym][d]["full"]][-DAYS:]
    if len(days) < MIN_DAYS:
        return None
    cv = np.mean([np.cumsum(HIST[sym][d]["vol"]) for d in days], axis=0)
    cval = np.mean([np.cumsum(HIST[sym][d]["val"]) for d in days], axis=0)
    rng = np.mean([(HIST[sym][d]["hi"] - HIST[sym][d]["lo"]) / HIST[sym][d]["cl"] * 100 for d in days])
    b = {"d": data_date, "cv": cv, "cval": cval, "rng": float(rng), "avg_val_cr": float(cval[-1] / 1e7), "n": len(days)}
    BASE[sym] = b
    return b


def exp_at(cum, m):
    """Expected cumulative amount at `m` minutes after 09:15 (linear inside a bucket)."""
    if m <= 0:
        return 0.0
    if m >= SESS:
        return float(cum[-1])
    p = m / BK
    i = int(p)
    lo = float(cum[i - 1]) if i > 0 else 0.0
    return lo + (p - i) * (float(cum[i]) - lo)


# ---------- today's own tape: cumulative volume seen at each minute, for the "last 15 minutes" check ----------
def ring_at(pts, m, k):
    """Cumulative volume (k=1) or value (k=2) at minute m from the points we recorded; None if m is before the first point."""
    if not pts:
        return None
    xs = [p[0] for p in pts]
    if m < xs[0] - 0.01:
        return None
    if m >= xs[-1]:
        return pts[-1][k]
    j = bisect.bisect_right(xs, m)
    (m0, a0, b0), (m1, a1, b1) = pts[j - 1], pts[j]
    f = (m - m0) / (m1 - m0) if m1 > m0 else 0
    return (a0 + f * (a1 - a0)) if k == 1 else (b0 + f * (b1 - b0))


def window_rvol(sym, pts, base, m, w=15):
    """Volume traded in the last `w` minutes against the usual volume in that same stretch of the day."""
    a, b = ring_at(pts, m, 1), ring_at(pts, m - w, 1)
    if a is None or b is None:
        return None
    exp = exp_at(base["cv"], m) - exp_at(base["cv"], m - w)
    return round((a - b) / exp, 2) if exp > 0 else None


# ---------- NSE snapshot ----------
def nse_rows():
    d = M.get_json(NSE + urllib.parse.quote(UNIVERSE))["data"]["data"]
    rows = {r["symbol"]: r for r in d if r.get("series") == "EQ"}
    nifty = None
    try:
        n = M.get_json(NSE + urllib.parse.quote("NIFTY 50"))["data"]["data"]
        nifty = next((r.get("pChange") for r in n if r.get("symbol") == "NIFTY 50"), None)
    except Exception:
        pass
    return rows, nifty


def data_date_of(rows):
    ds = []
    for r in list(rows.values())[:60]:
        t = str(r.get("lastUpdateTime") or "")
        for fmt, n in (("%Y-%m-%d", 10), ("%d-%b-%Y", 11)):     # NSE writes the date either way depending on the list
            try:
                ds.append(datetime.strptime(t[:n], fmt).date())
                break
            except Exception:
                pass
    return max(set(ds), key=ds.count) if ds else M.now_ist().date()


def is_expiry(day):
    """Monthly F&O expiry: the last Tuesday of the month (the previous trading day if that is a holiday)."""
    hol = M.holidays()
    for k in range(0, 8):
        x = day + timedelta(days=k)
        if x.weekday() == 1 and (x + timedelta(days=7)).month != x.month:
            e = x
            while not M.is_trading_day(e, hol):
                e -= timedelta(days=1)
            return e == day
    return False


def fnum(x, d=2):
    return None if x is None or x != x else round(float(x), d)


def row_for(sym, r, base, m, nifty):
    vol, val = r.get("totalTradedVolume") or 0, r.get("totalTradedValue") or 0
    ltp, prev, op, hi, lo = r.get("lastPrice"), r.get("previousClose"), r.get("open"), r.get("dayHigh"), r.get("dayLow")
    if not (ltp and prev and vol):
        return None
    ev, ex = exp_at(base["cv"], m), exp_at(base["cval"], m)
    ok = m >= 3 and ev > 0
    vwap = val / vol if val and vol else None
    pct = r.get("pChange") if r.get("pChange") is not None else (ltp / prev - 1) * 100
    fo = (ltp / op - 1) * 100 if op else None
    pts = RING.get(sym, [])
    row = {"sym": sym, "name": NAMES.get(sym, sym), "ltp": fnum(ltp), "pct": fnum(pct), "from_open": fnum(fo), "gap": fnum((op / prev - 1) * 100) if op else None,
           "rvol": fnum(vol / ev) if ok else None, "vrvol": fnum(val / ex) if ok and ex > 0 else None,
           "r15": window_rvol(sym, pts, base, m, 15) if m >= 15 else None,
           "r15p": None, "vol": int(vol), "val_cr": fnum(val / 1e7, 1), "avg_val_cr": fnum(base["avg_val_cr"], 1),
           "vwap_pos": fnum((ltp / vwap - 1) * 100) if vwap else None,
           "pos": fnum((ltp - lo) / (hi - lo)) if hi and lo and hi > lo else None,
           "disp": fnum(fo / base["rng"]) if fo is not None and base["rng"] else None,
           "rng_x": fnum((hi - lo) / prev * 100 / base["rng"]) if hi and lo and base["rng"] else None,
           "rs": fnum(pct - nifty) if nifty is not None else None, "days": base["n"]}
    if m >= 30 and pts:
        a, b = ring_at(pts, m - 15, 1), ring_at(pts, m - 30, 1)
        exp = exp_at(base["cv"], m - 15) - exp_at(base["cv"], m - 30)
        if a is not None and b is not None and exp > 0:
            row["r15p"] = round((a - b) / exp, 2)
    return row


def grade(row, t, floor, m):
    """Seven yes/no checks. Volume and value are the first two; the other five ask whether price agrees with the volume."""
    side = 1 if (row["pct"] or 0) >= 0 else -1
    g = lambda k: row.get(k)
    chk = [
        g("rvol") is not None and g("rvol") >= t,                                            # volume is unusual for this time of day
        g("vrvol") is not None and g("vrvol") >= t,                                          # so is the rupee value traded
        g("vwap_pos") is not None and side * g("vwap_pos") > 0,                              # price on the right side of VWAP
        g("from_open") is not None and g("disp") is not None and side * g("from_open") > 0 and abs(g("disp")) >= 0.5,   # a real move from the open
        g("pos") is not None and (g("pos") >= 0.7 if side > 0 else g("pos") <= 0.3),         # closing toward the high (or low)
        g("rs") is not None and side * g("rs") >= 0.3,                                       # beating (or lagging) Nifty
        g("r15") is not None and g("r15") >= t and (g("r15p") is None or g("r15p") >= 1.0),  # still going: last 15 minutes busy too
    ]
    flags = []
    opening = OPEN_FROM <= m < 15
    if opening:
        # Minutes 5-14: the 15-minute window, range position and move-from-open checks mean nothing yet, so a shorter five-check grade is used.
        gp = g("gap")
        chk = [
            chk[0], chk[1], chk[2],
            gp is not None and g("from_open") is not None and side * gp >= 0.3 and side * g("from_open") >= 0,   # gapped the right way and still holding the open
            chk[5],
        ]
        flags.append("OPENING")
    elif m < 15:
        flags.append("EARLY")
    n = sum(chk)
    if 345 <= m < SESS:
        flags.append("LATE")
    liquid = (g("avg_val_cr") or 0) >= floor
    if not liquid:
        flags.append("THIN")
    if "EARLY" in flags or "THIN" in flags:
        gr = ""
    elif opening:
        gr = "A" if n == 5 else "B" if n == 4 else ""
    else:
        gr = "A" if n >= 6 else "B" if n == 5 else "C" if n == 4 else ""
    return {"side": "bull" if side > 0 else "bear", "checks": [int(c) for c in chk], "score": n, "grade": gr, "flags": flags, "mode": "open" if opening else "full"}


# ---------- the loop ----------
def minute_float():
    t = M.now_ist()
    return t.hour * 60 + t.minute + t.second / 60 - 555


def cycle(log):
    rows, nifty = nse_rows()
    D = data_date_of(rows)
    live = M.is_open()
    m = min(SESS, max(0.0, minute_float())) if live else float(SESS)
    for s, r in rows.items():
        NAMES.setdefault(s, (r.get("companyName") or s).title())
    out = []
    for s, r in rows.items():
        base = base_for(s, D)
        if not base:
            continue
        row = row_for(s, r, base, m, nifty)
        if row:
            out.append(row)
    if live:
        for row in out:                     # remember today's cumulative volume so the next minutes can look back 15 and 30 minutes
            pts = RING.setdefault(row["sym"], [])
            if not pts or m > pts[-1][0] + 0.2:
                pts.append((m, float(row["vol"]), float(row["val_cr"] or 0) * 1e7))
        write_log(out, m)
    with LOCK:
        STATE.update(rows=out, time=datetime.now(timezone.utc).isoformat(timespec="seconds"), m=round(m, 1), live=live, nifty=nifty, data_date=D.isoformat(),
                     expiry=is_expiry(D), err="")
    return len(out)


def write_log(rows, m):
    """One line per stock per minute while the market is open. rvx.study reads these to measure what actually worked."""
    DATA.mkdir(parents=True, exist_ok=True)
    f = DATA / f"rvx-{M.now_ist().date().isoformat()}.csv"
    new = not f.exists()
    ts = M.now_ist().strftime("%H:%M:%S")
    with open(f, "a", newline="") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["t", "m", "sym", "ltp", "vol", "val", "rvol", "vrvol", "r15", "vwap_pos", "pct", "from_open", "rs", "score"])
        for r in rows:
            gd = grade(r, LOG_T, 0, m)
            sc = "" if m < 15 else gd["score"]        # the first 15 minutes are not a 7-check score, so they are kept out of the study
            w.writerow([ts, round(m, 2), r["sym"], r["ltp"], r["vol"], int((r["val_cr"] or 0) * 1e7), r["rvol"], r["vrvol"], r["r15"], r["vwap_pos"], r["pct"],
                        r["from_open"], r["rs"], sc])


def reload_ring():
    """After a restart, read today's own log back so the 15-minute checks work straight away."""
    f = DATA / f"rvx-{M.now_ist().date().isoformat()}.csv"
    if not f.exists():
        return
    try:
        df = pd.read_csv(f, usecols=["m", "sym", "vol", "val"])
        for s, g in df.groupby("sym"):
            RING[s] = [(float(a), float(b), float(c)) for a, b, c in g.sort_values("m")[["m", "vol", "val"]].values]
    except Exception:
        pass


def run(log=print):
    time.sleep(25)                           # let the main tape and the daily levels start first: they share Yahoo's request lanes
    reload_ring()
    loaded_day, last = None, 0
    while True:
        try:
            today = M.now_ist().date()
            if loaded_day != today:
                rows, _ = nse_rows()
                log(f"rvx: {len(rows)} stocks; loading 5-minute history")
                load_hist(list(rows), log)
                loaded_day = today
                last = 0
            live = M.is_open()
            if time.time() - last >= (60 if live else 900):
                n = cycle(log)
                last = time.time()
                if STATE["hist"]["done"] and not STATE.get("logged_once"):
                    STATE["logged_once"] = True
                    log(f"rvx: {n} stocks scored")
        except Exception as e:
            STATE["err"] = str(e)[:80]
            log(f"rvx: {e}")
            time.sleep(30)
        time.sleep(5)


# ---------- API ----------
def handle(path, q):
    if path == "/api/rvx/study":
        from . import study
        return study.run(float(q.get("floor") or 30), float(q.get("cost") or 0.1))
    t = float(q.get("t") or 1.5)
    floor = float(q.get("floor") or 30)
    with LOCK:
        rows, meta = list(STATE["rows"]), {k: v for k, v in STATE.items() if k not in ("rows",)}
    m = meta["m"] if meta["m"] is not None else SESS
    out = []
    for r in rows:
        out.append({**r, **grade(r, t, floor, m)})
    return {**meta, "rows": out, "t": t, "floor": floor, "n_log": len(list(DATA.glob("rvx-*.csv"))) if DATA.exists() else 0}
