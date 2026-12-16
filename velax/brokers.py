"""VELAX broker candles: Upstox and Fyers for the VELA chart, plus the settings and login that go with them.

Yahoo stays the default (engine.py). A broker is only used when the chart asks for it, and if the broker does not answer, engine.py
falls back to Yahoo and says so. Nothing outside the velax/ folder imports this file.

Your keys and tokens are written to data/velax/brokers.json (data/ is not committed to git) and are only ever sent to that broker.
The page never gets them back: it is only told which fields are saved. Settings can only be changed from the computer running the app."""
import datetime as dt
import gzip
import hashlib
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from html import escape

from sm import market as M

FILE = M.DATA / "velax" / "brokers.json"
INSTR_FILE = M.DATA / "velax" / "upstox-instruments.json"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
UP, FY = "https://api.upstox.com", "https://api-t1.fyers.in"
INSTR_URL = "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
NAMES = {"upstox": "Upstox", "fyers": "Fyers"}
FIELDS = {"upstox": ("api_key", "api_secret", "redirect_uri", "access_token"), "fyers": ("app_id", "secret_id", "redirect_uri", "access_token")}
SECRET = {"api_secret", "secret_id", "access_token"}
SAFE = re.compile(r"^[A-Za-z0-9&\-\^_ ]{1,24}$")
VALUE = re.compile(r"^[\x21-\x7e]{1,3000}$")                 # printable, no spaces: also keeps odd characters out of request headers
UA = {"User-Agent": "tuned-in-markets-velax"}

# how far back, and how many days one request may span (the brokers' own limits)
DEPTH = {"1": 20, "5": 60, "15": 120, "60": 365, "1D": 1825}
UP_TF = {"1": ("minutes", 1), "5": ("minutes", 5), "15": ("minutes", 15), "60": ("minutes", 60), "1D": ("days", 1)}
UP_SPAN = {"1": 28, "5": 28, "15": 28, "60": 85, "1D": 3000}
FY_RES = {"1": "1", "5": "5", "15": "15", "60": "60", "1D": "1D"}
FY_SPAN = {"1": 95, "5": 95, "15": 95, "60": 95, "1D": 360}
UP_INDEX = {"NIFTY": "NSE_INDEX|Nifty 50", "BANKNIFTY": "NSE_INDEX|Nifty Bank", "NIFTYIT": "NSE_INDEX|Nifty IT", "SENSEX": "BSE_INDEX|SENSEX"}
FY_INDEX = {"NIFTY": "NSE:NIFTY50-INDEX", "BANKNIFTY": "NSE:NIFTYBANK-INDEX", "NIFTYIT": "NSE:NIFTYIT-INDEX", "SENSEX": "BSE:SENSEX-INDEX"}

LOCK = threading.Lock()
SEM = threading.Semaphore(3)                  # never more than three broker calls at once
STATES, BAD, HIST, OUT = {}, {}, {}, {}       # logins in flight; brokers that just refused the token; old candles; short-lived answers
INSTR = {"t": 0, "map": {}}


class BrokerError(Exception):
    def __init__(self, msg, auth=False):
        super().__init__(msg)
        self.auth = auth


# ---------------------------------------------------------------- settings file
def _load():
    try:
        return json.loads(FILE.read_text("utf-8"))
    except Exception:
        return {}


def _write(d):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1), "utf-8")
    os.replace(tmp, FILE)


def status():
    s, out = _load(), {}
    for b, fields in FIELDS.items():
        c = s.get(b, {})
        out[b] = {"name": NAMES[b], "saved": {f: bool(c.get(f)) for f in fields}, "redirect_uri": c.get("redirect_uri", ""),
                  "id_hint": ("…" + c[fields[0]][-4:]) if c.get(fields[0]) else "", "token_time": c.get("token_time"), "bad": BAD.get(b, "")}
    return out


def save(broker, fields):
    if broker not in FIELDS:
        return {"error": "unknown broker"}
    new = {}
    for k, v in (fields or {}).items():
        v = str(v).strip()
        if k not in FIELDS[broker] or not v:                      # an empty box means "keep what is saved"
            continue
        if k == "redirect_uri":
            if not re.match(r"^https?://[^\s]{3,300}$", v):
                return {"error": "The redirect URL must start with http:// or https:// and have no spaces."}
        elif not VALUE.match(v):
            return {"error": f"{k.replace('_', ' ')}: paste it exactly as the broker shows it (no spaces)."}
        new[k] = v
    with LOCK:
        s = _load()
        c = s.setdefault(broker, {})
        c.update(new)
        if "access_token" in new:
            c["token_time"] = int(time.time())
            BAD.pop(broker, None)
        _write(s)
    _forget_cache(broker)
    return {"ok": True, "saved": sorted(new)}


def clear(broker, what):
    if broker not in FIELDS:
        return {"error": "unknown broker"}
    with LOCK:
        s = _load()
        if what == "all":
            s.pop(broker, None)
        else:
            c = s.get(broker, {})
            c.pop("access_token", None)
            c.pop("token_time", None)
        _write(s)
    BAD.pop(broker, None)
    _forget_cache(broker)
    return {"ok": True}


def _forget_cache(broker):
    for d in (HIST, OUT):
        for k in [k for k in d if k[0] == broker]:
            d.pop(k, None)


# ---------------------------------------------------------------- talking to the brokers
def _http(url, headers=None, data=None, timeout=25):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
    try:
        with SEM, urllib.request.urlopen(req, timeout=timeout) as r:
            code, raw = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, raw = e.code, e.read()
    try:
        obj = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        obj = {"message": raw[:120].decode("utf-8", "replace")}
    return code, obj


def _msg(o):
    if not isinstance(o, dict):
        return ""
    e = o.get("errors")
    if isinstance(e, list) and e and isinstance(e[0], dict):
        return str(e[0].get("message") or e[0].get("errorCode") or "")[:160]
    return str(o.get("message") or o.get("error_description") or o.get("error") or "")[:160]


def _refused(code, o):
    m = _msg(o).lower()
    return code == 401 or "token" in m or "unauthor" in m or (isinstance(o, dict) and o.get("code") in (-8, -15, -16, -17))


def _hdr(broker, c):
    if broker == "upstox":                                     # Upstox's candle service has been seen answering without a token, so one is sent only if you saved one
        return {"Accept": "application/json", **({"Authorization": "Bearer " + c["access_token"]} if c.get("access_token") else {})}
    return {"Accept": "application/json", "Authorization": f'{c["app_id"]}:{c["access_token"]}'}


def _days(d0, d1, span):
    """Windows of at most `span` days from d1 back to d0, newest first (the brokers cap how long one request may be)."""
    while d1 >= d0:
        a = max(d0, d1 - dt.timedelta(days=span - 1))
        yield a, d1
        d1 = a - dt.timedelta(days=1)


def _iso_ms(s):
    try:
        return int(dt.datetime.fromisoformat(s).timestamp() * 1000)
    except ValueError:
        return int(dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z").timestamp() * 1000)


# ---- Upstox
def _instruments():
    """Upstox identifies a stock by an instrument key, not its symbol. Their public list is cached on disk and refreshed once a day."""
    if INSTR["map"] and time.time() - INSTR["t"] < 86400:
        return INSTR["map"]
    try:
        if INSTR_FILE.exists() and time.time() - INSTR_FILE.stat().st_mtime < 86400:
            INSTR.update(t=time.time(), map=json.loads(INSTR_FILE.read_text("utf-8")))
            return INSTR["map"]
    except Exception:
        pass
    try:
        with SEM, urllib.request.urlopen(urllib.request.Request(INSTR_URL, headers=UA), timeout=60) as r:
            rows = json.loads(gzip.decompress(r.read()))
        m = {x["trading_symbol"].upper(): [x["instrument_key"], x.get("name") or x["trading_symbol"]]
             for x in rows if x.get("segment") == "NSE_EQ" and x.get("instrument_type") == "EQ" and x.get("trading_symbol") and x.get("instrument_key")}
        if not m:
            raise ValueError("empty list")
        INSTR_FILE.parent.mkdir(parents=True, exist_ok=True)
        INSTR_FILE.write_text(json.dumps(m), "utf-8")
        INSTR.update(t=time.time(), map=m)
    except Exception as e:
        if INSTR["map"]:
            return INSTR["map"]
        try:
            INSTR.update(t=time.time() - 80000, map=json.loads(INSTR_FILE.read_text("utf-8")))      # an older copy is better than none; retry soon
        except Exception:
            raise BrokerError(f"could not get Upstox's instrument list ({type(e).__name__})")
    return INSTR["map"]


def _up_key(sym):
    s = sym.upper()
    if s in UP_INDEX:
        return UP_INDEX[s], s
    hit = _instruments().get(s)
    if not hit:
        raise BrokerError(f"Upstox does not list {s}")
    return hit[0], hit[1]


def _up_rows(raw):
    return [[_iso_ms(r[0]), r[1], r[2], r[3], r[4], r[5]] for r in raw]


def _up_get(c, url):
    code, o = _http(url, _hdr("upstox", c))
    if code == 200 and isinstance(o, dict) and o.get("status") != "error":
        return _up_rows((o.get("data") or {}).get("candles") or [])
    raise BrokerError(_msg(o) or f"HTTP {code}", auth=_refused(code, o))


def _up_history(c, key, tf, d0, d1):
    unit, n = UP_TF[tf]
    rows = []
    for a, b in _days(d0, d1, UP_SPAN[tf]):
        rows += _up_get(c, f"{UP}/v3/historical-candle/{urllib.parse.quote(key, safe='')}/{unit}/{n}/{b:%Y-%m-%d}/{a:%Y-%m-%d}")
    return rows


def _up_today(c, key, tf, today):
    unit, n = UP_TF[tf]                                        # the intraday route also answers days/1: today's forming daily candle
    return _up_get(c, f"{UP}/v3/historical-candle/intraday/{urllib.parse.quote(key, safe='')}/{unit}/{n}")


# ---- Fyers
def _fy_symbol(sym):
    s = sym.upper()
    return FY_INDEX.get(s) or f"NSE:{s}-EQ"


def _fy_get(c, fsym, tf, t0, t1):
    q = urllib.parse.urlencode({"symbol": fsym, "resolution": FY_RES[tf], "date_format": 0, "range_from": int(t0), "range_to": int(t1), "cont_flag": 1})
    code, o = _http(FY + "/data/history?" + q, _hdr("fyers", c))
    if code == 200 and isinstance(o, dict) and o.get("s") == "ok":
        return [[int(r[0]) * 1000, r[1], r[2], r[3], r[4], r[5]] for r in (o.get("candles") or [])]
    if code == 200 and isinstance(o, dict) and o.get("s") == "no_data":
        return []
    raise BrokerError(_msg(o) or f"HTTP {code}", auth=_refused(code, o))


def _ist_epoch(d, end=False):
    return dt.datetime(d.year, d.month, d.day, 23 if end else 0, 59 if end else 0, 59 if end else 0, tzinfo=IST).timestamp()


def _unshift(rows, tf):
    """Fyers stamps intraday candles with real epoch times. If a stamp ever looks like local time written as UTC (the session would then
    sit 5.5 hours out), this notices and corrects it rather than drawing the whole day in the wrong place."""
    if tf == "1D" or not rows:
        return rows
    inside = lambda ms: 555 <= ((ms // 1000 + 19800) // 60) % 1440 < 930
    plain = sum(inside(r[0]) for r in rows)
    moved = sum(inside(r[0] - 19800000) for r in rows)
    return [[r[0] - 19800000] + r[1:] for r in rows] if moved > plain else rows


def _fy_history(c, fsym, tf, d0, d1):
    rows = []
    for a, b in _days(d0, d1, FY_SPAN[tf]):
        rows += _fy_get(c, fsym, tf, _ist_epoch(a), _ist_epoch(b, True))
    return _unshift(rows, tf)


def _fy_today(c, fsym, tf, today):
    d0 = today - dt.timedelta(days=4) if tf == "1D" else today
    return _unshift(_fy_get(c, fsym, tf, _ist_epoch(d0), time.time() + 60), tf)


# ---------------------------------------------------------------- candles for the chart
def _clean(rows, tf):
    out = {}
    for ms, o, h, l, c, v in rows:
        if None in (o, h, l, c):
            continue
        if tf == "1D":                                             # one stamp per day, 09:15 IST like Yahoo's
            d = dt.datetime.fromtimestamp(ms / 1000, IST)
            ms = int(dt.datetime(d.year, d.month, d.day, 9, 15, tzinfo=IST).timestamp() * 1000)
        elif not 555 <= ((ms // 1000 + 19800) // 60) % 1440 < 930:      # keep 09:15 to 15:30 IST
            continue
        out[ms] = [ms, round(o, 4), round(h, 4), round(l, 4), round(c, 4), int(v or 0)]
    return [out[k] for k in sorted(out)]


def _need(broker, c):
    return broker == "upstox" or all(c.get(k) for k in ("app_id", "access_token"))


def bars(broker, sym, tf, fresh=False):
    """Candles in the same shape engine.bars gives: {"bars": [[ms, o, h, l, c, v], ...], "prev_close", "name", "source"}, or {"error": ...}."""
    if broker not in FIELDS or tf not in DEPTH or not SAFE.match(sym or ""):
        return {"error": "bad symbol or timeframe"}
    c = _load().get(broker, {})
    nm = NAMES[broker]
    if not _need(broker, c):
        return {"error": f"{nm} is not connected yet"}
    if BAD.get(broker) and not fresh:
        return {"error": BAD[broker]}
    key = (broker, sym.upper(), tf)
    hit = OUT.get(key)
    if hit and not fresh and time.time() - hit[0] < 4:
        return hit[1]
    try:
        today = dt.datetime.now(IST).date()
        name, ref = sym.upper(), None
        if broker == "upstox":
            ref, name = _up_key(sym)
        else:
            ref = _fy_symbol(sym)
        h = HIST.get(key)
        if fresh or not h or h[0] != today or time.time() - h[1] > 1200:
            d0, d1 = today - dt.timedelta(days=DEPTH[tf]), today - dt.timedelta(days=1)
            old = _up_history(c, ref, tf, d0, d1) if broker == "upstox" else _fy_history(c, ref, tf, d0, d1)
            h = (today, time.time(), old)
            HIST[key] = h
            if len(HIST) > 60:
                HIST.pop(next(iter(HIST)))
        new = _up_today(c, ref, tf, today) if broker == "upstox" else _fy_today(c, ref, tf, today)
    except BrokerError as e:
        if e.auth:
            BAD[broker] = f"{nm} refused the login (it has probably expired): log in again under Data source."
            return {"error": BAD[broker]}
        return {"error": f"{nm}: {e}"}
    except Exception as e:
        return {"error": f"Could not reach {nm} ({type(e).__name__})"}
    rows = _clean(h[2] + new, tf)
    if not rows:
        return {"error": f"{nm} returned no candles for {sym.upper()}"}
    last_day = dt.datetime.fromtimestamp(rows[-1][0] / 1000, IST).date()
    prev = next((r[4] for r in reversed(rows) if dt.datetime.fromtimestamp(r[0] / 1000, IST).date() < last_day), None)
    res = {"sym": sym.upper(), "tf": tf, "bars": rows, "prev_close": prev, "name": name, "fetched": int(time.time()), "source": broker}
    OUT[key] = (time.time(), res)
    if len(OUT) > 100:
        OUT.pop(next(iter(OUT)))
    return res


def test(broker):
    r = bars(broker, "NIFTY", "5", fresh=True)
    if "error" in r:
        return {"ok": False, "msg": r["error"]}
    t = dt.datetime.fromtimestamp(r["bars"][-1][0] / 1000, IST)
    note = " Note: Upstox's candle service answers without checking a login, so this test cannot tell whether a saved token is valid." if broker == "upstox" else ""
    return {"ok": True, "msg": f"Working: {len(r['bars'])} Nifty 5-minute candles, the latest from {t:%d %b %H:%M} IST." + note}


# ---------------------------------------------------------------- login
def login_url(broker):
    c = _load().get(broker, {})
    ident = c.get("api_key" if broker == "upstox" else "app_id")
    secret = c.get("api_secret" if broker == "upstox" else "secret_id")
    if not (ident and secret and c.get("redirect_uri")):
        return {"error": "Save the key, the secret and the redirect URL first."}
    now = time.time()
    for k in [k for k, v in STATES.items() if v[1] < now]:
        STATES.pop(k, None)
    state = secrets.token_urlsafe(16)
    STATES[state] = (broker, now + 600)
    if broker == "upstox":
        url = f"{UP}/v2/login/authorization/dialog?" + urllib.parse.urlencode({"response_type": "code", "client_id": ident, "redirect_uri": c["redirect_uri"], "state": state})
    else:
        url = f"{FY}/api/v3/generate-authcode?" + urllib.parse.urlencode({"client_id": ident, "redirect_uri": c["redirect_uri"], "response_type": "code", "state": state})
    return {"url": url}


def _exchange(broker, c, code):
    if broker == "upstox":
        data = urllib.parse.urlencode({"code": code, "client_id": c["api_key"], "client_secret": c["api_secret"], "redirect_uri": c["redirect_uri"], "grant_type": "authorization_code"}).encode()
        st, o = _http(UP + "/v2/login/authorization/token", {"Accept": "application/json", "Content-Type": "application/x-www-form-urlencoded"}, data)
    else:
        h = hashlib.sha256(f'{c["app_id"]}:{c["secret_id"]}'.encode()).hexdigest()
        st, o = _http(FY + "/api/v3/validate-authcode", {"Content-Type": "application/json"}, json.dumps({"grant_type": "authorization_code", "appIdHash": h, "code": code}).encode())
    tok = o.get("access_token") if isinstance(o, dict) else None
    if not tok:
        raise BrokerError(_msg(o) or f"HTTP {st}")
    return tok


def _page(title, text, ok):
    col = "#14733f" if ok else "#b42336"
    return {"_html": f"<!doctype html><meta charset=utf-8><meta name=referrer content=no-referrer><title>{escape(title)}</title>"
                     f"<body style='font:15px/1.5 system-ui,sans-serif;max-width:520px;margin:12vh auto;padding:0 20px;color:#333'>"
                     f"<h2 style='color:{col};margin:0 0 8px'>{escape(title)}</h2><p>{escape(text)}</p></body>"}


def callback(broker, q):
    """The broker sends the browser back here after you log in; the one-time code in the address is swapped for the access token."""
    st = STATES.pop(q.get("state", ""), None)
    if broker not in FIELDS or not st or st[0] != broker or st[1] < time.time():
        return _page("Login not accepted", "This login link is old, or it was not started from the chart's Data source panel. Start it again from there.", False)
    code = q.get("code") if broker == "upstox" else q.get("auth_code")
    if not code:
        return _page("Login not finished", f"{NAMES[broker]} did not send back a login code. Try again from the chart.", False)
    try:
        tok = _exchange(broker, _load().get(broker, {}), code)
    except BrokerError as e:
        return _page("Login failed", f"{NAMES[broker]} said: {e}", False)
    except Exception as e:
        return _page("Login failed", f"Could not reach {NAMES[broker]} ({type(e).__name__}).", False)
    save(broker, {"access_token": tok})
    return _page(f"{NAMES[broker]} is connected", "You can close this window and go back to the chart.", True)


# ---------------------------------------------------------------- routes
def _local(req):
    """Settings are only for the computer the app runs on: not a phone on your network, not a tunnel."""
    if req is None or req.client_address[0] not in ("127.0.0.1", "::1", "::ffff:127.0.0.1"):
        return False
    return not any(req.headers.get(h) for h in ("X-Forwarded-For", "Cf-Connecting-Ip", "X-Forwarded-Host", "Forwarded"))


def handle(path, q, body=None, req=None):
    if not _local(req):
        return _page("Not allowed here", "Broker settings can only be used from the computer that runs this app.", False) if path.startswith("/api/velax/cb/") \
            else {"error": "Broker settings can only be changed from the computer that runs this app."}
    if path.startswith("/api/velax/cb/"):
        return callback(path.rsplit("/", 1)[1], q)
    if path == "/api/velax/broker/status":
        return {"brokers": status()}
    if path == "/api/velax/broker/login":
        return login_url(q.get("broker", "")) if q.get("broker") in FIELDS else {"error": "unknown broker"}
    if body is None:
        return {"error": "POST only"}
    b = str(body.get("broker", ""))
    if path == "/api/velax/broker/save":
        return save(b, body.get("fields"))
    if path == "/api/velax/broker/clear":
        return clear(b, body.get("what"))
    if path == "/api/velax/broker/test":
        return test(b) if b in FIELDS else {"error": "unknown broker"}
    return {"error": "not found"}
