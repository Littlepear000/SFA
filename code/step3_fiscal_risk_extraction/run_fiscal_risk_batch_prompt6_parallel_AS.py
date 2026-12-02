from pathlib import Path
import re
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed

from api.api_client import IMFAPIClient
from processing.prompt_builder import build_prompt, load_prompt
from processing.report_reader import get_report_metadata, read_report
from processing.results_validator import validate_result
from processing.output_writer import get_output_file, write_json
from config.config import (
    REPORT_FOLDER,
    PROMPT_FILE,
    OUTPUT_FOLDER,
    MAX_WORKERS,
)


# ============================================================
# RUN SETTINGS
# ============================================================

START_YEAR = 2023
END_YEAR = 2023

# Change run1 -> run2 for the second independent extraction.
OUTPUT_SUBFOLDER = "batch_2023_2023_prompt6_1_run2"


# Expected report filename format:
# Country_YYYY-MM-DD.txt  (YYYY = 19xx or 20xx; the package originally accepted 20xx only)
FILENAME_PATTERN = re.compile(
    r"^.+_((?:19|20)\d{2})-\d{2}-\d{2}\.txt$",
    re.IGNORECASE,
)


def get_report_year(report_file: Path):
    """Return publication year from Country_YYYY-MM-DD.txt."""
    match = FILENAME_PATTERN.match(report_file.name)

    if not match:
        return None

    return int(match.group(1))


def get_reports_to_process():
    """
    Search recursively under REPORT_FOLDER and select report TXT files
    in the requested publication-year range.
    """
    reports = []

    output_root_resolved = OUTPUT_FOLDER.resolve()

    for report_file in REPORT_FOLDER.rglob("*.txt"):

        resolved = report_file.resolve()

        # Do not accidentally scan STEP 3 outputs.
        try:
            resolved.relative_to(output_root_resolved)
            continue
        except ValueError:
            pass

        year = get_report_year(report_file)

        if year is None:
            continue

        if START_YEAR <= year <= END_YEAR:
            reports.append(resolved)

    reports = sorted(set(reports))

    # get_output_file() normally writes one JSON per TXT stem.
    # Stop if duplicate stems exist, because they could overwrite.
    stem_counts = Counter(
        report.stem.casefold()
        for report in reports
    )

    duplicate_stems = {
        stem
        for stem, count in stem_counts.items()
        if count > 1
    }

    if duplicate_stems:
        duplicate_files = [
            report
            for report in reports
            if report.stem.casefold() in duplicate_stems
        ]

        message = [
            "Duplicate report filename stems were found.",
            "These could overwrite one another in the output folder:",
        ]

        message.extend(
            f"  {report}"
            for report in duplicate_files
        )

        raise RuntimeError("\n".join(message))

    return reports


def process_report(
    report_file,
    client,
    prompt_template,
    output_folder,
):
    """Process one staff report."""
    try:
        metadata = get_report_metadata(report_file)
        report_text = read_report(report_file)

        prompt = build_prompt(
            prompt_template=prompt_template,
            country=metadata["country"],
            pdf_file_name=metadata["pdf_file_name"],
            txt_file_name=metadata["txt_file_name"],
            report_text=report_text,
        )

        result = client.extract(prompt)

        is_valid, errors = validate_result(result)

        if not is_valid:
            raise ValueError(
                "Result validation failed:\n"
                + "\n".join(errors)
            )

        output_file = get_output_file(
            output_folder,
            report_file,
        )

        write_json(
            result,
            output_file,
        )

        return {
            "success": True,
            "report_file": report_file,
            "events": len(result.get("events", [])),
            "output_file": output_file,
            "report_length": len(report_text),
            "prompt_length": len(prompt),
            "error": None,
        }

    except Exception as exc:
        return {
            "success": False,
            "report_file": report_file,
            "events": None,
            "output_file": None,
            "report_length": None,
            "prompt_length": None,
            "error": exc,
        }


def main():

    print("=" * 78)
    print("FISCAL-RISK BATCH EXTRACTION — PROMPT 6")
    print("=" * 78)

    print(f"Input root:      {REPORT_FOLDER}")
    print(f"Year range:      {START_YEAR}-{END_YEAR}")
    print(f"Prompt file:     {PROMPT_FILE}")
    print(f"Output root:     {OUTPUT_FOLDER}")
    print(f"Run folder:      {OUTPUT_SUBFOLDER}")
    print(f"Max workers:     {MAX_WORKERS}")

    if not REPORT_FOLDER.exists():
        raise FileNotFoundError(
            f"Input report folder does not exist:\n"
            f"{REPORT_FOLDER}"
        )

    if not PROMPT_FILE.exists():
        raise FileNotFoundError(
            f"Prompt file does not exist:\n"
            f"{PROMPT_FILE}"
        )

    OUTPUT_FOLDER.mkdir(
        parents=True,
        exist_ok=True,
    )

    reports = get_reports_to_process()

    print(f"\nReports selected: {len(reports)}")

    if not reports:
        print(
            "No reports matched the requested "
            "year range."
        )
        return

    print("\nFirst 10 selected reports:")

    for report_file in reports[:10]:
        print(f"  {report_file}")

    output_folder = (
        OUTPUT_FOLDER
        / OUTPUT_SUBFOLDER
    )

    output_folder.mkdir(
        parents=True,
        exist_ok=True,
    )

    prompt_template = load_prompt(
        PROMPT_FILE
    )

    # API client loads:
    # - .env location from config.py
    # - model from config.py unless MODEL is present in .env
    client = IMFAPIClient()

    # Runtime confirmation of the actual model used in API payloads.
    print(f"\nAPI model:       {client.model}")
    print(f"Output folder:   {output_folder}")

    successful = 0
    failed = 0

    print("\nStarting batch run...")
    print(
        f"Processing up to {MAX_WORKERS} "
        "reports in parallel.\n"
    )

    with ThreadPoolExecutor(
        max_workers=MAX_WORKERS
    ) as executor:

        futures = {
            executor.submit(
                process_report,
                report_file,
                client,
                prompt_template,
                output_folder,
            ): report_file
            for report_file in reports
        }

        for completed, future in enumerate(
            as_completed(futures),
            start=1,
        ):
            report_file = futures[future]

            print("-" * 78)
            print(
                f"[{completed}/{len(reports)}] "
                f"{report_file.name}"
            )

            try:
                status = future.result()

                if status["success"]:
                    successful += 1

                    print(
                        f"SUCCESS | "
                        f"events={status['events']} | "
                        f"report={status['report_length']:,} chars | "
                        f"prompt={status['prompt_length']:,} chars"
                    )

                    print(
                        f"Saved: "
                        f"{status['output_file']}"
                    )

                else:
                    failed += 1

                    print(
                        f"FAILED: "
                        f"{report_file.name}"
                    )

                    print(
                        f"Error: "
                        f"{status['error']}"
                    )

                    traceback.print_exception(
                        type(status["error"]),
                        status["error"],
                        status["error"].__traceback__,
                    )

            except Exception as exc:
                failed += 1

                print(
                    f"FAILED: "
                    f"{report_file.name}"
                )

                print(
                    "Error retrieving worker "
                    f"result: {exc}"
                )

                traceback.print_exc()

    print("\n" + "=" * 78)
    print("BATCH RUN COMPLETE")
    print("=" * 78)
    print(f"Reports selected: {len(reports)}")
    print(f"Successful:       {successful}")
    print(f"Failed:           {failed}")
    print(f"Model:            {client.model}")
    print(f"Output folder:    {output_folder}")
    print("=" * 78)


if __name__ == "__main__":
    main()
