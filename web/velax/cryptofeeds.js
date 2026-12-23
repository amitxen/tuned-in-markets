/* Extra crypto feeds for the VELA tab (Bybit, OKX, Kraken) and the "Crypto source" choice in the Data source panel.
   Binance, Coinbase and Hyperliquid come with the chart library. Everything here is public market data read straight from the exchange by your
   browser: no key, no login. To remove it: delete this file, its <script> tag and the lines in velax.html tagged "CRYPTO". */
(function () {
  "use strict";
  const TFS = ["1", "3", "5", "15", "30", "60", "240", "1D", "1W"];
  const norm = tf => String(tf).toUpperCase().replace(/^1(D|W|M)$/, "$1");
  const json = async url => {
    let r;
    for (let i = 0; ; i++) {
      r = await fetch(url, {headers: {Accept: "application/json"}});
      if (r.status !== 429 || i >= 5) break;                       // asked too fast while loading weeks of candles: wait, then ask again
      await new Promise(ok => setTimeout(ok, 700 * (i + 1)));
    }
    if (!r.ok) throw new Error(`${new URL(url).host} answered ${r.status}`);
    return r.json();
  };
  const bar = (t, o, h, l, c, v) => ({time: +t, open: +o, high: +h, low: +l, close: +c, volume: +v});

  // Ask for older and older pages until there are enough bars (or the exchange has no more). Every page is [bars]; `before` is in ms.
  async function collect(page, range) {
    const want = (range && range.limit) || 500, from = range && range.from, to = range && range.to;
    let out = [], before = to != null ? to + 1 : null;
    for (let i = 0; i < 40; i++) {
      const got = await page(before, want - out.length);
      if (!got.length) break;
      got.sort((a, b) => a.time - b.time);
      const older = before == null ? got : got.filter(b => b.time < before);
      if (!older.length) break;
      out = older.concat(out);
      before = older[0].time;
      if (from != null ? before <= from : out.length >= want) break;
    }
    if (from != null) out = out.filter(b => b.time >= from);
    if (to != null) out = out.filter(b => b.time <= to);
    return range && range.limit ? out.slice(-range.limit) : out;
  }

  function provider(name, load, fetchBars, tfs) {
    let list = null;
    const symbols = () => list || (list = load().catch(e => { list = null; console.warn("[crypto] " + name, e); return []; }));
    const find = async t => (await symbols()).find(s => s.ticker === String(t).toUpperCase());
    return {
      getBars: async (ticker, tf, range) => fetchBars(String(ticker).toUpperCase(), norm(tf), range, find),
      listSymbols: async () => (await symbols()).map(s => ({ticker: s.ticker, description: s.description, type: "crypto"})),
      async getSymbolInfo(ticker) {
        const k = String(ticker).toUpperCase(), s = (await find(k)) || {};
        const tick = s.tick || 0.01;
        return {ticker: k, tickerid: name.toUpperCase() + ":" + k, prefix: name.toUpperCase(), description: s.description || k, type: "crypto", currency: s.quote || "USD",
                mintick: tick, pricescale: Math.max(1, Math.round(1 / tick)), timezone: "Etc/UTC", session: "24x7", timeframes: {finest: "1", default: "60", list: tfs}};
      },
      info() { return {name: name, supportedTimeframes: tfs}; }
    };
  }

  // ---- Bybit (spot) ----
  const BYBIT_TF = {"1": "1", "3": "3", "5": "5", "15": "15", "30": "30", "60": "60", "240": "240", D: "D", W: "W"};
  const bybit = () => provider("Bybit",
    async () => (await json("https://api.bybit.com/v5/market/instruments-info?category=spot&limit=1000")).result.list
      .filter(s => s.status === "Trading")
      .map(s => ({ticker: s.symbol, description: `${s.baseCoin} / ${s.quoteCoin}`, quote: s.quoteCoin, tick: +s.priceFilter.tickSize})),
    (sym, tf, range) => {
      if (!BYBIT_TF[tf]) throw new Error("Bybit has no " + tf + " candles");
      return collect(async before => {
        const d = await json(`https://api.bybit.com/v5/market/kline?category=spot&symbol=${encodeURIComponent(sym)}&interval=${BYBIT_TF[tf]}&limit=1000${before ? "&end=" + (before - 1) : ""}`);
        if (d.retCode !== 0) throw new Error("Bybit: " + d.retMsg);
        return d.result.list.map(r => bar(r[0], r[1], r[2], r[3], r[4], r[5]));
      }, range);
    }, TFS);

  // ---- OKX (spot): recent candles come from one address, older ones from another ----
  const OKX_TF = {"1": "1m", "3": "3m", "5": "5m", "15": "15m", "30": "30m", "60": "1H", "240": "4H", D: "1Dutc", W: "1Wutc"};
  const okx = () => provider("OKX",
    async () => (await json("https://www.okx.com/api/v5/public/instruments?instType=SPOT")).data
      .filter(s => s.state === "live")
      .map(s => ({ticker: s.instId, description: `${s.baseCcy} / ${s.quoteCcy}`, quote: s.quoteCcy, tick: +s.tickSz})),
    (sym, tf, range) => {
      if (!OKX_TF[tf]) throw new Error("OKX has no " + tf + " candles");
      const q = `instId=${encodeURIComponent(sym)}&bar=${OKX_TF[tf]}&limit=300`;
      let old = false;                                             // once the recent list runs out, go straight to the history one
      return collect(async before => {
        const after = before ? "&after=" + before : "";
        let d = old ? null : await json(`https://www.okx.com/api/v5/market/candles?${q}${after}`);
        if (!d || (d.code === "0" && !d.data.length && before)) { old = true; d = await json(`https://www.okx.com/api/v5/market/history-candles?${q}${after}`); }
        if (d.code !== "0") throw new Error("OKX: " + d.msg);
        return d.data.map(r => bar(r[0], r[1], r[2], r[3], r[4], r[5]));
      }, range);
    }, TFS);

  // ---- Kraken (spot). Its public service only gives the latest 720 candles of each timeframe. ----
  const KRAKEN_TF = {"1": 1, "5": 5, "15": 15, "30": 30, "60": 60, "240": 240, D: 1440, W: 10080};
  const kname = a => a === "XBT" ? "BTC" : a === "XDG" ? "DOGE" : a;
  const KPAIR = {};
  const kraken = () => provider("Kraken",
    async () => Object.values((await json("https://api.kraken.com/0/public/AssetPairs")).result)
      .filter(p => p.wsname && (!p.status || p.status === "online"))
      .map(p => {
        const [base, quote] = p.wsname.split("/").map(kname);
        KPAIR[base + quote] = p.altname;
        return {ticker: base + quote, description: `${base} / ${quote}`, quote, tick: Math.pow(10, -p.pair_decimals)};
      }),
    async (sym, tf, range, find) => {
      if (!KRAKEN_TF[tf]) throw new Error("Kraken has no " + tf + " candles");
      await find(sym);
      const d = await json(`https://api.kraken.com/0/public/OHLC?pair=${encodeURIComponent(KPAIR[sym] || sym)}&interval=${KRAKEN_TF[tf]}`);
      if (d.error && d.error.length) throw new Error("Kraken: " + d.error[0]);
      const key = Object.keys(d.result).find(k => k !== "last");
      let out = d.result[key].map(r => bar(r[0] * 1000, r[1], r[2], r[3], r[4], r[6]));
      if (range) {
        if (range.from != null) out = out.filter(b => b.time >= range.from);
        if (range.to != null) out = out.filter(b => b.time <= range.to);
        if (range.limit) out = out.slice(-range.limit);
      }
      return out;
    }, TFS.filter(t => t !== "3"));

  // ---- which exchange crypto charts use ----
  const KEY = "velax.cryptosource";
  const VENUES = {
    binance: {label: "Binance", quote: "USDT", fmt: (b, q) => b + q},
    coinbase: {label: "Coinbase", quote: "USD", fmt: (b, q) => b + "-" + q},
    kraken: {label: "Kraken", quote: "USD", fmt: (b, q) => b + q},
    bybit: {label: "Bybit", quote: "USDT", fmt: (b, q) => b + q},
    okx: {label: "OKX", quote: "USDT", fmt: (b, q) => b + "-" + q}
  };
  let source = (() => { try { const v = localStorage.getItem(KEY); return VENUES[v] ? v : "auto"; } catch (e) { return "auto"; } })();
  let getWs = () => null, seen = new WeakMap(), show = () => {};

  const listed = (ws, venue, ticker) => { try { return !!ws.active.chart.data.symbols(venue).some(s => String(s.ticker).toUpperCase() === ticker); } catch (e) { return false; } };

  // The symbol this chart should use instead, or null to leave it alone.
  function better(ws, chart) {
    let r; try { r = chart.data.resolve(String(chart.market.symbol || "")); } catch (e) { return null; }
    if (!r || !r.provider) return null;
    const from = String(r.provider).toLowerCase(), m = /^([A-Z0-9]+?)[-/]?(USDT|USDC|USD)$/.exec(String(r.ticker).toUpperCase());
    if (!VENUES[from] || !m) return null;                                 // not a dollar pair on a spot exchange
    const [, base, quote] = m;
    const thin = from === "binance" && quote === "USD";                   // Binance's plain-USD pairs barely trade: flat candles, almost no volume
    let to;
    if (source === "auto") { if (!thin) return null; to = "coinbase"; }
    else { if (from === source && !thin) return null; to = source; }
    const v = VENUES[to];
    for (const q of [v.quote, quote]) {
      const t = v.fmt(base, q);
      if (!(to === "binance" && q === "USD") && listed(ws, to, t)) return to.toUpperCase() + ":" + t;
    }
    return null;
  }

  function tick() {
    const ws = getWs(); if (!ws) return;
    let cells; try { cells = ws.cells(); } catch (e) { return; }
    cells.forEach(c => {
      const ch = c.chart; let sym; try { sym = String(ch.market.symbol || ""); } catch (e) { return; }
      if (seen.get(ch) === sym) return;
      const next = better(ws, ch);
      if (next && next !== sym) {
        try { c.setSymbol(next); seen.set(ch, next); } catch (e) { console.warn("[crypto] switch", e); }      // the cell's own switch, so its labels follow
      } else {
        try { if (ch.data.resolve(sym) && ["binance", "coinbase", "kraken", "bybit", "okx"].every(n => ch.data.symbols(n).length)) seen.set(ch, sym); } catch (e) {}
      }
    });
    show();
  }

  function panel(root) {
    const box = root.querySelector("#csrc"), note = root.querySelector("#cstat"); if (!box) return;
    show = () => {
      box.querySelectorAll("button").forEach(b => b.classList.toggle("on", b.dataset.c === source));
      const t = source === "auto"
        ? "Auto: each symbol comes from the exchange you pick in search. Binance's plain-USD pairs (such as BTCUSD) barely trade, so those open on Coinbase."
        : `Every dollar crypto pair opens on ${VENUES[source].label}, whichever exchange you pick in search.` + (source === "kraken" ? " Kraken only gives its latest 720 candles." : "");
      if (note.textContent !== t) note.textContent = t;
    };
    box.querySelectorAll("button").forEach(b => b.onclick = () => {
      source = b.dataset.c; try { localStorage.setItem(KEY, source); } catch (e) {}
      seen = new WeakMap(); tick(); show();
    });
    show();
  }

  window.VelaCrypto = {
    providers: wrap => ({bybit: () => wrap(bybit()), okx: () => wrap(okx()), kraken: () => wrap(kraken())}),
    init(ws) { getWs = ws; setInterval(tick, 700); },
    panel
  };
})();
