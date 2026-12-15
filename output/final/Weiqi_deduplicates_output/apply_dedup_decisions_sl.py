"""
Apply the Extra Batch 2 de-duplication decisions to the pre-gap-fill panel (temporary; _sl = made by Shelley's side).

    pre-gap-fill 20261210_1236  +  dedup_decisions_sl.xlsx  ->  output/final/panel_pregapfill_<VERSION>.csv
                                                               (then Gap Fill on it, as usual, in the app)

Input
    PREGAP_CSV        the pre-gap-fill file the decisions were made on. If it is not on this computer, Weiqi's
                      kept + dropped CSVs in this folder are used instead (together they are the same rows).
    DECISIONS_XLSX    dedup_decisions_sl.xlsx, filled in (made by build_dedup_decisions_sl.py)

What each action does (sheet decisions; one row per flagged PDF)
    drop / use_kept   every row of the PDF goes out
    keep              its rows stay, under final_pdf_name
    use_dropped       its rows stay, under final_pdf_name; the rows of compare_pdf (the report it clashes with) go out
    manual            the rows of the PDF and of compare_pdf go out; the values typed in sheet review_values go in,
                      under final_pdf_name, for final_year
Rows that go in under another PDF name ("renamed") take json_file, pdf_file_name and the report's own facts
(country, publication date, consultation type, title, report number) from that report when it is in the panel.
Every row this script renames, moves in or adds gets update_origin = new and a note in extraction_notes (a "keep"
under its own name changes nothing); rows typed by hand are Round 3 rows (source_round = round3, extraction_method = human_review). Rows nobody decided on are copied as
they are.

Output
    <OUTPUT_DIR>/panel_pregapfill_<VERSION>.csv   the new pre-gap-fill panel (same 46 columns), for Gap Fill
    <OUTPUT_DIR>/panel_<VERSION>.json             a short manifest (the app shows it on the Panel database page)
    this folder/dedup_changes_sl_<VERSION>.csv    every row dropped, renamed or entered, with the decision
    this folder/dedup_excluded_pdfs_sl_<VERSION>.csv
                                                  the flagged PDFs whose own name is no longer a source, with where
                                                  they are under staff_reports. Move them out of staff_reports
                                                  before Gap Fill (MOVE_EXCLUDED_PDFS = True does it), or Gap Fill can
                                                  pick them up again as T+2..T+4 candidates.
Nothing is written if a decision is missing or does not fit (the script lists what to fix).
"""
from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]                      # <SFA>/output/final/Weiqi_deduplicates_output -> <SFA>
sys.path.insert(0, str(BASE / "code"))
import core  # noqa: E402
import final_schema as fs  # noqa: E402

# =============================================================== CONFIG
PREGAP_CSV = BASE / "output" / "final" / "panel_pregapfill_20261210_1236.csv"
KEPT_CSV = HERE / "panel_pregapfill_20261210_1236_kept.csv"          # used when PREGAP_CSV is not here
DROPPED_CSV = HERE / "panel_pregapfill_20261210_1236_dropped.csv"
DECISIONS_XLSX = HERE / "dedup_decisions_sl.xlsx"
OUTPUT_DIR = BASE / "output" / "final"   # the app's output folder (Settings); Gap Fill lists the files in it
VERSION = datetime.now().strftime("%Y%m%d_%H%M")
STAFF_REPORTS_DIR = BASE / "staff_reports"                           # searched for the PDFs to move out
MOVE_EXCLUDED_PDFS = False               # True: move them to EXCLUDED_DIR (keeping their sub-folders)
EXCLUDED_DIR = BASE / "staff_reports_excluded_dedup_sl"              # outside staff_reports, so Gap Fill skips it
# ==============================================================================

ACTIONS = {"drop", "keep", "use_kept", "use_dropped", "manual"}
REPORT_FACTS = ["country", "publication_date", "consultation_type", "report_title", "country_report_number"]
NOTE = "Extra Batch 2 de-duplication"
STAMP = datetime.now().strftime("%Y-%m-%d")


def clean(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return None if s in ("", "nan", "NaN", "None") else s


def num_text(v):
    """A typed number as text: 1.0 -> '1', 2.50 -> '2.5'."""
    v = clean(v)
    if v is None:
        return None
    f = float(str(v).replace(",", "").replace("−", "-"))
    return str(int(f)) if f == int(f) else repr(f)


def year_text(v):
    v = clean(v)
    if v is None:
        return None
    try:
        return str(int(float(v)))
    except ValueError:
        return v


def add_note(old, text):
    old = clean(old)
    return text if not old else f"{old} | {text}"


# ------------------------------------------------------------------ read
if PREGAP_CSV.is_file():
    panel = pd.read_csv(PREGAP_CSV, dtype=str, keep_default_na=False, na_values=[""])
    source_desc = PREGAP_CSV.name
else:
    panel = pd.concat([pd.read_csv(f, dtype=str, keep_default_na=False, na_values=[""]) for f in (KEPT_CSV, DROPPED_CSV)],
                      ignore_index=True)
    source_desc = f"{KEPT_CSV.name} + {DROPPED_CSV.name}"
panel = panel.reset_index(drop=True)
missing_cols = [c for c in fs.FINAL_COLUMNS if c not in panel.columns]
if missing_cols:
    raise SystemExit(f"The panel lacks the columns {missing_cols}")
dec = pd.read_excel(DECISIONS_XLSX, "decisions", dtype=str)
vals = pd.read_excel(DECISIONS_XLSX, "review_values", dtype=str)
print(f"Panel: {source_desc}: {len(panel):,} rows, {panel['json_file'].nunique():,} reports")
print(f"Decisions: {len(dec)} PDFs")

# ------------------------------------------------------------------ check the decisions
problems = []
pdfs = set(panel["pdf_file_name"].dropna())
for d in dec.to_dict("records"):
    pdf, act = d["pdf_file_name"], (clean(d.get("action")) or "").lower()
    if act not in ACTIONS:
        problems.append(f"{pdf}: action '{d.get('action') or ''}' (use one of {', '.join(sorted(ACTIONS))})")
        continue
    if pdf not in pdfs:
        problems.append(f"{pdf}: not in the panel")
    if act in ("keep", "use_dropped", "manual") and not clean(d.get("final_pdf_name")):
        problems.append(f"{pdf}: final_pdf_name is empty")
    if act in ("use_dropped", "manual") and not clean(d.get("compare_pdf")):
        problems.append(f"{pdf}: {act} needs compare_pdf (the report it replaces)")
    if act == "manual":
        if not year_text(d.get("final_year")):
            problems.append(f"{pdf}: manual needs final_year")
        v = vals[vals["pdf_file_name"] == pdf]
        typed = v[v["final_value"].map(clean).notna()]
        if typed.empty:
            problems.append(f"{pdf}: manual, but no final_value in review_values")
        for r in typed.to_dict("records"):
            try:
                num_text(r["final_value"])
            except ValueError:
                problems.append(f"{pdf} {r['hierarchy_id']}: final_value '{r['final_value']}' is not a number")
            if not fs.HID_RE.match(str(r["hierarchy_id"]).strip()):
                problems.append(f"{pdf}: hierarchy_id '{r['hierarchy_id']}' is not valid")
        hids = {str(h).strip() for h in typed["hierarchy_id"]}
        for h in hids:
            parent = ".".join(h.split(".")[:-1])
            if parent and parent not in hids:
                problems.append(f"{pdf}: {h} has a value but its parent {parent} has none")
# one PDF may only be replaced once
rep_targets = dec[dec["action"].str.lower().isin(["use_dropped", "manual"])]["compare_pdf"].dropna()
for t in rep_targets[rep_targets.duplicated()].unique():
    problems.append(f"{t} is compare_pdf of more than one use_dropped / manual decision")
if problems:
    raise SystemExit("Nothing was written. Fix these in the decisions file first:\n  " + "\n  ".join(problems))

# ------------------------------------------------------------------ apply
facts = {}  # pdf name -> the report's own facts, from its rows in the panel
for pdf, g in panel.groupby("pdf_file_name"):
    r = g.iloc[0]
    facts[pdf] = {c: r.get(c) for c in REPORT_FACTS}


def renamed(rows: pd.DataFrame, final: str, why: str) -> pd.DataFrame:
    rows = rows.copy()
    own = rows["pdf_file_name"].iloc[0]
    if final != own:
        rows["pdf_file_name"] = final
        rows["json_file"] = Path(final).stem + "_dsa.json"
        for c, v in (facts.get(final) or {}).items():
            rows[c] = v
        why = f"{why}; renamed from {own}"
    rows["update_origin"] = "new"
    rows["extraction_notes"] = rows["extraction_notes"].map(lambda x: add_note(x, f"{NOTE} ({STAMP}): {why}"))
    return rows


out_drop = set()          # panel row indexes that go out
new_parts, log = [], []


def log_rows(rows, pdf, act, change, final=None):
    for r in rows.to_dict("records"):
        log.append({"decision_pdf": pdf, "action": act, "change": change, "json_file": r["json_file"],
                    "pdf_file_name": r["pdf_file_name"], "final_pdf_name": final, "last_actual_year": r["last_actual_year"],
                    "hierarchy_id": r["hierarchy_id"], "label_verbatim": r["label_verbatim"], "value": r["value"],
                    "source_round": r["source_round"], "update_origin_before": r["update_origin"]})


for d in dec.to_dict("records"):
    pdf, act = d["pdf_file_name"], clean(d["action"]).lower()
    final = clean(d.get("final_pdf_name")) or pdf
    cmp_pdf = clean(d.get("compare_pdf"))
    mine = panel[panel["pdf_file_name"] == pdf]
    note = clean(d.get("note"))
    if act in ("drop", "use_kept"):
        out_drop |= set(mine.index)
        log_rows(mine, pdf, act, "dropped")
        continue
    if act == "keep" and final == pdf:
        log_rows(mine, pdf, act, "kept as it is", final)   # rows stay where they are, unchanged
        continue
    if act in ("keep", "use_dropped"):
        out_drop |= set(mine.index)
        new_parts.append(renamed(mine, final, f"{act}" + (f": {note}" if note else "")))
        log_rows(mine, pdf, act, "kept" if final == pdf else "renamed", final)
        if act == "use_dropped":
            theirs = panel[panel["pdf_file_name"] == cmp_pdf]
            out_drop |= set(theirs.index)
            log_rows(theirs, pdf, act, "replaced (compare_pdf)")
        continue
    # manual: both go, the typed values come in
    theirs = panel[panel["pdf_file_name"] == cmp_pdf]
    out_drop |= set(mine.index) | set(theirs.index)
    log_rows(mine, pdf, act, "replaced (manual)")
    log_rows(theirs, pdf, act, "replaced (compare_pdf, manual)")
    template_src = theirs if cmp_pdf == final and len(theirs) else mine
    template = template_src.iloc[0].to_dict()
    y = year_text(d["final_year"])
    typed = vals[(vals["pdf_file_name"] == pdf) & vals["final_value"].map(clean).notna()]
    labels = {str(r["hierarchy_id"]).strip(): clean(r.get("final_label")) for r in typed.to_dict("records")}
    rows = []
    for r in typed.to_dict("records"):
        h = str(r["hierarchy_id"]).strip()
        row = dict(template)
        row.update({c: None for c in fs.SELECTION_COLUMNS})
        row.update(fs.item_fields(h, labels))
        row.update(hierarchy_id=h, label_verbatim=labels.get(h), value=num_text(r["final_value"]),
                   last_actual_year=y, actual_column_label=y, table_found="True", extraction_method="human_review",
                   actual_column_validation_status="human_review", manual_review_required="No",
                   source_round="round3", gapfill_run=None, extraction_notes=None)
        rows.append(row)
    rows = pd.DataFrame(rows, columns=panel.columns)
    rows["pdf_file_name"] = pdf  # renamed() takes the name from here
    new = renamed(rows, final, "manual" + (f": {note}" if note else ""))
    new_parts.append(new)
    log_rows(new, pdf, act, "entered by hand", final)

def as_final(df: pd.DataFrame) -> pd.DataFrame:
    """FINAL_COLUMNS, each row keeping its own source_round / gapfill_run / update_origin."""
    df = df.reset_index(drop=True)
    out = fs.to_final(df, "x")
    for c in ("source_round", "gapfill_run", "update_origin"):
        out[c] = df[c].values
    return out


result = pd.concat([panel.drop(index=sorted(out_drop))] + new_parts, ignore_index=True)
result = fs.concat_final([as_final(result)])   # also writes the country names of code/countries.csv
checks = fs.check_final(result)
before = fs.check_final(as_final(panel))

# ------------------------------------------------------------------ the PDFs that are no longer a source
used = set(result["pdf_file_name"].dropna())
excluded = [p for p in dec["pdf_file_name"] if p not in used]
found = {}
if STAFF_REPORTS_DIR.is_dir():
    for p in STAFF_REPORTS_DIR.rglob("*.pdf"):
        if p.name in excluded:
            found.setdefault(p.name, []).append(p)
ex_rows = []
for name in excluded:
    paths = found.get(name, [])
    moved = []
    if MOVE_EXCLUDED_PDFS:
        for p in paths:
            dest = EXCLUDED_DIR / p.relative_to(STAFF_REPORTS_DIR)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dest))
            moved.append(str(dest))
    ex_rows.append({"pdf_file_name": name, "found_under_staff_reports": " | ".join(map(str, paths)),
                    "moved_to": " | ".join(moved)})

# ------------------------------------------------------------------ write
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
out_csv = OUTPUT_DIR / f"panel_pregapfill_{VERSION}.csv"
if out_csv.exists():
    raise SystemExit(f"{out_csv} already exists: set another VERSION.")
result.to_csv(out_csv, index=False, encoding="utf-8-sig")
changes = HERE / f"dedup_changes_sl_{VERSION}.csv"
pd.DataFrame(log).to_csv(changes, index=False, encoding="utf-8-sig")
ex_csv = HERE / f"dedup_excluded_pdfs_sl_{VERSION}.csv"
pd.DataFrame(ex_rows, columns=["pdf_file_name", "found_under_staff_reports", "moved_to"]).to_csv(ex_csv, index=False, encoding="utf-8-sig")
counts = dec["action"].str.lower().value_counts().to_dict()
manifest = {"version": VERSION, "created": datetime.now().isoformat(timespec="seconds"), "output_folder": str(OUTPUT_DIR),
            "pregapfill": {"file": out_csv.name, "written": datetime.now().isoformat(timespec="seconds"),
                           "made_by": "apply_dedup_decisions_sl.py (Extra Batch 2 de-duplication)",
                           "from": source_desc, "decisions": DECISIONS_XLSX.name, "actions": counts,
                           "rows_in": int(len(panel)), "rows_out": int(len(result)), "rows_removed": len(out_drop),
                           "rows_added": int(sum(len(p) for p in new_parts)), "problems": checks},
            "gapfill": None}
(OUTPUT_DIR / f"panel_{VERSION}.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

print(f"\nActions: {counts}")
print(f"Rows: {len(panel):,} in -> {len(result):,} out ({len(out_drop):,} removed, "
      f"{sum(len(p) for p in new_parts):,} put back renamed / kept / entered)")
print(f"Reports: {panel['json_file'].nunique():,} -> {result['json_file'].nunique():,}; "
      f"countries: {result['country'].nunique()}")
print(f"Layout check: {checks or 'ok'}" + (f"  (the input had: {before})" if before else ""))
print(f"PDFs no longer a source: {len(excluded)} ({sum(1 for r in ex_rows if r['found_under_staff_reports'])} found under "
      f"{STAFF_REPORTS_DIR}{', moved' if MOVE_EXCLUDED_PDFS else ''})")
print(f"\nWritten:\n  {out_csv}\n  {changes}\n  {ex_csv}")
