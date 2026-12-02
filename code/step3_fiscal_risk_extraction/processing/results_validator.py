from typing import Any


REQUIRED_TOP_LEVEL_KEYS = {
    "report",
    "search_result",
    "events",
    "numerical_values",
    "evidence",
    "rejected_candidates",
    "search_notes",
}


def validate_result(result: Any) -> tuple[bool, list[str]]:
    """
    Validate the basic structure of a fiscal-risk extraction result.

    Returns:
        (is_valid, errors)
    """

    errors = []

    # Result must be a dictionary.
    if not isinstance(result, dict):
        return False, ["Result is not a JSON object/dictionary."]

    # Check required top-level fields.
    missing_keys = REQUIRED_TOP_LEVEL_KEYS - set(result.keys())

    if missing_keys:
        errors.append(
            "Missing required top-level keys: "
            + ", ".join(sorted(missing_keys))
        )

    # Check basic types of the main fields.
    list_fields = {
        "events",
        "numerical_values",
        "evidence",
        "rejected_candidates",
    }

    for field in list_fields:
        if field in result and not isinstance(result[field], list):
            errors.append(
                f"'{field}' must be a list."
            )

    # These fields should normally be objects.
    object_fields = {
        "report",
        "search_result",
        "search_notes",
    }

    for field in object_fields:
        if field in result and not isinstance(result[field], dict):
            errors.append(
                f"'{field}' must be an object/dictionary."
            )

    return len(errors) == 0, errors