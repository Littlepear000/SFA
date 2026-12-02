from pathlib import Path


def read_report(report_file: Path) -> str:
    """
    Read an IMF staff report text file and return its contents.
    """

    if not report_file.exists():
        raise FileNotFoundError(
            f"Report file not found: {report_file}"
        )

    if report_file.suffix.lower() != ".txt":
        raise ValueError(
            f"Expected a .txt report file, got: {report_file}"
        )

    return report_file.read_text(
        encoding="utf-8",
        errors="replace",
    )


def get_report_metadata(report_file: Path) -> dict:
    """
    Extract basic metadata from a report filename.

    Expected filename format:
        Country_YYYY-MM-DD.txt

    Example:
        Chad_2021-12-15.txt
    """

    filename = report_file.name
    stem = report_file.stem

    parts = stem.rsplit("_", 1)

    if len(parts) != 2:
        raise ValueError(
            f"Unexpected report filename format: {filename}"
        )

    country = parts[0]
    report_date = parts[1]

    return {
        "country": country,
        "report_date": report_date,
        "pdf_file_name": f"{stem}.pdf",
        "txt_file_name": filename,
    }