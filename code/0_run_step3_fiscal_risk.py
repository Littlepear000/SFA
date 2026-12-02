"""
Step 3 controller: fiscal-risk extraction (independent of Step 1, the DSA table extraction).

Runs the package in code/step3_fiscal_risk_extraction/ (the colleague's code, unchanged) N_RUNS times on
the same TXT staff reports, with the same prompt, model and settings. The runs are independent extractions
of the same reports, compared and adjudicated later; only the run folder differs between them.

    code/step3_fiscal_risk_extraction/
        run_fiscal_risk_batch_prompt6_parallel_AS.py   the runner (main(): select the reports, call the API,
                                                       validate, write one JSON per report)
        api/  processing/  config/config.py            its helpers and its settings (model, retries, workers)
        README_REUSABLE_FISCAL_RISK_EXTRACTION.txt     the package's own instructions
    prompt/step3_fiscal_risk_prompt6_1_revised.txt     the prompt (Prompt 6.1)
    .env                                               the project's .env; Step 3 reads TENANT_ID, CLIENT_ID,
                                                       API_KEY and BASE_URL from it, like Step 1 (see .env.example)

Which reports: every TXT file under TXT_DIR (sub-folders too) named <Country>_<YYYY-MM-DD>.txt whose
publication year (the YYYY of the file name, 19xx or 20xx) is in START_YEAR..END_YEAR -- any range, not tied
to the five-year batches of Step 1.

Output, one folder per run (the runner writes <Country>_<YYYY-MM-DD>.json per report):

    output/step3_fiscal_risk/<START_YEAR>-<END_YEAR>/fiscal_risk_<RUN_DATE>_run<N>/
        <Country>_<YYYY-MM-DD>.json     one extraction per report
        run_settings.json               what this controller ran with (years, prompt, model, dates)
        data/debug/                     only when the model returned invalid JSON (the runner's debug files)

All settings are in the CONFIG section below. The package's own config/config.py points to the same
project folders, so the runner also works on its own; this controller sets the values for every run.

Nothing is started if one of the run folders already holds extractions (a folder with only run_settings.json,
left by a run that stopped before its first report, is reused): the runner has no "skip existing" mode and
would call the API again for every report and overwrite its JSON. To carry on after a failed run, keep its
folder, set FIRST_RUN_NO to the next number (and N_RUNS to the number left), or start a new RUN_DATE.
After each run the controller checks that every selected report has its JSON; if not, it stops before
the next run (STOP_IF_INCOMPLETE), as the package's README asks (check Run 1 before starting Run 2).
"""
import importlib.util
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

# =============================================================== CONFIG
BASE_DIR = Path(r"C:\Users\xli7\OneDrive - International Monetary Fund (PRD)\Shelley_My Projects\SFA")

START_YEAR = 2023      # publication years of the reports to run, inclusive (any range, e.g. 2008 - 2012)
END_YEAR = 2023
RUN_DATE = datetime.now().strftime("%Y%m%d")  # or set by hand, e.g. "20261202"; goes into the run folder names
N_RUNS = 2             # how many independent runs
FIRST_RUN_NO = 1       # number of the first run (folders are named run1, run2, ...)
STOP_IF_INCOMPLETE = True  # stop before the next run when a run left reports without a JSON

TXT_DIR = BASE_DIR / "staff_reports" / "text staff reports 1999-2026_new"   # the TXT staff reports
PROMPT_FILE = BASE_DIR / "prompt" / "step3_fiscal_risk_prompt6_1_revised.txt"
ENV_FILE = BASE_DIR / ".env"
OUTPUT_DIR = BASE_DIR / "output" / "step3_fiscal_risk"

# None = the package's own setting in config/config.py (MODEL = "gpt-6-luna", MAX_WORKERS = 1); a MODEL
# line in .env replaces the model, as in the package.
MODEL = None
MAX_WORKERS = None
# ==============================================================================

PACKAGE = "step3_fiscal_risk_extraction"
RUNNER = "run_fiscal_risk_batch_prompt6_parallel_AS.py"

# ================================================================= RUN
try:
    HERE = Path(__file__).resolve().parent
except NameError:  # run from an IPython / PyCharm console: look for the code folder
    HERE = next((c for c in (Path.cwd(), Path.cwd() / "code", BASE_DIR / "code") if (c / PACKAGE / RUNNER).exists()),
                BASE_DIR / "code")
PKG_DIR = HERE / PACKAGE

if START_YEAR > END_YEAR:
    raise SystemExit(f"START_YEAR ({START_YEAR}) is after END_YEAR ({END_YEAR}).")
if not TXT_DIR.is_dir():  # the folder name may be spelled a little differently (e.g. 1999~2026)
    hits = [d for d in (BASE_DIR / "staff_reports").glob("*")
            if d.is_dir() and re.fullmatch(r"text staff reports 1999[\W_]2026[\W_]?new", d.name.casefold())]
    if len(hits) != 1:
        raise SystemExit(f"TXT folder not found: {TXT_DIR}")
    TXT_DIR = hits[0]
for f in (PROMPT_FILE, ENV_FILE, PKG_DIR / RUNNER):
    if not f.is_file():
        raise SystemExit(f"Not found: {f}")

years = f"{START_YEAR}-{END_YEAR}"
run_dirs = {n: OUTPUT_DIR / years / f"fiscal_risk_{RUN_DATE}_run{n}" for n in range(FIRST_RUN_NO, FIRST_RUN_NO + N_RUNS)}
# The package's API login (api/azure_auth.py) needs these four in .env; check them before any folder is made
_env = {}
for _line in ENV_FILE.read_text(encoding="utf-8-sig").splitlines():
    if "=" in _line and not _line.lstrip().startswith("#"):
        _k, _v = _line.split("=", 1)
        _env[_k.strip()] = _v.strip().strip('"').strip("'")
_missing = [k for k in ("API_KEY", "CLIENT_ID", "BASE_URL", "TENANT_ID") if not _env.get(k)]
if _missing:
    raise SystemExit(f"Nothing was started. Missing in {ENV_FILE}: {', '.join(_missing)}")

# A run folder counts as existing once it holds an extraction (a run that stopped before its first report,
# e.g. at the API login, holds only run_settings.json and is reused)
def _has_results(d: Path) -> bool:
    return d.exists() and any(p.name != "run_settings.json" for p in d.glob("*.json"))


existing = [d for d in run_dirs.values() if _has_results(d)]
if existing:
    raise SystemExit("Nothing was started. These folders already exist:\n  " + "\n  ".join(map(str, existing)))

# The package imports its settings as `from config.config import ...` (and `api.`, `processing.`), so its
# own folder goes first on the import path, and its settings are set here before the runner reads them.
sys.path.insert(0, str(PKG_DIR))
import config.config as cfg  # noqa: E402  (code/step3_fiscal_risk_extraction/config/config.py)

cfg.REPORT_FOLDER = TXT_DIR
cfg.OUTPUT_FOLDER = OUTPUT_DIR
cfg.PROMPT_FILE = PROMPT_FILE
cfg.ENV_FILE = ENV_FILE
if MODEL:
    cfg.MODEL = MODEL
if MAX_WORKERS:
    cfg.MAX_WORKERS = MAX_WORKERS

start_dir = Path.cwd()
for run_no, run_dir in run_dirs.items():
    print(f"\n{'#' * 78}\n# Step 3 run {run_no} of {FIRST_RUN_NO + N_RUNS - 1}: {run_dir}\n{'#' * 78}", flush=True)
    # a fresh copy of the runner for every run, with this run's settings (its RUN SETTINGS block)
    spec = importlib.util.spec_from_file_location(f"step3_runner_run{run_no}", PKG_DIR / RUNNER)
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    runner.START_YEAR, runner.END_YEAR = START_YEAR, END_YEAR
    runner.OUTPUT_SUBFOLDER = Path(years) / run_dir.name
    run_dir.mkdir(parents=True, exist_ok=True)
    selected = runner.get_reports_to_process()
    (run_dir / "run_settings.json").write_text(json.dumps({
        "run": run_no, "run_date": RUN_DATE, "started": datetime.now().isoformat(timespec="seconds"),
        "start_year": START_YEAR, "end_year": END_YEAR, "reports_selected": len(selected),
        "txt_dir": str(TXT_DIR), "prompt_file": str(PROMPT_FILE), "model_setting": cfg.MODEL,
        "max_workers": cfg.MAX_WORKERS, "runner": str(PKG_DIR / RUNNER)}, indent=2), encoding="utf-8")
    os.chdir(run_dir)  # the API client writes its debug files to ./data/debug: keep them with the run
    try:
        runner.main()
    finally:
        os.chdir(start_dir)
    missing = [p.name for p in selected if not (run_dir / f"{p.stem}.json").is_file()]
    print(f"\nRun {run_no} finished: {len(selected) - len(missing)} of {len(selected)} reports have a JSON in {run_dir}",
          flush=True)
    if missing:
        print("Reports without a JSON:\n  " + "\n  ".join(missing[:50]) + ("\n  ..." if len(missing) > 50 else ""), flush=True)
        if STOP_IF_INCOMPLETE and run_no < FIRST_RUN_NO + N_RUNS - 1:
            raise SystemExit(f"Stopped before the next run: run {run_no} is incomplete (STOP_IF_INCOMPLETE).")

print("\nAll Step 3 runs finished:\n  " + "\n  ".join(map(str, run_dirs.values())))
