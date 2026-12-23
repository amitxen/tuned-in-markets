"""IMS engine: for every Nifty 500 stock, what modules A and B of the Intraday Momentum Suite say today.

Module A (open to close). If the stock rose in the first 30 minutes (09:15 to 09:45) the suite plans a LONG for the last 30 minutes of the day
(15:00 to 15:30); if it fell, a SHORT. Direction = the sign of ln(close of the bar that ends the opening window / open of the first bar).
Module B (lead market close to this open). The direction of the last 30 minutes of the US session (SPY, the 15:30 to 16:00 New York bar) before
today's NSE open: up means LONG for the opening window, down means SHORT. It is the same for every stock.

Both are plain Python on Yahoo's 5-minute (stocks) and 30-minute (SPY) candles, written to give the same answers as the Pine indicator with its
default settings (no strength filters). The same functions are what the check against the Pine output in VELA used.
"""
import json
import math
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sm import market as M

ET = ZoneInfo("America/New_York")
YF = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval={}&range={}&includePrePost=false"
DATA = M.DATA / "ims"
LIST = M.DATA / "nifty500.csv"
BAR = 300_000                                 # the 5-minute bar, in ms
FIRST_MIN, LAST_MIN = 30, 30                  # the indicator's opening and closing windows (its defaults)
SESS = 375                                    # minutes from 09:15 to 15:30
FRESH = 3.5 * 86_400_000                      # the lead bar must be younger than this (the indicator's own rule)
STATE = {"date": None, "live": False, "m": None, "a": {}, "b": None, "n": 0, "total": 0, "pending": 0, "err": "", "time": None}
LOCK = threading.Lock()
LEAD = {"t": 0, "events": []}
FAILS = {}


# ---------- the two signals, as pure functions ----------
def sign(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def module_a(bars):
    """bars: one IST day of 5-minute candles [(start_ms, open, high, low, close)], oldest first. Returns None until the opening window is over."""
    if not bars:
        return None
    t0, o0 = bars[0][0], bars[0][1]
    for t, o, h, l, c in bars:
        if t + BAR >= t0 + FIRST_MIN * 60_000:           # the first bar that closes at or after the end of the opening window
            r1 = math.log(c / o0)
            return {"dir": sign(r1), "r1": r1, "t": t}
    return None


def lead_events(spy):
    """spy: 30-minute or 1-hour candles [(start_ms, o, h, l, c)]. The closing half hour of each regular US session: the bar starting 15:30 New
    York time, or 12:30 on the few days the US market shuts early at 13:00. Hourly candles have no 12:30 bar, so there such a day gives no signal."""
    days = {}
    for t, o, h, l, c in spy:
        d = datetime.fromtimestamp(t / 1000, ET)
        days.setdefault(d.date(), {})[(d.hour, d.minute)] = (t, o, c)
    out = []
    for day in sorted(days):
        bars = days[day]
        if (15, 30) in bars:
            out.append(bars[(15, 30)])
        elif max(bars) <= (13, 0):                                   # an early close
            t, o, c = bars.get((12, 30)) or bars[max(bars)]
            out.append((t, o if (12, 30) in bars else c, c))
    return out


def lead_history():
    """Two years of closing half hours: from hourly candles (their 15:30 bar is the same half hour), with the last 60 days from 30-minute ones."""
    by_day = {}
    for interval, rng in (("1h", "2y"), ("30m", "60d")):
        for e in lead_events(fetch("SPY", interval, rng)):
            by_day[datetime.fromtimestamp(e[0] / 1000, ET).date()] = e
    return [by_day[d] for d in sorted(by_day)]


def module_b(events, first_bar_ms):
    """The lead market's last 30 minutes before the NSE day that starts at first_bar_ms. None if there is none fresh enough."""
    prev = [e for e in events if e[0] < first_bar_ms]
    if not prev:
        return None
    t, o, c = prev[-1]
    if first_bar_ms - t >= FRESH:
        return None
    ret = c / o - 1
    return {"dir": sign(ret), "ret": ret, "t": t}


# ---------- data ----------
def fetch(ysym, interval, rng):
    d = M.get_json(YF.format(urllib.parse.quote(ysym), interval, rng), 25)["chart"]["result"][0]
    q = d["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(d.get("timestamp") or []):
        o, h, l, c = (q[k][i] for k in ("open", "high", "low", "close"))
        if None not in (o, h, l, c):
            out.append((int(t) * 1000, float(o), float(h), float(l), float(c)))
    return out


def nse_days(raw):
    """Group candles by IST date, keeping 09:15 to 15:30 only (Yahoo adds a pre-open print before the open)."""
    days = {}
    for r in raw:
        mins = ((r[0] // 1000 + 19800) // 60) % 1440
        if 555 <= mins < 930:
            days.setdefault(datetime.fromtimestamp(r[0] / 1000, M.IST).date(), []).append(r)
    return days


def universe():
    try:
        import csv
        with open(LIST, newline="", encoding="utf-8") as fh:
            return [r["Symbol"].strip() for r in csv.DictReader(fh) if r.get("Symbol")]
    except Exception:
        return []


def session_date(now=None):
    """The NSE session the labels are about: today once it has started, else the last trading day."""
    now = now or M.now_ist()
    hol = M.holidays()
    d = now.date()
    if M.is_trading_day(d, hol) and now.hour * 60 + now.minute >= 555:
        return d
    d -= timedelta(days=1)
    while not M.is_trading_day(d, hol):
        d -= timedelta(days=1)
    return d


def first_bar_ms(d):
    return int(datetime(d.year, d.month, d.day, 9, 15, tzinfo=M.IST).timestamp() * 1000)


def lead_now():
    """The lead market's session-closing bars, refreshed at most every 5 minutes (B is the same for every stock)."""
    if time.time() - LEAD["t"] > 300 or not LEAD["events"]:
        LEAD["events"] = lead_events(fetch("SPY", "30m", "1mo"))
        LEAD["t"] = time.time()
    return LEAD["events"]


# ---------- the loop ----------
def minute_float():
    t = M.now_ist()
    return t.hour * 60 + t.minute + t.second / 60 - 555


def cache_file(d):
    return DATA / f"ims-{d.isoformat()}.json"


def load_cache(d):
    try:
        return json.loads(cache_file(d).read_text())
    except Exception:
        return None


def save_cache(d, a):
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        for old in DATA.glob("ims-*.json"):
            if old.name != cache_file(d).name:
                old.unlink()
        cache_file(d).write_text(json.dumps({"date": d.isoformat(), "a": a}))
    except Exception:
        pass


def one(sym, d, live_cut):
    """Fetch one stock's recent 5-minute candles and read module A for session d. Returns (sym, result|None|'err')."""
    try:
        bars = nse_days(fetch(urllib.parse.quote(sym, safe="") + ".NS", "5m", "5d")).get(d, [])
    except Exception:
        return sym, "err"
    if live_cut is not None:
        bars = [b for b in bars if b[0] + BAR <= live_cut]          # only candles that have closed
    return sym, module_a(bars)


def cycle(log):
    now = M.now_ist()
    d = session_date(now)
    live = M.is_open() and d == now.date()
    m = min(SESS, max(0.0, minute_float())) if live else float(SESS)
    syms = universe()
    with LOCK:
        if STATE["date"] != d.isoformat():
            cached = load_cache(d)
            STATE.update(date=d.isoformat(), a=(cached or {}).get("a", {}), total=len(syms))
            FAILS.clear()
        known = dict(STATE["a"])
    b = None
    try:
        b = module_b(lead_now(), first_bar_ms(d))
        err = ""
    except Exception as e:
        err = f"lead market: {type(e).__name__}"
    if live and m < FIRST_MIN + 1:                       # the opening window has not closed yet: nothing to read for A
        todo = []
    else:
        todo = [s for s in syms if s not in known and FAILS.get(s, 0) < 3]
    got = 0
    if todo:
        cut = int(time.time() * 1000) if live else None
        with ThreadPoolExecutor(4) as ex:
            for s, r in ex.map(lambda s: one(s, d, cut), todo):
                if r == "err":
                    FAILS[s] = FAILS.get(s, 0) + 1
                elif r is None:
                    if not live:
                        known[s] = {"dir": 0, "r1": None, "none": True}      # no candles that day (suspended, or not listed yet)
                    # while live, "no candles yet" is simply tried again next minute
                else:
                    known[s] = {"dir": r["dir"], "r1": round(r["r1"], 6)}
                    got += 1
        if got or not live:
            save_cache(d, known)
    with LOCK:
        STATE.update(live=live, m=round(m, 1), a=known, b=b, n=len(known), total=len(syms), err=err,
                     pending=len([s for s in syms if s not in known]), time=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return got


def run(log=print):
    time.sleep(40)                         # let the main tape and the RVOL history start first: they share Yahoo's request lanes
    last = 0
    while True:
        try:
            live = M.is_open()
            if time.time() - last >= (60 if live else 900):
                n = cycle(log)
                last = time.time()
                if n:
                    log(f"ims: read {n} stocks")
        except Exception as e:
            STATE["err"] = str(e)[:80]
            log(f"ims: {e}")
            time.sleep(30)
        time.sleep(5)


# ---------- API ----------
def handle(path, q):
    with LOCK:
        s = dict(STATE)
    m, live = s["m"], s["live"]
    if live:
        st = "wait" if m < FIRST_MIN else "plan" if m < SESS - LAST_MIN else "on"
    else:
        st = "done"
    b = s["b"]
    bst = None
    if b is not None:
        bst = {"dir": b["dir"], "ret": round(b["ret"] * 100, 3), "lead": datetime.fromtimestamp(b["t"] / 1000, ET).strftime("%a %d %b %H:%M ET"),
               "state": "trade" if live and m < FIRST_MIN else "ended" if live else "done"}
    a = {k: [v["dir"], None if v.get("r1") is None else round(v["r1"] * 100, 3)] for k, v in s["a"].items() if not v.get("none")}
    return {"date": s["date"], "live": live, "m": m, "a_state": st, "a": a, "b": bst, "n": s["n"], "total": s["total"], "pending": s["pending"], "err": s["err"],
            "time": s["time"]}
