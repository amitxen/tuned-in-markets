// Pre-build step for install-velax.bat (runs after npm ci, before bundling): a small cursor fix inside the Vela chart library (Apache-2.0).
//
// Vela shows a hand over its own drawings and marks, but not over what Pine scripts paint in the chart: labels, signal shapes (plotshape/plotchar),
// boxes, lines and tables. Those are drawn onto the canvas and Vela only remembers hit areas for ones that carry a tooltip.
// The patch makes the drawing renderer remember a hit area for EVERY label, shape, box, line and table, and lets the chart's existing cursor hook
// ask for it. Nothing else changes: the crosshair, the tooltips and the drawing tools work as before.
//
// usage: node patch-vela.js   (from the velax folder)   - safe to run again; skips with a message when the library text no longer matches.
const fs = require("fs");
const path = require("path");
const file = path.join(__dirname, "node_modules", "@luxalgo", "vela", "dist", "chunk-RE3CCZ2L.js");
if (!fs.existsSync(file)) { console.error("patch-vela: library file not found: " + file); process.exit(1); }
let src = fs.readFileSync(file, "utf8");
const MARK = "/*velax-hit*/";
if (src.includes(MARK)) { console.log("patch-vela: already applied."); process.exit(0); }

const E = [];
const edit = (old, neu, all) => E.push({ old, neu, all: !!all });

// 1. the drawing renderer: a list of hit areas per render, next to the tooltip list
edit("    this.tipRegions = [];\n    if (this.isEmpty()) return;", "    this.tipRegions = [];\n    this.hitRegions = [];" + MARK + "\n    if (this.isEmpty()) return;");
edit("  labelTipRegions() {\n    return this.tipRegions;\n  }", "  labelTipRegions() {\n    return this.tipRegions;\n  }\n  labelHitRegions() {\n    return this.hitRegions || [];\n  }");
// 2. labels and signal shapes (all three look: point shapes, plain text, bubbles)
edit("        if (lb.tooltip) {\n          const r = Math.max(4, fontPx * 0.6) + 3;\n          this.tipRegions.push({ left: px - r, top: py - r, right: px + r, bottom: py + r, text: lb.tooltip });\n        }",
     "        {\n          const r = Math.max(4, fontPx * 0.6) + 3;\n          this.hitRegions.push({ left: px - r, top: py - r, right: px + r, bottom: py + r });\n          if (lb.tooltip) this.tipRegions.push({ left: px - r, top: py - r, right: px + r, bottom: py + r, text: lb.tooltip });\n        }");
edit("          if (lb.tooltip) this.tipRegions.push(this.textRegion(ctx, lb, px, py, fontPx, lb.tooltip));",
     "          this.hitRegions.push(this.textRegion(ctx, lb, px, py, fontPx, \"\"));\n          if (lb.tooltip) this.tipRegions.push(this.textRegion(ctx, lb, px, py, fontPx, lb.tooltip));");
edit("        const r = this.drawBubble(ctx, lb, px, py, fontPx, color);", "        const r = this.drawBubble(ctx, lb, px, py, fontPx, color);\n        this.hitRegions.push({ left: r.x, top: r.y, right: r.x + r.w, bottom: r.y + r.h });");
// 3. boxes and lines
edit("      if (right < 0 || left > W || bottom < 0 || top > H) continue;", "      if (right < 0 || left > W || bottom < 0 || top > H) continue;\n      this.hitRegions.push({ left, top, right, bottom });");
edit("      const [ax, ay, bx, by] = extendEndpoints(x1, y1, x2, y2, ln.extend, W, H);", "      const [ax, ay, bx, by] = extendEndpoints(x1, y1, x2, y2, ln.extend, W, H);\n      this.hitRegions.push({ seg: [ax, ay, bx, by], tol: Math.max(4, ln.width / 2 + 3) });");
// 4. the indicator slice painter: collect the pane's hit areas (tables add their own), shift them to chart space, and answer objectAt()
edit("    this.tips = [];", "    this.tips = [];\n    this.hits = [];", true);
edit("    paneTips.push(...this.drawScene.labelTipRegions());", "    paneTips.push(...this.drawScene.labelTipRegions());\n    const paneHits = [...this.drawScene.labelHitRegions()];\n    paneTips.hits = paneHits;");
edit("    ctx.restore();\n    for (const r of paneTips) {", "    ctx.restore();\n    for (const r of paneHits) (this.hits || (this.hits = [])).push(r.seg ? { seg: [r.seg[0], r.seg[1] + pane.bounds.top, r.seg[2], r.seg[3] + pane.bounds.top], tol: r.tol } : { ...r, top: r.top + pane.bounds.top, bottom: r.bottom + pane.bounds.top });\n    for (const r of paneTips) {");
edit("  labelTooltipAt(x, y) {", "  /** True when a plot-space point is over any label, signal shape, box, line or table a script painted. */\n  objectAt(x, y) {\n    for (const r of this.hits || []) {\n      if (r.seg) {\n        const [ax, ay, bx, by] = r.seg, dx = bx - ax, dy = by - ay, len2 = dx * dx + dy * dy;\n        const t = len2 ? Math.max(0, Math.min(1, ((x - ax) * dx + (y - ay) * dy) / len2)) : 0;\n        if (Math.hypot(x - (ax + t * dx), y - (ay + t * dy)) <= r.tol) return true;\n      } else if (x >= r.left && x <= r.right && y >= r.top && y <= r.bottom) return true;\n    }\n    return false;\n  }\n  labelTooltipAt(x, y) {");
// 5. tables: the whole table is one object
edit("  const x0 = x + fw;\n  const y0 = y + fw;", "  const x0 = x + fw;\n  const y0 = y + fw;\n  if (tips && tips.hits) tips.hits.push({ left: x0, top: y0, right: x0 + layout.w, bottom: y0 + layout.h });");
// 6. the cursor hook the chart already has: a hand over the marks and drawings; now over those objects too
edit("(this.chrome.markGlyphAt(x, y) ? \"pointer\" : null)", "(this.chrome.markGlyphAt(x, y) || this.indicatorSlices.objectAt(x, y) ? \"pointer\" : null)");

let out = src, bad = [];
for (const e of E) {
  const n = out.split(e.old).length - 1;
  if ((e.all && n < 1) || (!e.all && n !== 1)) { bad.push(e.old.split("\n")[0].trim().slice(0, 70) + " (" + n + " matches)"); continue; }
  out = e.all ? out.split(e.old).join(e.neu) : out.replace(e.old, () => e.neu);
}
if (bad.length) {
  console.log("patch-vela: the library text changed in this Vela version; nothing was changed. The hand cursor over script objects is skipped. Unmatched:\n  " + bad.join("\n  "));
  process.exit(0);
}
fs.writeFileSync(file, out);
console.log("patch-vela: hand cursor over script objects applied.");
