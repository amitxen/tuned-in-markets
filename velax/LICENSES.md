# Licences of what the VELA tab uses

Nothing from these packages is stored in git. `install-velax.bat` downloads them from npm (install scripts switched off), and builds one browser file,
`web/velax/vendor/velax.bundle.js`, which stays on your computer. The licence texts are copied next to it.

| Package | Licence | Notes |
| --- | --- | --- |
| `@luxalgo/vela` (the chart, 0.11.3) | Apache-2.0 | LuxAlgo's open-source core. |
| `@luxalgo/vela-pinets` (Pine Script addon, 0.3.6) | **AGPL-3.0-only** | Licensed this way because the PineTS runtime below is. |
| `pinets` (the Pine Script runtime, 0.13.1) | **AGPL-3.0-only** | LuxAlgo's PineTS. |
| `esbuild` (build step only) | MIT | Packs the files above into the one browser file. |

The AGPL parts matter if you ever give the running app to other people, or let them use it over a network. This app is for your own computer.
If that changes, read the licences, or LuxAlgo's commercial options, first.

Pine Script is a trademark of TradingView, Inc. These packages are independent of TradingView.
