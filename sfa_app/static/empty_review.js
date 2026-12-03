/* Empty-value review (temporary tool). Talks to /api/wf/ev/* (sfa_app/empty_review.py). */
(function () {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const fmtN = (n) => (n == null ? "" : Number(n).toLocaleString("en-US"));
  const stemDate = (pdf) => { const m = /_(\d{4}-\d{2}-\d{2})/.exec(pdf || ""); return m ? m[1] : ""; };
  const pdfUrl = (p) => "/api/wf/pdf?path=" + encodeURIComponent(p.path) + "#" + (p.page ? "page=" + p.page + "&" : "") + "view=FitH";
  const CAT_OF = { 1: "change in debt", 2: "identified flows", 3: "primary balance", 4: "automatic debt dynamics", 5: "other identified flows", 6: "residual" };
  const STATUS = { todo: "to do", edited: "edited", checked: "no change needed" };
  const store = (k, v) => { try { if (v === undefined) return localStorage.getItem("ev_" + k); localStorage.setItem("ev_" + k, v); } catch (e) { return null; } return null; };
  function toast(msg) { const t = $("toast"); t.textContent = msg; t.hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => { t.hidden = true; }, 6000); }
  function api(path, body, query) {
    let url = "/api/wf/" + path;
    if (query) { const q = new URLSearchParams(); Object.keys(query).forEach((k) => { if (query[k] != null && query[k] !== "") q.set(k, query[k]); }); url += "?" + q.toString(); }
    const opt = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
    return fetch(url, opt).catch(() => { throw new Error(NOT_SERVED); })
      .then((r) => r.json().catch(() => { throw new Error(NOT_SERVED); })
        .then((j) => { if (!r.ok) throw new Error(j.error || "HTTP " + r.status); return j; }));
  }
  // The page only works when the app serves it: its buttons talk to the app's server. Opened as a file
  // (double-click in Explorer / Finder, or PyCharm's "Open in browser"), every request fails.
  const APP_URL = "http://127.0.0.1:8765/empty_review.html";
  const NOT_SERVED = "This page cannot reach the app. Start the app (sfa_app\\start.bat on Windows, sfa_app/start.command on a Mac), " +
    "then open " + APP_URL + " in the browser (use the port the app's window shows, if it is not 8765). Opening the HTML file itself does not work.";
  if (location.protocol === "file:" || location.port === "63342") {
    document.querySelector("main").insertAdjacentHTML("afterbegin",
      `<div class="card"><p class="bad-txt"><b>Open this page through the app.</b> ${esc(NOT_SERVED)}</p><p><a class="btn primary" href="${APP_URL}">Open ${APP_URL}</a></p></div>`);
  }
  function browse(kind, start, title) {
    toast("Opening the file dialog… (on Windows it can open behind the browser window: check the taskbar)");
    return api("browse", { kind, start, title }).then((r) => {
      $("toast").hidden = true;
      if (r.path) return r.path;
      if (r.unavailable) toast("No file dialog on this computer (" + (r.error || "") + "): type or paste the path instead.");
      return null;
    }).catch((e) => { toast(e.message); $("ev-info").innerHTML = `<span class="bad-txt">${esc(e.message)}</span>`; return null; });
  }

  const E = { path: null, d: null, cur: null, item: null, rows: [], filter: store("filter") || "todo", kind: store("kind") == null ? "h56" : store("kind"), search: "" };

  // ------------------------------------------------------------------ 1. load
  api("output").then((o) => {
    const files = o.files || [];
    $("ev-pick").innerHTML = `<option value="">—</option>` + files.map((f) => `<option value="${esc(f.path)}">${esc(f.name)}</option>`).join("");
    const last = store("path");
    if (last) { $("ev-path").value = last; load(last); }
  }).catch(() => { $("ev-pick").innerHTML = `<option value="">—</option>`; });
  $("ev-pick").addEventListener("change", () => { if ($("ev-pick").value) { $("ev-path").value = $("ev-pick").value; load($("ev-pick").value); } });
  $("ev-browse").addEventListener("click", () => browse("file", $("ev-path").value, "Choose the panel CSV").then((p) => { if (p) { $("ev-path").value = p; load(p); } }));
  $("ev-open").addEventListener("click", () => load($("ev-path").value.trim()));
  $("ev-path").addEventListener("keydown", (e) => { if (e.key === "Enter") load($("ev-path").value.trim()); });

  function load(path, keep) {
    if (!path) return;
    $("ev-info").textContent = "Reading the file…";
    return api("ev/list", null, { path }).then((d) => {
      E.path = d.path; E.d = d; store("path", d.path);
      $("ev-info").innerHTML = `<b>${esc(d.name)}</b> · ${fmtN(d.n_rows_file)} rows · <b>${fmtN(d.items.length)}</b> report-years with an empty or non-number value · year column: <code>${esc(d.year_col)}</code>` +
        (d.has_update_origin ? "" : ` · <span class="warn-txt">no update_origin column</span>`) +
        `<br>Answers are saved in ${esc(d.state_dir)}`;
      $("ev-work").hidden = false; $("ev-exp").hidden = false;
      if (!keep || !$("ev-out").value) $("ev-out").value = d.default_export;
      $("ev-filter").value = E.filter; $("ev-kind").value = E.kind;
      paintQueue();
      if (!keep) { const first = filtered()[0] || d.items[0]; if (first) openItem(first.key); else $("ev-main").innerHTML = `<p class="muted">No empty values in this file.</p>`; }
    }).catch((e) => { $("ev-info").innerHTML = `<span class="bad-txt">${esc(e.message)}</span>`; });
  }

  // ------------------------------------------------------------------ 2. the list and one report-year
  $("ev-filter").addEventListener("change", () => { E.filter = $("ev-filter").value; store("filter", E.filter); paintQueue(); });
  $("ev-kind").addEventListener("change", () => { E.kind = $("ev-kind").value; store("kind", E.kind); paintQueue(); });
  $("ev-search").addEventListener("input", () => { E.search = $("ev-search").value.trim().toLowerCase(); paintQueue(); });

  function filtered() {
    const k = E.kind;
    return E.d.items.filter((i) => (E.filter === "all" || i.status === E.filter) &&
      (!k || (k === "h56" && i.h56_missing) || (k === "h56top" && i.h56_top_missing) || (k === "top" && i.top_missing) || (k === "all" && i.all_missing) || (k === "text" && i.n_text) ||
        ((k === "previous" || k === "new") && (i.update_origin || "").split("/").indexOf(k) >= 0)) &&
      (!E.search || (i.country || "").toLowerCase().indexOf(E.search) >= 0 || (i.pdf || "").toLowerCase().indexOf(E.search) >= 0));
  }
  function paintQueue() {
    const c = E.d.counts, total = E.d.items.length, done = total - c.todo;
    $("ev-prog").innerHTML = `<div class="bar-multi"><span class="b-rev" style="width:${(100 * c.edited) / Math.max(total, 1)}%"></span><span class="b-sk" style="width:${(100 * c.checked) / Math.max(total, 1)}%"></span></div>
      <div class="small-txt"><b>${fmtN(done)}</b> of ${fmtN(total)} done · ${fmtN(c.edited)} edited · ${fmtN(c.checked)} no change needed</div>`;
    const list = filtered();
    $("ev-list").innerHTML = list.map((i) => `<li class="${i.key === E.cur ? "cur" : ""}" data-key="${esc(i.key)}">
        <span class="st st-${i.status}" title="${esc(STATUS[i.status])}"></span>
        <span class="q-main"><b>${esc(i.country)}</b> <span class="muted">${esc(i.year || "no year")}</span> <span class="muted small-txt">${esc(stemDate(i.pdf))}</span>
          <span class="ev-badges"><span class="gbadge ${i.all_missing ? "g-bad" : "g-warn"}">${i.all_missing ? "all empty" : `${fmtN(i.n_blank + i.n_text)} of ${fmtN(i.n_rows)} empty`}</span>
          ${i.h56_missing ? `<span class="gbadge g-bad">H5/H6</span>` : ""}${i.n_text ? `<span class="gbadge g-warn">text</span>` : ""}<span class="gbadge g-mute">${esc(i.source_round)}${i.update_origin ? " · " + esc(i.update_origin) : ""}</span></span></span></li>`).join("") ||
      `<li class="muted empty-li">Nothing here.</li>`;
    $("ev-list").querySelectorAll("li[data-key]").forEach((li) => li.addEventListener("click", () => openItem(li.dataset.key)));
  }
  function openItem(key) {
    E.cur = key; paintQueue();
    $("ev-main").innerHTML = `<p class="muted">Loading…</p>`;
    api("ev/item", null, { path: E.path, key }).then((x) => { E.item = x; paintItem(); })
      .catch((e) => { $("ev-main").innerHTML = `<p class="bad-txt">${esc(e.message)}</p>`; });
  }
  function initialRows(x) {
    const orig = {}; x.rows.forEach((r) => { orig[r.hierarchy_id] = r; });
    if (x.edit && x.edit.status === "edited") {
      const ids = new Set(x.edit.rows.map((r) => r.hierarchy_id));
      const out = x.edit.rows.map((r) => ({ ...r, old: (orig[r.hierarchy_id] || {}).value, bad: !!(orig[r.hierarchy_id] || {}).bad, added: !orig[r.hierarchy_id] }));
      x.rows.forEach((r) => { if (!ids.has(r.hierarchy_id)) out.push({ ...r, old: r.value, dropped: true }); });
      return out;
    }
    return x.rows.map((r) => ({ ...r, old: r.value }));
  }
  function paintItem() {
    const x = E.item, m = x.meta || {}, ed = x.edit || {}, pdfs = x.pdfs || [];
    const items = filtered(), idx = items.findIndex((i) => i.key === E.cur);
    E.rows = initialRows(x);
    $("ev-main").innerHTML = `
      <div class="hr-head">
        <div><h2>${esc(m.country || x.json_file)} <span class="muted hr-date">${x.year ? esc(x.year_col) + " " + esc(x.year) : "no year"}</span></h2>
          <div class="muted small-txt">${esc(m.pdf_file_name || x.json_file)}${m.table_title ? " · " + esc(m.table_title) : ""}${m.report_title ? `<br>${esc(m.report_title)}` : ""}
            <br>source_round <b>${esc(m.source_round || "")}</b>${m.update_origin ? ` · update_origin <b>${esc(m.update_origin)}</b>` : ""}${m.page_pdf ? ` · table on PDF page ${esc(m.page_pdf)}` : ""}${m.extraction_notes ? `<br>Note: ${esc(m.extraction_notes)}` : ""}</div>
          <div class="hr-tags">${ed.status ? `<span class="gbadge st-badge-reviewed">Saved: ${esc(STATUS[ed.status])} · ${esc((ed.saved_at || "").replace("T", " ").slice(0, 16))}</span>` : ""}</div></div>
        <div class="head-actions"><span class="muted small-txt">${idx >= 0 ? `${idx + 1} of ${items.length}` : ""}</span>
          <button class="btn small" id="ev-prev" ${idx <= 0 ? "disabled" : ""}>← Previous</button><button class="btn small" id="ev-next" ${idx < 0 || idx >= items.length - 1 ? "disabled" : ""}>Next →</button></div>
      </div>
      <div class="hr-split">
        <div class="hr-pdf">
          <div class="pdf-tabs">${pdfs.map((p, i) => `<button type="button" class="pdf-tab" data-i="${i}" aria-pressed="${i === 0}">${esc(p.label)}</button>`).join("")}
            ${pdfs.length ? `<a class="btn small" id="pdf-open" target="_blank" href="${pdfUrl(pdfs[0])}">Open in new tab ↗</a>` : ""}</div>
          ${pdfs.length ? `<iframe class="pdf-frame" id="pdf-frame" title="Staff report pages" src="${pdfUrl(pdfs[0])}"></iframe>`
            : `<div class="pdf-missing"><b>PDF not found on this computer</b><p class="muted">${esc(m.pdf_file_name || "")}<br>The page looks in the selected pages of the batches' runs, the PDF folder and the staff reports root folder (Settings).</p></div>`}
        </div>
        <div class="hr-form">
          <div class="lay-row">
            <label>Year <input id="ev-year" type="text" value="${esc(ed.year_new || x.year || "")}" maxlength="4" inputmode="numeric" spellcheck="false" placeholder="e.g. 2019" style="width:6rem"></label>
            <span class="muted small-txt">The year the values are for (${esc(x.year_col)}). In the file: <b>${esc(x.year || "none")}</b>. For a fiscal year such as 2018/19 enter its end year, 2019.</span>
          </div>
          <div class="table-wrap hr-table-wrap"><table class="grid hr-table" id="ev-table">
            <thead><tr><th>ID</th><th>Line item</th><th class="num">In the file</th><th class="num">Value</th><th></th></tr></thead>
            <tbody></tbody></table></div>
          <div class="hr-tools"><button type="button" class="btn small" id="ev-add">+ Add line item</button>
            <span class="muted small-txt">Highlighted: the value is empty or not a number. Leave a value empty when the table really has no number there. Keep the hierarchy id: it identifies the indicator (5 = other identified flows, 5.1 its first item …).</span></div>
          <label class="note-lbl">Note <textarea id="ev-note" rows="2" placeholder="Optional: what you checked; goes into extraction_notes">${esc(ed.note || "")}</textarea></label>
          <div class="hr-msg bad-txt" id="ev-msg"></div>
          <div class="actions hr-actions">
            <button class="btn primary" id="ev-save" title="Ctrl+Enter">✓ Save</button>
            <button class="btn" id="ev-checked">No change needed</button>
            ${ed.status ? `<button class="btn" id="ev-reset">Undo my answer</button>` : ""}
            <span class="muted small-txt">Saving moves on to the next report-year to do.</span>
          </div>
        </div>
      </div>`;
    paintRows();
    $("ev-main").querySelectorAll(".pdf-tab").forEach((b) => b.addEventListener("click", () => {
      const p = pdfs[+b.dataset.i]; $("pdf-frame").src = pdfUrl(p); $("pdf-open").href = pdfUrl(p);
      $("ev-main").querySelectorAll(".pdf-tab").forEach((y) => y.setAttribute("aria-pressed", String(y === b)));
    }));
    $("ev-add").addEventListener("click", () => { readRows(); E.rows.push({ hierarchy_id: "", label_verbatim: "", value: "", added: true }); paintRows(); });
    $("ev-prev").addEventListener("click", () => openItem(items[idx - 1].key));
    $("ev-next").addEventListener("click", () => openItem(items[idx + 1].key));
    $("ev-save").addEventListener("click", () => save("save"));
    $("ev-checked").addEventListener("click", () => save("checked"));
    if ($("ev-reset")) $("ev-reset").addEventListener("click", () => save("reset"));
  }
  function paintRows() {
    const tb = $("ev-table").querySelector("tbody");
    tb.innerHTML = E.rows.map((r, i) => {
      const lvl = (String(r.hierarchy_id).match(/\./g) || []).length;
      const h56 = /^[56](\.|$)/.test(String(r.hierarchy_id));
      return `<tr class="${r.bad && !r.dropped ? "row-bad row-diff" : ""}${h56 ? " row-h56" : ""}${r.dropped ? " row-dropped" : ""}" data-i="${i}">
        <td><input class="in-hid" value="${esc(r.hierarchy_id)}" title="${esc(CAT_OF[String(r.hierarchy_id)[0]] || "")}" spellcheck="false" aria-label="Hierarchy id"></td>
        <td style="padding-left:${6 + 12 * lvl}px"><input class="in-lbl" value="${esc(r.label_verbatim)}" spellcheck="false" aria-label="Line item label"></td>
        <td class="num old-val">${r.added ? '<span class="muted">new</span>' : r.old === "" || r.old == null ? '<span class="muted">—</span>' : esc(r.old)}</td>
        <td class="num"><input class="in-val" value="${esc(r.value == null ? "" : r.value)}" inputmode="decimal" spellcheck="false" aria-label="Value"></td>
        <td><button type="button" class="x-btn" title="${r.dropped ? "Put this line item back" : "Remove this line item"}">${r.dropped ? "↺" : "×"}</button></td></tr>`;
    }).join("") || `<tr><td colspan="5" class="muted">No line items. Add them with “+ Add line item”.</td></tr>`;
    tb.querySelectorAll("tr[data-i]").forEach((tr) => tr.querySelector(".x-btn").addEventListener("click", () => {
      readRows(); const r = E.rows[+tr.dataset.i];
      if (r.added && !r.hierarchy_id && !r.value) E.rows.splice(+tr.dataset.i, 1); else r.dropped = !r.dropped;
      paintRows();
    }));
  }
  function readRows() {
    $("ev-table").querySelectorAll("tbody tr[data-i]").forEach((tr) => {
      const r = E.rows[+tr.dataset.i];
      r.hierarchy_id = tr.querySelector(".in-hid").value.trim(); r.label_verbatim = tr.querySelector(".in-lbl").value; r.value = tr.querySelector(".in-val").value.trim();
    });
  }
  function save(action) {
    readRows();
    const body = { path: E.path, key: E.cur, action, note: $("ev-note").value.trim(), year: $("ev-year").value.trim(),
      rows: E.rows.filter((r) => !r.dropped).map((r) => ({ hierarchy_id: r.hierarchy_id, label_verbatim: r.label_verbatim, value: r.value })) };
    $("ev-msg").textContent = "";
    api("ev/save", body).then((res) => {
      const it = E.d.items.find((i) => i.key === E.cur);
      const before = filtered(), pos = before.findIndex((i) => i.key === E.cur);
      if (it) { E.d.counts[it.status]--; E.d.counts[res.status] = (E.d.counts[res.status] || 0) + 1; it.status = res.status; }
      toast(res.status === "edited" ? "Saved: edited." : res.status === "checked" ? (action === "save" ? "Nothing changed: saved as 'no change needed'." : "Saved: no change needed.") : "Answer removed.");
      paintQueue();
      if (action === "reset") { openItem(E.cur); return; }
      const after = filtered();
      const nxt = after.find((i, k) => k >= pos && i.status === "todo" && i.key !== E.cur) || after.find((i) => i.status === "todo" && i.key !== E.cur);
      if (nxt) openItem(nxt.key); else { openItem(E.cur); toast("Every report-year in this list is done."); }
    }).catch((e) => { $("ev-msg").textContent = e.message; });
  }
  document.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key === "Enter" && $("ev-save")) { e.preventDefault(); save("save"); } });

  // ------------------------------------------------------------------ 3. export
  $("ev-outdir").addEventListener("click", () => {
    const cur = $("ev-out").value.trim(); const name = cur.split(/[\\/]/).pop() || "reviewed.csv";
    browse("dir", cur, "Choose the folder to save the new CSV in").then((d) => { if (d) $("ev-out").value = d.replace(/[\\/]$/, "") + (d.indexOf("\\") >= 0 ? "\\" : "/") + name; });
  });
  $("ev-export").addEventListener("click", () => {
    const edited = E.d ? E.d.counts.edited : 0;
    if (!edited && !confirm("No report-year has been edited yet, so the new file will be a copy of the input. Export anyway?")) return;
    $("ev-result").innerHTML = `<span class="muted">Writing…</span>`;
    api("ev/export", { path: E.path, out_path: $("ev-out").value.trim(), overwrite: $("ev-over").checked }).then((r) => {
      $("ev-result").innerHTML = `<div class="ok-txt"><b>Written:</b> ${esc(r.file)}</div>
        <div class="small-txt">${fmtN(r.report_years_changed)} report-year(s) changed · ${fmtN(r.values_changed)} value(s) changed, added or removed · ${fmtN(r.rows_set_to_new)} row(s) set to update_origin = new · ${fmtN(r.rows_out)} rows (input: ${fmtN(r.rows_in)})</div>
        <div class="small-txt muted">Layout: ${esc(r.layout)}, ${fmtN(r.n_columns)} columns${(r.columns_dropped || []).length ? ` (left out, not panel columns: ${esc(r.columns_dropped.join(", "))})` : ""} · list of changes: ${esc(r.changes_file)}</div>
        ${(r.problems || []).length ? `<div class="small-txt warn-txt">Check: ${esc(r.problems.join(" · "))}</div>` : ""}`;
    }).catch((e) => { $("ev-result").innerHTML = `<span class="bad-txt">${esc(e.message)}</span>`; });
  });
})();
