"""Market settings for the swing lab (India / NSE): every module reads them from here."""
import json

US = False

from sm import market as M
BARS, BENCH, TRADES, SUMMARY, CLS = "bars", "NIFTY", "swing_trades.pkl", "swing_summary.json", "classification.json"
INDICES = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK", "SENSEX": "^BSESN", "FINNIFTY": "NIFTY_FIN_SERVICE.NS",
           "MIDCPNIFTY": "NIFTY_MID_SELECT.NS", "NIFTYIT": "^CNXIT", "NIFTYAUTO": "^CNXAUTO", "NIFTYPHARMA": "^CNXPHARMA",
           "NIFTYMETAL": "^CNXMETAL", "NIFTYFMCG": "^CNXFMCG", "NIFTYREALTY": "^CNXREALTY", "NIFTYENERGY": "^CNXENERGY",
           "NIFTYPSUBANK": "^CNXPSUBANK", "NIFTYINFRA": "^CNXINFRA", "NIFTYMIDCAP": "NIFTY_MIDCAP_100.NS", "INDIAVIX": "^INDIAVIX"}
SUFFIX, TZ, VAL, MCAP = ".NS", M.IST, 1e7, 1e7
COST = None                     # computed in swing.py from the Indian delivery charges
SIZE = [(50000, "Large cap (₹50k cr+)"), (15000, "Mid cap (₹15–50k cr)"), (1, "Small cap (< ₹15k cr)")]
LIQ = ([0, 10, 30, 100, 1e9], ["Turnover < ₹10 cr/day", "₹10–30 cr/day", "₹30–100 cr/day", "₹100 cr+/day"])
BENCH_NAME, RS_TITLE, RS_WEAK = "Nifty 50", "Strength vs Nifty (3 months)", "Weaker than Nifty"
CAND = None                     # defined in swing_live.py

def universe():
    return None

def now():
    return M.now_ist()
AFTER_CLOSE = 16
