"""
Build the decision workbook for the Extra Batch 2 de-duplication (temporary; _sl = made by Shelley's side).

Input (this folder, from Weiqi's check):
    panel_pregapfill_20261210_1236_kept.csv      rows Weiqi kept
    panel_pregapfill_20261210_1236_dropped.csv   rows of the 183 PDFs he flagged (kept + dropped = the whole
                                                 pre-gap-fill file 20261210_1236)
    dropped_country_year_check.xlsx              sheet by_pdf: one verdict per flagged PDF
Output (this folder):
    dedup_decisions_sl.xlsx
        README          what to fill in
        decisions       one row per flagged PDF: action (prefilled where the verdict decides it),
                        final_pdf_name (the PDF name the rows go under), final_year (manual only), note
        review_values   the line items of the 24 REVIEW reports next to the report they clash with, lined up
                        by hierarchy_id; final_value is filled in only for action = manual

Then fill in the yellow cells and run apply_dedup_decisions_sl.py (same folder).

Naming rule (user's decision, 2026-12-15): a flagged PDF that is the same report as an earlier one keeps the
earlier report's PDF name; a separate document keeps its own name. Prefilled here as:
    dup_of_corpus                          -> the counterpart's name
    supplement whose counterpart is dated 0-400 days after it (the report it accompanies)
                                           -> the counterpart's name
    anything else (no counterpart, or a counterpart years away) -> its own name, marked "check" in rename_rule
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
import core  # noqa: E402  (country names, year labels)

KEPT = HERE / "panel_pregapfill_20261210_1236_kept.csv"
DROPPED = HERE / "panel_pregapfill_20261210_1236_dropped.csv"
CHECK = HERE / "dropped_country_year_check.xlsx"
OUT = HERE / "dedup_decisions_sl.xlsx"
SUPPLEMENT_DAYS = 400                       # a supplement and its report: at most this many days apart

ACTIONS = ["drop", "keep", "use_kept", "use_dropped", "manual"]

# ------------------------------------------------------------------ data
kept = pd.read_csv(KEPT, dtype=str)
dropped = pd.read_csv(DROPPED, dtype=str)
by_pdf = pd.read_excel(CHECK, "by_pdf", dtype=str)
base = pd.concat([kept.assign(_set="kept"), dropped.assign(_set="dropped")], ignore_index=True)
base["_country"] = core.unify_countries(base)
base["_year"] = base["last_actual_year"].map(lambda v: core.parse_year_label(v)[2])

# one line per report (json_file) of the pre-gap-fill file
rep = (base.groupby("json_file", sort=False)
       .agg(pdf=("pdf_file_name", "first"), country=("_country", "first"), year=("_year", "first"),
            year_label=("last_actual_year", "first"), rows=("hierarchy_id", "size"), set=("_set", "first"),
            origin=("update_origin", lambda s: "/".join(sorted(set(s.dropna())))),
            source=("source_round", lambda s: "/".join(sorted(set(s.dropna())))),
            page=("page_pdf", "first"), table=("table_title", "first"))
       .reset_index())
kept_rep = rep[rep["set"] == "kept"]


def pdf_date(name):
    m = re.search(r"_(\d{4})-(\d{2})-(\d{2})", str(name or ""))
    return date(int(m.group(1)), int(m.group(2)), int(m.group(3))) if m else None


def clean(v):
    return None if v is None or (isinstance(v, float) and pd.isna(v)) or str(v).strip() in ("", "nan") else str(v).strip()


# ------------------------------------------------------------------ decisions
rows = []
for b in by_pdf.to_dict("records"):
    pdf = b["dropped_pdf"]
    mine = rep[rep["pdf"] == pdf]
    r0 = mine.iloc[0] if len(mine) else None
    country, year = (r0["country"], r0["year"]) if r0 is not None else (b.get("country"), None)
    verdict = b["verdict"]
    cp = clean(b.get("counterpart_pdf"))
    md = clean(b.get("manifest_decision")) or ""
    # the kept report(s) with the same country and year: what this PDF's rows clash with
    same_cy = kept_rep[(kept_rep["country"] == country) & (kept_rep["year"] == year)] if year is not None else kept_rep.iloc[0:0]
    same_cy = same_cy.sort_values("rows", ascending=False)
    if len(same_cy):
        compare = same_cy.iloc[0]["pdf"]
    elif cp and cp in set(kept_rep["pdf"]):
        compare = cp
    else:
        compare = None
    cmp_row = rep[rep["pdf"] == compare].iloc[0] if compare else None
    # naming
    d0, d1 = pdf_date(pdf), pdf_date(cp)
    if md == "dup_of_corpus" and cp:
        final, rule = cp, "same report as the counterpart (dup_of_corpus): its name"
    elif md == "supplement" and cp and d0 and d1 and 0 <= (d1 - d0).days <= SUPPLEMENT_DAYS:
        final, rule = cp, f"supplement to the counterpart ({(d1 - d0).days} days later): its name"
    elif cp:
        final, rule = pdf, (f"check: counterpart {cp} is {(d1 - d0).days if d0 and d1 else '?'} days away; "
                            "own name kept")
    else:
        final, rule = pdf, "no counterpart: own name"
    if verdict.startswith("DROP"):
        action = "drop"
    elif verdict.startswith("KEEP"):
        action = "keep"
    else:
        action = None
    rows.append({
        "pdf_file_name": pdf, "country": country, "last_actual_year": r0["year_label"] if r0 is not None else b.get("last_actual_year"),
        "rows": int(r0["rows"]) if r0 is not None else 0, "update_origin": r0["origin"] if r0 is not None else None,
        "source_round": r0["source"] if r0 is not None else None, "page_pdf": r0["page"] if r0 is not None else None,
        "verdict": verdict, "manifest_decision": md or None, "counterpart_pdf": cp,
        "compare_pdf": compare, "compare_year": cmp_row["year_label"] if cmp_row is not None else None,
        "compare_page_pdf": cmp_row["page"] if cmp_row is not None else None,
        "value_match": clean(b.get("best_value_match")),
        "action": action, "final_pdf_name": final, "final_year": None, "note": None, "rename_rule": rule,
    })
dec = pd.DataFrame(rows)
order = {"REVIEW": 0, "DECIDE": 1, "KEEP": 2, "DROP": 3}
dec["_o"] = dec["verdict"].str.split(":").str[0].map(order)
dec = dec.sort_values(["_o", "verdict", "country", "pdf_file_name"]).drop(columns="_o").reset_index(drop=True)

# ------------------------------------------------------------------ review values (REVIEW reports)
rv_rows = []
for d in dec[dec["verdict"].str.startswith("REVIEW")].to_dict("records"):
    a = base[base["pdf_file_name"] == d["pdf_file_name"]]
    c = base[(base["pdf_file_name"] == d["compare_pdf"]) & (base["_set"] == "kept")] if d["compare_pdf"] else base.iloc[0:0]
    av = {str(r["hierarchy_id"]): r for r in a.to_dict("records")}
    cv = {str(r["hierarchy_id"]): r for r in c.to_dict("records")}
    hids = sorted(set(av) | set(cv), key=lambda h: [int(p) if p.isdigit() else 10 ** 6 for p in h.split(".")])
    for h in hids:
        x, y = av.get(h, {}), cv.get(h, {})
        vx, vy = clean(x.get("value")), clean(y.get("value"))
        try:
            same = vx is not None and vy is not None and abs(float(vx) - float(vy)) < 1e-9
        except ValueError:
            same = vx == vy
        rv_rows.append({
            "pdf_file_name": d["pdf_file_name"], "compare_pdf": d["compare_pdf"], "hierarchy_id": h,
            "label_this": clean(x.get("label_verbatim")), "value_this": vx,
            "label_compare": clean(y.get("label_verbatim")), "value_compare": vy,
            "same": "yes" if same else ("" if vx is None and vy is None else "no"),
            "final_label": clean(x.get("label_verbatim")) or clean(y.get("label_verbatim")), "final_value": None,
        })
rv = pd.DataFrame(rv_rows)

# ------------------------------------------------------------------ workbook
F = "Arial"
HEAD = PatternFill("solid", fgColor="1F3864")
FILL = PatternFill("solid", fgColor="FFFF00")      # cells to fill in
PRE = PatternFill("solid", fgColor="FFF2CC")       # prefilled, change if needed
GREY = PatternFill("solid", fgColor="F2F2F2")
thin = Side(style="thin", color="BFBFBF")
BOX = Border(left=thin, right=thin, top=thin, bottom=thin)

wb = Workbook()
ws = wb.active
ws.title = "README"
notes = [
    ("Extra Batch 2 de-duplication: decisions (file made by build_dedup_decisions_sl.py)", True),
    (f"Base: the pre-gap-fill file 20261210_1236 = Weiqi's kept + dropped rows ({len(kept):,} + {len(dropped):,} rows). "
     f"{len(dec)} flagged PDFs, verdicts from Weiqi's dropped_country_year_check.xlsx.", False),
    ("", False),
    ("What to fill in", True),
    ("Yellow cells must be filled in; light-yellow cells are prefilled and can be changed. Nothing else needs editing.", False),
    ("Sheet decisions, column action (one per PDF):", False),
    ("   drop         leave all rows of this PDF out (prefilled for every DROP verdict)", False),
    ("   keep         keep its rows, under final_pdf_name (prefilled for every KEEP verdict)", False),
    ("   use_kept     REVIEW: the report in compare_pdf is right; leave this PDF's rows out (same as drop)", False),
    ("   use_dropped  REVIEW: this PDF is right; its rows go in under final_pdf_name, the rows of compare_pdf go out", False),
    ("   manual       REVIEW: neither is right as it is; enter final_year (decisions) and final_value (review_values);", False),
    ("                the rows of this PDF and of compare_pdf go out, your values go in under final_pdf_name", False),
    ("DECIDE (not Article IV): drop or keep.", False),
    ("final_pdf_name: the PDF name the kept rows go under. Prefilled with the earlier report's name when this PDF is the "
     "same report (dup_of_corpus, or a supplement dated within 400 days before it); otherwise its own name. "
     "rename_rule says why; rows starting with 'check' are worth a look.", False),
    ("Sheet review_values (only for action = manual): one line item per row, this PDF next to compare_pdf, lined up by "
     "hierarchy_id. Type the right number in final_value; a line left empty is left out. final_label can be changed.", False),
    ("", False),
    ("Example (decisions)", True),
    ("   action = manual, final_pdf_name = Barbados_2003-03-05.pdf, final_year = 2002, note = 'corpus copy read the "
     "2002 column; dup read 2001 by mistake' + final_value filled in review_values for that PDF", False),
    ("", False),
    ("Then", True),
    ("Run apply_dedup_decisions_sl.py (this folder). It checks the decisions, writes a new panel_pregapfill_<version>.csv to "
     "the output folder, a list of changes, and the list of PDFs to move out of staff_reports before Gap Fill.", False),
]
for i, (t, bold) in enumerate(notes, start=1):
    c = ws.cell(row=i, column=1, value=t)
    c.font = Font(name=F, bold=bold, size=12 if i == 1 else 10)
    c.alignment = Alignment(wrap_text=True, vertical="top")
ws.column_dimensions["A"].width = 150


def sheet(name, df, widths, fill_cols=(), pre_cols=()):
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
            if col in ("rows",) and v is not None:
                v = int(v)
            c = s.cell(row=i, column=j, value=v)
            c.font = Font(name=F, size=10)
            c.border = BOX
            if col in fill_cols(rec) if callable(fill_cols) else col in fill_cols:
                c.fill = FILL
            elif col in pre_cols:
                c.fill = PRE
    s.freeze_panes = "B2"
    s.auto_filter.ref = s.dimensions
    return s


need = lambda rec: {"action"} if rec.action is None else set()  # noqa: E731
ds = sheet("decisions", dec, {"pdf_file_name": 42, "country": 18, "verdict": 40, "counterpart_pdf": 42, "compare_pdf": 42,
                              "final_pdf_name": 42, "rename_rule": 60, "note": 40, "manifest_decision": 18,
                              "update_origin": 12, "source_round": 14, "last_actual_year": 11, "compare_year": 11,
                              "action": 13, "final_year": 10, "rows": 6},
           fill_cols=need, pre_cols=("action", "final_pdf_name", "final_year", "note"))
cols = list(dec.columns)
ac = get_column_letter(cols.index("action") + 1)
dv = DataValidation(type="list", formula1='"' + ",".join(ACTIONS) + '"', allow_blank=True)
dv.add(f"{ac}2:{ac}{len(dec) + 1}")
ds.add_data_validation(dv)
ds[f"{ac}1"].comment = Comment("drop / keep / use_kept / use_dropped / manual (see README)", "build_dedup_decisions_sl")
for i, rec in enumerate(dec.itertuples(index=False), start=2):
    if str(rec.rename_rule).startswith("check"):
        ds.cell(row=i, column=cols.index("rename_rule") + 1).font = Font(name=F, size=10, color="C00000")

rs = sheet("review_values", rv, {"pdf_file_name": 42, "compare_pdf": 42, "hierarchy_id": 10, "label_this": 40,
                                 "label_compare": 40, "final_label": 40, "value_this": 11, "value_compare": 11,
                                 "same": 6, "final_value": 11},
           fill_cols=("final_value",), pre_cols=("final_label",))
# a grey band for every other report, so the reports are easy to tell apart
band, last = False, None
for i, rec in enumerate(rv.itertuples(index=False), start=2):
    if rec.pdf_file_name != last:
        band, last = not band, rec.pdf_file_name
    if band:
        for j, col in enumerate(rv.columns, start=1):
            if col not in ("final_value", "final_label"):
                rs.cell(row=i, column=j).fill = GREY
    if rec.same == "no":
        rs.cell(row=i, column=list(rv.columns).index("same") + 1).font = Font(name=F, size=10, bold=True, color="C00000")

wb.save(OUT)
print(f"{OUT}\n  decisions: {len(dec)} PDFs, action to fill in: {int(dec['action'].isna().sum())}; "
      f"renamed by default: {int((dec['final_pdf_name'] != dec['pdf_file_name']).sum())}; "
      f"'check' naming: {int(dec['rename_rule'].str.startswith('check').sum())}\n  review_values: {len(rv)} lines, "
      f"{rv['pdf_file_name'].nunique()} reports")
print(dec.groupby("verdict").agg(pdfs=("pdf_file_name", "size"),
                                 renamed=("final_pdf_name", lambda s: int((s != dec.loc[s.index, "pdf_file_name"]).sum())),
                                 no_compare=("compare_pdf", lambda s: int(s.isna().sum()))).to_string())
