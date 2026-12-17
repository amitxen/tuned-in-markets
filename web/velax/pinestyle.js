// VELA: "Style" and "Visibility" tabs on a Pine script's settings dialog, like TradingView's.
// Vela's own dialog for a script has Inputs (and Properties) only. This adds two tabs next to them:
//   Style      every plot / hline / plotshape / plotchar / plotarrow / fill / bgcolor / barcolor the script draws, with its Show box,
//              colours (and opacity), line thickness and style, shape and position. Colours that are written into the code can be
//              changed here; colours the script works out itself (inputs, conditions) show only the fixed colours found in the code.
//   Visibility which timeframe kinds (minutes, hours, days, weeks, months) the script shows on.
// A Style change is a small text edit of the script (the same colour, width or display argument), applied with handle.updateCode when OK
// is pressed, so nothing else of the script is touched. Plain script, no dependencies; window.VelaStyle.init(() => workspace).
(function () {
  "use strict";
  const NAMED = {aqua: "#00BCD4", black: "#363A45", blue: "#2962FF", fuchsia: "#E040FB", gray: "#787B86", green: "#4CAF50", lime: "#00E676", maroon: "#880E4F", navy: "#311B92", olive: "#808000", orange: "#FF9800", purple: "#9C27B0", red: "#F23645", silver: "#B2B5BE", teal: "#089981", white: "#FFFFFF", yellow: "#FDD835"};
  const COLOR_RE = /color\.new\(\s*(#[0-9a-fA-F]{6,8}|color\.[a-z]+)\s*,\s*(\d+(?:\.\d+)?)\s*\)|color\.rgb\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d+(?:\.\d+)?)\s*)?\)|#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?|color\.(?:aqua|black|blue|fuchsia|gray|green|lime|maroon|navy|olive|orange|purple|red|silver|teal|white|yellow)\b/g;
  // positional order of each call's arguments (Pine v5/v6)
  const ORDER = {
    plot: ["series", "title", "color", "linewidth", "style", "trackprice", "histbase", "offset", "join", "editable", "show_last", "display"],
    hline: ["price", "title", "color", "linestyle", "linewidth", "editable", "display"],
    plotshape: ["series", "title", "style", "location", "color", "offset", "text", "textcolor", "editable", "size", "show_last", "display"],
    plotchar: ["series", "title", "char", "location", "color", "offset", "text", "textcolor", "editable", "size", "show_last", "display"],
    plotarrow: ["series", "title", "colorup", "colordown", "offset", "minheight", "maxheight", "editable", "show_last", "display"],
    plotcandle: ["open", "high", "low", "close", "title", "color", "wickcolor", "editable", "show_last", "bordercolor", "display"],
    plotbar: ["open", "high", "low", "close", "title", "color", "editable", "show_last", "display"],
    bgcolor: ["color", "offset", "editable", "show_last", "title", "display"],
    barcolor: ["color", "offset", "editable", "show_last", "title", "display"],
    fill: ["plot1", "plot2", "color", "title", "editable", "show_last", "fillgaps", "display"]
  };
  const COLORARGS = {plot: ["color"], hline: ["color"], plotshape: ["color", "textcolor"], plotchar: ["color", "textcolor"], plotarrow: ["colorup", "colordown"], plotcandle: ["color", "wickcolor", "bordercolor"], plotbar: ["color"], bgcolor: ["color"], barcolor: ["color"], fill: ["color"]};
  const DEFCOLOR = {plot: "#2962FF", hline: "#787B86", plotshape: "#2962FF", plotchar: "#2962FF"};
  const DEFTITLE = {plot: "Plot", hline: "Level", plotshape: "Shape", plotchar: "Character", plotarrow: "Arrow", plotcandle: "Candles", plotbar: "Bars", bgcolor: "Background", barcolor: "Bar colour", fill: "Fill"};
  const PLOT_STYLES = ["line", "linebr", "stepline", "histogram", "columns", "area", "areabr", "circles", "cross"];
  const SHAPES = ["arrowdown", "arrowup", "circle", "cross", "diamond", "flag", "labeldown", "labelup", "square", "triangledown", "triangleup", "xcross"];
  const LOCS = ["abovebar", "belowbar", "top", "bottom", "absolute"];
  const LOC_NAME = {abovebar: "Above bar", belowbar: "Below bar", top: "Top", bottom: "Bottom", absolute: "Absolute"};

  // ---- colours ----
  const hex2 = n => ("0" + Math.max(0, Math.min(255, n | 0)).toString(16)).slice(-2);
  const baseHex = s => { if (s[0] === "#") return s.slice(0, 7).toUpperCase(); const n = NAMED[s.slice(6)]; return n || null; };
  function parseColor(t) {
    let m;
    if (t.startsWith("color.new")) { m = /^color\.new\(\s*(\S+?)\s*,\s*(\d+(?:\.\d+)?)\s*\)$/.exec(t); const b = m && baseHex(m[1]); return b ? {hex: b, a: Math.max(0, Math.min(1, 1 - parseFloat(m[2]) / 100))} : null; }
    if (t.startsWith("color.rgb")) { m = /(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*(\d+(?:\.\d+)?))?/.exec(t); return m ? {hex: ("#" + hex2(+m[1]) + hex2(+m[2]) + hex2(+m[3])).toUpperCase(), a: m[4] == null ? 1 : Math.max(0, 1 - parseFloat(m[4]) / 100)} : null; }
    if (t[0] === "#") return {hex: t.slice(0, 7).toUpperCase(), a: t.length >= 9 ? parseInt(t.slice(7, 9), 16) / 255 : 1};
    const n = NAMED[t.slice(6)]; return n ? {hex: n, a: 1} : null;
  }
  const fmtColor = c => c.a >= 0.995 ? c.hex : `color.new(${c.hex}, ${Math.round((1 - c.a) * 100)})`;

  // ---- reading the script ----
  // the code with comments blanked and string contents replaced, so brackets and commas can be counted safely (same length as the source)
  function mask(src) {
    let o = "", i = 0; const n = src.length;
    while (i < n) {
      const c = src[i];
      if (c === "/" && src[i + 1] === "/") { while (i < n && src[i] !== "\n") { o += " "; i++; } continue; }
      if (c === '"' || c === "'") { o += c; i++; while (i < n && src[i] !== c) { if (src[i] === "\\" && i + 1 < n) { o += "xx"; i += 2; continue; } o += src[i] === "\n" ? "\n" : "x"; i++; } if (i < n) { o += c; i++; } continue; }
      o += c; i++;
    }
    return o;
  }
  function closeParen(code, i) { let d = 0; for (let k = i; k < code.length; k++) { const c = code[k]; if (c === "(") d++; else if (c === ")") { d--; if (d === 0) return k; } } return -1; }
  function splitArgs(code, s, e) {
    const out = []; let d = 0, st = s;
    const push = (a, b) => { while (a < b && /\s/.test(code[a])) a++; while (b > a && /\s/.test(code[b - 1])) b--; if (b > a) out.push({s: a, e: b}); };
    for (let k = s; k < e; k++) { const c = code[k]; if ("([{".includes(c)) d++; else if (")]}".includes(c)) d--; else if (c === "," && d === 0) { push(st, k); st = k + 1; } }
    push(st, e); return out;
  }
  function scan(src) {
    const code = mask(src), rows = [], used = {};
    const re = /(?<![\w.])(plotshape|plotchar|plotarrow|plotcandle|plotbar|plot|bgcolor|barcolor|fill|hline)\s*\(/g; let m, n = 0;
    while ((m = re.exec(code))) {
      const fn = m[1], open = m.index + m[0].length - 1, close = closeParen(code, open); if (close < 0) continue;
      const raw = splitArgs(code, open + 1, close); if (!raw.length) continue;
      const args = {}; let pos = 0;
      raw.forEach(a => { const nm = /^([A-Za-z_]\w*)\s*=(?!=)\s*/.exec(code.slice(a.s, a.e)); if (nm) args[nm[1]] = {s: a.s + nm[0].length, e: a.e}; else { const k = ORDER[fn][pos++]; if (k) args[k] = {s: a.s, e: a.e}; } });
      const last = raw[raw.length - 1].e, id = "r" + (n++), row = {id, fn, colors: [], fields: {}};
      let title = ""; const t = args.title && /^(["'])([\s\S]*)\1$/.exec(src.slice(args.title.s, args.title.e)); if (t) title = t[2];
      if (!title) title = DEFTITLE[fn]; used[title] = (used[title] || 0) + 1; row.title = used[title] > 1 ? title + " " + used[title] : title;
      // colours: every fixed colour written in the colour arguments
      COLORARGS[fn].forEach((key, ki) => {
        const a = args[key];
        if (!a) { if (ki === 0 && DEFCOLOR[fn]) row.colors.push({ins: true, pos: last, arg: key, c: parseColor(DEFCOLOR[fn])}); return; }
        const txt = src.slice(a.s, a.e); COLOR_RE.lastIndex = 0; let cm;
        while ((cm = COLOR_RE.exec(txt))) { const c = parseColor(cm[0]); if (c) row.colors.push({s: a.s + cm.index, e: a.s + cm.index + cm[0].length, arg: key, c}); }
      });
      const lit = (key, re) => { const a = args[key]; if (!a) return null; const mm = re.exec(src.slice(a.s, a.e)); return mm ? {s: a.s, e: a.e, v: mm[1]} : false; };
      if (fn === "plot" || fn === "hline") {
        const w = lit("linewidth", /^(\d+)$/);
        if (w) row.fields.linewidth = {s: w.s, e: w.e, v: +w.v}; else if (w === null) row.fields.linewidth = {ins: true, pos: last, arg: "linewidth", v: 1};
      }
      if (fn === "plot") {
        const st = lit("style", /^plot\.style_(\w+)$/);
        if (st && PLOT_STYLES.includes(st.v)) row.fields.style = {s: st.s, e: st.e, v: st.v}; else if (st === null) row.fields.style = {ins: true, pos: last, arg: "style", v: "line"};
      }
      if (fn === "plotshape") {
        const sh = lit("style", /^shape\.(\w+)$/);
        if (sh && SHAPES.includes(sh.v)) row.fields.shape = {s: sh.s, e: sh.e, v: sh.v}; else if (sh === null) row.fields.shape = {ins: true, pos: last, arg: "style", v: "xcross"};
      }
      if (fn === "plotshape" || fn === "plotchar") {
        const lc = lit("location", /^location\.(\w+)$/);
        if (lc && LOCS.includes(lc.v)) row.fields.location = {s: lc.s, e: lc.e, v: lc.v}; else if (lc === null) row.fields.location = {ins: true, pos: last, arg: "location", v: "abovebar"};
      }
      const dp = args.display, off = dp && /display\.none/.test(src.slice(dp.s, dp.e));
      row.show = {s: dp ? dp.s : null, e: dp ? dp.e : null, pos: last, v: !off, exprShow: !!dp && !/^display\.(all|none)$/.test(src.slice(dp.s, dp.e).trim())};
      rows.push(row);
    }
    return rows;
  }
  // the text edits that turn the staged changes into a new script
  function buildSource(src, rows, chg) {
    const reps = [], ins = {};
    const addIns = (pos, text) => { ins[pos] = (ins[pos] || "") + text; };
    const edit = (f, text) => { if (f.ins) addIns(f.pos, ", " + f.arg + "=" + text); else reps.push({s: f.s, e: f.e, text}); };
    rows.forEach(r => {
      r.colors.forEach((t, i) => { const v = chg[r.id + ":c" + i]; if (v) edit({ins: t.ins, pos: t.pos, arg: t.arg, s: t.s, e: t.e}, fmtColor(v)); });
      const F = r.fields, w = chg[r.id + ":linewidth"], st = chg[r.id + ":style"], sh = chg[r.id + ":shape"], lc = chg[r.id + ":location"];
      if (w != null && F.linewidth) edit(F.linewidth, String(w));
      if (st != null && F.style) edit(F.style, "plot.style_" + st);
      if (sh != null && F.shape) edit(F.shape, "shape." + sh);
      if (lc != null && F.location) edit(F.location, "location." + lc);
      const sw = chg[r.id + ":show"];
      if (sw != null) { const txt = sw ? "display.all" : "display.none"; if (r.show.s != null) reps.push({s: r.show.s, e: r.show.e, text: txt}); else if (!sw) addIns(r.show.pos, ", display=display.none"); }
    });
    Object.keys(ins).forEach(p => reps.push({s: +p, e: +p, text: ins[p]}));
    reps.sort((a, b) => b.s - a.s || b.e - a.e);                       // from the end, so earlier offsets stay true; an insert at the end of an argument goes before the replace that ends there
    let out = src; reps.forEach(r => { out = out.slice(0, r.s) + r.text + out.slice(r.e); });
    return out;
  }

  // ---- visibility by timeframe kind ----
  const VIS_KEY = "velax.vis", KINDS = [["m", "Minutes"], ["h", "Hours"], ["d", "Days"], ["w", "Weeks"], ["mo", "Months"]];
  const visLoad = () => { try { return JSON.parse(localStorage.getItem(VIS_KEY)) || {}; } catch (e) { return {}; } };
  const visSave = v => { try { localStorage.setItem(VIS_KEY, JSON.stringify(v)); } catch (e) {} };
  function tfKind(tf) {
    tf = String(tf || "").toUpperCase();
    if (/^\d+$/.test(tf)) { const n = +tf; return n < 60 ? "m" : n < 1440 ? "h" : "d"; }
    const m = /^(\d*)([SDWM])$/.exec(tf); if (!m) return "m";
    return m[2] === "D" ? "d" : m[2] === "W" ? "w" : m[2] === "M" ? "mo" : "m";
  }
  const nameOf = h => { const m = /(?:indicator|strategy|study)\s*\(\s*(?:title\s*=\s*)?["']([^"']{1,60})["']/.exec(h.source || ""); return m ? m[1] : ""; };
  const keyOf = (h, cell) => String(cell && (cell.id || cell.cellId) || "c") + ":" + h.id + ":" + nameOf(h);   // the name too, so a removed script's setting never lands on a new one that gets the same id
  const applied = {};
  function tick(ws) {
    let cfg; try { cfg = visLoad(); if (!Object.keys(cfg).length) return; ws.cells().forEach(c => { const kind = tfKind(c.chart.market.timeframe); c.chart.indicators().forEach(h => {
      const k = keyOf(h, c), v = cfg[k]; if (!v || h.source == null) return;
      const allow = v[kind] !== false; if (applied[k] === allow && h.visible === allow) return;
      if (h.visible !== allow) h.setVisible(allow); applied[k] = allow;
    }); }); } catch (e) {}
  }

  // ---- the dialog ----
  let getWs = null, css = null;
  function addCss() {
    if (css) return; css = document.createElement("style");
    css.textContent = `.vsx-panel{padding:14px 20px;overflow:hidden auto;flex:1 1 auto;color:var(--vela-fg,#e8ecee);font-size:13px}
.vsx-row{display:flex;align-items:center;gap:10px;padding:7px 0;flex-wrap:wrap}.vsx-row.sub{padding:3px 0 3px 30px}
.vsx-row .t{flex:1 1 140px;min-width:100px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.vsx-row .sub-l{flex:1 1 100px;color:var(--vela-fg-muted,#8b9299)}
.vsx-panel input[type=checkbox]{width:16px;height:16px;accent-color:var(--vela-accent,#46a76f);margin:0;flex:none}
.vsx-sw{width:34px;height:30px;padding:0;border:1px solid var(--vela-border,#2a2d31);border-radius:6px;background:none;cursor:pointer;flex:none}
.vsx-sw::-webkit-color-swatch-wrapper{padding:3px}.vsx-sw::-webkit-color-swatch{border:0;border-radius:4px}
.vsx-op{width:64px;accent-color:var(--vela-accent,#46a76f);flex:none}
.vsx-panel select,.vsx-panel input[type=number]{height:30px;border:1px solid var(--vela-border,#2a2d31);border-radius:6px;background:var(--vela-surface-sunken,#0f1012);color:inherit;padding:0 8px;font:inherit;flex:none}
.vsx-panel input[type=number]{width:60px}
.vsx-note{color:var(--vela-fg-muted,#8b9299);font-size:12px;line-height:1.5;margin-top:12px}
.vsx-off{opacity:.45}`;
    document.head.appendChild(css);
  }
  const el = (tag, props, kids) => { const e = document.createElement(tag); Object.assign(e, props || {}); (kids || []).forEach(k => e.appendChild(typeof k === "string" ? document.createTextNode(k) : k)); return e; };
  function swatch(c, onChange) {
    const cur = {hex: c.hex, a: c.a};
    const inp = el("input", {type: "color", className: "vsx-sw", value: cur.hex.toLowerCase(), title: "Colour"});
    const op = el("input", {type: "range", className: "vsx-op", min: 0, max: 100, value: Math.round(cur.a * 100), title: "Opacity"});
    const fire = () => onChange({hex: cur.hex, a: cur.a});
    inp.oninput = () => { cur.hex = inp.value.toUpperCase(); fire(); };
    op.oninput = () => { cur.a = op.value / 100; fire(); };
    return [inp, op];
  }
  const sel = (opts, val, label, onChange) => { const s = el("select", {}, opts.map(o => el("option", {value: o, textContent: label(o), selected: o === val}))); s.onchange = () => onChange(s.value); return s; };

  function buildStyle(rows, chg, dirty) {
    const p = el("div", {className: "vsx-panel", hidden: true});
    if (!rows.length) { p.appendChild(el("div", {className: "vsx-note", textContent: "This script draws no plots, shapes or fills that this tab can style. Lines, labels, boxes and tables that the script draws itself follow its own code and its Inputs."})); return p; }
    rows.forEach(r => {
      const line = el("div", {className: "vsx-row"}), box = el("input", {type: "checkbox", checked: r.show.v, title: "Show"});
      const ttl = el("span", {className: "t", textContent: r.title, title: r.title});
      box.onchange = () => { chg[r.id + ":show"] = box.checked; line.classList.toggle("vsx-off", !box.checked); dirty(); };
      if (r.show.exprShow) { box.disabled = true; box.title = "The script decides when this shows"; }
      line.append(box, ttl);
      const multi = r.colors.length > 1;
      if (!multi && r.colors[0]) swatch(r.colors[0].c, v => { chg[r.id + ":c0"] = v; dirty(); }).forEach(x => line.appendChild(x));
      const F = r.fields;
      if (F.shape) line.appendChild(sel(SHAPES, F.shape.v, o => o, v => { chg[r.id + ":shape"] = v; dirty(); }));
      if (F.location) line.appendChild(sel(LOCS, F.location.v, o => LOC_NAME[o], v => { chg[r.id + ":location"] = v; dirty(); }));
      if (F.style) line.appendChild(sel(PLOT_STYLES, F.style.v, o => o, v => { chg[r.id + ":style"] = v; dirty(); }));
      if (F.linewidth) { const w = el("input", {type: "number", min: 1, max: 8, value: F.linewidth.v, title: "Thickness"}); w.onchange = () => { const n = Math.max(1, Math.min(8, Math.round(+w.value) || 1)); w.value = n; chg[r.id + ":linewidth"] = n; dirty(); }; line.appendChild(w); }
      line.classList.toggle("vsx-off", !r.show.v);
      p.appendChild(line);
      if (multi) r.colors.forEach((t, i) => { const sub = el("div", {className: "vsx-row sub"}, [el("span", {className: "sub-l", textContent: "Color " + i})]); swatch(t.c, v => { chg[r.id + ":c" + i] = v; dirty(); }).forEach(x => sub.appendChild(x)); p.appendChild(sub); });
    });
    p.appendChild(el("div", {className: "vsx-note", textContent: "Changes are written into the script when you press OK. Colours the script works out itself (from inputs or conditions) are changed under Inputs or in the code."}));
    return p;
  }
  function buildVis(key, chg2) {
    const p = el("div", {className: "vsx-panel", hidden: true}), cfg = visLoad()[key] || {};
    p.appendChild(el("div", {className: "vsx-note", textContent: "Show this script on:", style: "margin:0 0 6px"}));
    KINDS.forEach(([k, name]) => { const row = el("div", {className: "vsx-row"}), b = el("input", {type: "checkbox", checked: cfg[k] !== false}); b.onchange = () => { chg2[k] = b.checked; }; row.append(b, el("span", {className: "t", textContent: name})); p.appendChild(row); });
    p.appendChild(el("div", {className: "vsx-note", textContent: "A script you hide for a kind of timeframe disappears when the chart is on it and comes back on the others."}));
    return p;
  }

  function findHandle(dlg) {
    const ws = getWs && getWs(); if (!ws) return null;
    let cells; try { cells = ws.cells(); } catch (e) { return null; }
    for (const c of cells) { let list = []; try { list = c.chart.indicators(); } catch (e) {} for (const h of list) { if (h.source != null && h.language === "pine" && dlg.querySelector(`[id^="vela-inp-${h.id}-"]`)) return {h, cell: c}; } }
    return null;
  }
  function enhance(dlg, tries) {
    if (dlg.dataset.vsx || (tries === 0 && dlg.dataset.vsxP)) return;
    dlg.dataset.vsxP = "1";
    const tl = dlg.querySelector('[role="tablist"]'), body = dlg.querySelector(".vela-dialog-body");
    const hit = tl && body && findHandle(dlg);
    if (!hit) { if (tries < 25) setTimeout(() => enhance(dlg, tries + 1), 80); return; }
    dlg.dataset.vsx = "1";
    const {h, cell} = hit, src0 = h.source, rows = scan(src0), chg = {}, visChg = {}, ws = getWs();
    const natTabs = [...tl.querySelectorAll('[role="tab"]')], natPanels = [...body.querySelectorAll(':scope > [role="tabpanel"]')];
    const mkTab = label => { const b = natTabs[0].cloneNode(false); ["id", "data-value", "aria-controls", "data-selected", "data-focus"].forEach(a => b.removeAttribute(a)); b.setAttribute("aria-selected", "false"); b.tabIndex = -1; b.textContent = label; return b; };
    const stTab = mkTab("Style"), vsTab = mkTab("Visibility");
    const stPanel = buildStyle(rows, chg, () => {}), vsPanel = buildVis(keyOf(h, cell), visChg);
    const mine = [[stTab, stPanel], [vsTab, vsPanel]];
    tl.append(stTab, vsTab); (natPanels[natPanels.length - 1] || body.lastElementChild).after(stPanel); stPanel.after(vsPanel);
    const showPanel = (p, on) => { p.hidden = !on; p.style.display = on ? (p.classList.contains("vsx-panel") ? "block" : "grid") : "none"; };
    const selectTab = (t, on) => { t.setAttribute("aria-selected", on ? "true" : "false"); if (on) t.setAttribute("data-selected", ""); else t.removeAttribute("data-selected"); t.tabIndex = on ? 0 : -1; };
    mine.forEach(([t, p]) => t.addEventListener("click", e => {
      e.preventDefault(); e.stopPropagation();
      natTabs.forEach(b => selectTab(b, false)); natPanels.forEach(q => showPanel(q, false));
      mine.forEach(([t2, p2]) => { selectTab(t2, t2 === t); showPanel(p2, p2 === p); });
    }));
    natTabs.forEach((b, i) => b.addEventListener("click", () => setTimeout(() => {                 // Vela may not notice a tab it already had selected: put the right panel back myself
      mine.forEach(([t2, p2]) => { selectTab(t2, false); showPanel(p2, false); });
      natTabs.forEach((b2, j) => selectTab(b2, j === i)); natPanels.forEach((q, j) => showPanel(q, j === i));
    }, 0)));
    const foot = dlg.querySelector(".vela-dialog-footer");
    if (foot) foot.addEventListener("click", e => {
      const b = e.target.closest && e.target.closest("button"); if (!b || b.textContent.trim() !== "OK") return;
      setTimeout(async () => {
        if (Object.keys(visChg).length) { const all = visLoad(), k = keyOf(h, cell); all[k] = Object.assign({}, all[k], visChg); visSave(all); delete applied[k]; tick(ws); }
        if (!Object.keys(chg).length) return;
        try {
          const now = h.source != null ? h.source : src0, next = now === src0 ? buildSource(src0, rows, chg) : null;
          if (next == null) { ws.toast("The script changed while the dialog was open, so the style changes were not applied. Open the settings again.", "error"); return; }
          if (next === now) return;
          const r = await h.updateCode(next);
          if (!r.ok) ws.toast("The style change could not be applied: " + String(r.error && r.error.message || r.error || "the script no longer runs").slice(0, 160), "error");
          else { try { ws.markStateDirty && ws.markStateDirty(); } catch (e2) {} }
        } catch (e3) { try { ws.toast("The style change failed: " + (e3 && e3.message || e3), "error"); } catch (e4) {} }
      }, 0);
    }, true);
  }
  function init(getter) {
    if (getWs) return; getWs = getter; addCss();
    const look = () => document.querySelectorAll(".vela-ind-dialog:not([data-vsx])").forEach(d => enhance(d, 0));
    new MutationObserver(look).observe(document.body, {childList: true, subtree: true});
    look();
  }
  window.VelaStyle = {init, tick, scan, buildSource, tfKind};
})();
