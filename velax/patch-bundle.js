// Post-build step for install-velax.bat: one small fix inside the bundled Pine engine (PineTS, AGPL-3.0, inside @luxalgo/vela-pinets).
//
// request.security() on a symbol that trades at other hours than the chart (a US index feeding an NSE chart) returned na on every bar:
// the engine only matched a chart bar to a secondary bar whose time window CONTAINS it. TradingView carries the last closed secondary bar
// forward instead (gaps off). The patch keeps the exact-window match first and only when none exists falls back to the latest bar that
// had already closed. Nothing changes for symbols whose hours overlap the chart's.
//
// usage: node patch-bundle.js <bundle.js>   - safe to run again; says so when the library text no longer matches.
const fs = require("fs");
const file = process.argv[2];
if (!file || !fs.existsSync(file)) { console.error("patch-bundle: bundle not found: " + file); process.exit(1); }
const OLD = "function Mp(t,e,n,r,i=!1,s=!1){for(let a=0;a<n.length;a++)if(n[a]<=t&&t<r[a])return i||s||e>=r[a]?a:a-1;return-1}";
const NEW = "function Mp(t,e,n,r,i=!1,s=!1){let b=-1;for(let a=0;a<n.length;a++){if(n[a]<=t&&t<r[a])return i||s||e>=r[a]?a:a-1;if(r[a]<=t)b=a}return b}";
let src = fs.readFileSync(file, "utf8");
const hits = src.split(OLD).length - 1;
if (hits === 1) {
  fs.writeFileSync(file, src.replace(OLD, () => NEW));
  console.log("patch-bundle: cross-session request.security fix applied.");
} else if (src.includes(NEW)) {
  console.log("patch-bundle: already applied.");
} else {
  console.log("patch-bundle: the engine text changed in this Pine library version (" + hits + " matches); skipped. Cross-market request.security may return na outside the chart's hours.");
}
