// Market profile (India). The pages read window.MK.
(function () {
  const IN = {
    id: "IN", label: "India", tzName: "IST", rsTitle: "Strength vs Nifty (3 months)", cur: "₹", loc: "en-IN", tz: "Asia/Kolkata", open: 555, sess: 375, eod: "15:15",
    bench: "NIFTY 50", benchS: "NIFTY", benchTitle: "Nifty", exch: "NSE",
    idx: [["NIFTY", "NIFTY"], ["BANKNIFTY", "BANKNIFTY"], ["SENSEX", "SENSEX"]],
    idxSet: ["NIFTY", "BANKNIFTY", "SENSEX", "FINNIFTY", "MIDCPNIFTY"],
    ticks: [["09:15", 0], ["10:00", 45], ["11:00", 105], ["12:00", 165], ["13:00", 225], ["14:00", 285], ["15:00", 345]],
    mcap: v => "₹" + Math.round(v / 1e7).toLocaleString("en-IN") + " cr",
    unit: "cr", unitName: "₹ crore", src: "NSE filings", filer: "NSE", tape: "F&O",
    t: {}
  };
  const all = {IN};
  const id = "IN";

  // minutes ahead of UTC that the exchange's clock is at a given instant (handles daylight saving)
  const offMin = (tz, ms) => {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-US", {timeZone: tz, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit"}).formatToParts(new Date(ms)).map(x => [x.type, x.value]));
    return (Date.UTC(+p.year, +p.month - 1, +p.day, +p.hour, +p.minute) - Math.floor(ms / 60000) * 60000) / 60000;
  };
  for (const m of Object.values(all)) {
    m.names = Object.fromEntries(m.idx);
    m.keys = m.idx.map(x => x[0]);
    // minutes into the trading day, kept between 1 and the session length
    m.nowMin = () => Math.max(1, Math.min(m.sess, Math.floor((Date.now() / 60000 + offMin(m.tz, Date.now())) % 1440) - m.open));
    // the UTC second at which a given exchange date's session opens (a daily candle's time)
    m.dayOpen = day => { const guess = Date.parse(day + "T00:00:00Z") + m.open * 60000; return (guess - offMin(m.tz, guess) * 60000) / 1000; };
    m.num = (v, d = 2) => Number(v).toLocaleString(m.loc, {minimumFractionDigits: d, maximumFractionDigits: d});
  }
  window.MARKETS = all;
  window.MK = all[id];
  window.setMarket = k => { try { localStorage.setItem("mlab.market", k); } catch (e) {} const u = new URL(location.href); u.searchParams.set("m", k); location.href = u.toString(); };
  // chart time axis: lightweight-charts labels in UTC by default, so ticks are formatted in the market's own time zone (the crosshair already is)
  window.tickFmt = (t, type) => {
    const d = new Date(t * 1000), o = {timeZone: window.MK.tz};
    if (type === 0) return d.toLocaleString(window.MK.loc, {...o, year: "numeric"});
    if (type === 1) return d.toLocaleString(window.MK.loc, {...o, month: "short"});
    if (type === 2) return d.toLocaleString(window.MK.loc, {...o, day: "numeric"});
    return d.toLocaleTimeString("en-GB", {...o, hour: "2-digit", minute: "2-digit", ...(type === 4 ? {second: "2-digit"} : {})});
  };
})();
