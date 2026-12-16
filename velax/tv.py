"""VELAX: Pine Script indicators from TradingView's public script service, for the chart's Indicators dialog.

Four read-only jobs: the list of TradingView's own built-in scripts, the source code of one script, a search of public open-source scripts, and the code of a library a script imports.
Everything is fetched from this computer only when you ask, and the answers are kept in data/velax/tv/ (not in git) so TradingView is asked once.
The code is never run here: it goes to the chart page, where the Pine engine runs it in your browser.
These are TradingView's unofficial web endpoints, not a published API, so they can change or refuse at any time; the dialog then says so.
Pine Script and TradingView are trademarks of TradingView, Inc. This is not affiliated with or endorsed by them.
"""
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from sm import market as M

BASE = "https://pine-facade.tradingview.com/pine-facade/"
SEARCH = "https://www.tradingview.com/pubscripts-suggest-json/?search={}&offset={}"
UA = {"User-Agent": "Mozilla/5.0 (compatible; local-chart)", "Accept": "application/json"}
ID_OK = re.compile(r"^(STD;[A-Za-z0-9_%.\- ]{1,90}|PUB;[A-Za-z0-9]{16,64})$")
SHORT_OK = re.compile(r"^[A-Za-z0-9]{6,12}$")
DIR = M.DATA / "velax" / "tv"
DAY = 86400
LAST = {"t": 0.0}                                  # one request at a time and a short gap, so a click never turns into a burst


def _get(url, timeout=25):
    wait = 0.35 - (time.time() - LAST["t"])
    if wait > 0:
        time.sleep(wait)
    LAST["t"] = time.time()
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read(4_000_000))


def _disk(name):
    return DIR / name


def _read(path, max_age=None):
    try:
        if max_age is not None and time.time() - path.stat().st_mtime > max_age:
            return None
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _write(path, obj):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(obj), encoding="utf-8")
    except Exception:
        pass


def listing():
    """TradingView's built-in scripts: [{id, name, kind: study|strategy, short}]. Kept for a day; an old copy is used if TradingView does not answer."""
    path = _disk("standard.json")
    hit = _read(path, DAY)
    if hit is not None:
        return {"scripts": hit}
    try:
        raw = _get(BASE + "list/?filter=standard")
        rows = []
        for r in raw:
            k = (r.get("extra") or {}).get("kind")
            if k in ("study", "strategy") and ID_OK.match(r.get("scriptIdPart", "")):
                rows.append({"id": r["scriptIdPart"], "name": r.get("scriptName") or r["scriptIdPart"], "kind": k})
        rows.sort(key=lambda x: x["name"].lower())
        _write(path, rows)
        return {"scripts": rows}
    except Exception as e:
        old = _read(path)
        if old is not None:
            return {"scripts": old, "stale": True}
        return {"error": f"TradingView's script list did not answer ({type(e).__name__})."}


def source(sid):
    """The Pine source of one script by id (STD;... built-in, PUB;... public open-source). Protected and invite-only scripts have no readable source."""
    if not ID_OK.match(sid or ""):
        return {"error": "That is not a script id."}
    path = _disk("src-" + re.sub(r"[^A-Za-z0-9]", "_", sid) + ".json")
    hit = _read(path, 7 * DAY)
    if hit is not None:
        return hit
    try:
        d = _get(BASE + "get/" + urllib.parse.quote(sid, safe="") + "/last")
    except urllib.error.HTTPError as e:
        return {"error": "TradingView refused the code of this script." + (" It may be protected or invite-only." if e.code in (401, 403, 404) else f" (HTTP {e.code})")}
    except Exception as e:
        return {"error": f"TradingView did not answer ({type(e).__name__})."}
    src = d.get("source") or ""
    if not src.strip() or d.get("scriptAccess") not in (None, "open_no_auth", "open"):
        return {"error": "This script is protected or invite-only: TradingView keeps its code private, so it cannot run here."}
    out = {"id": sid, "name": d.get("scriptName") or sid, "source": src, "version": d.get("version")}
    _write(path, out)
    return out


def search(q, offset=0):
    """Public open-source scripts matching a word. Each row says who wrote it; the dialog marks them as community code."""
    q = (q or "").strip()[:60]
    if len(q) < 2:
        return {"results": []}
    try:
        off = max(0, min(int(offset), 200))
    except (TypeError, ValueError):
        off = 0
    try:
        raw = _get(SEARCH.format(urllib.parse.quote(q), off))
    except Exception as e:
        return {"error": f"TradingView's search did not answer ({type(e).__name__})."}
    rows = []
    for r in raw.get("results", []):
        sid = r.get("scriptIdPart", "")
        if not ID_OK.match(sid) or r.get("access") not in (1, None) or (r.get("extra") or {}).get("kind") not in ("study", "strategy"):
            continue
        rows.append({"id": sid, "name": r.get("scriptName") or r.get("title") or sid, "kind": r["extra"]["kind"], "author": (r.get("author") or {}).get("username", ""),
                     "likes": r.get("agreeCount", 0), "short": r.get("imageUrl", "")})
    return {"results": rows}


# Ids of libraries the search cannot find by name (their names are too common to rank). Each is the public id of the library on TradingView; the code itself is still fetched from TradingView.
KNOWN_LIBS = {("tradingview", "ta"): "PUB;77c0f0012daa4ff09d68b6f3bed95a7f", ("tradingview", "relativevalue"): "PUB;6833441ada4d4ec3b4d4d90904e5e21a",
              ("pinecoders", "time"): "PUB;8d1a7398dfe74e90b61565306a76cb60", ("tradingview", "valueattime"): "PUB;93c370b77ca04be790a370fdbf8a7f3c"}
LIB_OK = re.compile(r"^([A-Za-z0-9_.\-]{1,40})/([A-Za-z0-9_.\-]{1,60})/([0-9]{1,4})$")


def library(path):
    """The source of a TradingView library named in an `import user/name/version` line, found by searching the open library list.
    The answer for a given user/name/version never changes, so it is kept for good. Returns {source} or {error}."""
    m = LIB_OK.match(path or "")
    if not m:
        return {"error": "That is not a library path."}
    user, name, ver = m.group(1), m.group(2), m.group(3)
    disk = _disk("lib-" + re.sub(r"[^A-Za-z0-9]", "_", path) + ".json")
    hit = _read(disk)
    if hit is not None:
        return hit
    idp = _disk("libid-" + re.sub(r"[^A-Za-z0-9]", "_", user + "_" + name) + ".json")
    lib_id = KNOWN_LIBS.get((user.lower(), name.lower())) or (_read(idp, 30 * DAY) or {}).get("id")
    try:
        if not lib_id:
            if _read(_disk("libno-" + re.sub(r"[^A-Za-z0-9]", "_", user + "_" + name) + ".json"), DAY) is not None:
                return {"error": f"The library {path} could not be found in TradingView's public library list."}
            for q, offs in ((name, range(0, 200, 20)), (user + " " + name, (0, 20))):
                for off in offs:
                    for r in _get(SEARCH.format(urllib.parse.quote(q), off)).get("results", []):
                        if ((r.get("extra") or {}).get("kind") == "library" and (r.get("author") or {}).get("username", "").lower() == user.lower()
                                and str(r.get("scriptName", "")).lower() == name.lower() and ID_OK.match(r.get("scriptIdPart", ""))):
                            lib_id = r["scriptIdPart"]
                            break
                    if lib_id:
                        break
                if lib_id:
                    break
            if not lib_id:
                _write(_disk("libno-" + re.sub(r"[^A-Za-z0-9]", "_", user + "_" + name) + ".json"), {"no": 1})
                return {"error": f"The library {path} could not be found in TradingView's public library list."}
            _write(idp, {"id": lib_id})
        d = _get(BASE + "get/" + urllib.parse.quote(lib_id, safe="") + "/" + ver + ".0")
    except urllib.error.HTTPError as e:
        return {"error": f"TradingView did not give the library {path} (HTTP {e.code})."}
    except Exception as e:
        return {"error": f"TradingView did not answer for the library {path} ({type(e).__name__})."}
    src = d.get("source") or ""
    if not src.strip():
        return {"error": f"The library {path} has no readable code."}
    out = {"path": path, "source": src}
    _write(disk, out)
    return out


def link(url):
    """A pasted tradingview.com/script/<id>-<name>/ link: find that script through the search, by the short id in the link."""
    m = re.match(r"^https?://(?:www\.)?tradingview\.com/script/([A-Za-z0-9]{6,12})(?:-([^/?#]{0,80}))?", (url or "").strip())
    if not m or not SHORT_OK.match(m.group(1)):
        return {"error": "Paste a link that looks like tradingview.com/script/AbCd1234-Name/"}
    short, words = m.group(1), re.sub(r"[-_]+", " ", m.group(2) or "").strip()
    for q in [words, words.split(" ")[0] if words else ""]:
        for off in (0, 20, 40):
            r = search(q, off)
            if r.get("error"):
                return r
            for row in r["results"]:
                if row["short"] == short:
                    return {"results": [row]}
            if len(r["results"]) < 10:
                break
    return {"results": [], "note": "That script was not found. It may be protected, invite-only, or too new for the search."}


def handle(path, q):
    if path == "/api/velax/tv/list":
        return listing()
    if path == "/api/velax/tv/source":
        return source(q.get("id", ""))
    if path == "/api/velax/tv/search":
        return search(q.get("q", ""), q.get("offset", 0) or 0)
    if path == "/api/velax/tv/lib":
        return library(q.get("path", ""))
    if path == "/api/velax/tv/link":
        return link(q.get("url", ""))
    return {"error": "not found"}
