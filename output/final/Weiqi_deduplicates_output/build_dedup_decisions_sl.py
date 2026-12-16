"""
Build the decision workbook for the Extra Batch 2 de-duplication (temporary; _sl = made by Shelley's side).

It follows Weiqi's dropped_country_year_check.xlsx one to one: one row per dropped_pdf of his sheet by_pdf,
compared with the same kept_pdf his sheet review_side_by_side shows (by_pdf.compare_to).

Input (this folder)
    dropped_country_year_check.xlsx              Weiqi's check (by_pdf, review_side_by_side)
    panel_pregapfill_20261210_1236_kept.csv      the rows he kept
    panel_pregapfill_20261210_1236_dropped.csv   the rows of the dropped PDFs (kept + dropped = the whole
                                                 pre-gap-fill file 20261210_1236)
Output (this folder)
    dedup_decisions_sl.xlsx
        README          how to fill it in
        decisions       one row per dropped_pdf: values_from, name_from (prefilled where Weiqi's verdict decides
                        it), final_pdf_name (only for name_from = other), final_year (only for manual), note
        review_values   the line items of the REVIEW / DECIDE reports, dropped_pdf next to kept_pdf, lined up by
                        hierarchy_id (Weiqi's review_side_by_side lines them up by row number); final_value is
                        filled in only for values_from = manual
Then run apply_dedup_decisions_sl.py (same folder).
"""
from __future__ import annotations

import re
import sys
from datetime import date
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

HERE = Path(__file__).resolve().parent
BASE = HERE.parents[2]                      # <SFA>/output/final/Weiqi_deduplicates_output -> <SFA>
sys.path.insert(0, str(BASE / "code"))
import core  # noqa: E402

CHECK = HERE / "dropped_country_year_check.xlsx"
KEPT = HERE / "panel_pregapfill_20261210_1236_kept.csv"
DROPPED = HERE / "panel_pregapfill_20261210_1236_dropped.csv"
OUT = HERE / "dedup_decisions_sl.xlsx"
SUPPLEMENT_DAYS = 400       # a supplement counts as the same report as its counterpart when issued at most this long before it

VALUES_FROM = ["kept", "dropped", "both", "manual"]
NAME_FROM = ["dropped", "kept", "other", "both"]


def clean(v):
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return None
    s = str(v).strip()
    return None if s in ("", "nan", "NaN", "None") else s


def pdf_date(name):
    m = re.search(r"_(\d{4})-(\d{2})-(\d{2})", str(name or ""))
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


# ------------------------------------------------------------------ data
by_pdf = pd.read_excel(CHECK, "by_pdf", dtype=str)
kept = pd.read_csv(KEPT, dtype=str)
dropped = pd.read_csv(DROPPED, dtype=str)
base = pd.concat([kept.assign(_set="kept"), dropped.assign(_set="dropped")], ignore_index=True)
base["_country"] = core.unify_countries(base)
base["_year"] = base["last_actual_year"].map(lambda v: core.parse_year_label(v)[2])
rep = (base.groupby("pdf_file_name", sort=False)
       .agg(year=("last_actual_year", "first"), y=("_year", "first"), country=("_country", "first"),
            rows=("hierarchy_id", "size"), set=("_set", "first"), page=("page_pdf", "first"),
            origin=("update_origin", lambda s: "/".join(sorted(set(s.dropna())))))
       .reset_index())
info = rep.set_index("pdf_file_name")
kept_rep = rep[rep["set"] == "kept"]

# ------------------------------------------------------------------ decisions
rows = []
for b in by_pdf.to_dict("records"):
    dpdf = b["dropped_pdf"]
    kpdf = clean(b.get("compare_to"))                    # = review_side_by_side.kept_pdf
    verdict = b["verdict"]
    cp = clean(b.get("counterpart_pdf"))
    md = clean(b.get("manifest_decision")) or ""
    di = info.loc[dpdf] if dpdf in info.index else None
    ki = info.loc[kpdf] if kpdf and kpdf in info.index else None
    # other kept reports of the same country and year (context only)
    others = []
    if di is not None and di["y"] is not None:
        same = kept_rep[(kept_rep["country"] == di["country"]) & (kept_rep["y"] == di["y"]) & (kept_rep["pdf_file_name"] != kpdf)]
        others = list(same["pdf_file_name"])
    # is the dropped PDF the same report as an earlier one? (user's rule: then it takes that report's name)
    d0, d1 = pdf_date(dpdf), pdf_date(cp)
    same_report = bool(cp) and (md == "dup_of_corpus" or
                                (md == "supplement" and d0 and d1 and 0 <= (d1 - d0).days <= SUPPLEMENT_DAYS))
    values_from = name_from = final = None
    if verdict.startswith("DROP"):
        values_from, name_from = "kept", "kept"
    elif verdict.startswith("KEEP"):
        values_from, name_from = "both", "both"     # both reports stay, each under its own name ...
        if same_report:
            final = cp                              # ... except the dropped one, which takes the earlier report's name
    if not cp:
        why = "no counterpart"
    elif same_report:
        why = f"same report as counterpart ({md}" + (f", {(d1 - d0).days} days later)" if md == "supplement" else ")")
    else:
        why = f"counterpart {(d1 - d0).days if d0 and d1 else '?'} days away: probably a separate document"
    rows.append({
        "dropped_pdf": dpdf, "kept_pdf": kpdf, "verdict": verdict, "country": b.get("country"),
        "dropped_year": di["year"] if di is not None else clean(b.get("last_actual_year")),
        "kept_year": ki["year"] if ki is not None else clean(b.get("best_kept_year")),
        "dropped_rows": int(di["rows"]) if di is not None else 0, "kept_rows": int(ki["rows"]) if ki is not None else 0,
        "dropped_page": di["page"] if di is not None else None, "kept_page": ki["page"] if ki is not None else None,
        "dropped_origin": di["origin"] if di is not None else None,
        "values_from": values_from, "name_from": name_from, "final_pdf_name": final, "final_year": None, "note": None,
        "manifest_decision": md or None, "counterpart_pdf": cp, "same_report": why,
        "also_in_kept_same_year": " | ".join(others) or None,
    })
dec = pd.DataFrame(rows)
order = {"REVIEW": 0, "DECIDE": 1, "KEEP": 2, "DROP": 3}
dec["_o"] = dec["verdict"].str.split(":").str[0].map(order)
dec = dec.sort_values(["_o", "verdict", "country", "dropped_pdf"]).drop(columns="_o").reset_index(drop=True)

# ------------------------------------------------------------------ review values (REVIEW and DECIDE)
rv_rows = []
for d in dec[dec["verdict"].str.startswith(("REVIEW", "DECIDE"))].to_dict("records"):
    a = base[base["pdf_file_name"] == d["dropped_pdf"]]
    c = base[base["pdf_file_name"] == d["kept_pdf"]] if d["kept_pdf"] else base.iloc[0:0]
    av = {str(r["hierarchy_id"]): r for r in a.to_dict("records")}
    cv = {str(r["hierarchy_id"]): r for r in c.to_dict("records")}
    for h in sorted(set(av) | set(cv), key=lambda h: [int(p) if p.isdigit() else 10 ** 6 for p in h.split(".")]):
        x, y = av.get(h, {}), cv.get(h, {})
        vx, vy = clean(x.get("value")), clean(y.get("value"))
        try:
            same = vx is not None and vy is not None and abs(float(vx) - float(vy)) < 1e-9
        except ValueError:
            same = vx == vy
        rv_rows.append({
            "dropped_pdf": d["dropped_pdf"], "kept_pdf": d["kept_pdf"], "hierarchy_id": h,
            "dropped_label": clean(x.get("label_verbatim")), "dropped_value": vx,
            "kept_label": clean(y.get("label_verbatim")), "kept_value": vy,
            "same": "yes" if same else ("" if vx is None and vy is None else "no"),
            "final_label": clean(x.get("label_verbatim")) or clean(y.get("label_verbatim")), "final_value": None,
        })
rv = pd.DataFrame(rv_rows)

# ------------------------------------------------------------------ workbook
F = "Arial"
HEAD = PatternFill("solid", fgColor="1F3864")
FILL = PatternFill("solid", fgColor="FFFF00")
PRE = PatternFill("solid", fgColor="FFF2CC")
GREY = PatternFill("solid", fgColor="F2F2F2")
thin = Side(style="thin", color="BFBFBF")
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)

wb = Workbook()
ws = wb.active
ws.title = "README"
notes = [
    ("Extra Batch 2 de-duplication: decisions (made by build_dedup_decisions_sl.py)", True),
    (f"One row per dropped_pdf of Weiqi's dropped_country_year_check.xlsx ({len(dec)} PDFs), compared with the same kept_pdf "
     "as in his review_side_by_side. Base: the pre-gap-fill file 20261210_1236 (= his kept + dropped rows).", False),
    ("", False),
    ("Two choices per row (sheet decisions)", True),
    ("values_from: whose values stay for this country-year", False),
    ("   kept      the kept_pdf's values; the dropped_pdf's rows go out", False),
    ("   dropped   the dropped_pdf's values; the kept_pdf's rows go out", False),
    ("   both      both stay (they are different reports, or different years)", False),
    ("   manual    the values you type in sheet review_values (final_value), for final_year; both PDFs' rows go out", False),
    ("name_from: which PDF name the values that stay go under (with values_from = both: every set that stays)", False),
    ("   dropped   the dropped_pdf's name", False),
    ("   kept      the kept_pdf's name", False),
    ("   other     the name you type in final_pdf_name (e.g. the counterpart_pdf)", False),
    ("   both      only with values_from = both: each set keeps its own name; if final_pdf_name is filled in, the "
     "dropped_pdf's set takes that name instead (the kept_pdf's set always keeps its own)", False),
    ("Two sets that stay under one name must be for different years (else the same line item would be there twice): "
     "the script checks it.", False),
    ("", False),
    ("Your cases", True),
    ("   original name + original values  -> values_from = kept,    name_from = kept", False),
    ("   new name + new values            -> values_from = dropped, name_from = dropped", False),
    ("   new values under the original name -> values_from = dropped, name_from = kept", False),
    ("   original values under the new name -> values_from = kept,    name_from = dropped", False),
    ("   both stay, each under its own name -> values_from = both,  name_from = both", False),
    ("   both stay, both under one name   -> values_from = both,    name_from = dropped / kept / other", False),
    ("   both stay, the dropped one renamed (e.g. to its counterpart_pdf) -> values_from = both, name_from = both, "
     "final_pdf_name = that name", False),
    ("   corrected values                 -> values_from = manual,  name_from = the name to use, final_year, and final_value "
     "in review_values (a line left empty is left out)", False),
    ("", False),
    ("Prefilled", True),
    ("Yellow = to fill in (REVIEW and DECIDE rows); light yellow = prefilled, change if needed. DROP rows: kept / kept "
     "(the dropped PDF just goes). KEEP rows: both / both; when the dropped PDF is the same report as an earlier one, "
     "final_pdf_name = that report's name (the rule 'the same report takes the earlier name'; column same_report says "
     "why).", False),
    ("Columns for context only: counterpart_pdf (the report Weiqi matched it to), same_report, also_in_kept_same_year "
     "(other kept reports for the same country and year, which this file does not change).", False),
    ("", False),
    ("Then run apply_dedup_decisions_sl.py (this folder). It checks the decisions first and writes nothing while one is "
     "missing or does not fit.", False),
]
for i, (t, bold) in enumerate(notes, start=1):
    c = ws.cell(row=i, column=1, value=t)
    c.font = Font(name=F, bold=bold, size=12 if i == 1 else 10)
    c.alignment = Alignment(wrap_text=True, vertical="top")
ws.column_dimensions["A"].width = 150


def sheet(name, df, widths, fill_if=lambda rec, col: False, pre_cols=()):
    s = wb.create_sheet(name)
    for j, col in enumerate(df.columns, start=1):
        c = s.cell(row=1, column=j, value=col)
        c.font = Font(name=F, bold=True, color="FFFFFF")
        c.fill = HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center")
        c.border = BOX
        s.column_dimensions[get_column_letter(j)].width = widths.get(col, 14)
    for i, rec in enumerate(df.itertuples(index=False), start=2):
        for j, (col, v) in enumerate(zip(df.columns, rec), start=1):
            v = None if v is None or (isinstance(v, float) and pd.isna(v)) else v
            c = s.cell(row=i, column=j, value=v)
            c.font = Font(name=F, size=10)
            c.border = BOX
            if fill_if(rec, col):
                c.fill = FILL
            elif col in pre_cols:
                c.fill = PRE
    s.freeze_panes = "B2"
    s.auto_filter.ref = s.dimensions
    return s


todo = lambda rec, col: col in ("values_from", "name_from") and getattr(rec, col) is None  # noqa: E731
ds = sheet("decisions", dec, {"dropped_pdf": 42, "kept_pdf": 42, "verdict": 40, "country": 16, "final_pdf_name": 40,
                              "note": 36, "counterpart_pdf": 42, "same_report": 46, "also_in_kept_same_year": 46,
                              "values_from": 12, "name_from": 12, "final_year": 10, "dropped_year": 10, "kept_year": 10,
                              "dropped_rows": 8, "kept_rows": 8, "dropped_page": 8, "kept_page": 8, "manifest_decision": 16},
           fill_if=todo, pre_cols=("values_from", "name_from", "final_pdf_name", "final_year", "note"))
cols = list(dec.columns)
for col, opts in (("values_from", VALUES_FROM), ("name_from", NAME_FROM)):
    L = get_column_letter(cols.index(col) + 1)
    dv = DataValidation(type="list", formula1='"' + ",".join(opts) + '"', allow_blank=True)
    dv.add(f"{L}2:{L}{len(dec) + 1}")
    ds.add_data_validation(dv)
    ds[f"{L}1"].comment = Comment(" / ".join(opts) + " (see README)", "build_dedup_decisions_sl")

rs = sheet("review_values", rv, {"dropped_pdf": 42, "kept_pdf": 42, "hierarchy_id": 10, "dropped_label": 40,
                                 "kept_label": 40, "final_label": 40, "dropped_value": 12, "kept_value": 12,
                                 "same": 6, "final_value": 11},
           fill_if=lambda rec, col: col == "final_value", pre_cols=("final_label",))
band, last = False, None
for i, rec in enumerate(rv.itertuples(index=False), start=2):
    if rec.dropped_pdf != last:
        band, last = not band, rec.dropped_pdf
    if band:
        for j, col in enumerate(rv.columns, start=1):
            if col not in ("final_value", "final_label"):
                rs.cell(row=i, column=j).fill = GREY
    if rec.same == "no":
        rs.cell(row=i, column=list(rv.columns).index("same") + 1).font = Font(name=F, size=10, bold=True, color="C00000")

wb.save(OUT)
print(f"{OUT}\n  decisions: {len(dec)} PDFs; to fill in: {int(dec['values_from'].isna().sum())}; "
      f"review_values: {len(rv)} lines, {rv['dropped_pdf'].nunique()} reports")
print(dec.groupby(["verdict", "values_from", "name_from"], dropna=False).size().to_string())
