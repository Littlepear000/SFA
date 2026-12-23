import sys
import unicodedata
from pathlib import Path
import pdfplumber

# ========== EDIT THESE TWO PATHS ==========
PDF_FOLDER = r"Q:\DATA\FP\Staff Working Files\Whan\SFA\staff_reports\batch2_from_elib\pdfs"
TXT_FOLDER = r"Q:\DATA\FP\Staff Working Files\Whan\SFA\staff_reports\batch2_from_elib\extracted_text"
# ==========================================

def list_files(folder, suffix):
    """List files with the given suffix (top level only, hidden files skipped)."""
    return sorted(
        p for p in folder.iterdir()
        if p.is_file() and p.suffix.lower() == suffix and not p.name.startswith(".")
    )


def name_key(path):
    """File name used for matching: no suffix, case-insensitive."""
    return unicodedata.normalize("NFC", path.stem).strip().lower()


def pdf_to_text(pdf_path):
    """Return (text, pages without text). Each page starts with a page marker."""
    parts, blank_pages = [], []
    with pdfplumber.open(pdf_path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            if text.strip():
                parts.append(f"--- Page {number} ---\n{text}")
            else:
                blank_pages.append(number)
            page.close()  # free memory on long PDFs
    return "\n\n".join(parts), blank_pages


def main():
    pdf_dir = Path(PDF_FOLDER).expanduser()
    txt_dir = Path(TXT_FOLDER).expanduser()
    for folder in (pdf_dir, txt_dir):
        if not folder.is_dir():
            sys.exit(f"Folder not found, please check the path: {folder}")

    pdfs = list_files(pdf_dir, ".pdf")
    txts = list_files(txt_dir, ".txt")
    done = {name_key(t) for t in txts}
    missing = [p for p in pdfs if name_key(p) not in done]

    print(f"Found {len(pdfs)} PDF file(s) and {len(txts)} TXT file(s).")
    if not missing:
        print("Every PDF already has a matching TXT. Nothing to convert.")
        return

    print(f"\nPDFs without a matching TXT ({len(missing)}):")
    for p in missing:
        print(f"  - {p.name}")

    print("\nConverting:")
    failed = []
    for i, pdf in enumerate(missing, 1):
        print(f"  [{i}/{len(missing)}] {pdf.name} ... ", end="", flush=True)
        try:
            text, blank_pages = pdf_to_text(pdf)
            if not text:
                raise ValueError("no text found, probably a scanned PDF that needs OCR")
            # Mode "x" never overwrites an existing file.
            # Windows line endings match the existing TXT files.
            out_path = txt_dir / f"{pdf.stem}.txt"
            with open(out_path, "x", encoding="utf-8", newline="\r\n") as f:
                f.write(text)
            note = f", pages without text: {blank_pages}" if blank_pages else ""
            print(f"OK ({len(text)} characters{note})")
        except Exception as e:
            reason = str(e) or type(e).__name__
            failed.append((pdf.name, reason))
            print(f"FAILED: {reason}")

    print(f"\nDone: {len(missing) - len(failed)} converted, {len(failed)} failed.")
    for name, reason in failed:
        print(f"  - {name}: {reason}")


if __name__ == "main":
    main()