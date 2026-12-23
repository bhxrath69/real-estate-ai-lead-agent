"""
Reusable brochure validation for the existing lead-agent project.

Does not modify kb.py, tools.py, agent.py, ui.py, or the database.
Uses the existing KnowledgeBase.build() and KnowledgeBase.search() interfaces.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import kb
from config import BROCHURE_PATH, TOP_K


def clean(value):
    return re.sub(r"\s+", " ", str(value or "")).strip().lower()


def load_cases(path):
    if not path:
        return []
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("Question file must contain a JSON list.")
    for i, item in enumerate(data, 1):
        if not isinstance(item, dict) or not item.get("question"):
            raise ValueError(f"Case {i} must contain a question.")
        if not isinstance(item.get("expected_any"), list) or not item["expected_any"]:
            raise ValueError(
                f"Case {i} needs expected_any: a list of terms/phrases that "
                "should appear in at least one retrieved chunk."
            )
    return data


def main():
    parser = argparse.ArgumentParser(
        description="Validate a brochure using the project's existing retrieval code."
    )
    parser.add_argument("--brochure", default=BROCHURE_PATH,
                        help="PDF path (defaults to config.BROCHURE_PATH)")
    parser.add_argument("--questions", default=None,
                        help="Optional property-specific JSON test cases")
    parser.add_argument("--top-k", type=int, default=TOP_K)
    args = parser.parse_args()

    pdf = Path(args.brochure)
    print("=" * 76)
    print("BROCHURE VALIDATION")
    print("=" * 76)
    print(f"PDF: {pdf}")

    checks = []
    def report(name, passed, detail):
        checks.append(bool(passed))
        print(f"[{'PASS' if passed else 'FAIL'}] {name}: {detail}")

    if not pdf.is_file():
        report("PDF exists", False, "File not found")
        print(f"\nResult: 0/{len(checks)} checks passed.")
        return 1
    report("PDF exists", True, "File found")

    try:
        extracted = kb.extract_text(str(pdf))
        word_count = len(extracted.split())
        report("Text extraction", word_count >= 100,
               f"{word_count} words extracted")
        if word_count < 100:
            print("Extraction looks unusually short. Check whether OCR is needed.")
            return 1
    except Exception as exc:
        report("Text extraction", False, f"{type(exc).__name__}: {exc}")
        return 1

    try:
        chunks = kb.chunk_fixed(extracted)
        report("Chunk creation", len(chunks) > 0,
               f"{len(chunks)} chunks created")
        if not chunks:
            return 1
        empty_chunks = sum(1 for chunk in chunks if not clean(chunk))
        report("Chunk content", empty_chunks == 0,
               f"{empty_chunks} empty chunks")
    except Exception as exc:
        report("Chunk creation", False, f"{type(exc).__name__}: {exc}")
        return 1

    try:
        print("\nLoading embedding model and building the existing knowledge base...")
        index = kb.KnowledgeBase.build(chunks)
        report("Embedding/index build", len(index.vectors) == len(chunks),
               f"{len(index.vectors)} vectors for {len(chunks)} chunks")
    except Exception as exc:
        report("Embedding/index build", False, f"{type(exc).__name__}: {exc}")
        return 1

    # Generic smoke checks: these verify that retrieval returns usable results,
    # not that the brochure necessarily contains every fact category.
    generic_queries = [
        "What is the name of the project?",
        "Where is the project located?",
        "What apartment configurations are mentioned?",
        "What amenities or facilities are described?",
        "What construction or building features are mentioned?",
    ]
    print("\nGeneric retrieval smoke checks")
    for query in generic_queries:
        try:
            results = index.search(query, k=args.top_k)
            usable = bool(results) and all(
                isinstance(item, dict) and clean(item.get("text"))
                for item in results
            )
            report(f"Search: {query}", usable,
                   f"{len(results)} usable result(s)" if usable else "No usable results")
        except Exception as exc:
            report(f"Search: {query}", False, f"{type(exc).__name__}: {exc}")

    cases = load_cases(args.questions)
    if cases:
        print("\nProperty-specific evidence checks")
        passed_cases = 0
        for case in cases:
            query = case["question"]
            expected = [clean(term) for term in case["expected_any"]]
            results = index.search(query, k=args.top_k)
            retrieved_text = " ".join(clean(item.get("text")) for item in results)
            matched = [term for term in expected if term in retrieved_text]
            ok = bool(matched)
            if ok:
                passed_cases += 1
            report(query, ok,
                   f"matched: {matched}" if ok else
                   f"none of expected terms found: {case['expected_any']}")
        print(f"\nProperty-specific checks: {passed_cases}/{len(cases)}")

    total = len(checks)
    passed = sum(checks)
    print("\n" + "=" * 76)
    print(f"TOTAL: {passed}/{total} checks passed")
    if passed == total:
        print("VALIDATION PASSED")
        return 0
    print("VALIDATION NEEDS ATTENTION")
    return 1


if __name__ == "__main__":
    sys.exit(main())
