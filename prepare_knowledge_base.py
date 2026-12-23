#!/usr/bin/env python3
"""
Prepare extracted brochure text for the RAG pipeline.

Input:  brochure_text.txt (created by extract_brochure.py)
Output:
  brochure_clean.txt
  fixed_chunks.json
  section_chunks.json
  cleaning_report.json

This script is deliberately conservative: it does not invent or rewrite brochure
facts. It removes empty/obviously unusable pages, normalizes common PDF encoding
artifacts, and keeps page numbers with every chunk.
"""
from __future__ import annotations
import argparse
import json
import re
from pathlib import Path

PAGE_RE = re.compile(
    r"===== PAGE\s+(\d+)\s*\|\s*([^=]+?)\s*=====\s*(.*?)(?=^===== PAGE\s+\d+\s*\||\Z)",
    re.M | re.S
)

# Pages known from the first extraction review to be mostly graphic/OCR noise.
# They are excluded from the initial text-only RAG index, not deleted from source.
DEFAULT_EXCLUDE = {2, 4, 6, 9, 10, 36, 37, 42, 43, 46}

def normalize_text(text: str) -> str:
    replacements = {
        "\u00c3\u00a2\u00e2\u20ac\u201d": "—",
        "â€”": "—", "â€“": "–", "â€™": "’", "â€˜": "‘",
        "â€œ": "“", "â€\u009d": "”", "â€¦": "…",
        "\ufeff": "", "\u00a0": " ",
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n[ \t]+", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

def parse_pages(raw: str):
    pages = []
    for match in PAGE_RE.finditer(raw):
        page_no = int(match.group(1))
        method = match.group(2).strip()
        body = normalize_text(match.group(3))
        pages.append({"page": page_no, "method": method, "text": body})
    return pages

def looks_like_noise(text: str) -> bool:
    if len(text) < 80:
        return True
    letters = sum(ch.isalpha() for ch in text)
    visible = sum(not ch.isspace() for ch in text)
    if not visible:
        return True
    # Conservative signal only; don't remove a page based on this alone unless
    # it is also very short. OCR noise pages are handled by the explicit list.
    return letters / visible < 0.22 and len(text) < 500

def make_fixed_chunks(pages, size=900, overlap=150):
    chunks = []
    for page in pages:
        words = page["text"].split()
        if not words:
            continue
        start = 0
        while start < len(words):
            end = min(start + size, len(words))
            body = " ".join(words[start:end])
            chunks.append({
                "chunk_id": f"fixed_p{page['page']}_{start}",
                "page": page["page"],
                "method": "fixed",
                "text": body
            })
            if end == len(words):
                break
            start = max(end - overlap, start + 1)
    return chunks

def make_section_chunks(pages, max_words=220):
    """Group consecutive paragraphs by page; split oversized groups by words."""
    chunks = []
    for page in pages:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", page["text"]) if p.strip()]
        groups, current = [], []
        count = 0
        for para in paragraphs:
            n = len(para.split())
            if current and count + n > max_words:
                groups.append("\n\n".join(current))
                current, count = [], 0
            current.append(para)
            count += n
        if current:
            groups.append("\n\n".join(current))

        for i, group in enumerate(groups, 1):
            words = group.split()
            if len(words) <= max_words:
                chunks.append({
                    "chunk_id": f"section_p{page['page']}_{i}",
                    "page": page["page"],
                    "method": "section",
                    "text": group
                })
            else:
                for j in range(0, len(words), max_words):
                    chunks.append({
                        "chunk_id": f"section_p{page['page']}_{i}_{j}",
                        "page": page["page"],
                        "method": "section",
                        "text": " ".join(words[j:j + max_words])
                    })
    return chunks

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="brochure_text.txt")
    parser.add_argument("--exclude-pages", default=",".join(map(str, sorted(DEFAULT_EXCLUDE))),
                        help="Comma-separated page numbers excluded from the initial text RAG index")
    parser.add_argument("--include-reviewed-pages", action="store_true",
                        help="Include all pages, including pages previously identified as noisy")
    args = parser.parse_args()

    source = Path(args.input)
    if not source.exists():
        raise SystemExit(f"Input not found: {source.resolve()}")

    excluded = set() if args.include_reviewed_pages else {
        int(x) for x in args.exclude_pages.split(",") if x.strip()
    }
    pages = parse_pages(source.read_text(encoding="utf-8", errors="replace"))
    if not pages:
        raise SystemExit("No page markers found. Expected ===== PAGE n | method ===== markers.")

    kept, removed = [], []
    for p in pages:
        reason = None
        if p["page"] in excluded:
            reason = "excluded from initial text RAG index; page needs visual/manual review"
        elif looks_like_noise(p["text"]):
            reason = "empty, very short, or likely OCR noise"
        if reason:
            removed.append({"page": p["page"], "reason": reason, "characters": len(p["text"])})
        else:
            kept.append(p)

    clean_parts = []
    for p in kept:
        clean_parts.append(f"===== PAGE {p['page']} | {p['method']} =====\n{p['text']}")
    Path("brochure_clean.txt").write_text("\n\n".join(clean_parts) + "\n", encoding="utf-8")

    fixed = make_fixed_chunks(kept)
    section = make_section_chunks(kept)
    Path("fixed_chunks.json").write_text(json.dumps(fixed, ensure_ascii=False, indent=2), encoding="utf-8")
    Path("section_chunks.json").write_text(json.dumps(section, ensure_ascii=False, indent=2), encoding="utf-8")
    report = {
        "input": str(source),
        "pages_found": len(pages),
        "pages_kept": [p["page"] for p in kept],
        "pages_excluded": removed,
        "fixed_chunk_count": len(fixed),
        "section_chunk_count": len(section),
        "notes": [
            "Excluded pages are not deleted from the original PDF or extracted text.",
            "Review brochure_clean.txt before creating embeddings.",
            "OCR-derived facts must be checked against the original brochure page image.",
            "The two chunk files are alternative experiments; do not combine them for evaluation."
        ]
    }
    Path("cleaning_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Pages found: {len(pages)}")
    print(f"Pages kept: {len(kept)}")
    print(f"Pages excluded: {len(removed)}")
    print(f"Fixed chunks: {len(fixed)}")
    print(f"Section chunks: {len(section)}")
    print("Created brochure_clean.txt, fixed_chunks.json, section_chunks.json, cleaning_report.json")

if __name__ == "__main__":
    main()
