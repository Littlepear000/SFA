"""
The Gap Fill map as one self-contained HTML file, to share with colleagues.

    build_html(status) -> str        status = workflow.gap_status(<version>)

The file has everything in it (data, styles, script; nothing is loaded from the internet), so it opens in
any browser, also offline or as an e-mail attachment. It shows:
    - the counts (observed, gaps, filled, not filled)
    - the country x year map, coloured by state, with the same sort / filter / search as the app, and a
      tooltip per cell (result, source report, last failure, candidate reports)
    - a list of every country-year that is still missing, with why and which reports were tried, which can
      be filtered and downloaded as CSV -- a checklist for reviewing the missing years by hand
"""
from __future__ import annotations

import html
import json
from datetime import datetime

STATES = {  # code: (label, colour)
    "o": ("Observed (Round 1-3 or earlier gap fill)", "#c9d6e3"),
    "f": ("Filled", "#2f9e5b"),
    "w": ("Filled, with a warning", "#8fd0a5"),
    "g": ("Gap: not tried yet", "#f0a646"),
    "x": ("Gap: no later report to read it from", "#f6dcb4"),
    "n": ("Not filled: no later report", "#f6dcb4"),
    "u": ("Not filled: no actual value found", "#d9534f"),
    "e": ("API error (run again)", "#8e6bd1"),
}

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root{ --fg:#17171a; --muted:#6b6b74; --line:#e3e3e6; --bg:#f6f6f4; --panel:#fff; --accent:#1d4ed8; }
*{ box-sizing:border-box; } body{ margin:0; background:var(--bg); color:var(--fg); font:14px/1.45 -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; }
main{ max-width:1500px; margin:0 auto; padding:20px 24px 48px; display:flex; flex-direction:column; gap:16px; }
h1{ font-size:20px; margin:0; } h2{ font-size:16px; margin:0 0 8px; } .muted{ color:var(--muted); } .small{ font-size:12.5px; }
.card{ background:var(--panel); border:1px solid var(--line); border-radius:10px; padding:16px 18px; }
.tiles{ display:grid; grid-template-columns:repeat(auto-fit, minmax(10rem,1fr)); gap:10px; }
.tile{ border:1px solid var(--line); border-radius:8px; padding:8px 12px; } .tile b{ display:block; font-size:22px; font-variant-numeric:tabular-nums; }
.legend{ display:flex; flex-wrap:wrap; gap:6px 16px; font-size:12.5px; margin:8px 0; } .legend i{ display:inline-block; width:12px; height:12px; border-radius:2px; margin-right:6px; vertical-align:-1px; }
.tools{ display:flex; flex-wrap:wrap; gap:10px 16px; align-items:center; font-size:13px; margin-bottom:8px; }
select, input{ font:inherit; padding:5px 8px; border:1px solid #cfcfd4; border-radius:6px; background:#fff; }
.map{ position:relative; overflow:auto; max-height:75vh; border:1px solid var(--line); border-radius:8px; padding:6px; }
.map text{ font:11px -apple-system, "Segoe UI", Helvetica, Arial, sans-serif; fill:#55555c; } .map text.yr{ fill:var(--muted); font-size:10.5px; }
.map rect.c:hover{ stroke:#17171a; stroke-width:1.5; }
.tip{ position:absolute; display:none; pointer-events:none; background:#fff; border:1px solid #cfcfd4; border-radius:8px; padding:8px 10px; font-size:12.5px; box-shadow:0 6px 18px rgba(0,0,0,.14); max-width:30rem; z-index:3; }
.tip b{ display:block; margin-bottom:3px; } .tip div{ color:var(--muted); margin-top:3px; }
table{ border-collapse:collapse; width:100%; font-size:12.5px; } th, td{ text-align:left; padding:5px 8px; border-bottom:1px solid var(--line); vertical-align:top; }
th{ position:sticky; top:0; background:#fff; color:#55555c; } .tbl{ max-height:60vh; overflow:auto; border:1px solid var(--line); border-radius:8px; }
.sw{ display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:6px; }
button{ font:inherit; padding:5px 12px; border-radius:6px; border:1px solid #cfcfd4; background:#fff; cursor:pointer; } button:hover{ border-color:var(--accent); color:var(--accent); }
</style></head><body><main>
<div><h1>__TITLE__</h1><div class="muted small">__SUBTITLE__</div></div>
<div class="card"><div class="tiles" id="tiles"></div><div class="legend" id="legend"></div></div>
<div class="card">
  <h2>Country × year</h2>
  <div class="tools">
    <label>Sort <select id="sort"><option value="gaps">Most missing first</option><option value="name">A–Z</option></select></label>
    <label><input type="checkbox" id="only" checked> Only countries with gaps</label>
    <input type="search" id="q" placeholder="Country">
  </div>
  <div class="map" id="map"><div class="tip" id="tip"></div></div>
</div>
<div class="card">
  <h2>Still missing</h2>
  <div class="tools">
    <label>State <select id="tstate"></select></label>
    <input type="search" id="tq" placeholder="Country">
    <span class="muted" id="tcount"></span>
    <button id="csv">Download as CSV</button>
  </div>
  <div class="tbl"><table><thead><tr><th>Country</th><th>Year</th><th>State</th><th>Last try</th><th>Candidate reports (T+2 … T+4)</th></tr></thead><tbody id="tbody"></tbody></table></div>
</div>
<p class="muted small">Made with the DSA Database app. Gap Fill reads a missing year from the same country's later staff reports (T+2, T+3, T+4), and keeps it only when that report shows the year as an actual (historical) column.</p>
</main>
<script>
const D = __DATA__;
const S = D.states, $ = (id) => document.getElementById(id);
const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (n) => Number(n || 0).toLocaleString("en-US");
const c = D.counts, total = D.countries.length * D.years.length;
const filled = (c.f || 0) + (c.w || 0), gaps = total - (c.o || 0) - (c["."] || 0), notf = (c.u || 0) + (c.n || 0) + (c.x || 0);
$("tiles").innerHTML = [["Countries × years", `${fmt(D.countries.length)} × ${fmt(D.years.length)}`], ["Observed", fmt(c.o)], ["Gaps", fmt(gaps)],
  ["Filled", `${fmt(filled)} <span class="muted small">(${gaps ? Math.round(100 * filled / gaps) : 0}%)</span>`], ["Still missing", fmt(gaps - filled)]]
  .map(([l, v]) => `<div class="tile"><span class="muted">${l}</span><b>${v}</b></div>`).join("");
const used = new Set(D.grid.join(""));
$("legend").innerHTML = Object.keys(S).filter((k) => used.has(k)).map((k) => `<span><i style="background:${S[k][1]}"></i>${S[k][0]}</span>`).join("");
const isGap = (ch) => ch !== "o" && ch !== ".";
function draw() {
  const q = $("q").value.trim().toLowerCase(), only = $("only").checked, byName = $("sort").value === "name";
  let rows = D.countries.map((name, i) => ({ name, i, row: D.grid[i], n: [...D.grid[i]].filter((ch) => isGap(ch) && ch !== "f" && ch !== "w").length,
    g: [...D.grid[i]].filter(isGap).length }));
  if (only) rows = rows.filter((r) => r.g > 0);
  if (q) rows = rows.filter((r) => r.name.toLowerCase().includes(q));
  rows.sort(byName ? (a, b) => a.name.localeCompare(b.name) : (a, b) => b.n - a.n || b.g - a.g || a.name.localeCompare(b.name));
  const cw = 24, ch = 15, left = 210, top = 26, ny = D.years.length, W = left + ny * cw + 60, H = top + rows.length * ch + 6;
  let s = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}"><defs><pattern id="h" width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="4" height="4" fill="${S.x[1]}"/><line x1="0" y1="0" x2="0" y2="4" stroke="${S.g[1]}" stroke-width="1.3"/></pattern></defs>`;
  D.years.forEach((y, j) => { s += `<text x="${left + j * cw + cw / 2}" y="${top - 10}" text-anchor="middle" class="yr">${String(y).slice(2)}</text>`; });
  rows.forEach((r, k) => {
    const y = top + k * ch;
    s += `<text x="${left - 8}" y="${y + ch - 4}" text-anchor="end">${esc(r.name.length > 32 ? r.name.slice(0, 31) + "…" : r.name)}</text>`;
    for (let j = 0; j < ny; j++) {
      const code = r.row[j]; if (code === ".") continue;
      const fill = code === "x" || code === "n" ? "url(#h)" : S[code][1];
      s += `<rect class="c" x="${left + j * cw + 1}" y="${y + 1}" width="${cw - 2}" height="${ch - 2}" rx="2" fill="${fill}" data-i="${r.i}" data-j="${j}"/>`;
    }
    s += `<text x="${left + ny * cw + 6}" y="${y + ch - 4}" class="yr">${r.n ? r.n + " missing" : ""}</text>`;
  });
  $("map").innerHTML = `<div class="tip" id="tip"></div>` + (rows.length ? s + "</svg>" : `<p class="muted">No country matches.</p>`);
}
$("map").addEventListener("mousemove", (e) => {
  const t = e.target, tip = $("tip");
  if (!t.dataset || t.dataset.i == null) { tip.style.display = "none"; return; }
  const i = +t.dataset.i, j = +t.dataset.j, code = D.grid[i][j], d = D.detail[i + "|" + j];
  tip.innerHTML = `<b>${esc(D.countries[i])} · ${D.years[j]}</b>${esc(S[code][0])}` + (d ? (d.source_report ? `<div>from ${esc(d.source_report)} (T+${esc(d.source_offset_years)})</div>` : "") +
    (d.last_failure_status ? `<div>last try: ${esc(d.last_failure_status)}${d.last_failure_detail ? " — " + esc(String(d.last_failure_detail).slice(0, 160)) : ""}</div>` : "") +
    (d.candidate_reports ? `<div>candidate reports: ${esc(d.candidate_reports)}</div>` : "") + (d.warnings ? `<div>${esc(d.warnings)}</div>` : "") : "");
  const m = $("map").getBoundingClientRect();
  tip.style.display = "block"; tip.style.left = (e.clientX - m.left + $("map").scrollLeft + 14) + "px"; tip.style.top = (e.clientY - m.top + $("map").scrollTop + 10) + "px";
});
$("map").addEventListener("mouseleave", () => { $("tip").style.display = "none"; });
["sort", "only", "q"].forEach((id) => $(id).addEventListener("input", draw));
// the checklist: every country-year still missing
const missing = [];
D.countries.forEach((name, i) => D.years.forEach((y, j) => {
  const code = D.grid[i][j]; if (!isGap(code) || code === "f" || code === "w") return;
  const d = D.detail[i + "|" + j] || {};
  missing.push({ country: name, year: y, code, state: S[code][0], last: [d.last_failure_status, d.last_failure_detail].filter(Boolean).join(" — "), tried: d.candidate_reports || "" });
}));
const codes = [...new Set(missing.map((m) => m.code))];
$("tstate").innerHTML = `<option value="">All (${fmt(missing.length)})</option>` + codes.map((k) => `<option value="${k}">${esc(S[k][0])} (${fmt(missing.filter((m) => m.code === k).length)})</option>`).join("");
function rowsShown() { const st = $("tstate").value, q = $("tq").value.trim().toLowerCase(); return missing.filter((m) => (!st || m.code === st) && (!q || m.country.toLowerCase().includes(q))); }
function table() {
  const r = rowsShown();
  $("tcount").textContent = `${fmt(r.length)} country-year(s)`;
  $("tbody").innerHTML = r.map((m) => `<tr><td>${esc(m.country)}</td><td>${m.year}</td><td><span class="sw" style="background:${S[m.code][1]}"></span>${esc(m.state)}</td><td>${esc(m.last)}</td><td>${esc(m.tried)}</td></tr>`).join("");
}
["tstate", "tq"].forEach((id) => $(id).addEventListener("input", table));
$("csv").addEventListener("click", () => {
  const q = (v) => `"${String(v == null ? "" : v).replace(/"/g, '""')}"`;
  const text = "﻿country,year,state,last_try,candidate_reports\n" + rowsShown().map((m) => [m.country, m.year, m.state, m.last, m.tried].map(q).join(",")).join("\n");
  const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([text], { type: "text/csv" }));
  a.download = `gap_fill_${D.version}_still_missing.csv`; a.click();
});
draw(); table();
</script></body></html>
"""


def build_html(status: dict) -> str:
    rec = status.get("record") or {}
    data = {"version": status["stamp"], "countries": status["countries"], "years": status["years"], "grid": status["grid"],
            "detail": status["detail"], "counts": status["counts"], "states": STATES}
    title = f"Gap Fill map · version {status['stamp']}"
    sub = (f"Input: {rec.get('input') or rec.get('input_csv') or ''} · years {'-'.join(str(y) for y in rec.get('years') or [])}"
           f" · exported {datetime.now():%Y-%m-%d %H:%M}")
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")  # safe inside <script>
    return (PAGE.replace("__TITLE__", html.escape(title)).replace("__SUBTITLE__", html.escape(sub))
            .replace("__DATA__", payload))
