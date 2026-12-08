"""Earnings, dividends, ownership and insider activity for the long-term view.

Holder percentages and earnings history come from Yahoo; India's promoter and public holding by
quarter comes from NSE's shareholding filings."""
from datetime import date, datetime, timedelta

from sm import market as M
from . import yahoo as Y


def _raw(d, k):
    v = (d or {}).get(k)
    return v.get("raw") if isinstance(v, dict) else v


def _day(ts):
    try:
        return datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d") if ts else None
    except Exception:
        return None


def events(mk, sym, y):
    out = {"source": "Yahoo Finance", "next_earnings": None, "earnings": [], "dividend": None}
    try:
        r = Y.summary(y, "calendarEvents,earningsHistory,summaryDetail")
    except Exception as e:
        out["error"] = f"Yahoo summary unavailable ({type(e).__name__})"
        return out
    ce = r.get("calendarEvents") or {}
    ed = (ce.get("earnings") or {}).get("earningsDate") or []
    nxt = [_day(_raw(x, "raw") if isinstance(x, dict) and "raw" in x else x.get("raw") if isinstance(x, dict) else None) for x in ed]
    nxt = [d for d in nxt if d and d >= date.today().isoformat()]
    out["next_earnings"] = nxt[0] if nxt else None
    for h in (r.get("earningsHistory") or {}).get("history") or []:
        out["earnings"].append({"quarter": _day(_raw(h, "quarter")), "actual": _raw(h, "epsActual"), "estimate": _raw(h, "epsEstimate"),
                                "surprise_pct": None if _raw(h, "surprisePercent") is None else round(_raw(h, "surprisePercent") * 100, 1)})
    sd = r.get("summaryDetail") or {}
    if _raw(sd, "dividendRate") or _raw(sd, "trailingAnnualDividendRate"):
        out["dividend"] = {"yield": None if _raw(sd, "dividendYield") is None else round(_raw(sd, "dividendYield") * 100, 2), "rate": _raw(sd, "dividendRate") or _raw(sd, "trailingAnnualDividendRate"),
                           "ex_date": _day(_raw(sd, "exDividendDate")), "payout": None if _raw(sd, "payoutRatio") is None else round(_raw(sd, "payoutRatio") * 100)}
    return out


def holders_yahoo(y):
    try:
        r = Y.summary(y, "majorHoldersBreakdown,institutionOwnership")
    except Exception:
        return None
    mh = r.get("majorHoldersBreakdown") or {}
    top = [{"name": h.get("organization"), "pct": None if _raw(h, "pctHeld") is None else round(_raw(h, "pctHeld") * 100, 2), "shares": _raw(h, "position"), "date": _day(_raw(h, "reportDate"))}
           for h in (r.get("institutionOwnership") or {}).get("ownershipList", [])[:10]]
    return {"insiders_pct": None if _raw(mh, "insidersPercentHeld") is None else round(_raw(mh, "insidersPercentHeld") * 100, 1),
            "institutions_pct": None if _raw(mh, "institutionsPercentHeld") is None else round(_raw(mh, "institutionsPercentHeld") * 100, 1),
            "institutions_count": _raw(mh, "institutionsCount"), "top": top, "source": "Yahoo Finance (from regulatory holder filings)"}


def shareholding_nse(sym):
    """Promoter and public holding by quarter from NSE's shareholding-pattern filings."""
    d = M.get_json(f"https://www.nseindia.com/api/corporate-share-holdings-master?index=equities&symbol={sym}", 20)
    rows = []
    for x in d[:12]:
        try:
            rows.append({"date": datetime.strptime(x["date"], "%d-%b-%Y").strftime("%Y-%m-%d"), "promoter": float(x["pr_and_prgrp"]), "public": float(x["public_val"])})
        except Exception:
            pass
    return sorted(rows, key=lambda r: r["date"])


def ownership(mk, sym, y):
    out = {"holders": holders_yahoo(y)}
    try:
        out["shareholding"] = {"rows": shareholding_nse(sym), "source": "NSE shareholding pattern filings"}
    except Exception as e:
        out["shareholding_error"] = f"NSE shareholding unavailable ({type(e).__name__})"
    return out
