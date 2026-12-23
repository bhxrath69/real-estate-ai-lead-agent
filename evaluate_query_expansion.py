"""
Compare original BM25 with manually expanded BM25 queries for the Mana Dale brochure.

This is an evaluation-only experiment. It does not modify kb.py or the live agent.
Run:
    python evaluate_query_expansion.py

Optional:
    python evaluate_query_expansion.py --candidate-k 20
"""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import numpy as np

BASE_DIR = Path(__file__).resolve().parent
TOP_K = 3

QUESTIONS = [
    {"question": "How many units does Mana Dale have?", "expected_pages": [5]},
    {"question": "How many towers are there in Mana Dale?", "expected_pages": [5]},
    {"question": "How large is the project?", "expected_pages": [5]},
    {"question": "How large is the clubhouse?", "expected_pages": [5, 12]},
    {"question": "What facilities are available in the clubhouse?", "expected_pages": [35, 33, 32]},
    {"question": "Does Mana Dale have a swimming pool?", "expected_pages": [35]},
    {"question": "Does Mana Dale have a gym and spa?", "expected_pages": [35]},
    {"question": "Where is Mana Dale located?", "expected_pages": [48, 25]},
    {"question": "What is Mivan Technology?", "expected_pages": [19]},
    {"question": "What is on the 20th floor of Mana Dale?", "expected_pages": [11, 5]},
    {"question": "What apartment configurations are available?", "expected_pages": [3, 38, 40]},
    {"question": "What is the exact site address of Mana Dale?", "expected_pages": [48]},
    {"question": "Does Mana Dale have indoor sports facilities?", "expected_pages": [35]},
    {"question": "Does Mana Dale have a children's play area?", "expected_pages": [12]},
    {"question": "What environmental features does Mana Dale offer?", "expected_pages": [11, 7, 5]},
]

# Add only vocabulary likely to occur in the brochure. These are search hints,
# not facts supplied to the answering model.
EXPANSIONS = {
    "How many units does Mana Dale have?": " apartments residences homes 680 units",
    "How many towers are there in Mana Dale?": " residential towers six towers 6 towers",
    "How large is the project?": " acres land area 6.39 acres project",
    "How large is the clubhouse?": " clubhouse 55000 sq ft 55,000 square feet",
    "What facilities are available in the clubhouse?": " clubhouse amenities facilities indoor games recreation",
    "Does Mana Dale have a swimming pool?": " swimming pool pool aqua",
    "Does Mana Dale have a gym and spa?": " gym fitness centre spa wellness",
    "Where is Mana Dale located?": " Survey No 60/1 Kodathi Village Varthur Hobli Bengaluru",
    "What is Mivan Technology?": " Mivan construction technology formwork aluminium formwork",
    "What is on the 20th floor of Mana Dale?": " 20th floor sky deck 360 degree views",
    "What apartment configurations are available?": " 2 BHK 3 BHK 4 BHK apartment configurations",
    "What is the exact site address of Mana Dale?": " Survey No 60/1 Kodathi Village Varthur Hobli Bengaluru 560035",
    "Does Mana Dale have indoor sports facilities?": " indoor sports badminton squash table tennis billiards",
    "Does Mana Dale have a children's play area?": " children kids play area play park",
    "What environmental features does Mana Dale offer?": " greywater grey water treatment STP greenery orchards trees landscape eco friendly",
}


def tokenize(text):
    return re.findall(r"[a-z0-9]+", str(text).lower())


def load_records(path):
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {path.name}. Keep this script beside fixed_embeddings.json "
            "and section_embeddings.json."
        )
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        data = data.get("chunks", data.get("records"))
    if not isinstance(data, list) or not data:
        raise ValueError(f"Unexpected or empty JSON data in {path.name}")

    records = []
    for item in data:
        if not isinstance(item, dict):
            continue
        page = item.get("page")
        if page is None and isinstance(item.get("metadata"), dict):
            page = item["metadata"].get("page")
        text = item.get("text", "")
        if not text or page is None:
            continue
        try:
            page = int(page)
        except (TypeError, ValueError):
            continue
        records.append({"page": page, "text": text})
    if not records:
        raise ValueError(f"No usable text/page records found in {path.name}")
    return records


def bm25_ranking(query, records):
    docs = [tokenize(r["text"]) for r in records]
    query_terms = tokenize(query)
    n_docs = len(docs)
    avgdl = sum(len(d) for d in docs) / max(n_docs, 1)
    doc_lens = [len(d) for d in docs]
    frequencies = [Counter(d) for d in docs]
    df = Counter()
    for freq in frequencies:
        df.update(freq.keys())

    k1, b = 1.5, 0.75
    scores = [0.0] * n_docs
    for term in query_terms:
        term_df = df.get(term, 0)
        if term_df == 0:
            continue
        idf = np.log(1 + (n_docs - term_df + 0.5) / (term_df + 0.5))
        for i, freq in enumerate(frequencies):
            tf = freq.get(term, 0)
            if tf == 0:
                continue
            denominator = tf + k1 * (
                1 - b + b * doc_lens[i] / max(avgdl, 1)
            )
            scores[i] += idf * (tf * (k1 + 1)) / denominator

    order = np.argsort(scores)[::-1]
    return [(int(i), float(scores[i])) for i in order if scores[i] > 0]


def distinct_page_top(ranking, records, k=TOP_K):
    output, seen = [], set()
    for idx, score in ranking:
        page = records[idx]["page"]
        if page in seen:
            continue
        seen.add(page)
        output.append((page, float(score)))
        if len(output) >= k:
            break
    return output


def is_hit(results, expected):
    return any(page in expected for page, _ in results)


def fmt(results):
    if not results:
        return "none"
    return ", ".join(f"p{p} ({s:.3f})" for p, s in results)


def evaluate(label, path, candidate_k):
    records = load_records(path)
    counts = {"Original BM25": 0, "Expanded BM25": 0}
    print("\n" + "=" * 90)
    print(label.upper())
    print("=" * 90)

    for item in QUESTIONS:
        q = item["question"]
        expanded_q = q + EXPANSIONS.get(q, "")
        expected = item["expected_pages"]

        original = distinct_page_top(bm25_ranking(q, records), records)
        expanded = distinct_page_top(
            bm25_ranking(expanded_q, records), records
        )

        original_hit = is_hit(original, expected)
        expanded_hit = is_hit(expanded, expected)
        counts["Original BM25"] += int(original_hit)
        counts["Expanded BM25"] += int(expanded_hit)

        print(f"\nQ: {q}")
        print(f"Expected: {expected}")
        print(f"  Original : {fmt(original)} | {'HIT' if original_hit else 'MISS'}")
        print(f"  Expanded : {fmt(expanded)} | {'HIT' if expanded_hit else 'MISS'}")
        if original_hit != expanded_hit:
            print("  >>> RESULT CHANGED")

    print("\nTOP-3 HIT RATE")
    for name, count in counts.items():
        print(f"  {name:15s}: {count:2d}/{len(QUESTIONS)} = {count / len(QUESTIONS) * 100:.1f}%")
    return counts


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixed", default="fixed_embeddings.json")
    parser.add_argument("--section", default="section_embeddings.json")
    parser.add_argument("--candidate-k", type=int, default=10,
                        help="Retained for command compatibility; top-3 is evaluated.")
    args = parser.parse_args()

    fixed = evaluate("Fixed-size chunks", BASE_DIR / args.fixed, args.candidate_k)
    section = evaluate("Section-based chunks", BASE_DIR / args.section, args.candidate_k)

    print("\n" + "=" * 90)
    print("COMPARISON SUMMARY")
    print("=" * 90)
    for method in fixed:
        print(
            f"{method:15s} | Fixed: {fixed[method]}/{len(QUESTIONS)} "
            f"({fixed[method] / len(QUESTIONS) * 100:.1f}%)"
            f" | Section: {section[method]}/{len(QUESTIONS)} "
            f"({section[method] / len(QUESTIONS) * 100:.1f}%)"
        )


if __name__ == "__main__":
    main()
