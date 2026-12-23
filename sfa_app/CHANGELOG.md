# Changelog

The app's version is the first heading below. Each release is tagged in git as `app-v<version>`.

## 0.11.3 — 2026-12-18

- **Changed**: Gap Fill: the confirmation of *Fill the gaps (API)* says what it does: how many gap years are already filled (skipped) and how many are read again, including those that had an API error. (The old text, "Start reading the gap years with the API?", could be read as finding the gaps again; it never did.)

## 0.11.2 — 2026-12-10

- **Changed**: Gap Fill: after *Fill the gaps (API)* (or a dry run / rebuild) the job's progress card shows right under the buttons of step 2, the button turns off while it runs, and the map refreshes every few seconds at once (before, the card was only in the "Find the gaps" box and the page changed only when the job ended).

## 0.11.1 — 2026-12-03

- **Changed**: the Empty-value review is a tab of the app again (**Empty-value review**, last in the top bar, in its own colour); the page opens inside the app. `/empty_review.html` still works on its own.

## 0.11.0 — 2026-12-03

- **Added**: Empty-value review, **working on it together**: an *Answers folder* on the page (empty = this computer; or a folder shared with colleagues, e.g. OneDrive / Teams). One CSV's answers are found by the file's content, not its name or path, so copies of the same CSV on different computers share them. *Your name* is saved with each answer and shown in the list. *My part* splits the list by the first letter of the country name at the letter that makes the two parts most even (it can be moved). *Refresh* shows what others saved. Two different answers for one report-year are flagged ("Two answers" filter), saving over someone else's answer asks first, and Export asks before using the latest of two answers. *Copy my answers from this computer* moves answers saved locally into the shared folder.
- **Added**: Empty-value review, **Drop**: leaves every row of a report-year out of the exported file (listed as `dropped` in the changes file); *Undo the answer* takes it back.

## 0.10.1 — 2026-12-03

- **Changed**: Empty-value review: a **Year** field for each report-year (required to save; filled in from the file when it has one). The export writes it to the file's year column, gives every edited report-year the same report fields as a Human Review (Round 3) row (table_found True, validation status human_review, the runs' year-selection fields blank; actual_column_label = the new year when it changed), and writes the whole file in the panel database's own layout (PANEL_COLUMNS with `year`, or FINAL_COLUMNS with `last_actual_year` before Gap Fill), with the country names of `code/countries.csv`. The export result shows the layout and any problem the layout check finds; the changes list has a `year_before` column.

## 0.10.0 — 2026-11-30

- **Added**: Round 1 / Round 2 check (1c) has a new group, **All values empty** (`all_values_empty`): the runs agree (table found, same year, same rows) but no line item has a number in any run. Before, such a report counted as fully matched and went into the panel with blank values. Now it is not ready for the panel: Round 2 reads it again (it is in "the runs disagree" list) and Human Review shows it, with its own filter. Applies to checks run from now on.
- **Changed**: Gap Fill (4a): a country-year whose report has no number at all (`table_but_no_values` in the report inventory) is a gap, not an observation, so Gap Fill looks for it in later reports.
- **Added**: **Empty-value review** (temporary tool, a page of its own: `http://127.0.0.1:8765/empty_review.html`): pick a panel CSV, go through every report-year with a value that is empty or not a number, with the PDF on the left and the line items on the right, fill them in or mark "no change needed" (saved as you go), then export a new CSV under a name and folder of your choice. It opens on the report-years where Hierarchy 5 or 6 (or a 5.x / 6.x item) is empty; other filters show the rest. Rows of a report-year you edited get `update_origin = new` and `source_round = round3`; a `…_changes.csv` lists every change. Meant for files built before this version; delete `empty_review.py` and `static/empty_review.*` once it is no longer needed.

## 0.9.0 — 2026-11-30

- **Changed**: the app's folder is now **`sfa_app/`** (was `coverage_app/`): it runs the whole pipeline, not only Coverage. Start it with `sfa_app/start.command` (Mac) or `sfa_app\start.bat` (Windows). Records, settings and outputs stay where they were.
- **Changed**: **one country-name step for the whole project.** `code/countries.csv` lists the panel's 190 countries, each with the other names it goes by (aliases). `code/core.py` (`normalize_country`, `country_key`, `unify_countries`) is the only place that turns a name into a country; Build panel and Gap Fill write the result into the panel's `country` column, and every count (Panel database, Build panel, Gap Fill, Coverage, the 5x scripts) uses it. The 20261120 panel now counts 190 countries, not 193 ("Bosnia & Herzegovina", "Democratic Republic of São Tomé and Princípe", "Yugoslav Republic of Macedonia" were counted apart). Matching also ignores accents and case, a trailing "(...)", and "St " without a dot.
- **Changed**: Gap Fill's panel always holds the countries of `countries.csv` (the 190 × the years), plus any country in the input that the list does not know.
- **Added**: names that `countries.csv` does not know are flagged on Build panel (as a problem) and on the Panel database page ("N not in countries.csv"). Fix: add the name as an alias of its country.

## 0.8.0 — 2026-11-21

- **Added**: **Gap Fill → *Export as HTML***: the gap map as one self-contained HTML file to share (opens in any browser, offline too). It has the counts, the country × year map with the same sort / filter / search and a tooltip per cell (result, source report, last failure, candidate reports), and a list of every country-year still missing, filterable and downloadable as CSV.

## 0.7.3 — 2026-11-20

- **Fixed**: On Windows, a job could stop with `PermissionError` ("Access is denied" / "used by another process") when it replaced one of its JSON files (progress, gap fill checkpoint, a report's answers) at the moment another program had it open: OneDrive syncing it, or the app reading the progress. Every such write now tries again for up to about 20 seconds; the progress file (`status.json`) never stops a job. Gap Fill's per-report answers are now written through a temporary file too. A job's progress is written at most once a second (Gap Fill logged dozens of lines a second, each one rewriting the progress file).

## 0.7.2 — 2026-11-20

- **Fixed**: Gap Fill's step 3 crashed on Windows right after "Loading the API and PDF helpers" (access violation in onnxruntime): PyMuPDF with the `pymupdf-layout` add-on loads onnxruntime on import, which crashes once pandas is loaded. Every job now loads PyMuPDF first (`runner.py`), the order Round One / Two already had.

## 0.7.1 — 2026-11-20

- **Fixed**: A job whose process dies without a Python error (a crash inside a C library, out of memory, a closed console) now says so on its card with the exit code and what it means, and the log ends with the Python stack of every thread at the moment of the crash (`faulthandler`), instead of only "The job's process ended without finishing".
- **Changed**: Gap Fill's step 3 logs "Loading the API and PDF helpers …" and "Signing in to the API …" before those steps, so a stop there shows in the log.

## 0.7.0 — 2026-11-20

- **Added**: **Human Review → *Drop this report***, next to *Skip for now*: for a report whose values cannot be used at all. Build panel then leaves out every row of it, also the rows the previous database has for it, and says how many it removed. Saving the report again with another choice undoes it. Dropped reports have their own status filter, a red mark in the list, and a column in Intermediate data.
- **Added**: **Human Review list: filter by kind of disagreement** (e.g. only *Some rows differ*), or *All except "No table in any run"*; it combines with the status filter and the search, and is remembered.

## 0.6.0 — 2026-11-18

- **Changed**: **One column layout for every source.** The panel database files (`panel_pregapfill_*`, `panel_gapfill_*`) now have the 43 columns of a Round One / Round Two run CSV (as `1b` writes them) + `source_round` + `gapfill_run` (+ `update_origin`, below) instead of 21. Round 1 and Round 2 rows keep all their columns; Round 3 (human review) rows keep the report's facts, table, page and column-header audit (`extraction_method = human_review`; the run's own year-choice fields are left blank, the reviewer's year is used); Gap Fill rows fill the report facts, table, page, page printed, column status and header, and the column-header audit (`actual_column_validation_status` = the gap's result, e.g. `resolved`), and take the report's title, date and number from the panel when the gap-fill call did not read them. See `code/final_schema.py`.
- **Changed**: **Year columns by stage.** Round 1, Round 2, Round 3 and the Pre Gap Fill file keep `last_actual_year` (the report's latest historical year). Gap Fill rows use `year` instead, and the panel database after Gap Fill (`panel_gapfill_*`) has only `year`, in the same position: a Round 1-3 row's `year` is its last actual year, a Gap Fill row's `year` is the gap year. A gap-filled panel used as the previous database of a new build is read back with `year` as `last_actual_year`. Coverage and Gap Fill read either column.
- **Added**: Column **`update_origin`** (last column) for updates: `previous` = a row taken over unchanged from the previous database (its Round 1-3 rows; its Gap Fill rows are always removed first), `new` = a row from this update (the new Round 1 / 2 / 3 results and this Gap Fill run). Build panel's *Check* shows both counts; the Panel database page can filter on it. The panel database files now have 46 columns.
- **Changed**: A merged file made before (21 columns, e.g. `final_all_batches_with_gapfill_20261028.csv`) still works as the previous database: the other columns stay blank for its rows.
- **Changed**: With the column-header audit now in the panel, Gap Fill's first step (4a) can say, for each gap, whether a later report shows that year as an actual column.

## 0.5.1 — 2026-11-18

- **Fixed**: After the computer restarts, a job that was running before is always shown as stopped or interrupted (so *Resume* is offered), even if its old process number now belongs to another program.

## 0.5.0 — 2026-11-17

- **Added**: **Resume** for Round One and Round Two. A version that stopped before it finished (*Stop*, the computer went to sleep or was shut down, the app was closed) shows how far each run got and a *▶ Resume* button, in the versions table and on the stopped job. Resume keeps the version, scripts, prompt and runs it was started with: in each run the reports that already have a result are not sent again, reports that only have an error are tried again, runs not started yet run in full; then every run is compiled and the runs compared. An unfinished comparison folder is moved aside as `<round>_check_<version>_incomplete_<time>`.
- **Changed**: `1a` and `2a` write each `*_dsa.json` through a temporary file, so a run stopped mid-write never leaves a cut-off file; both skip the reports already done when `SKIP_EXISTING` is set (the app sets it on Resume; the default stays off, so the `0_run_*.py` controllers work as before).

## 0.4.1 — 2026-11-17

- **Changed**: **Round Two** uses the new prompt `2a_dsa_prompt_20261117.txt` by default. Its script now reads landscape (rotated) pages in their displayed orientation, keeps table rows whose cells sit at slightly different heights on one line, and, when no public DSA table is found in the selected pages, tries the next candidate page range once.
- **Changed**: **Build panel**: the previous database comes from one place at a time (*The output folder*, *Another file* or *None*), and the chosen file's name is shown.

## 0.4.0 — 2026-11-16

- **Added**: **Version management**. The app's version shows at the top left of every page; click it for this changelog. Every record the app writes (coverage run records, `panel_<version>.json`, the Round One / Round Two run records) stores `app_version`, so each output says which version of the app built it.
- **Added**: **Build panel** step: the previous database (its Gap Fill rows removed) + the new Round 1 / Round 2 fully matched reports + the Round 3 reviewed reports of every batch ticked. *Check* shows what goes in; *Write* saves `panel_pregapfill_<version>.csv` to the output folder. A report already in the previous database: keep its rows, or replace them.
- **Changed**: **Gap Fill** starts from a pre-gap-fill file and takes its version. Answers saved by earlier runs are reused, so a report is not asked about the same year twice. *Write* saves `panel_gapfill_<version>.csv`.
- **Changed**: The **output folder** (Settings) holds only the two panel files per version plus `panel_<version>.json` (how it was built). **Panel database** and **Coverage** read from it.
- **Added**: **Intermediate data**: every round's results of every batch, and every panel build and gap fill run, to open or download as CSV.
- **Added**: Every *Browse…* button opens the computer's own folder or file dialog.

## 0.3.0 — 2026-11-13

- **Added**: The whole pipeline in one app (**DSA Database**): **Workflow** with Settings, Round One, Round Two, Human Review and Gap Fill, then **Panel database** and **Coverage**.
- **Added**: Round One and Round Two run the same scripts as the `0_run_*.py` controllers, in a separate process (`runner.py`), with progress, a log and *Stop*. *Review results* shows the fully matched reports and the ones with disagreement, every run side by side.
- **Added**: **Human Review**: one page per report the runs disagree on, with the selected PDF pages, the three runs' values and a *Final value* column.

## 0.2.0 — 2026-11-11

- **Changed**: Dashboard legend sits right under the chart; the plain gray part is called "Unavailable, other reasons".
- **Changed**: Wider layout on large screens (about 1.5x on an ultrawide monitor).
- **Added**: `how_it_works.html` and `browser_and_server_zh.html`: how the Generate button reaches Python, and where each part of the code is.

## 0.1.0 — 2026-11-11

- **Added**: First version of the coverage app: **Generate** (builds the country-year coverage database from the final CSV and the staff report folders, saved as a new version with its run record), **Database** (filter, pick fields, download) and **Dashboard**.
- **Added**: Dashboard: one stacked column per year for all 190 panel countries, split by source (Round 1 / Round 2 / Round 3 / Gap fill) or Unavailable, with a slicer per indicator and a T+1 … T+4 switch marking unavailable countries with no staff report in the following years.
