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
TF = {"1": ("1m", "5d"), "5": ("5m", "60d"), "15": ("15m", "60d"), "30": ("30m", "60d"), "60": ("60m", "2y"), "1D": ("1d", "5y")}      # Yahoo's own limits per interval (30 is for scripts that ask for it)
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


# ---- other markets, for scripts that ask for them (request.security("AMEX:SPY", ...)): TradingView names in, Yahoo candles out ----
GTF = {"1": ("1m", "5d"), "5": ("5m", "60d"), "15": ("15m", "60d"), "30": ("30m", "60d"), "60": ("60m", "2y"), "1D": ("1d", "10y"), "1W": ("1wk", "10y"), "1M": ("1mo", "20y")}
GALIAS = {"D": "1D", "W": "1W", "M": "1M", "1H": "60", "H": "60"}
GSYM = {                                                   # TradingView ticker (no exchange) -> Yahoo symbol
    "SPX": "^GSPC", "SP500": "^GSPC", "NDX": "^NDX", "IXIC": "^IXIC", "COMP": "^IXIC", "DJI": "^DJI", "DJA": "^DJI", "RUT": "^RUT", "VIX": "^VIX",
    "NI225": "^N225", "NIKKEI": "^N225", "HSI": "^HSI", "UKX": "^FTSE", "DAX": "^GDAXI", "DEU40": "^GDAXI", "CAC40": "^FCHI", "FRA40": "^FCHI", "SHCOMP": "000001.SS",
    "KOSPI": "^KS11", "TWII": "^TWII", "AXJO": "^AXJO", "STI": "^STI", "DXY": "DX-Y.NYB", "US10Y": "^TNX", "US05Y": "^FVX", "US30Y": "^TYX",
    "GOLD": "GC=F", "XAUUSD": "GC=F", "SILVER": "SI=F", "XAGUSD": "SI=F", "USOIL": "CL=F", "UKOIL": "BZ=F", "NATGAS": "NG=F", "COPPER": "HG=F",
    "BTCUSD": "BTC-USD", "ETHUSD": "ETH-USD", "NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK", "SENSEX": "^BSESN", "CNXIT": "^CNXIT",
}
GSUFFIX = {"LSE": ".L", "TSE": ".T", "HKEX": ".HK", "XETR": ".DE", "FWB": ".F", "EURONEXT": ".PA", "ASX": ".AX", "TSX": ".TO", "BSE": ".BO", "NSE_DLY": ".NS", "SGX": ".SI", "KRX": ".KS", "SSE": ".SS", "SZSE": ".SZ"}
GFX = {"FX", "FX_IDC", "OANDA", "FOREXCOM", "SAXO", "CAPITALCOM", "ICE", "PEPPERSTONE"}
GSAFE = re.compile(r"^[A-Za-z0-9&\-\^_ .=!]{1,24}$")


# Vela hands the engine's request.security only the bare ticker, so each provider must LIST the tickers it serves. This is that list: the usual lead markets, ETFs,
# mega caps, FX and futures. (An exchange-prefixed symbol typed on the chart works for any ticker; this list is for scripts and the search box.)
GLIST = [
    ("TVC", "index", [("SPX", "S&P 500"), ("NDX", "Nasdaq 100"), ("DJI", "Dow Jones Industrial"), ("IXIC", "Nasdaq Composite"), ("RUT", "Russell 2000"), ("VIX", "CBOE Volatility Index"),
                      ("NI225", "Nikkei 225"), ("HSI", "Hang Seng"), ("UKX", "FTSE 100"), ("DAX", "DAX"), ("CAC40", "CAC 40"), ("SHCOMP", "Shanghai Composite"), ("KOSPI", "KOSPI"),
                      ("TWII", "Taiwan Weighted"), ("AXJO", "ASX 200"), ("STI", "Straits Times"), ("DXY", "US Dollar Index"), ("US10Y", "US 10Y yield"), ("US05Y", "US 5Y yield"),
                      ("US30Y", "US 30Y yield")]),
    ("TVC", "futures", [("GOLD", "Gold"), ("SILVER", "Silver"), ("USOIL", "WTI crude"), ("UKOIL", "Brent crude"), ("NATGAS", "Natural gas"), ("COPPER", "Copper")]),
    ("AMEX", "stock", [("SPY", "SPDR S&P 500 ETF"), ("DIA", "SPDR Dow Jones ETF"), ("IWM", "iShares Russell 2000 ETF"), ("GLD", "SPDR Gold"), ("SLV", "iShares Silver"), ("USO", "US Oil Fund"),
                       ("EEM", "iShares Emerging Markets"), ("EFA", "iShares EAFE"), ("FXI", "iShares China Large-Cap"), ("INDA", "iShares MSCI India"), ("EWJ", "iShares Japan"),
                       ("XLK", "Technology Select Sector"), ("XLF", "Financial Select Sector"), ("XLE", "Energy Select Sector"), ("XLV", "Health Care Select Sector"),
                       ("XLY", "Consumer Discretionary Select Sector"), ("XLP", "Consumer Staples Select Sector"), ("XLI", "Industrial Select Sector"), ("XLU", "Utilities Select Sector"),
                       ("XLB", "Materials Select Sector"), ("XLRE", "Real Estate Select Sector"), ("XLC", "Communication Services Select Sector"), ("HYG", "iShares High Yield Corporate Bond"),
                       ("LQD", "iShares Investment Grade Corporate Bond"), ("VXX", "iPath VIX Short-Term Futures")]),
    ("NASDAQ", "stock", [("QQQ", "Invesco QQQ"), ("TLT", "iShares 20+ Year Treasury"), ("SMH", "VanEck Semiconductor"), ("AAPL", "Apple"), ("MSFT", "Microsoft"), ("NVDA", "NVIDIA"),
                         ("AMZN", "Amazon"), ("GOOGL", "Alphabet A"), ("META", "Meta Platforms"), ("TSLA", "Tesla"), ("AVGO", "Broadcom"), ("NFLX", "Netflix"), ("AMD", "AMD"),
                         ("COST", "Costco"), ("INTC", "Intel")]),
    ("NYSE", "stock", [("JPM", "JPMorgan Chase"), ("V", "Visa"), ("MA", "Mastercard"), ("WMT", "Walmart"), ("XOM", "Exxon Mobil"), ("UNH", "UnitedHealth"), ("BAC", "Bank of America"),
                       ("HD", "Home Depot"), ("BRK.B", "Berkshire Hathaway B"), ("INFY", "Infosys ADR"), ("HDB", "HDFC Bank ADR"), ("IBN", "ICICI Bank ADR")]),
    ("FX", "forex", [("EURUSD", "Euro / US Dollar"), ("GBPUSD", "British Pound / US Dollar"), ("USDJPY", "US Dollar / Japanese Yen"), ("USDINR", "US Dollar / Indian Rupee"),
                     ("AUDUSD", "Australian Dollar / US Dollar"), ("USDCAD", "US Dollar / Canadian Dollar"), ("USDCHF", "US Dollar / Swiss Franc"), ("NZDUSD", "New Zealand Dollar / US Dollar"),
                     ("EURGBP", "Euro / British Pound"), ("EURJPY", "Euro / Japanese Yen"), ("USDSGD", "US Dollar / Singapore Dollar")]),
    ("CME_MINI", "futures", [("ES1!", "E-mini S&P 500 futures"), ("NQ1!", "E-mini Nasdaq 100 futures"), ("YM1!", "E-mini Dow futures"), ("RTY1!", "E-mini Russell 2000 futures")]),
    ("NYMEX", "futures", [("CL1!", "Crude oil futures"), ("NG1!", "Natural gas futures")]),
    ("COMEX", "futures", [("GC1!", "Gold futures"), ("SI1!", "Silver futures"), ("HG1!", "Copper futures")]),
]


def global_symbols():
    return [{"s": t, "n": n, "t": typ, "p": pre} for pre, typ, rows in GLIST for t, n in rows]


def global_symbol(prefix, tk):
    tk = tk.strip().upper()
    if prefix in GSUFFIX:
        return tk.lstrip("0").zfill(4) + ".HK" if prefix == "HKEX" and tk.isdigit() else tk + GSUFFIX[prefix]
    if tk in GSYM:
        return GSYM[tk]
    if prefix in GFX and len(tk) == 6 and tk.isalpha():
        return tk + "=X"
    if prefix in ("CME", "CME_MINI", "COMEX", "NYMEX", "CBOT", "ICEUS") and tk.endswith("1!"):
        return {"ES": "ES=F", "NQ": "NQ=F", "YM": "YM=F", "RTY": "RTY=F", "CL": "CL=F", "GC": "GC=F", "SI": "SI=F", "NG": "NG=F"}.get(tk[:-2], tk[:-2] + "=F")
    return tk.replace(".", "-")                       # BRK.B -> BRK-B


def global_bars(full, tf):
    """full is the TradingView name, 'AMEX:SPY' or just 'SPY'. No NSE hours filter and no .NS suffix here."""
    tf = GALIAS.get(str(tf).upper(), tf)
    if tf not in GTF or not GSAFE.match((full or "").split(":")[-1]):
        return {"error": "bad symbol or timeframe"}
    prefix, _, tk = full.upper().rpartition(":") if ":" in full else ("", "", full.upper())
    ysym = global_symbol(prefix, tk)
    key = ("G:" + ysym, tf)
    hit = CACHE.get(key)
    if hit and time.time() - hit[0] < TTL:
        return hit[1]
    interval, rng = GTF[tf]
    try:
        d = M.get_json(YF.format(urllib.parse.quote(ysym), interval, rng), 25)["chart"]["result"][0]
    except Exception as e:
        return {"error": f"Yahoo did not answer for {ysym}: {type(e).__name__}"}
    q = d["indicators"]["quote"][0]
    m = d.get("meta") or {}
    stock = m.get("instrumentType") in ("EQUITY", "ETF") and tf not in ("1D", "1W", "1M")
    out = []
    for i, t in enumerate(d.get("timestamp") or []):
        o, h, l, c, v = (q[k][i] for k in ("open", "high", "low", "close", "volume"))
        if None in (o, h, l, c):
            continue
        if stock and not v and o == h == l == c:                      # the flat, volume-less closing print Yahoo adds after the last real bar
            continue
        out.append([int(t) * 1000, round(o, 6), round(h, 6), round(l, 6), round(c, 6), int(v or 0)])
    res = {"sym": full.upper(), "yahoo": ysym, "tf": tf, "bars": out, "tz": m.get("exchangeTimezoneName"), "type": m.get("instrumentType"),
           "currency": m.get("currency"), "name": m.get("longName") or m.get("shortName") or ysym, "fetched": int(time.time()), "source": "yahoo"}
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
    if path == "/api/velax/gbars":
        return global_bars(q.get("sym", ""), q.get("tf", "5"))
    if path == "/api/velax/gsymbols":
        return {"symbols": global_symbols()}
    if path == "/api/velax/symbols":
        return {"symbols": symbols()}
    if path.startswith("/api/velax/tv/"):
        return TV.handle(path, q)
    if path.startswith(("/api/velax/broker/", "/api/velax/cb/")):
        return BR.handle(path, q, body, req)
    return {"error": "not found"}
