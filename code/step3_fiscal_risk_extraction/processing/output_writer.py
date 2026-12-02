import json
from pathlib import Path
from typing import Any


def write_json(
    result: dict[str, Any],
    output_file: Path,
) -> None:
    """
    Write an extraction result to a JSON file.
    """

    output_file.parent.mkdir(
        parents=True,
        exist_ok=True,
    )

    with output_file.open(
        "w",
        encoding="utf-8",
    ) as f:
        json.dump(
            result,
            f,
            ensure_ascii=False,
            indent=2,
        )


def get_output_file(
    output_folder: Path,
    report_file: Path,
) -> Path:
    """
    Construct the JSON output filename from the report filename.

    Example:
        Albania_1999-07-01.txt
        ->
        Albania_1999-07-01.json
    """

    return output_folder / f"{report_file.stem}.json"