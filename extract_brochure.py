"""
Extract brochure text page-by-page using pypdf, with Tesseract OCR fallback.

Usage:
    python extract_brochure.py
    python extract_brochure.py --pdf brochure.pdf
    python extract_brochure.py --pdf brochure.pdf --dpi 300
    python extract_brochure.py --pdf brochure.pdf --poppler-path "C:\\path\\to\\poppler\\Library\\bin"

Outputs:
    brochure_text.txt       Combined text, with page markers
    extraction_report.json  Per-page extraction method and character counts
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from pypdf import PdfReader
from pdf2image import convert_from_path
import pytesseract


DEFAULT_TESSERACT = Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe")


def configure_tesseract() -> None:
    """Find the Tesseract executable, including the common Windows install path."""
    executable = shutil.which("tesseract")
    if executable:
        pytesseract.pytesseract.tesseract_cmd = executable
    elif DEFAULT_TESSERACT.exists():
        pytesseract.pytesseract.tesseract_cmd = str(DEFAULT_TESSERACT)
    else:
        raise RuntimeError(
            "Tesseract was not found. Install it or add it to PATH. "
            r"Expected the common path C:\Program Files\Tesseract-OCR\tesseract.exe"
        )


def extract_pdf_text(pdf_path: Path, min_chars: int, dpi: int,
                     poppler_path: str | None, language: str) -> tuple[str, list[dict]]:
    reader = PdfReader(str(pdf_path))
    total_pages = len(reader.pages)
    page_outputs: list[str] = []
    report: list[dict] = []

    print(f"Found {total_pages} pages in {pdf_path.name}")

    for page_index, page in enumerate(reader.pages):
        page_number = page_index + 1
        native_text = (page.extract_text() or "").strip()
        method = "pypdf"
        final_text = native_text

        # OCR only pages where the PDF text layer is missing or very sparse.
        if len(native_text) < min_chars:
            print(f"[{page_number}/{total_pages}] Sparse text ({len(native_text)} chars); running OCR...")
            try:
                images = convert_from_path(
                    str(pdf_path),
                    dpi=dpi,
                    first_page=page_number,
                    last_page=page_number,
                    poppler_path=poppler_path,
                    fmt="png",
                    thread_count=1,
                )
                if images:
                    ocr_text = pytesseract.image_to_string(
                        images[0],
                        lang=language,
                        config="--psm 6",
                    ).strip()
                    if len(ocr_text) > len(native_text):
                        final_text = ocr_text
                        method = "tesseract_ocr"
                    else:
                        method = "pypdf_sparse_no_better_ocr"
                else:
                    method = "pypdf_sparse_ocr_no_image"
            except Exception as exc:
                raise RuntimeError(
                    f"OCR failed on page {page_number}: {exc}\n"
                    "Check that Poppler is installed and its bin folder is on PATH, "
                    "or pass --poppler-path."
                ) from exc

        page_outputs.append(
            f"\n\n===== PAGE {page_number} | {method} =====\n\n{final_text}"
        )
        report.append({
            "page": page_number,
            "method": method,
            "pypdf_characters": len(native_text),
            "final_characters": len(final_text),
        })
        print(f"[{page_number}/{total_pages}] {method}: {len(final_text)} characters")

    return "".join(page_outputs).strip() + "\n", report


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract brochure text with OCR fallback.")
    parser.add_argument("--pdf", default="brochure.pdf", help="Input PDF path (default: brochure.pdf)")
    parser.add_argument("--min-chars", type=int, default=100,
                        help="OCR pages with fewer native text characters (default: 100)")
    parser.add_argument("--dpi", type=int, default=250, help="OCR render resolution (default: 250)")
    parser.add_argument("--lang", default="eng", help="Tesseract language code (default: eng)")
    parser.add_argument("--poppler-path", default=None,
                        help="Optional path to Poppler's bin folder on Windows")
    parser.add_argument("--text-out", default="brochure_text.txt", help="Combined text output")
    parser.add_argument("--report-out", default="extraction_report.json", help="JSON report output")
    args = parser.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.is_file():
        print(f"ERROR: PDF not found: {pdf_path.resolve()}", file=sys.stderr)
        return 1

    if args.min_chars < 0 or args.dpi < 100:
        print("ERROR: --min-chars must be >= 0 and --dpi must be >= 100.", file=sys.stderr)
        return 1

    try:
        configure_tesseract()
        text, report = extract_pdf_text(
            pdf_path=pdf_path,
            min_chars=args.min_chars,
            dpi=args.dpi,
            poppler_path=args.poppler_path,
            language=args.lang,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    text_path = Path(args.text_out)
    report_path = Path(args.report_out)
    text_path.write_text(text, encoding="utf-8")
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    ocr_pages = sum(1 for row in report if row["method"] == "tesseract_ocr")
    print("\nExtraction complete.")
    print(f"Text file:   {text_path.resolve()}")
    print(f"Report file: {report_path.resolve()}")
    print(f"OCR pages:   {ocr_pages}/{len(report)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
