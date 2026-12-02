REUSABLE FISCAL-RISK EXTRACTION PACKAGE
COLLEAGUE INSTRUCTIONS FOR TWO INDEPENDENT RUNS
================================================

PURPOSE
-------
This package runs the fiscal-risk extraction prompt (Prompt 6.1) on IMF staff
report text files and saves one JSON extraction per report.

Please use the SAME package, prompt, model, and report set for two independent
runs. The only difference between Run 1 and Run 2 should be the output folder
name.

The two runs will later be compared and adjudicated separately. Do not compare,
edit, reconcile, or copy results between the two runs.


============================================================
1. WHAT IS IN THE PACKAGE
============================================================

Main runner:

    run_fiscal_risk_batch_prompt6_parallel_AS.py

Prompt:

    fiscal_risk_prompt6_1_revised.txt

Configuration:

    config\config.py

Supporting code:

    api\
    processing\
    config\

Authentication file:

    .env

IMPORTANT SECURITY NOTE:
Do not use or share another person's populated .env file. Each user should use
their own approved API credentials/settings. If you received a package with an
existing populated .env, delete/replace it before running.

The required .env entries are:

    TENANT_ID=
    CLIENT_ID=
    API_KEY=
    API_URL=

The package may also contain BASE_URL, but the current extraction code uses
API_URL. Do not send API keys or populated .env files back by email or Teams.


============================================================
2. PYTHON REQUIREMENTS
============================================================

The package uses standard Python plus these external packages:

    requests
    msal
    python-dotenv

If they are not already installed, run:

    py -m pip install --user requests msal python-dotenv

Run all commands from the ROOT of the unzipped package, i.e. the folder that
contains:

    run_fiscal_risk_batch_prompt6_parallel_AS.py


============================================================
3. WHERE TO UNZIP THE PACKAGE
============================================================

You may unzip the package to a normal working folder where you have write
access, for example:

    Q:\...\YourName\fiscal_risk_extraction_prompt6_1

or a local folder such as:

    C:\Users\<your username>\Documents\fiscal_risk_extraction_prompt6_1

Do not run directly from inside the ZIP file.

The code automatically identifies the package root, so the exact location of
the package itself does not need to match the original author's location.


============================================================
4. INPUT STAFF REPORTS
============================================================

The code reads plain-text (.txt) versions of IMF staff reports.

The report folder may contain subfolders; the code searches recursively.

Expected filename format:

    Country_YYYY-MM-DD.txt

Examples:

    Albania_2021-12-09.txt
    Chad_2022-01-15.txt
    United Kingdom_2020-11-18.txt

The publication year in the filename determines whether a report is selected.

Do NOT rename report files unless necessary. The JSON output uses the same file
stem as the TXT report.

The runner checks for duplicate filename stems and stops if duplicates could
overwrite one another.


============================================================
5. EDIT config\config.py
============================================================

Open:

    config\config.py

Normally only TWO paths need to be changed.

A. REPORT_FOLDER

Set this to the folder containing the staff-report TXT files.

Example:

    REPORT_FOLDER = Path(
        r"C:\Users\<your username>\Desktop\staff reports 1999-2026"
    )

B. OUTPUT_FOLDER

Set this to the parent folder where the two extraction-run folders should be
created.

Example:

    OUTPUT_FOLDER = Path(
        r"C:\Users\<your username>\Desktop\fiscal risk outputs"
    )

Do NOT change:

    PROMPT_FILE
    MODEL
    retry settings
    API timeout
    MAX_WORKERS

unless the project lead specifically asks you to.

For reproducibility, keep:

    MODEL = "gpt-6-luna"
    MAX_WORKERS = 1


============================================================
6. CREATE YOUR .env FILE
============================================================

The .env file must be in the ROOT of the extraction package, next to the main
runner.

Required format:

    TENANT_ID=<your approved tenant ID>
    CLIENT_ID=<your approved client ID>
    API_KEY=<your approved API key>
    API_URL=<approved API URL>

Do not add quotation marks unless your local setup specifically requires them.

On the first API call, an Azure/Microsoft authentication window may open. Sign
in using your authorized account.

If authentication fails, do not modify the Python authentication code. Check
your .env values or contact the project lead/API support.


============================================================
7. SET THE YEAR RANGE FOR BOTH RUNS
============================================================

Open:

    run_fiscal_risk_batch_prompt6_parallel_AS.py

Near the top of the file find:

    START_YEAR = 2023
    END_YEAR = 2023

Change these to the assigned year range.

Example for 2020-2022:

    START_YEAR = 2020
    END_YEAR = 2022

Use EXACTLY the same START_YEAR and END_YEAR for Run 1 and Run 2.


============================================================
8. RUN 1
============================================================

In the same RUN SETTINGS section, set:

    OUTPUT_SUBFOLDER = "batch_YYYY_YYYY_prompt6_1_run1"

Example for 2020-2022:

    OUTPUT_SUBFOLDER = "batch_2020_2022_prompt6_1_run1"

Save the file.

Open PowerShell/Terminal in the package root and run:

    py run_fiscal_risk_batch_prompt6_parallel_AS.py

At startup, check the printed settings carefully:

    Input root
    Year range
    Prompt file
    Output root
    Run folder
    Max workers
    Reports selected
    API model

Confirm that:

1. the year range is correct;
2. the number of selected reports looks reasonable;
3. the first 10 filenames belong to the requested years;
4. the output folder says run1;
5. the API model is gpt-6-luna.

Then let the batch complete.


============================================================
9. CHECK RUN 1 BEFORE STARTING RUN 2
============================================================

At the end, the terminal prints a summary similar to:

    BATCH RUN COMPLETE
    Reports selected: XXX
    Successful:       XXX
    Failed:           0
    Model:            gpt-6-luna
    Output folder:    ...

A complete run should have:

    Successful = Reports selected
    Failed = 0

Also confirm that the Run 1 output folder contains one JSON for each selected
report.

Each successful report should produce:

    Country_YYYY-MM-DD.json

If any reports fail:

- keep the full terminal error message;
- note the failed filenames;
- do not manually create or edit JSONs;
- send the failed-report list/error to the project lead for rerun guidance.

IMPORTANT:
The current runner does NOT have a "skip existing valid JSON" resume mode.
Rerunning the same command into the same folder will call the API again for the
full selected report set and may overwrite existing JSONs.

Therefore, if a run is interrupted or has failures, do not casually restart it
into the same output folder. Contact the project lead or use a separate rerun
folder if instructed.


============================================================
10. RUN 2
============================================================

Run 2 must be a NEW independent extraction.

Do NOT change:

    START_YEAR
    END_YEAR
    REPORT_FOLDER
    prompt file
    model
    MAX_WORKERS
    any substantive code

Change ONLY:

    OUTPUT_SUBFOLDER

from:

    batch_YYYY_YYYY_prompt6_1_run1

to:

    batch_YYYY_YYYY_prompt6_1_run2

Example:

    OUTPUT_SUBFOLDER = "batch_2020_2022_prompt6_1_run2"

Save the script and run again:

    py run_fiscal_risk_batch_prompt6_parallel_AS.py

This second execution must make fresh API calls. Do not copy Run 1 JSONs into
Run 2.

At completion, again confirm:

    Successful = Reports selected
    Failed = 0


============================================================
11. WHAT MAKES THE TWO RUNS "INDEPENDENT"
============================================================

The two runs intentionally use:

- the same staff-report texts;
- the same Prompt 6.1;
- the same model;
- the same year range;
- the same code and settings.

They are independent because the extraction API is called again from scratch
for each report in Run 2.

Do NOT:

- show Run 1 results to the model during Run 2;
- use Run 1 output as input to Run 2;
- manually harmonize the two runs;
- delete events because they differ across runs;
- modify Prompt 6.1 between runs.

Differences between the runs are expected and are handled later by the
comparison/adjudication pipeline.


============================================================
12. EXPECTED OUTPUT FOLDERS
============================================================

For an assigned range YYYY-YYYY, the output root should contain:

    batch_YYYY_YYYY_prompt6_1_run1\
        Country1_YYYY-MM-DD.json
        Country2_YYYY-MM-DD.json
        ...

    batch_YYYY_YYYY_prompt6_1_run2\
        Country1_YYYY-MM-DD.json
        Country2_YYYY-MM-DD.json
        ...

The two folders should contain the SAME set of report filenames if both runs
completed successfully.


============================================================
13. WHAT TO SEND BACK TO THE PROJECT LEAD
============================================================

Please send:

1. the complete Run 1 output folder;
2. the complete Run 2 output folder;
3. the final terminal summary for Run 1;
4. the final terminal summary for Run 2;
5. a note listing any reports that failed or required reruns.

Preferred format:

    batch_YYYY_YYYY_prompt6_1_run1.zip
    batch_YYYY_YYYY_prompt6_1_run2.zip

Do NOT include your populated .env file or API credentials in the ZIPs.


============================================================
14. COMMON ERRORS / TROUBLESHOOTING
============================================================

A. "Input report folder does not exist"

Check REPORT_FOLDER in:

    config\config.py


B. "Prompt file does not exist"

The following file must remain in the package root:

    fiscal_risk_prompt6_1_revised.txt


C. "Missing .env entries"

The current code requires:

    API_KEY
    CLIENT_ID
    API_URL
    TENANT_ID

Check the .env file in the package root.


D. Azure/Microsoft sign-in window opens

This is expected when authentication is needed. Sign in with your authorized
account.


E. HTTP 401

The code will attempt to refresh the Azure token automatically. If it continues
to fail, verify credentials/access.


F. HTTP 429 / 500 / 502 / 503 / 504

The API client automatically retries temporary rate-limit/server errors.


G. "Model returned invalid JSON"

The code automatically makes one additional request asking the model to return
the SAME extraction as syntactically valid JSON.

If the correction also fails, diagnostic output is saved under:

    data\debug\

Send the failed filename and error to the project lead.


H. Duplicate report filename stems

The runner intentionally stops because two reports would otherwise write to the
same JSON filename. Send the duplicate filenames to the project lead.


I. Reports selected = 0

Check:

- START_YEAR / END_YEAR;
- REPORT_FOLDER;
- file naming convention Country_YYYY-MM-DD.txt.


============================================================
15. FILES YOU SHOULD NOT EDIT
============================================================

Unless explicitly instructed, do NOT edit:

    fiscal_risk_prompt6_1_revised.txt

    api\api_client.py
    api\azure_auth.py

    processing\prompt_builder.py
    processing\report_reader.py
    processing\results_validator.py
    processing\output_writer.py

    config\config0.py

The active configuration file is:

    config\config.py


============================================================
16. FINAL CHECKLIST
============================================================

Before Run 1:

[ ] Package is unzipped.
[ ] Python packages are installed.
[ ] My own .env is in the package root.
[ ] REPORT_FOLDER points to the staff-report TXT files.
[ ] OUTPUT_FOLDER points to my output location.
[ ] START_YEAR and END_YEAR are correct.
[ ] OUTPUT_SUBFOLDER ends in run1.
[ ] MODEL is gpt-6-luna.
[ ] MAX_WORKERS is 1.

After Run 1:

[ ] Successful = Reports selected.
[ ] Failed = 0.
[ ] JSON count matches selected report count.
[ ] Run 1 folder is preserved unchanged.

Before Run 2:

[ ] Year range is unchanged.
[ ] Prompt is unchanged.
[ ] Model is unchanged.
[ ] Report folder is unchanged.
[ ] Only OUTPUT_SUBFOLDER changed from run1 to run2.

After Run 2:

[ ] Successful = Reports selected.
[ ] Failed = 0.
[ ] JSON count matches selected report count.
[ ] Run 1 and Run 2 contain the same report filenames.
[ ] Both output folders are zipped.
[ ] No .env/API credentials are included in files sent back.


============================================================
17. QUICK COMMAND REFERENCE
============================================================

Install packages if needed:

    py -m pip install --user requests msal python-dotenv

Run extraction:

    py run_fiscal_risk_batch_prompt6_parallel_AS.py

Run this command once for Run 1 and once again for Run 2 after changing only
OUTPUT_SUBFOLDER.


END OF README
