from pathlib import Path


def load_prompt(prompt_file: Path) -> str:
    """
    Load the fiscal-risk extraction prompt from a text file.
    """

    if not prompt_file.exists():
        raise FileNotFoundError(
            f"Prompt file not found: {prompt_file}"
        )

    return prompt_file.read_text(
        encoding="utf-8",
    )


def build_prompt(
    prompt_template: str,
    country: str,
    pdf_file_name: str,
    txt_file_name: str,
    report_text: str,
) -> str:
    """
    Fill the fiscal-risk prompt template with report-specific information.
    """

    replacements = {
        "{{COUNTRY}}": country,
        "{{PDF_FILE_NAME}}": pdf_file_name,
        "{{TXT_FILE_NAME}}": txt_file_name,
        "{{FULL_REPORT_TEXT}}": report_text,
    }

    prompt = prompt_template

    for placeholder, value in replacements.items():
        prompt = prompt.replace(
            placeholder,
            value,
        )

    return prompt