"""
Apply the Extra Batch 2 de-duplication decisions to the pre-gap-fill panel (temporary; _sl = made by Shelley's side).

    pre-gap-fill 20261210_1236  +  dedup_decisions_sl.xlsx  ->  output/final/panel_pregapfill_<VERSION>.csv
                                                               (then Gap Fill on it, as usual, in the app)

Input
    PREGAP_CSV        the pre-gap-fill file the decisions were made on. If it is not on this computer, Weiqi's
                      kept + dropped CSVs in this folder are used instead (together they are the same rows).
    DECISIONS_XLSX    dedup_decisions_sl.xlsx, filled in (made by build_dedup_decisions_sl.py)

One row per dropped_pdf, compared with its kept_pdf (as in Weiqi's check). The name N = the dropped_pdf's name
(name_from = dropped), the kept_pdf's (kept) or final_pdf_name (other); with values_from = both it applies to both
sets. name_from = both (only with values_from = both): each set keeps its own name, except that the dropped_pdf's set
takes final_pdf_name when that is filled in.
    values_from = kept      the dropped_pdf's rows go out; the kept_pdf's rows stay (under N)
                = dropped   the kept_pdf's rows go out; the dropped_pdf's rows stay (under N)
                = both      both stay, under N (or each under its own name: name_from = both)
                = manual    both go out; the values typed in review_values (final_value) go in, under N, for final_year
Rows that end up under another PDF name ("renamed") take json_file, pdf_file_name and that report's own facts
(country, publication date, consultation type, title, report number) when that report is in the panel. Every
renamed or typed row gets update_origin = new and a note in extraction_notes; typed rows are Round 3 rows
(source_round = round3, extraction_method = human_review). Rows that stay under their own name are not changed.

Output
    <OUTPUT_DIR>/panel_pregapfill_<VERSION>.csv   the new pre-gap-fill panel (same 46 columns), for Gap Fill
    <OUTPUT_DIR>/panel_<VERSION>.json             a short manifest (the app shows it on the Panel database page)
    this folder/dedup_changes_sl_<VERSION>.csv    every row removed, renamed or typed, with its decision
    this folder/dedup_excluded_pdfs_sl_<VERSION>.csv
                                                  the PDFs of the decisions whose name no longer appears in the panel,
                                                  with where they are under staff_reports. Move them out of
                                                  staff_reports before Gap Fill (MOVE_EXCLUDED_PDFS = True does it), or
                                                  Gap Fill can pick them up again as T+2..T+4 candidates.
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

VALUES_FROM = {"kept", "dropped", "both", "manual"}
NAME_FROM = {"dropped", "kept", "other", "both"}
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
    f = float(str(clean(v)).replace(",", "").replace("−", "-"))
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
print(f"Decisions: {len(dec)} dropped PDFs")

# ------------------------------------------------------------------ check the decisions
pdfs = set(panel["pdf_file_name"].dropna())
problems, plans, touched = [], [], {}
for d in dec.to_dict("records"):
    dpdf, kpdf = d["dropped_pdf"], clean(d.get("kept_pdf"))
    vf, nf = (clean(d.get("values_from")) or "").lower(), (clean(d.get("name_from")) or "").lower()
    if vf not in VALUES_FROM:
        problems.append(f"{dpdf}: values_from '{d.get('values_from') or ''}' (use {', '.join(sorted(VALUES_FROM))})")
        continue
    if nf not in NAME_FROM:
        problems.append(f"{dpdf}: name_from '{d.get('name_from') or ''}' (use {', '.join(sorted(NAME_FROM))})")
        continue
    if dpdf not in pdfs:
        problems.append(f"{dpdf}: not in the panel")
    if kpdf and kpdf not in pdfs:
        problems.append(f"{dpdf}: its kept_pdf {kpdf} is not in the panel")
    if nf == "both" and vf != "both":
        problems.append(f"{dpdf}: name_from = both goes only with values_from = both")
        continue
    name = {"dropped": dpdf, "kept": kpdf, "other": clean(d.get("final_pdf_name")),
            "both": clean(d.get("final_pdf_name")) or dpdf}[nf]   # both: the name of the dropped_pdf's set
    if not name and not (vf == "kept" and not kpdf):
        problems.append(f"{dpdf}: name_from = {nf}, but " + ("there is no kept_pdf" if nf == "kept" else "final_pdf_name is empty"))
    if vf == "manual":
        if not year_text(d.get("final_year")):
            problems.append(f"{dpdf}: manual needs final_year")
        typed = vals[(vals["dropped_pdf"] == dpdf) & vals["final_value"].map(clean).notna()]
        if typed.empty:
            problems.append(f"{dpdf}: manual, but no final_value in review_values")
        hids = set()
        for r in typed.to_dict("records"):
            h = str(r["hierarchy_id"]).strip()
            hids.add(h)
            try:
                num_text(r["final_value"])
            except ValueError:
                problems.append(f"{dpdf} {h}: final_value '{r['final_value']}' is not a number")
            if not fs.HID_RE.match(h):
                problems.append(f"{dpdf}: hierarchy_id '{h}' is not valid")
        for h in hids:
            parent = ".".join(h.split(".")[:-1])
            if parent and parent not in hids:
                problems.append(f"{dpdf}: {h} has a value but its parent {parent} has none")
    if vf == "both" and nf != "both" and kpdf:  # two sets under one name: only for different years
        yd = set(panel.loc[panel["pdf_file_name"] == dpdf, "last_actual_year"].dropna())
        yk = set(panel.loc[panel["pdf_file_name"] == kpdf, "last_actual_year"].dropna())
        if yd & yk:
            problems.append(f"{dpdf}: both sets would go under {name} for the same year {sorted(yd & yk)}; "
                            "use name_from = both, or keep one set (values_from = kept / dropped)")
    # a kept_pdf may be removed or renamed by one decision only
    if kpdf and (vf in ("dropped", "manual") or (vf in ("kept", "both") and nf != "both" and name and name != kpdf)):
        touched.setdefault(kpdf, []).append(dpdf)
    plans.append({**d, "vf": vf, "nf": nf, "name": name, "kpdf": kpdf})
for k, ds in touched.items():
    if len(ds) > 1:
        problems.append(f"{k} is removed or renamed by more than one decision ({', '.join(ds)}): keep one of them")
if problems:
    raise SystemExit("Nothing was written. Fix these in the decisions file first:\n  " + "\n  ".join(problems))

# ------------------------------------------------------------------ apply
facts = {pdf: {c: g.iloc[0].get(c) for c in REPORT_FACTS} for pdf, g in panel.groupby("pdf_file_name")}
out_idx, new_parts, log = set(), [], []


def renamed(rows: pd.DataFrame, name: str, why: str) -> pd.DataFrame:
    rows = rows.copy()
    own = rows["pdf_file_name"].iloc[0]
    rows["pdf_file_name"] = name
    rows["json_file"] = Path(name).stem + "_dsa.json"
    for c, v in (facts.get(name) or {}).items():
        rows[c] = v
    rows["update_origin"] = "new"
    rows["extraction_notes"] = rows["extraction_notes"].map(lambda x: add_note(x, f"{NOTE} ({STAMP}): {why}; was {own}"))
    return rows


def log_rows(rows, d, change, name=None):
    for r in rows.to_dict("records"):
        log.append({"dropped_pdf": d["dropped_pdf"], "kept_pdf": d["kpdf"], "values_from": d["vf"], "name_from": d["nf"],
                    "change": change, "pdf_file_name": r["pdf_file_name"], "now_under": name,
                    "last_actual_year": r["last_actual_year"], "hierarchy_id": r["hierarchy_id"],
                    "label_verbatim": r["label_verbatim"], "value": r["value"], "source_round": r["source_round"],
                    "update_origin_before": r["update_origin"]})


def move_in(rows, d, name, why):
    """rows stay in the panel under `name` (unchanged when that is already their name)."""
    if rows.empty:
        return
    if not name or rows["pdf_file_name"].iloc[0] == name:
        log_rows(rows, d, "stays as it is", rows["pdf_file_name"].iloc[0])
        return
    out_idx.update(rows.index)
    new_parts.append(renamed(rows, name, why))
    log_rows(rows, d, "renamed", name)


for d in plans:
    D = panel[panel["pdf_file_name"] == d["dropped_pdf"]]
    K = panel[panel["pdf_file_name"] == d["kpdf"]] if d["kpdf"] else panel.iloc[0:0]
    vf, name = d["vf"], d["name"]
    why = f"values from {vf}, name from {d['nf']}" + (f" ({clean(d.get('note'))})" if clean(d.get("note")) else "")
    if vf == "kept":
        out_idx.update(D.index)
        log_rows(D, d, "removed")
        move_in(K, d, name, why)
    elif vf == "dropped":
        out_idx.update(K.index)
        log_rows(K, d, "removed")
        move_in(D, d, name, why)
    elif vf == "both":
        move_in(D, d, name, why)
        if d["nf"] != "both":
            move_in(K, d, name, why)
    else:  # manual
        out_idx.update(D.index)
        out_idx.update(K.index)
        log_rows(D, d, "removed (manual)")
        log_rows(K, d, "removed (manual)")
        src = K if name == d["kpdf"] and len(K) else D
        template = src.iloc[0].to_dict()
        y = year_text(d["final_year"])
        typed = vals[(vals["dropped_pdf"] == d["dropped_pdf"]) & vals["final_value"].map(clean).notna()]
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
        new = renamed(pd.DataFrame(rows, columns=panel.columns), name, why)
        new_parts.append(new)
        log_rows(new, d, "typed by hand", name)


def as_final(df: pd.DataFrame) -> pd.DataFrame:
    """FINAL_COLUMNS, each row keeping its own source_round / gapfill_run / update_origin."""
    df = df.reset_index(drop=True)
    out = fs.to_final(df, "x")
    for c in ("source_round", "gapfill_run", "update_origin"):
        out[c] = df[c].values
    return out


result = pd.concat([panel.drop(index=sorted(out_idx))] + new_parts, ignore_index=True)
result = fs.concat_final([as_final(result)])   # also writes the country names of code/countries.csv
checks = fs.check_final(result)
before = fs.check_final(as_final(panel))

# ------------------------------------------------------------------ the PDFs that are no longer a source
used = set(result["pdf_file_name"].dropna())
gone = [(p, "dropped_pdf") for p in dec["dropped_pdf"] if p not in used]
gone += [(p, "kept_pdf") for p in dec["kept_pdf"].dropna().unique() if p not in used]
found = {}
if STAFF_REPORTS_DIR.is_dir():
    names = {p for p, _ in gone}
    for p in STAFF_REPORTS_DIR.rglob("*.pdf"):
        if p.name in names:
            found.setdefault(p.name, []).append(p)
ex_rows = []
for name, role in gone:
    paths, moved = found.get(name, []), []
    if MOVE_EXCLUDED_PDFS:
        for p in paths:
            dest = EXCLUDED_DIR / p.relative_to(STAFF_REPORTS_DIR)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(dest))
            moved.append(str(dest))
    ex_rows.append({"pdf_file_name": name, "role": role, "found_under_staff_reports": " | ".join(map(str, paths)),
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
pd.DataFrame(ex_rows, columns=["pdf_file_name", "role", "found_under_staff_reports", "moved_to"]).to_csv(
    ex_csv, index=False, encoding="utf-8-sig")
choices: dict = {}
for d in plans:
    choices[f"{d['vf']}/{d['nf']}"] = choices.get(f"{d['vf']}/{d['nf']}", 0) + 1
manifest = {"version": VERSION, "created": datetime.now().isoformat(timespec="seconds"), "output_folder": str(OUTPUT_DIR),
            "pregapfill": {"file": out_csv.name, "written": datetime.now().isoformat(timespec="seconds"),
                           "made_by": "apply_dedup_decisions_sl.py (Extra Batch 2 de-duplication)",
                           "from": source_desc, "decisions": DECISIONS_XLSX.name, "values_from/name_from": choices,
                           "rows_in": int(len(panel)), "rows_out": int(len(result)), "rows_removed": len(out_idx),
                           "rows_added": int(sum(len(p) for p in new_parts)), "problems": checks},
            "gapfill": None}
(OUTPUT_DIR / f"panel_{VERSION}.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8")

print(f"\nvalues_from/name_from: {choices}")
print(f"Rows: {len(panel):,} in -> {len(result):,} out ({len(out_idx):,} removed or moved, "
      f"{sum(len(p) for p in new_parts):,} put back renamed or typed)")
print(f"Reports: {panel['json_file'].nunique():,} -> {result['json_file'].nunique():,}; countries: {result['country'].nunique()}")
print(f"Layout check: {checks or 'ok'}" + (f"  (the input had: {before})" if before else ""))
print(f"PDFs no longer in the panel: {len(gone)} ({sum(1 for r in ex_rows if r['found_under_staff_reports'])} found under "
      f"{STAFF_REPORTS_DIR}{', moved' if MOVE_EXCLUDED_PDFS else ''})")
print(f"\nWritten:\n  {out_csv}\n  {changes}\n  {ex_csv}")
