"""VELAX data endpoints: the chart page's NSE candles and symbol list, the broker settings (brokers.py) and TradingView's Pine scripts (tv.py). Everything else is in the browser."""
import json
import re
import time
import urllib.parse

from sm import market as M
from velax import brokers as BR
from velax import tv as TV

NSE_LIST = "https://www.nseindia.com/api/NextApi/apiClient/marketWatchApi?functionName=getIndicesData&symbol=" + urllib.parse.quote("NIFTY 500")
YF = "https://query1.finance.yahoo.com/v8/finance/chart/{}?interval={}&range={}&includePrePost=false"
TF = {"1": ("1m", "5d"), "5": ("5m", "60d"), "15": ("15m", "60d"), "60": ("60m", "2y"), "1D": ("1d", "5y")}      # Yahoo's own limits per interval
INDICES = [("NIFTY", "^NSEI", "Nifty 50"), ("BANKNIFTY", "^NSEBANK", "Nifty Bank"), ("NIFTYIT", "^CNXIT", "Nifty IT"), ("SENSEX", "^BSESN", "Sensex")]
SAFE = re.compile(r"^[A-Za-z0-9&\-\^_ ]{1,24}$")
CACHE, SYMS = {}, {"t": 0, "rows": []}
TTL = 20                                     # seconds a candle answer is reused, so several open tabs do not each hit Yahoo
DISK = M.DATA / "velax" / "symbols.json"


def yahoo_symbol(sym):
    sym = sym.strip()
    for name, y, _ in INDICES:
        if sym.upper() == name:
            return y
    return sym if sym.startswith("^") or sym.endswith(".NS") else sym + ".NS"


def bars(sym, tf):
    if tf not in TF or not SAFE.match(sym or ""):
        return {"error": "bad symbol or timeframe"}
    key = (sym.upper(), tf)
    hit = CACHE.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    interval, rng = TF[tf]
    try:
        d = M.get_json(YF.format(urllib.parse.quote(yahoo_symbol(sym)), interval, rng), 25)["chart"]["result"][0]
    except Exception as e:
        return {"error": f"Yahoo did not answer: {type(e).__name__}"}
    q = d["indicators"]["quote"][0]
    out = []
    for i, t in enumerate(d.get("timestamp") or []):
        o, h, l, c, v = (q[k][i] for k in ("open", "high", "low", "close", "volume"))
        if None in (o, h, l, c):
            continue
        if tf != "1D" and not 555 <= ((int(t) + 19800) // 60) % 1440 < 930:      # keep 09:15 to 15:30 IST: drops the pre-open print Yahoo adds before the open
            continue
        out.append([int(t) * 1000, round(o, 4), round(h, 4), round(l, 4), round(c, 4), int(v or 0)])
    m = d.get("meta") or {}
    res = {"sym": sym.upper(), "tf": tf, "bars": out, "prev_close": m.get("chartPreviousClose"), "name": m.get("longName") or m.get("shortName") or sym.upper(),
           "fetched": int(time.time()), "source": "yahoo"}
    CACHE[key] = (time.time(), res)
    if len(CACHE) > 200:
        CACHE.pop(next(iter(CACHE)))
    return res


def symbols():
    """Indices plus the Nifty 500 stocks, for the search box. The list changes rarely, so it is kept on disk and refreshed once a day."""
    if SYMS["rows"] and time.time() - SYMS["t"] < 86400:
        return SYMS["rows"]
    rows = None
    try:
        d = M.get_json(NSE_LIST, 20)["data"]["data"]
        rows = sorted(({"s": r["symbol"], "n": (r.get("companyName") or r["symbol"]).title()} for r in d if r.get("series") == "EQ"), key=lambda x: x["s"])
        DISK.parent.mkdir(parents=True, exist_ok=True)
        DISK.write_text(json.dumps(rows))
    except Exception:
        try:
            rows = json.loads(DISK.read_text())
        except Exception:
            rows = []
    rows = [{"s": n, "n": d, "t": "index"} for n, _, d in INDICES] + rows
    SYMS.update(t=time.time(), rows=rows)
    return rows


def handle(path, q, body=None, req=None):
    if path == "/api/velax/bars":
        sym, tf, src = q.get("sym", ""), q.get("tf", "5"), q.get("source", "yahoo")
        if src in BR.FIELDS:                                  # a broker was asked for; Yahoo is the safety net, and the answer says so
            r = BR.bars(src, sym, tf)
            if "error" not in r:
                return r
            return {**bars(sym, tf), "warn": f"{BR.NAMES[src]} did not give candles ({r['error']}) so this is Yahoo."}
        return bars(sym, tf)
    if path == "/api/velax/symbols":
        return {"symbols": symbols()}
    if path.startswith("/api/velax/tv/"):
        return TV.handle(path, q)
    if path.startswith(("/api/velax/broker/", "/api/velax/cb/")):
        return BR.handle(path, q, body, req)
    return {"error": "not found"}
