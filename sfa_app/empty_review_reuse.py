"""
Empty-value review: reuse the answers saved for an earlier panel CSV on a newer one (temporary tool).

The review page keeps its answers per CSV, found by the file's content (empty_review.py, csv_<fingerprint>), so a
new panel file starts with no answers. This script copies over every earlier answer whose report-year is still
in the new file with exactly the same line items (hierarchy id, label, value): the page then shows it as done.

    python sfa_app/empty_review_reuse.py                     (from the project folder; settings below)
    python sfa_app/empty_review_reuse.py --old <answers folder> --new <new panel CSV> [--answers <shared folder>]

    --old      the earlier answers: a csv_<fingerprint> folder (with edits/ inside)
    --new      the new panel CSV, as it will be loaded on the review page
    --answers  the review page's "Answers folder" if a shared one is used; empty = this computer's
               (output/workflow/empty_review)

Nothing is overwritten: an answer that already exists for the new file is kept. A list of what was copied and
what was not (and why) is written next to the new answers: reuse_<date>_<time>.csv.
"""
from __future__ import annotations

import argparse
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

APP_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(APP_DIR))
import empty_review as ev  # noqa: E402
import workflow as wf  # noqa: E402

# ------------------------------------------------------------------ settings (or use the options above)
OLD_ANSWERS = wf.OUTPUT / "workflow" / "empty_review" / "csv_d916cc29"       # answers for panel_gapfill_20261120_1203
NEW_CSV = wf.OUTPUT / "final" / "panel_gapfill_20261217_1449.csv"
ANSWERS = ""                                                                 # "" = this computer


def main(old: Path, new_csv: Path, answers: str) -> None:
    p = ev.source(str(new_csv))
    df = ev.frame(p)
    listed = {i["key"]: i for i in ev.list_reports(str(p), answers)["items"]}
    target = ev.state_dir(p, answers) / "edits"
    target.mkdir(parents=True, exist_ok=True)
    have = ev.edits(p, answers)
    rows = []
    for f in sorted((old / "edits").glob("*.json")):
        e = wf.read_json(f)
        if not e or not e.get("key"):
            continue
        key = e["key"]
        rec = {"key": key, "status": e.get("status"), "reviewer": e.get("reviewer"), "saved_at": e.get("saved_at")}
        if key in have:
            rows.append({**rec, "result": "kept the answer already there for the new file"})
            continue
        try:
            now = ev.plain_rows(ev.report_rows(df, key))
        except wf.UserError:
            rows.append({**rec, "result": "not copied: this report-year is not in the new file"})
            continue
        if not ev.same_rows(now, e.get("original_rows") or []):
            rows.append({**rec, "result": "not copied: its line items changed in the new file (review it again)"})
            continue
        new = {**e, "source_csv": str(p), "reused_from": str(f), "reused_at": wf.now()}
        wf.write_json(ev.edit_path(p, key, answers), new)
        rows.append({**rec, "result": "copied" + ("" if key in listed else " (no empty value left in the new file)")})
    for key in sorted(set(listed) - {r["key"] for r in rows} - set(have)):
        rows.append({"key": key, "status": None, "reviewer": None, "saved_at": None,
                     "result": "new in this file: no earlier answer (to review)"})
    log = pd.DataFrame(rows)
    out = target.parent / f"reuse_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
    log.to_csv(out, index=False, encoding="utf-8-sig")
    print(f"New file: {p.name}  ({len(listed)} report-years with an empty value)")
    print(f"Answers:  {target.parent}")
    print(log["result"].value_counts().to_string())
    print(f"List: {out}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--old", default=None)
    ap.add_argument("--new", default=None)
    ap.add_argument("--answers", default=None)
    a, _ = ap.parse_known_args()
    main(Path(a.old) if a.old else OLD_ANSWERS, Path(a.new) if a.new else NEW_CSV,
         a.answers if a.answers is not None else ANSWERS)
