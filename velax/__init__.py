"""VELAX: the VELA tab, a standalone chart with Pine Script indicators (Vela by LuxAlgo + the vela-pinets addon).

Nothing else in the app imports this package. The only places that mention it are the lines tagged "VELAX" in app.py (an import, one GET route,
one POST route for the broker settings, and a cache header for the VELA page) and the VELAX block in web/index.html (it builds its own tab button and frame). To remove the tab:
delete this folder, web/velax.html, web/velax/, install-velax.bat, local-patch/velax-tab.patch and apply-velax-patch.bat, and take out those
tagged lines. It has no background threads, no shared state and no effect on the SMC or RVOL tabs.

Data: engine.py serves Yahoo candles (the default). brokers.py adds Upstox and Fyers as options, with the settings and login for them; the keys
are kept in data/velax/brokers.json (not in git). tv.py fetches TradingView's built-in Pine scripts (and public open-source ones you search for)
for the Indicators dialog and keeps them in data/velax/tv/. Crypto candles (Binance, Coinbase, Hyperliquid) are fetched by the browser itself
through Vela's own providers, with no key and nothing passing through this app. If you remove the tab you can also delete data/velax/ to wipe
any saved keys and cached scripts.

The chart library is not stored in git: install-velax.bat fetches it from npm and builds web/velax/vendor/velax.bundle.js (see LICENSES.md).
"""
