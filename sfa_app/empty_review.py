"""
Empty-value review (temporary tool): fill in the line items of a panel CSV whose value is empty or not a number.

Page: http://127.0.0.1:8765/empty_review.html (a page of its own; not linked from the app's tabs). It was made for the
panel files built before Round 1 / Round 2 sent "all values empty" reports to Human Review (1c, app 0.10.0);
once every panel file comes from that pipeline it is no longer needed, and this file, static/empty_review.html
and static/empty_review.js can be deleted (plus the "ev/" routes in server.py).

Working on it together
    Answers can be kept in a folder shared with colleagues (e.g. OneDrive / Teams) instead of on this computer:
    pick it as "Answers folder" on the page. Everyone loads the same CSV (best: the copy in that shared folder);
    one CSV's answers are found by the file's content, not its path, so copies on different computers share them.
    Each report-year is one small JSON file, so people working on different countries never write the same
    file. The page splits the list by the first letter of the country name ("My part") at the letter that
    makes the parts most even, and shows who saved each answer. If two answers exist for one report-year
    (both saved it, or OneDrive kept a conflict copy), the list marks it and Export asks first.

How it works
    1. Load: a panel CSV (any file of the output folder, or any path). Every report-year (json_file + year)
       with at least one line item whose value is blank or not a number is listed.
    2. Review one at a time: the PDF on the left (the selected DSA pages of the batch if they are on this
       computer, and the original PDF at the table's page), the line items on the right. Edit the values (and
       labels / hierarchy ids), add or delete rows, then "Save" -- or "No change needed" when the blanks are
       right as they are, or "Drop" to leave the whole report-year out of the exported file. Each answer is saved at once to output/workflow/empty_review/<file>/ so you can stop
       and continue later.
    3. Export: a new CSV, name and folder of your choice; the input file is never changed. In the new file
       a report-year you changed has your rows (same columns as the input; top_category, level and
       parent_label follow from the hierarchy id), and on all of its rows: update_origin = "new" (it was
       "previous" for a report of the earlier database), source_round = "round3" (human review),
       extraction_method = "human_review", gapfill_run blank, the year you entered (in the file's year column),
       the Round 3 report fields (table_found True, validation status human_review, the run's year-selection
       fields blank), and a note in extraction_notes. The new file is written in the panel database's own
       layout (final_schema: PANEL_COLUMNS with "year", or FINAL_COLUMNS with last_actual_year before Gap Fill). Everything else is
       copied as it is. A <name>_changes.csv next to it lists every value changed, added or removed.
"""
from __future__ import annotations

import hashlib
import json
import shutil
from datetime import datetime
from pathlib import Path

import pandas as pd

import workflow as wf  # sets up the import path for code/ (core, final_schema)
import core  # noqa: E402
import final_schema as fs  # noqa: E402

STATE_ROOT = wf.WF_DIR / "empty_review"
STATUSES = ("edited", "checked", "dropped")
NOTE = "Values entered by hand in the empty-value review"


# --------------------------------------------------------------------------- helpers
def number(v):
    """float, or None when the cell is blank or not a number."""
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip().replace(",", "").replace("−", "-").replace("–", "-")
    if not s:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def source(path: str) -> Path:
    p = wf.proj_path(path)
    if not str(path or "").strip():
        raise wf.UserError("Pick a panel CSV first.")
    if p.suffix.lower() != ".csv" or not p.is_file():
        raise wf.UserError(f"Not a CSV file: {p}")
    return p.resolve()


def frame(p: Path) -> pd.DataFrame:
    def load():
        df = wf.read_csv(p)
        need = {"json_file", "hierarchy_id", "value"}
        if not need <= set(df.columns):
            raise wf.UserError(f"{p.name} lacks the columns {sorted(need - set(df.columns))}; it is not a panel CSV.")
        return df
    return wf.cached(("evframe", str(p)), [p], load)


def year_col(df: pd.DataFrame) -> str:
    return "year" if "year" in df.columns else "last_actual_year"


def key_of(jf, y) -> str:
    return f"{jf}||{'' if y is None or (isinstance(y, float) and pd.isna(y)) else y}"


def fingerprint(p: Path) -> str:
    """The same for the same file on every computer (size + its first and last MB), so two people reviewing
    copies of one CSV (e.g. in a shared OneDrive folder) share one set of answers."""
    def build():
        h = hashlib.sha1(str(p.stat().st_size).encode())
        with open(p, "rb") as f:
            h.update(f.read(1 << 20))
            if p.stat().st_size > 2 << 20:
                f.seek(-(1 << 20), 2)
                h.update(f.read())
        return h.hexdigest()[:8]
    return wf.cached(("evfp", str(p)), [p], build)


def answers_root(answers) -> Path:
    """Where the answers are kept: this computer (default), or a folder shared with colleagues."""
    a = str(answers or "").strip().strip('"')
    if not a:
        return STATE_ROOT
    root = Path(a)
    if not root.is_dir():
        raise wf.UserError(f"The answers folder does not exist: {root}")
    return root


def state_dir(p: Path, answers=None) -> Path:
    # named by the file's content only, so copies with other names or on other computers find the same answers
    d = answers_root(answers) / f"csv_{fingerprint(p)}"
    if not answers and not d.exists():  # answers saved by 0.10.x, keyed by the file's path on this computer
        old = STATE_ROOT / f"{wf.safe_name(p.stem)}_{hashlib.sha1(str(p).encode('utf-8')).hexdigest()[:8]}"
        if old.is_dir():
            old.rename(d)
    return d


def edit_path(p: Path, key: str, answers=None) -> Path:
    return state_dir(p, answers) / "edits" / (wf.safe_name(key.replace("||", "__")) + ".json")


def edits_all(p: Path, answers=None) -> tuple:
    """key -> the latest answer, and the keys with more than one different answer (two people saved the same
    report-year, or OneDrive kept a conflict copy of one file)."""
    folder = state_dir(p, answers) / "edits"
    by_key: dict = {}
    for f in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        e = wf.read_json(f)
        if e and e.get("key"):
            by_key.setdefault(e["key"], []).append(e)
    out, conflicts = {}, {}
    for k, lst in by_key.items():
        lst.sort(key=lambda e: e.get("saved_at") or "")
        out[k] = lst[-1]
        if len({(e.get("status"), json.dumps(e.get("rows"), sort_keys=True), e.get("year_new")) for e in lst}) > 1:
            conflicts[k] = [{"reviewer": e.get("reviewer"), "status": e.get("status"), "saved_at": e.get("saved_at")} for e in lst]
    return out, conflicts


def edits(p: Path, answers=None) -> dict:
    return edits_all(p, answers)[0]


def report_rows(df: pd.DataFrame, key: str) -> pd.DataFrame:
    jf, y = key.split("||", 1)
    yc = year_col(df)
    ys = df[yc].fillna("") if yc in df.columns else pd.Series("", index=df.index)
    sub = df[(df["json_file"] == jf) & (ys == y)]
    if sub.empty:
        raise wf.UserError(f"{jf} ({y or 'no year'}) is not in this file.")
    return sub


def plain_rows(sub: pd.DataFrame) -> list:
    return [{"hierarchy_id": wf.clean(r.get("hierarchy_id")) or "", "label_verbatim": wf.clean(r.get("label_verbatim")) or "",
             "value": wf.clean(r.get("value")) or ""} for r in sub.to_dict("records")]


def same_rows(a: list, b: list) -> bool:
    def norm(rows):
        out = []
        for r in rows:
            v = str(r.get("value") or "").strip()
            n = number(v)
            out.append((str(r.get("hierarchy_id") or "").strip(), str(r.get("label_verbatim") or "").strip(),
                        n if n is not None else v.lower()))
        return sorted(out, key=lambda t: fs.hid_sort_key(t[0]))
    return norm(a) == norm(b)


# --------------------------------------------------------------------------- the list
def list_reports(path: str, answers=None) -> dict:
    p = source(path)
    df = frame(p)
    yc = year_col(df)
    d = df.assign(_y=df[yc].fillna("") if yc in df.columns else "",
                  _num=df["value"].map(number).notna(),
                  _blank=df["value"].fillna("").str.strip() == "",
                  _top=df["hierarchy_id"].fillna("").str.fullmatch(r"[1-6]"),
                  _h56=df["hierarchy_id"].fillna("").str.match(r"^[56](?:\.|$)"),
                  _h56top=df["hierarchy_id"].fillna("").isin(["5", "6"]),
                  _country=core.unify_countries(df) if {"country", "pdf_file_name"} & set(df.columns) else "")
    d["_bad"] = ~d["_num"]
    ed, conflicts = edits_all(p, answers)
    items = []
    for (jf, y), g in d.groupby(["json_file", "_y"], sort=False):
        if not g["_bad"].any():
            continue
        k = key_of(jf, y)
        e = ed.get(k)
        items.append({
            "key": k, "json_file": jf, "year": y, "country": wf.clean(g["_country"].iloc[0]),
            "pdf": wf.clean(g["pdf_file_name"].iloc[0]) if "pdf_file_name" in g else None,
            "source_round": "/".join(sorted(set(g["source_round"].dropna()))) if "source_round" in g else "",
            "update_origin": "/".join(sorted(set(g["update_origin"].dropna()))) if "update_origin" in g else "",
            "n_rows": int(len(g)), "n_blank": int((g["_bad"] & g["_blank"]).sum()), "n_text": int((g["_bad"] & ~g["_blank"]).sum()),
            "top_missing": bool((g["_bad"] & g["_top"]).any()), "all_missing": bool(g["_bad"].all()),
            "h56_missing": bool((g["_bad"] & g["_h56"]).any()), "h56_top_missing": bool((g["_bad"] & g["_h56top"]).any()),
            "status": e.get("status") if e else "todo", "saved_at": e.get("saved_at") if e else None,
            "reviewer": e.get("reviewer") if e else None, "conflict": k in conflicts,
        })
    items.sort(key=lambda x: (str(x["country"] or "").lower(), x["year"], x["json_file"]))
    counts = {s: sum(1 for i in items if i["status"] == s) for s in ("todo", *STATUSES)}
    stale = sorted(set(ed) - {i["key"] for i in items})  # saved answers for report-years that now have values
    return {"path": str(p), "name": p.name, "year_col": yc, "n_rows_file": int(len(df)), "items": items, "counts": counts,
            "has_update_origin": "update_origin" in df.columns, "saved_elsewhere": len(stale),
            "state_dir": str(state_dir(p, answers)), "shared": bool(str(answers or "").strip()),
            "conflicts": [{"key": k, "answers": v} for k, v in conflicts.items()],
            "local_answers": local_count(p) if str(answers or "").strip() else 0,
            "reviewers": sorted({i["reviewer"] for i in items if i.get("reviewer")}),
            "default_export": str(p.with_name(f"{p.stem}_reviewed_{wf.stamp_now()}.csv"))}


def local_count(p: Path) -> int:
    d = state_dir(p) / "edits"
    return len(list(d.glob("*.json"))) if d.is_dir() else 0


def copy_local(body: dict) -> dict:
    """Copy the answers saved on this computer into the shared answers folder (an answer already there is kept)."""
    p = source(body.get("path"))
    if not str(body.get("answers") or "").strip():
        raise wf.UserError("Pick the shared answers folder first.")
    src, dst = state_dir(p) / "edits", state_dir(p, body["answers"]) / "edits"
    dst.mkdir(parents=True, exist_ok=True)
    n = skipped = 0
    for f in sorted(src.glob("*.json")) if src.is_dir() else []:
        if (dst / f.name).exists():
            skipped += 1
            continue
        shutil.copy2(f, dst / f.name)
        n += 1
    return {"copied": n, "kept_existing": skipped}


# --------------------------------------------------------------------------- one report-year
def report_pdfs(pdf_name: str, page) -> list:
    out = []
    stem = Path(pdf_name or "").stem
    if stem:
        for d in core.discover_selected_pdf_dirs(wf.OUTPUT):
            for f in sorted(d.glob(f"{wf.glob_escape(stem)}_*.pdf")):
                out.append({"label": f"Selected pages · {d.parent.name} · {f.name[len(stem) + 1:]}", "path": str(f), "kind": "selected"})
            if out:
                break
    orig = wf.find_original_pdf(pdf_name) if pdf_name else None
    if orig:
        pg = int(number(page)) if number(page) else None
        out.append({"label": "Original PDF" + (f" · page {pg}" if pg else ""), "path": str(orig), "page": pg, "kind": "original"})
    return out


def item(path: str, key: str, answers=None) -> dict:
    p = source(path)
    df = frame(p)
    sub = report_rows(df, key)
    first = sub.iloc[0]
    meta_cols = ["json_file", "pdf_file_name", "country", "publication_date", "consultation_type", "report_title",
                 "table_number", "table_title", "page_pdf", "page_printed", "actual_column_label", "source_round",
                 "update_origin", "extraction_notes"]
    meta = {c: wf.clean(first.get(c)) for c in meta_cols if c in sub.columns}
    meta["country"] = wf.clean(core.unify_countries(sub.iloc[:1]).iloc[0]) if "country" in sub.columns else None
    jf, y = key.split("||", 1)
    rows = plain_rows(sub)
    for r in rows:
        r["bad"] = number(r["value"]) is None
    return {"key": key, "json_file": jf, "year": y, "year_col": year_col(df), "meta": meta, "rows": rows,
            "edit": edits(p, answers).get(key), "pdfs": report_pdfs(meta.get("pdf_file_name"), meta.get("page_pdf")),
            "top_categories": fs.TOP_BY_ID}


def check_rows(rows_in: list) -> list:
    rows, seen, problems = [], set(), []
    for r in rows_in or []:
        hid = str(r.get("hierarchy_id") or "").strip()
        label = str(r.get("label_verbatim") or "").strip()
        value = str(r.get("value") if r.get("value") is not None else "").strip()
        if not hid and not label and not value:
            continue
        if not fs.HID_RE.match(hid):
            problems.append(f"Hierarchy id '{hid}' is not valid (1-6, then .1, .2 ... e.g. 5.2).")
            continue
        if hid in seen:
            problems.append(f"Hierarchy id {hid} appears twice.")
        seen.add(hid)
        if value and number(value) is None:
            problems.append(f"{hid}: '{value}' is not a number (leave it empty if the table has no number there).")
        rows.append({"hierarchy_id": hid, "label_verbatim": label, "value": value})
    for r in rows:
        parent = ".".join(r["hierarchy_id"].split(".")[:-1])
        if parent and parent not in seen:
            problems.append(f"{r['hierarchy_id']} has no parent row {parent}.")
    if not rows:
        problems.append("No line items left. (To leave the report as it is, use 'No change needed'.)")
    if problems:
        raise wf.UserError(" ".join(problems[:6]) + (" …" if len(problems) > 6 else ""))
    return sorted(rows, key=lambda r: fs.hid_sort_key(r["hierarchy_id"]))


def check_year(v) -> str:
    """The year the values are for: four digits (a fiscal-year label such as 2012/13 is entered as its end year)."""
    y = str(v if v is not None else "").strip()
    if not y:
        raise wf.UserError("Enter the year the values are for.")
    if not (y.isdigit() and len(y) == 4 and 1980 <= int(y) <= 2035):
        raise wf.UserError(f"Year '{y}' is not a year: enter four digits, e.g. 2019 (for 2018/19 enter 2019).")
    return y


def save(body: dict) -> dict:
    p = source(body.get("path"))
    key = str(body.get("key") or "")
    sub = report_rows(frame(p), key)
    original = plain_rows(sub)
    answers = body.get("answers")
    target = edit_path(p, key, answers)
    if body.get("action") == "reset":
        if target.exists():
            target.unlink()
        return {"status": "todo"}
    jf, y = key.split("||", 1)
    if body.get("action") == "checked":
        rows, status, year_new = original, "checked", y
    elif body.get("action") == "drop":  # leave every row of this report-year out of the exported file
        rows, status, year_new = [], "dropped", y
    else:
        rows = check_rows(body.get("rows"))
        year_new = check_year(body.get("year"))
        status = "checked" if same_rows(rows, original) and year_new == y else "edited"
    about = target.parent.parent / "about.json"
    if not about.exists():
        wf.write_json(about, {"what": "Empty-value review answers for one panel CSV (any copy of it)",
                              "first_file": p.name, "created": wf.now()})
    wf.write_json(target, {"key": key, "json_file": jf, "year": y, "year_new": year_new, "source_csv": str(p), "status": status,
                           "rows": rows, "original_rows": original, "note": str(body.get("note") or "").strip() or None,
                           "reviewer": str(body.get("reviewer") or "").strip() or None, "saved_at": wf.now()})
    return {"status": status}


# --------------------------------------------------------------------------- export
def export(body: dict) -> dict:
    p = source(body.get("path"))
    out = Path(str(body.get("out_path") or "").strip().strip('"'))
    if not out.name:
        raise wf.UserError("Enter the file name to export to.")
    if not out.is_absolute():
        out = p.parent / out
    if out.suffix.lower() != ".csv":
        out = out.with_name(out.name + ".csv")
    if not out.parent.is_dir():
        raise wf.UserError(f"The folder does not exist: {out.parent}")
    if out.resolve() == p:
        raise wf.UserError("Pick a new file name: the input file is never overwritten.")
    if out.exists() and not body.get("overwrite"):
        raise wf.UserError(f"{out.name} already exists there. Tick 'overwrite' or pick another name.")
    df = frame(p).copy()
    cols = list(df.columns)
    yc = year_col(df)
    df["_order"] = range(len(df))
    all_answers, conflicts = edits_all(p, body.get("answers"))
    if conflicts and not body.get("ignore_conflicts"):
        raise wf.UserError(f"{len(conflicts)} report-year(s) have two different answers (e.g. "
                           f"{next(iter(conflicts)).replace('||', ' / ')}). Open them (filter 'Two answers'), save the "
                           "right one again, or tick 'export anyway' to use the latest answer of each.")
    changed = {k: e for k, e in all_answers.items() if e.get("status") in ("edited", "dropped")}
    stamp = datetime.now().strftime("%Y-%m-%d")
    new_parts, drop_idx, log = [], [], []
    for key, e in changed.items():
        try:
            sub = report_rows(df, key)
        except wf.UserError:
            continue  # the report-year is not in this file (any more)
        if not same_rows(plain_rows(sub), e.get("original_rows") or []):
            raise wf.UserError(f"{key.replace('||', ' / ')} changed in the input file since it was reviewed; "
                               "review it again (Reset, then edit) before exporting.")
        by_hid = {str(r["hierarchy_id"]): {k: wf.clean(v) for k, v in r.items()} for r in sub.to_dict("records")}
        origin_before = "/".join(sorted(set(sub["update_origin"].dropna()))) if "update_origin" in sub else ""
        round_before = "/".join(sorted(set(sub["source_round"].dropna()))) if "source_round" in sub else ""
        if e.get("status") == "dropped":
            for hid, old in by_hid.items():
                log.append({"json_file": e["json_file"], yc: None, "year_before": e["year"], "hierarchy_id": hid,
                            "label_verbatim": old.get("label_verbatim"), "old_value": old.get("value"), "new_value": None,
                            "change": "dropped", "update_origin_before": origin_before, "source_round_before": round_before})
            drop_idx.extend(sub.index)
            continue
        labels = {r["hierarchy_id"]: r["label_verbatim"] for r in e["rows"]}
        template = {k: wf.clean(v) for k, v in sub.iloc[0].to_dict().items()}
        year_new = str(e.get("year_new") or e["year"] or "")
        base_order = float(sub["_order"].min())
        for i, r in enumerate(e["rows"]):
            old = by_hid.get(r["hierarchy_id"])
            row = dict(old if old else template)
            row.update(fs.item_fields(r["hierarchy_id"], labels))
            row.update(hierarchy_id=r["hierarchy_id"], label_verbatim=r["label_verbatim"] or None, value=r["value"] or None)
            # the same report-level fields as a Human Review (Round 3) row: the year is the reviewer's, so the
            # run's own year-selection fields no longer describe it
            row.update({c: None for c in fs.SELECTION_COLUMNS if c in cols})
            row[yc] = year_new or None
            if year_new != str(e["year"] or ""):
                row["actual_column_label"] = year_new
            row.update(table_found="True", actual_column_validation_status="human_review", manual_review_required="No")
            if "update_origin" in cols:
                row["update_origin"] = "new"
            # the values are now a person's reading of the table: a Round 3 (human review) row
            row["source_round"] = "round3"
            if "gapfill_run" in cols:
                row["gapfill_run"] = None
            if "extraction_method" in cols:
                row["extraction_method"] = "human_review"
            if "extraction_notes" in cols:
                prev = str(row.get("extraction_notes") or "").strip()
                note = f"{NOTE} ({stamp})" + (f": {e['note']}" if e.get("note") else "")
                row["extraction_notes"] = note if not prev or prev.startswith(NOTE) else f"{prev} | {note}"
            row["_order"] = base_order + (i + 1) / 10000
            new_parts.append(row)
            ov, nv = (old or {}).get("value"), r["value"] or None
            if old is None or str(ov or "").strip() != str(nv or "").strip() or str(old.get("label_verbatim") or "").strip() != str(r["label_verbatim"] or "").strip():
                log.append({"json_file": e["json_file"], yc: year_new, "year_before": e["year"], "hierarchy_id": r["hierarchy_id"],
                            "label_verbatim": r["label_verbatim"], "old_value": ov, "new_value": nv,
                            "change": "added" if old is None else "edited", "update_origin_before": origin_before,
                            "source_round_before": round_before})
        if year_new != str(e["year"] or "") and not any(x["json_file"] == e["json_file"] and x.get("year_before") == e["year"] for x in log):
            log.append({"json_file": e["json_file"], yc: year_new, "year_before": e["year"], "hierarchy_id": None, "label_verbatim": None,
                        "old_value": None, "new_value": None, "change": "year", "update_origin_before": origin_before,
                        "source_round_before": round_before})
        kept = {r["hierarchy_id"] for r in e["rows"]}
        for hid, old in by_hid.items():
            if hid not in kept:
                log.append({"json_file": e["json_file"], yc: year_new, "year_before": e["year"], "hierarchy_id": hid, "label_verbatim": old.get("label_verbatim"),
                            "old_value": old.get("value"), "new_value": None, "change": "removed", "update_origin_before": origin_before,
                            "source_round_before": round_before})
        drop_idx.extend(sub.index)
    result = df.drop(index=drop_idx)
    if new_parts:
        result = pd.concat([result, pd.DataFrame(new_parts)], ignore_index=True)
    result = result.sort_values("_order", kind="stable")[cols].reset_index(drop=True)
    # the unified layout of the panel database (final_schema): PANEL_COLUMNS for a file with "year" (after Gap
    # Fill), FINAL_COLUMNS for one with last_actual_year (pre gap fill); country names as in code/countries.csv
    final = wf.as_final(result)
    if yc == "year":
        final = fs.to_panel(final)
    if "country" in final.columns:
        final["country"] = core.unify_countries(final)
    problems = fs.check_final(final)
    dropped_cols = [c for c in cols if c not in final.columns]
    final.to_csv(out, index=False, encoding="utf-8-sig")
    log_path = out.with_name(out.stem + "_changes.csv")
    pd.DataFrame(log, columns=["json_file", yc, "year_before", "hierarchy_id", "label_verbatim", "old_value", "new_value", "change",
                               "update_origin_before", "source_round_before"]).to_csv(log_path, index=False, encoding="utf-8-sig")
    info = {"file": str(out), "changes_file": str(log_path), "rows_in": int(len(df)), "rows_out": int(len(final)),
            "layout": "PANEL_COLUMNS (year)" if yc == "year" else "FINAL_COLUMNS (last_actual_year)",
            "n_columns": int(len(final.columns)), "columns_dropped": dropped_cols, "problems": problems,
            "report_years_changed": len({(r["json_file"], r["year_before"]) for r in log}), "values_changed": len(log),
            "rows_set_to_new": int(len(new_parts)) if "update_origin" in cols else 0, "exported_at": wf.now(),
            "report_years_dropped": sum(1 for e in changed.values() if e.get("status") == "dropped"),
            "rows_dropped": sum(1 for r in log if r["change"] == "dropped"),
            "source_csv": str(p)}
    wf.write_json(state_dir(p, body.get("answers")) / "exports" / f"{wf.stamp_now()}.json", info)
    return info
