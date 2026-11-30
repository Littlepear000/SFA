"""
Shared library for the SFA pipeline (no API, no network; reads existing files only).
Imported by the Gap Fill scripts (0_run_gapfill, 4a-4c) and by check_coverage_database.py.

General helpers, used across the pipeline:
  * normalize_country()   the panel's name for every spelling of a country (list: code/countries.csv);
    country_key(), unify_countries(), COUNTRIES, NOT_A_COUNTRY go with it -- the first step of every count
  * parse_year_label()    a year column label (2019, 2012/13, FY2012, ...) -> (kind, y0, y1, note)
  * load_rows()           read the merged final CSV: one effective year per row, numeric value,
                          normalized country (used by check_coverage_database.py)

Gap-year fill logic:

Kept separate from 4c_gapfill_3_run_api.py so it can be unit-tested on any machine:
  * candidate report ordering (T+2 first, then T+3, then T+4; latest report of a year first), and the Step 2
    candidate-map table built from it (also used by 4b and by 4a's own preview, so there is exactly one
    place that decides what counts as a candidate report)
  * the selected-PDF inventory (shared by 4b, to persist the candidate map, and 4c, to run the API)
  * the resolve/cascade loop across rounds, with a checkpoint/resume hook (save_checkpoint,
    load_checkpoint, run_cascade's on_progress) so a long run that gets killed, loses network, or stalls
    through a laptop sleep does not have to start over -- re-running with the same OUTPUT_DIR/STAMP picks
    up the checkpoint and only retries gap years that were not already resolved
  * validation that an extracted column is an ACTUAL / HISTORICAL year
  * flattening results and writing the output tables, in the same column shape as the rest of the
    pipeline (json_file, pdf_file_name, country, year, top_category, hierarchy_id, level, parent_label,
    label_verbatim, value, source_category="Gap Fill") so the result is a plain pd.concat onto the
    unified panel, not a separate reconciliation step. The row keeps the REAL source report's identity
    (json_file/pdf_file_name) -- never a synthetic one -- because later steps may need to go back and
    read other things from that same PDF. This means one real report can legitimately own two row-groups
    in the unified table: its own normal extraction at its own year, and a gap-fill row-group at an
    earlier year it also supplied -- so the unique row key is country + report + year + hierarchy, not
    country + report + hierarchy.
"""
from __future__ import annotations

import json
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import pandas as pd

# ------------------------------------------------ country names (the first step for every count)
# THE one place that decides which country a name belongs to. Every script and every page of the app
# (round reviews, Build panel, Gap Fill, the panel database, Coverage, the 5x analysis scripts) reads country
# names through normalize_country() / country_key() below, and the panel files carry the result in their
# country column (unify_countries()), so every count of countries is a count of the names in countries.csv.
#
# code/countries.csv lists the panel's countries (190), one row each, in the spelling the panel uses, with the
# other names the same country goes by in PDF file names or in the data ("aliases", separated by " | ",
# matched case-insensitively). A new spelling that splits a country in two (e.g. "Bosnia & Herzegovina"):
# add it to that country's aliases. A country that is genuinely new: add a row. Names that are not in the
# file show up as "not in countries.csv" on the Build panel and Panel database pages.
#
# Rules applied before the lookup (so they need no alias): curly apostrophes, the dotted "İ" of "Türki̇ye",
# "St.Vincent" -> "St. Vincent", dashes, a leading "The", a leading "Republic of", and two families of
# file names: "People's Republic of China-Hong Kong/Macao ..." and "Kingdom of the Netherlands-<part>".
COUNTRIES_CSV = Path(__file__).resolve().parent / "countries.csv"


def _plain(text: str) -> str:
    """Lower case without accents: "Côte d'Ivoire" and "COTE D'IVOIRE" give the same key."""
    import unicodedata
    t = unicodedata.normalize("NFKD", str(text).casefold())
    return re.sub(r"\s+", " ", "".join(ch for ch in t if not unicodedata.combining(ch))).strip()


def _load_countries(path: Path = COUNTRIES_CSV):
    import csv
    names, lookup = [], {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name = (row.get("country") or "").strip()
            if not name:
                continue
            names.append(name)
            lookup[_plain(name)] = name
            for a in (row.get("aliases") or "").split("|"):
                if a.strip():
                    lookup[_plain(a)] = name
    return names, lookup


COUNTRIES, _LOOKUP = _load_countries()   # COUNTRIES: the panel's country names, as countries.csv lists them
_REPUBLIC_OF = re.compile(r"^republic of (.+)$", re.I)
# File-name prefixes that are not one country (regional / multi-country reports; matched case-insensitively)
NOT_A_COUNTRY = re.compile(
    r"cluster|multi-country|central and eastern europe|euro area|monetary (?:community|union)|currency union", re.I)


def normalize_country(raw: str) -> str:
    """The panel's name for a country, from any spelling (a PDF-file-name prefix or a country cell). A name
    countries.csv does not know comes back tidied but otherwise unchanged (see is_listed_country)."""
    s = str(raw).strip().replace("’", "'")
    # "Türki̇ye" spelled with a combining dot above the i (U+0307, what lower-casing "İ" produces) vs plain
    # "Türkiye"; "St.Vincent" vs "St. Vincent" -- otherwise each spelling becomes a separate country.
    s = s.replace("İ", "I").replace("̇", "")
    s = re.sub(r"\bSt\.(?=\S)", "St. ", s)
    s = re.sub(r"^St(?=\s)", "St.", s)  # "St Lucia" -> "St. Lucia"
    s = re.sub(r"[–—]+", "-", s)
    s = re.sub(r"\s*-\s*", "-", s)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"^the\s+", "", s, flags=re.I)
    low = s.casefold()
    m = re.match(r"^people's republic of china-(.+)$", low)
    if m:
        return "Hong Kong SAR, China" if "hong kong" in m.group(1) else "Macao SAR, China"
    m = re.match(r"^kingdom of (?:the )?netherlands?-(.+)$", low)  # "Netherland-" / "Kingdom Of Netherlands-" variants
    if m:
        t = re.sub(r"^the\s+", "", m.group(1))  # the part after the dash can itself start with "the "
        if t == "netherlands":
            return "Netherlands"
        if t == "aruba":
            return "Aruba"
        return "Curaçao and Sint Maarten"
    if re.match(r"^kingdom of (?:the )?netherlands?$", low):
        return "Netherlands"
    # look the name up (case and accents ignored): as it is, without a trailing "(...)" such as
    # "North Macedonia (FYROM)", and without a leading "Republic of" ("Republic of Turkey" -> "Türkiye")
    bare = re.sub(r"\s*\([^)]*\)\s*$", "", s)
    for cand in (s, bare):
        if _plain(cand) in _LOOKUP:
            return _LOOKUP[_plain(cand)]
        m = _REPUBLIC_OF.match(cand)
        if m and _plain(m.group(1)) in _LOOKUP:
            return _LOOKUP[_plain(m.group(1))]
    m = _REPUBLIC_OF.match(s)
    return m.group(1).strip() if m else s


def country_key(raw: str) -> str:
    """normalize_country() in lower case: the key used to match countries across files."""
    return normalize_country(raw).casefold()


_LISTED = {c.casefold() for c in COUNTRIES}


def is_listed_country(name: str) -> bool:
    """True when the (normalized) name is one of the countries in countries.csv."""
    return str(name).casefold() in _LISTED


_PDF_PREFIX = re.compile(r"^(.*?)_\d{4}-\d{2}-\d{2}")


def unify_countries(df: pd.DataFrame) -> pd.Series:
    """The panel's country name for every row of a table that has pdf_file_name and/or country: read from
    the PDF file name (<Country>_<YYYY-MM-DD>...) when it has one, else from the country cell, then through
    normalize_country(). This is how Gap Fill (4a) has always read countries, so every count agrees with the
    gap map. Build panel writes it into the panel's country column; readers apply it again to older files."""
    if "pdf_file_name" in df.columns:
        raw = df["pdf_file_name"].fillna("").astype(str).str.extract(_PDF_PREFIX)[0]
        if "country" in df.columns:
            raw = raw.where(raw.notna() & (raw != ""), df["country"])
    else:
        raw = df["country"]
    uniq = {n: normalize_country(str(n)) for n in raw.dropna().unique() if str(n).strip()}
    return raw.map(uniq)


# -------------------------------------------------------------------- years
def parse_year_label(value):
    """Return (kind, y0, y1, note); kind in single | range | invalid.

    Fiscal-year labels (2012/13, 2012-13, FY2012) map to the fiscal-year END year
    for the two-part forms; FY2012 is taken as 2012. Multi-year spans
    (2002-2010) are ranges and are never a single observation year.
    """
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return "invalid", None, None, "missing"
    text = re.sub(r"\s+", " ", str(value)).strip()
    if not text or text.lower() == "nan":
        return "invalid", None, None, "missing"
    m = re.fullmatch(r"(?:FY\s?)?(\d{4})\s*[/-]\s*(\d{2}|\d{4})", text, flags=re.I)
    if m:
        a = int(m.group(1))
        b_txt = m.group(2)
        b = int(b_txt) if len(b_txt) == 4 else int(str(a)[:2] + b_txt)
        if b - a == 1:
            return "single", b, b, f"fiscal_year_end_of_{text}"
        if b > a:
            return "range", a, b, f"multi_year_range_{text}"
        return "invalid", None, None, f"unparsed_{text}"
    m = re.fullmatch(r"(?:FY\s?)?(\d{4})", text, flags=re.I)
    if m:
        return "single", int(m.group(1)), int(m.group(1)), "fy_label" if text.upper().startswith("FY") else ""
    years = re.findall(r"\b(\d{4})\b", text)
    if len(set(years)) == 1:
        y = int(years[0])
        return "single", y, y, f"extracted_from_text_{text}"
    return "invalid", None, None, f"unparsed_{text}"


# ------------------------------------------------------------------ merged final CSV
FIELDS = {"6": "residual", "5": "other_identified_flows"}
# values within this far apart are treated as the same observation re-reported, not a genuine conflict
# (e.g. a typo-level rounding difference), well inside the identity-check tolerance used elsewhere
VALUE_TOLERANCE = 0.05


def _parsed_year(label: str) -> float:
    """y1 (the single year, or a fiscal-year label's end year) from parse_year_label() above, or
    NaN if unparseable. A pandas-missing cell reads back as the float NaN here, not the string "nan" --
    `pd.Series.fillna("")` upstream is what prevents the classic `nan or default` truthiness trap (NaN is
    truthy in Python, so a bare `or` never falls through to the fallback column)."""
    kind, _y0, y1, _note = parse_year_label(label)
    return float(y1) if kind != "invalid" else float("nan")


ALL_HIERARCHIES = object()  # sentinel for load_rows(): no hierarchy_id filter at all


def load_rows(input_csv: Path, hierarchy_ids=FIELDS) -> pd.DataFrame:
    """hierarchy_ids: an iterable of hierarchy_id values to keep (default: FIELDS, i.e. residual +
    other_identified_flows only), or ALL_HIERARCHIES to keep every row regardless of hierarchy_id (used
    e.g. by check_coverage_database.py)."""
    # "year" (gap-fill rows' own year) and "gapfill_run" only exist in some versions of the merged file;
    # the slim 20261026+ files keep a gap-fill row's year in last_actual_year instead.
    wanted = ["country", "hierarchy_id", "value", "year", "last_actual_year", "source_round", "gapfill_run"]
    present = set(pd.read_csv(input_csv, nrows=0).columns)
    df = pd.read_csv(input_csv, usecols=[c for c in wanted if c in present], dtype=str)
    for c in ("year", "last_actual_year", "gapfill_run"):  # the panel after Gap Fill has year, not last_actual_year
        if c not in df.columns:
            df[c] = None
    if hierarchy_ids is not ALL_HIERARCHIES:
        df = df[df["hierarchy_id"].isin(hierarchy_ids)].copy()
    else:
        df = df.copy()

    year_s = df["year"].fillna("").str.strip()
    lay_s = df["last_actual_year"].fillna("").str.strip()
    effective_label = year_s.where(year_s != "", lay_s)  # year if present, else last_actual_year
    df["effective_year"] = effective_label.map(_parsed_year)

    df["value_num"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["effective_year", "value_num"])
    df["effective_year"] = df["effective_year"].astype(int)

    df["country_norm"] = df["country"].map(lambda c: normalize_country(str(c).strip()))
    df["country_key"] = df["country_norm"].str.casefold()
    # canonical display label per casefold group: the most common normalized spelling seen for it
    label_by_key = (
        df.groupby("country_key")["country_norm"]
        .agg(lambda s: s.value_counts().idxmax())
    )
    df["country_label"] = df["country_key"].map(label_by_key)
    return df


# ------------------------------------------------------------------ settings
OFFSETS = (2, 3, 4)  # report year = gap year + 2, then + 3, then + 4. Stop after that.
ELIGIBLE = {"actual", "historical"}
NOT_ACTUAL = {"preliminary", "estimate", "projection"}
ROLES = [
    "debt_level", "change_in_debt", "identified_flows", "primary_balance",
    "automatic_debt_dynamics", "other_identified_flows", "residual",
]
PANEL_ROLES = ROLES[1:]  # same six categories as the Step 1 flattening
RESOLVED = {"resolved", "resolved_with_warning"}
STOP_STATUSES = {"api_error", "not_run"}  # do not fall through to the next report
IDENTITY_TOLERANCE = 0.25

REASON_TO_STATUS = {
    "year_not_in_table": "year_not_in_table",
    "year_only_in_merged_range": "merged_range_only",
    "column_is_preliminary": "rejected_not_actual",
    "column_is_estimate": "rejected_not_actual",
    "column_is_projection": "rejected_not_actual",
    "status_unclear": "rejected_not_actual",
    "values_unreadable": "values_unreadable",
}

_STATUS_PATTERNS = {
    "preliminary": [r"\bprel\b", r"\bprel\.", r"\bpreliminary\b", r"\bprovisional\b"],
    "estimate": [r"\best\b", r"\best\.", r"\bestimate\b", r"\bestimated\b"],
    "projection": [
        r"\bproj\b", r"\bproj\.", r"\bprojection\b", r"\bprojections\b", r"\bforecast\b",
        r"\bmedium[- ]term projection\b", r"\bextended projection\b",
    ],
}


# ------------------------------------------------------------ report indexing
_FILE_RE = re.compile(r"^(?P<prefix>.*?)_(?P<date>\d{4}-\d{2}-\d{2})")


def parse_report_file(path: Path) -> Optional[Dict[str, Any]]:
    m = _FILE_RE.match(path.name)
    if not m:
        return None
    date = m.group("date")
    return {
        "pdf_file_name": path.name,
        "path": str(path),
        "country": normalize_country(m.group("prefix")),
        "date": date,
        "year": int(date[:4]),
    }


def index_by_country_year(reports: List[Dict[str, Any]]) -> Dict[Tuple[str, int], List[Dict[str, Any]]]:
    idx: Dict[Tuple[str, int], List[Dict[str, Any]]] = {}
    seen = set()
    for r in reports:
        if r["pdf_file_name"] in seen:
            continue
        seen.add(r["pdf_file_name"])
        idx.setdefault((r["country"], r["year"]), []).append(r)
    return idx


def build_candidates(
    country: str,
    gap_year: int,
    idx: Dict[Tuple[str, int], List[Dict[str, Any]]],
    skip: set,
    offsets: Tuple[int, ...] = OFFSETS,
) -> List[Dict[str, Any]]:
    """Ordered source reports for one gap year: T+2 (latest first), then T+3, then T+4."""
    out: List[Dict[str, Any]] = []
    for off in offsets:
        reps = sorted(
            idx.get((country, gap_year + off), []),
            key=lambda r: (r["date"], r["pdf_file_name"]),
            reverse=True,
        )
        for r in reps:
            if r["pdf_file_name"] in skip:
                continue
            out.append({**r, "offset": off})
    return out


def build_candidate_map_rows(
    gap_items: List[Dict[str, Any]],
    idx: Dict[Tuple[str, int], List[Dict[str, Any]]],
    skip: set,
    offsets: Tuple[int, ...] = OFFSETS,
) -> List[Dict[str, Any]]:
    """
    One row per (gap year, candidate rank): the exact ordered candidate list build_candidates() would
    try for that gap year, as a persistable table (Step 2's "map of gap year -> report", written before
    any API call). A gap year with no candidate at all gets one row with rank=None so it still shows up.
    """
    rows: List[Dict[str, Any]] = []
    for g in gap_items:
        country, gap_year = g["country"], int(g["gap_year"])
        cands = build_candidates(country, gap_year, idx, skip, offsets=offsets)
        if not cands:
            rows.append({
                "gap_id": g.get("gap_id"), "country": country, "gap_year": gap_year,
                "rank": None, "candidate_report": None, "offset_years": None, "publication_date": None,
            })
            continue
        for rank, c in enumerate(cands, start=1):
            rows.append({
                "gap_id": g.get("gap_id"), "country": country, "gap_year": gap_year,
                "rank": rank, "candidate_report": c["pdf_file_name"], "offset_years": c["offset"],
                "publication_date": c["date"],
            })
    return rows


# ------------------------------------------------------- selected PDF lookup
# A selected PDF is named "<report stem><any suffix>.pdf". The report stem is "<country>_<YYYY-MM-DD>",
# optionally followed by a Country Report number ("_CR2019-283"). Whatever comes after (_pages_5_8,
# _page_6_table_crop_fallback, or anything else) is only used to guess how the PDF was made.
_STEM_RE = re.compile(r"^(?P<stem>.+?_\d{4}-\d{2}-\d{2}(?:_CR\d{4}-\d+)?)(?P<suffix>_.*)?\.pdf$", re.IGNORECASE)
# Best fidelity first (used only when there is no timing.json to say which file was sent).
_METHOD_ORDER = [
    "selected_pdf_direct", "selected_pdf_image_compressed",
    "pymupdf_pillow_table_crop_fallback", "pymupdf_pillow_visual_fallback",
]


def parse_selected_name(name: str):
    """(report stem, method) for a selected-PDF file name, else None if it has no <country>_<date> part."""
    m = _STEM_RE.match(name)
    if not m:
        return None
    suffix = (m.group("suffix") or "").lower()
    if "crop" in suffix:
        method = "pymupdf_pillow_table_crop_fallback"
    elif "vision" in suffix or "visual" in suffix:
        method = "pymupdf_pillow_visual_fallback"
    elif "compress" in suffix:
        method = "selected_pdf_image_compressed"
    else:
        method = "selected_pdf_direct"
    return m.group("stem"), method


_ROUND_RUN_RE = re.compile(r"^round(\d+)_(\d{4,8})_run(\d+)$")


def discover_selected_pdf_dirs(output_dir: Path) -> List[Path]:
    """
    One selected_pdf_pages source per batch folder directly under output_dir (e.g. output/2016-2020/),
    in either of the two layouts different people's machines have produced:
      - output/<batch>/selected_pdf_pages/ directly -- a simpler layout some colleagues used, with no
        round/run subfolders.
      - output/<batch>/round{1,2}_<YYYYMMDD>_run{1,2,3}/selected_pdf_pages/ -- the two-round/three-run
        layout. The DSA table's position in a given PDF does not change between rounds or runs, so
        round 1's first run is as good a page-location source as any; it is picked consistently (over
        round 2 or a later run) so the result does not depend on whichever run happened to finish last
        on a given machine. If several round1_*_run1 folders exist (reruns on different dates), the most
        recent one wins; if round1_run1 itself is missing for a batch, the lowest available (round, run)
        pair is used instead (most recent stamp among those).
    A batch folder with neither layout is skipped (contributes nothing -- not an error).
    """
    dirs: List[Path] = []
    root = Path(output_dir)
    if not root.is_dir():
        return dirs
    for batch_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        direct = batch_dir / "selected_pdf_pages"
        if direct.is_dir():
            dirs.append(direct)
            continue
        candidates = []
        for d in batch_dir.iterdir():
            m = d.is_dir() and _ROUND_RUN_RE.match(d.name)
            if m and (d / "selected_pdf_pages").is_dir():
                round_no, stamp, run_no = int(m.group(1)), m.group(2), int(m.group(3))
                candidates.append((round_no, run_no, -int(stamp), d))
        if candidates:
            best = min(candidates)  # lowest round, then lowest run, then most recent stamp (negated)
            dirs.append(best[3] / "selected_pdf_pages")
    return dirs


def index_selected_pdfs(dirs: List[Path]) -> Dict[str, List[Dict[str, Any]]]:
    """stem -> selected PDFs found in `dirs` (each with its folder rank and method rank)."""
    idx: Dict[str, List[Dict[str, Any]]] = {}
    for dir_rank, d in enumerate(dirs):
        if not d.exists():
            print(f"  WARNING: selected-PDF folder not found: {d}")
            continue
        ignored = []
        for p in sorted(d.glob("*.pdf")):
            parsed = parse_selected_name(p.name)
            if parsed:
                stem, method = parsed
                idx.setdefault(stem, []).append(
                    {"path": p, "method": method, "dir": d, "dir_rank": dir_rank,
                     "method_rank": _METHOD_ORDER.index(method)}
                )
            else:
                ignored.append(p.name)
        if ignored:
            print(f"  WARNING: {len(ignored)} PDF(s) in {d} have no <country>_<YYYY-MM-DD> in the name and are ignored, e.g. {ignored[:3]}")
    return idx


def reports_from_selected(idx: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """One report record (country, date, year from the file name) per report that has a selected PDF."""
    reports = []
    for stem in sorted(idx):
        rec = parse_report_file(Path(stem + ".pdf"))
        if rec:
            reports.append(rec)
    return reports


def list_staff_reports(root_dir: Path) -> List[Dict[str, Any]]:
    """
    Every real staff-report PDF under root_dir -- the ORIGINAL PDFs, laid out one subfolder per batch
    (e.g. staff_reports/pdf staff reports/2016-2020/<Country>_<date>.pdf), not the selected/cropped
    subsets Step 1 produces. This is the candidate universe: it does not depend on Step 1 ever having
    successfully located a table in a report in any particular run, and it is batch-agnostic (a T+2/T+3/T+4
    candidate can come from any batch folder under root_dir, found by build_candidates() the same way
    regardless of which subfolder it is actually in).
    """
    reports = []
    seen = set()
    for pdf_path in sorted(Path(root_dir).rglob("*.pdf")):
        if pdf_path.name in seen:
            continue
        seen.add(pdf_path.name)
        rec = parse_report_file(pdf_path)
        if rec:
            reports.append(rec)
    return reports


# ---------------------------------------------------------------- validation
def classify_header_text(value: Any) -> str:
    text = re.sub(r"\s+", " ", str(value or "")).strip().lower()
    for status, patterns in _STATUS_PATTERNS.items():
        if any(re.search(p, text, flags=re.I) for p in patterns):
            return status
    if re.search(r"\bactual\b|\boutturn\b|\bfinal\b", text):
        return "actual"
    if re.search(r"\bhistorical\b|\bhistory\b", text):
        return "historical"
    return "unknown"


def to_float(x: Any) -> Optional[float]:
    if x is None:
        return None
    s = str(x).strip().replace(",", "").replace("−", "-").replace("–", "-")
    try:
        return float(s)
    except ValueError:
        return None


def role_value(decomp: Optional[Dict[str, Any]], role: str) -> Optional[float]:
    node = (decomp or {}).get(role)
    return to_float(node.get("value")) if isinstance(node, dict) else None


def _audit_single_year_columns(source: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    audit = (source or {}).get("column_header_audit") or {}
    cols = audit.get("columns") if isinstance(audit, dict) else None
    out = []
    for c in cols or []:
        if not isinstance(c, dict):
            continue
        kind, y0, _y1, _ = parse_year_label(c.get("year_label"))
        out.append({
            "kind": kind, "year": y0,
            "label": c.get("year_label"),
            "status": str(c.get("status") or "unknown").strip().lower(),
        })
    return out


def identity_warnings(decomp: Optional[Dict[str, Any]]) -> List[str]:
    w = []
    chg, idf, res = (role_value(decomp, r) for r in ("change_in_debt", "identified_flows", "residual"))
    if None not in (chg, idf, res) and abs(chg - (idf + res)) > IDENTITY_TOLERANCE:
        w.append(f"identity change_in_debt = identified_flows + residual fails: {chg} vs {round(idf + res, 3)}")
    pb, ad, oth = (role_value(decomp, r) for r in ("primary_balance", "automatic_debt_dynamics", "other_identified_flows"))
    if None not in (idf, pb, ad, oth) and abs(idf - (pb + ad + oth)) > 1.5 * IDENTITY_TOLERANCE:
        w.append(f"identity identified_flows = primary + automatic + other fails: {idf} vs {round(pb + ad + oth, 3)}")
    return w


def validate_target(
    target: Dict[str, Any], source: Optional[Dict[str, Any]]
) -> Tuple[str, List[Tuple[str, str]], List[str]]:
    """
    Check one model answer for one target year.

    Returns (status, errors, warnings); errors is a list of (code, message).
    status is 'resolved' when there are no errors. 'needs_independent_audit' is
    returned only when the sole problem is that the model's own column audit is
    missing or disagrees; every other problem is a hard rejection, because the
    panel must never receive a preliminary, estimate or projection value.
    """
    year = target.get("target_year")
    if target.get("extractable") is not True:
        reason = target.get("not_extractable_reason")
        return REASON_TO_STATUS.get(reason, "not_extracted"), [], []

    errors: List[Tuple[str, str]] = []
    warnings: List[str] = []

    status = str(target.get("column_status") or "").strip().lower()
    if status not in ELIGIBLE:
        errors.append(("status", f"column_status is '{status or 'missing'}', not actual/historical"))

    kind, y0, _y1, _ = parse_year_label(target.get("matched_year_label"))
    if kind != "single" or y0 != year:
        errors.append(("label", f"matched_year_label '{target.get('matched_year_label')}' is not target year {year}"))

    header_text = " ".join(
        str(target.get(k) or "") for k in ("column_header_verbatim", "matched_year_label")
    )
    explicit = classify_header_text(header_text)
    if explicit in NOT_ACTUAL:
        errors.append(("header_text", f"header text is explicitly {explicit}: {header_text.strip()!r}"))

    cols = _audit_single_year_columns(source)
    matching = [c for c in cols if c["kind"] == "single" and c["year"] == year]
    if len(matching) != 1:
        errors.append(("audit_missing", f"column audit lists {len(matching)} single-year columns for {year}"))
    else:
        audit_status = matching[0]["status"]
        if audit_status not in ELIGIBLE:
            errors.append(("audit_status", f"column audit says {year} is '{audit_status}'"))
        elif status in ELIGIBLE and audit_status != status:
            warnings.append(f"column_status '{status}' differs from audit status '{audit_status}' (both eligible)")
    later_not_actual = [
        c for c in cols if c["kind"] == "single" and c["year"] is not None and c["year"] < year and c["status"] in NOT_ACTUAL
    ]
    if later_not_actual:
        errors.append((
            "monotonic",
            f"year {year} is called actual but an earlier column ({later_not_actual[0]['label']}) is {later_not_actual[0]['status']}",
        ))

    decomp = target.get("decomposition")
    if not isinstance(decomp, dict) or all(role_value(decomp, r) is None for r in PANEL_ROLES):
        errors.append(("no_values", "no numeric value found in any of the six decomposition roles"))
    else:
        warnings.extend(identity_warnings(decomp))

    if not errors:
        return "resolved", [], warnings
    if all(code in {"audit_missing", "audit_status"} for code, _ in errors) and status in ELIGIBLE:
        return "needs_independent_audit", errors, warnings
    return "rejected_not_actual", errors, warnings


def audit_confirms(audit_result: Dict[str, Any], year: int) -> Tuple[bool, str]:
    """Independent header audit: is `year` a single, actual/historical column?"""
    cols = _audit_single_year_columns({"column_header_audit": (audit_result or {}).get("column_header_audit")})
    matching = [c for c in cols if c["kind"] == "single" and c["year"] == year]
    if len(matching) != 1:
        return False, f"independent audit lists {len(matching)} single-year columns for {year}"
    status = matching[0]["status"]
    if status not in ELIGIBLE:
        return False, f"independent audit says {year} is '{status}'"
    if any(c["kind"] == "single" and c["year"] is not None and c["year"] < year and c["status"] in NOT_ACTUAL for c in cols):
        return False, "independent audit shows an earlier year that is estimate/projection"
    return True, f"independent audit confirms {year} as {status}"


# ------------------------------------------------------------------- cascade
def _json_safe(obj: Any) -> Any:
    """Recursively convert pandas/numpy scalars (and NaN) to plain JSON-able Python values."""
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float) and pd.isna(obj):
        return None
    if hasattr(obj, "item"):  # numpy scalar (int64, float64, bool_, ...)
        return obj.item()
    return obj


def replace_retry(tmp: Path, path: Path, tries: int = 20) -> None:
    """tmp.replace(path), tried again for up to ~20 s on Windows "Access is denied" / "used by another
    process": OneDrive syncing the file, or another program (the web app showing progress, Excel) reading
    it at that moment, briefly blocks replacing it."""
    for i in range(tries):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(min(0.05 * 2 ** i, 2.0))


def save_checkpoint(state: List[Dict[str, Any]], path: Path) -> None:
    """Persist run_cascade()'s current state so a later run can resume from it (see load_checkpoint)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(_json_safe(state), ensure_ascii=False, indent=2), encoding="utf-8")
    replace_retry(tmp, path)  # atomic on both POSIX and Windows -- never leaves a half-written checkpoint


def load_checkpoint(path: Path) -> List[Dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else []


def run_cascade(
    gap_items: List[Dict[str, Any]],
    candidates_fn: Callable[[str, int], List[Dict[str, Any]]],
    process_fn: Callable[[Dict[str, Any], List[int]], Dict[int, Dict[str, Any]]],
    max_workers: int = 4,
    log: Callable[[str], None] = print,
    on_progress: Optional[Callable[[List[Dict[str, Any]]], None]] = None,
) -> List[Dict[str, Any]]:
    """
    Try each gap year's candidate reports in order until one gives an
    actual/historical value. One call per report per wave, covering every gap
    year of that country that is pointed at that report in this wave.

    on_progress(state), when given, is called after every wave with the current state of every gap
    year passed in (resolved, still pending, or exhausted so far) -- the caller's hook for checkpointing
    an in-progress run so a crash, sleep/wake stall, or a killed console loses at most one wave's worth
    of work, not the whole run.

    Every gap year logs a running "[done/total] country year: final_status" line the moment it reaches
    a final status (processing happens per-wave, many gap years at once, so this counts completions as
    they land rather than claiming a single in-progress item -- there is no one "current" item to name).
    """
    state = []
    for g in gap_items:
        cands = candidates_fn(g["country"], int(g["gap_year"]))
        state.append({
            **g, "gap_year": int(g["gap_year"]), "cands": cands, "next": 0,
            "attempts": [], "final_status": None, "resolved": None, "stopped": None,
        })
    total = len(state)

    def _log_done(st: Dict[str, Any]) -> None:
        done = sum(1 for s in state if s["final_status"] is not None)
        log(f"  [{done}/{total}] {st['country']} {st['gap_year']}: {st['final_status']}")

    wave_no = 0
    while True:
        wave: Dict[str, Tuple[Dict[str, Any], List[Dict[str, Any]]]] = {}
        for st in state:
            if st["final_status"] is not None:
                continue
            if st["next"] >= len(st["cands"]):
                st["final_status"] = "unresolved" if st["cands"] else "unresolved_no_candidate_reports"
                _log_done(st)
                continue
            rep = st["cands"][st["next"]]
            wave.setdefault(rep["pdf_file_name"], (rep, []))[1].append(st)
        if not wave:
            break
        wave_no += 1
        log(f"Wave {wave_no}: {len(wave)} report(s) for {sum(len(v[1]) for v in wave.values())} gap year(s)")

        jobs = {name: (rep, sorted({s["gap_year"] for s in sts})) for name, (rep, sts) in wave.items()}

        def _run(item):
            name, (rep, years) = item
            try:
                return name, process_fn(rep, years)
            except Exception as exc:  # never lose the whole wave to one report
                return name, {y: {"status": "api_error", "errors": [str(exc)], "warnings": []} for y in years}

        if max_workers > 1 and len(jobs) > 1:
            with ThreadPoolExecutor(max_workers=max_workers) as ex:
                results = dict(ex.map(_run, jobs.items()))
        else:
            results = dict(_run(i) for i in jobs.items())

        for name, (rep, sts) in wave.items():
            res = results[name]
            for st in sts:
                out = res.get(st["gap_year"]) or {"status": "not_run", "errors": [], "warnings": []}
                st["attempts"].append({
                    "attempt_no": len(st["attempts"]) + 1,
                    "report": name,
                    "offset": rep["offset"],
                    "status": out["status"],
                    "errors": "; ".join(out.get("errors", [])),
                    "warnings": "; ".join(out.get("warnings", [])),
                })
                if out["status"] in RESOLVED:
                    st["final_status"] = out["status"]
                    st["resolved"] = {"report": name, "offset": rep["offset"], "outcome": out}
                    _log_done(st)
                elif out["status"] in STOP_STATUSES:
                    st["final_status"] = "pending_" + out["status"]
                    st["stopped"] = out["status"]
                    _log_done(st)
                else:
                    st["next"] += 1

        if on_progress is not None:
            on_progress(state)
    return state


# ---------------------------------------------------------------- flattening
def flatten_node(node, rows, top_category, level, parent_label, hierarchy_id):
    if not isinstance(node, dict):
        return
    rows.append({
        "top_category": top_category, "hierarchy_id": hierarchy_id, "level": level,
        "parent_label": parent_label,
        "label_verbatim": node.get("label_verbatim"), "value": node.get("value"),
    })
    children = node.get("children")
    if isinstance(children, list):
        for i, child in enumerate(children, start=1):
            flatten_node(child, rows, top_category, level + 1, node.get("label_verbatim"), f"{hierarchy_id}.{i}")


def flatten_decomposition(decomp: Optional[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for n, cat in enumerate(PANEL_ROLES, start=1):
        node = (decomp or {}).get(cat)
        if node is not None:
            flatten_node(node, rows, cat, 0, None, str(n))
    return rows


# ------------------------------------------------------------------- outputs
def write_outputs(
    state: List[Dict[str, Any]],
    targets_meta: Optional[pd.DataFrame],
    out_dir: Path,
    stamp: str,
    panel_csv: Optional[Path] = None,
) -> Dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: Dict[str, Path] = {}
    meta = {}
    if targets_meta is not None and len(targets_meta):
        meta = {(r["country"], int(r["gap_year"])): r for _, r in targets_meta.iterrows()}

    attempts, resolution, long_rows, wide_rows = [], [], [], []
    for st in state:
        for a in st["attempts"]:
            attempts.append({"gap_id": st.get("gap_id"), "country": st["country"], "gap_year": st["gap_year"], **a})
        m = meta.get((st["country"], st["gap_year"]))
        last = st["attempts"][-1] if st["attempts"] else {}
        res = st["resolved"]
        expected = None if m is None else m.get("audit_expected_source_report")
        resolution.append({
            "gap_id": st.get("gap_id"), "country": st["country"], "gap_year": st["gap_year"],
            "final_status": st["final_status"],
            "source_report": res["report"] if res else None,
            "source_offset_years": res["offset"] if res else None,
            "n_attempts": len(st["attempts"]),
            "candidate_reports": "; ".join(c["pdf_file_name"] for c in st["cands"]),
            "last_failure_status": None if res else last.get("status"),
            "last_failure_detail": None if res else last.get("errors"),
            "warnings": res["outcome"].get("warnings") and "; ".join(res["outcome"]["warnings"]) if res else None,
            "audit_fill_status": None if m is None else m.get("audit_fill_status"),
            "audit_expected_source_report": expected,
            "source_matches_audit_expectation": (None if not (res and isinstance(expected, str)) else res["report"] == expected),
        })
        if res:
            out = res["outcome"]
            decomp = out.get("decomposition")
            meta_src = out.get("meta", {})
            pdf_file_name = res["report"]
            json_file = Path(pdf_file_name).stem + "_dsa.json"
            for r in flatten_decomposition(decomp):
                long_rows.append({
                    "json_file": json_file, "pdf_file_name": pdf_file_name,
                    "country": st["country"], "year": st["gap_year"],
                    "table_found": "TRUE", "source_category": "Gap Fill",
                    **r,
                })
            wide_rows.append({
                "country": st["country"], "year": st["gap_year"], "gap_id": st.get("gap_id"),
                "source_report": res["report"], "source_offset_years": res["offset"],
                "resolution_status": st["final_status"],
                "column_status": out.get("column_status"),
                "column_header_verbatim": out.get("column_header_verbatim"),
                "framework": meta_src.get("framework"), "units_verbatim": meta_src.get("units_verbatim"),
                "table_number": meta_src.get("table_number"), "page_pdf": meta_src.get("page_pdf"),
                "confidence": meta_src.get("confidence"),
                "warnings": "; ".join(out.get("warnings", [])),
                **{c: role_value(decomp, c) for c in PANEL_ROLES},
            })

    def save(name, rows):
        p = out_dir / f"{name}_{stamp}.csv"
        pd.DataFrame(rows).to_csv(p, index=False, encoding="utf-8-sig")
        paths[name] = p

    save("gapfill_attempts", attempts)
    save("gapfill_resolution", resolution)
    save("gapfill_values_long", long_rows)
    save("gapfill_values_wide", wide_rows)

    # The same values in the panel database layout (final_schema.FINAL_COLUMNS: the 43 columns of a Round
    # 1/2 compiled CSV + source_round + gapfill_run), ready to append. One row per line item, like 1b:
    # last_actual_year = the gap year; the report facts, table, page and column-header audit come from the
    # gap-fill call (answers saved before 0.6.0 lack some of them; the app fills the report facts it can
    # from the panel when it writes the gap-filled file).
    from final_schema import PANEL_COLUMNS, to_final, to_panel  # same folder
    final_rows = []
    for st in state:
        res = st["resolved"]
        if not res:
            continue
        out = res["outcome"]
        m = out.get("meta", {}) or {}
        audit = m.get("column_header_audit")
        page = m.get("page_pdf")
        report = {
            "json_file": Path(res["report"]).stem + "_dsa.json", "pdf_file_name": res["report"], "country": st["country"],
            "publication_date": m.get("publication_date"), "consultation_type": m.get("consultation_type"),
            "table_found": "True", "framework": m.get("framework"), "table_number": m.get("table_number"),
            "table_title": m.get("table_title"), "page_pdf": None if page is None else str(page).removesuffix(".0"),
            "page_printed": m.get("page_printed"), "last_actual_year": str(st["gap_year"]),
            "actual_column_label": out.get("matched_year_label") or out.get("column_header_verbatim") or str(st["gap_year"]),
            "actual_column_status": out.get("column_status"), "actual_column_header_verbatim": out.get("column_header_verbatim"),
            "actual_column_validation_status": st["final_status"],
            "actual_column_validation_issues": json.dumps(out.get("warnings") or [], ensure_ascii=False),
            "manual_review_required": "No",
            "column_header_audit_json": json.dumps(audit, ensure_ascii=False) if audit else None,
            "confidence": m.get("confidence"), "extraction_method": m.get("extraction_method"),
            "extraction_notes": out.get("notes"),
        }
        for r in flatten_decomposition(out.get("decomposition")):
            final_rows.append({**report, **r})
    # written with "year" (the gap year) in place of last_actual_year: final_schema.PANEL_COLUMNS
    final = to_panel(to_final(pd.DataFrame(final_rows), "gapfill", gapfill_run=stamp)) if final_rows else pd.DataFrame(columns=PANEL_COLUMNS)
    final["update_origin"] = "new"  # a gap year read in this run
    p_final = out_dir / f"gapfill_rows_final_{stamp}.csv"
    final.to_csv(p_final, index=False, encoding="utf-8-sig")
    paths["gapfill_rows_final"] = p_final

    if panel_csv is not None and Path(panel_csv).exists() and wide_rows:
        panel = pd.read_csv(panel_csv)
        wide = pd.DataFrame(wide_rows).set_index(["country", "year"])
        for idx, row in panel.iterrows():
            key = (row["country"], row["year"])
            if row["status"] == "GAP" and key in wide.index:
                w = wide.loc[key]
                panel.loc[idx, "status"] = "FILLED"
                panel.loc[idx, "source_report"] = w["source_report"]
                for c in PANEL_ROLES:
                    panel.loc[idx, c] = w[c]
        p = out_dir / f"panel_structure_filled_{stamp}.csv"
        panel.to_csv(p, index=False, encoding="utf-8-sig")
        paths["panel_structure_filled"] = p
    return paths
