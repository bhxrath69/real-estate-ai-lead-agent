"""Compare the previous weighted-RRF ranker with the evidence-aware ranker.

Run from the project folder:
    python evaluate_retrieval.py

This builds the embedding index once, then tests both rankers on identical
questions and the same brochure chunks. Hit@3 means at least one of the top
three chunks contains the expected evidence terms. Review misses manually;
this is a small project-specific evaluation, not a universal benchmark.
"""
import re

import kb
from config import BROCHURE_PATH

TOP_K = 3

# Each case contains a question and evidence that should appear in a retrieved
# chunk. Keep evidence phrases specific enough to avoid accidental matches.
TESTS = [
    ("How many residential units are there?", [r"\b680\b", r"\bunits\b"]),
    ("Where is Mana Dale located?", [r"\bKodathi\b", r"\bSarjapur\b", r"\bBengaluru\b"]),
    ("What facilities are available in the clubhouse?", [r"\bclubhouse\b", r"\brestaurant\b", r"\bgym\b"]),
    ("Does the project have a swimming pool?", [r"\bswimming pool\b", r"\bpool\b"]),
    ("What construction technology is used?", [r"\bMivan\b", r"\bformwork\b"]),
    ("Are there apartments with three bedrooms?", [r"\b3\s*BHK\b", r"\bthree bedroom"]),
    ("What green and sustainable features are included?", [r"\borchard", r"\bgrey.?water\b", r"\bgreen"]),
    ("Tell me about the number of homes in this development.", [r"\b680\b", r"\bunits\b"]),
    ("Can you share the project's address?", [r"\bSurvey No", r"\bKodathi\b", r"\b560035\b"]),
    ("What can residents do for recreation and fitness?", [r"\bclubhouse\b", r"\bgym\b", r"\bbadminton\b"]),
    ("How many towers are part of the project?", [r"\b6 towers\b", r"\bsix towers\b", r"\btowers\b"]),
    ("How large is the project site?", [r"\b6\.39 acres\b", r"\b6\.39\b"]),
    ("Is there a sky deck?", [r"\bsky deck\b", r"\b20th floor\b"]),
    ("What indoor sports can residents play?", [r"\bbadminton\b", r"\bbilliards\b", r"\btable tennis\b"]),
    ("What apartment configurations are offered?", [r"\b2 BHK\b", r"\b3 BHK\b", r"\b4 BHK\b"]),
]


def is_hit(results, patterns):
    text = "\n".join(item["text"] for item in results)
    return any(re.search(pattern, text, re.I) for pattern in patterns)


def main():
    print(f"Loading brochure: {BROCHURE_PATH}")
    text = kb.extract_text(BROCHURE_PATH)
    chunks = kb.chunk_fixed(text)
    print(f"Extracted {len(text.split())} words; built {len(chunks)} chunks.")
    print("Building one embedding index; both rankers will use this same index...")
    index = kb.KnowledgeBase.build(chunks)

    old_hits = 0
    new_hits = 0
    print("\n" + "=" * 100)
    print(f"{'QUESTION':52} {'OLD@3':8} {'NEW@3':8} {'RESULT'}")
    print("-" * 100)

    for question, evidence in TESTS:
        old = index.search_legacy(question, k=TOP_K)
        new = index.search(question, k=TOP_K)
        old_hit = is_hit(old, evidence)
        new_hit = is_hit(new, evidence)
        old_hits += int(old_hit)
        new_hits += int(new_hit)
        label = "improved" if new_hit and not old_hit else (
            "regressed" if old_hit and not new_hit else "same"
        )
        short_q = question if len(question) <= 50 else question[:47] + "..."
        print(f"{short_q:52} {str(old_hit):8} {str(new_hit):8} {label}")

        if old_hit != new_hit:
            print("  Old top-3:")
            for item in old:
                print(f"    [{item['chunk_id']}] {item['text'][:180].replace(chr(10), ' ')}")
            print("  New top-3:")
            for item in new:
                print(f"    [{item['chunk_id']}] {item['text'][:180].replace(chr(10), ' ')}")

    total = len(TESTS)
    print("\n" + "=" * 100)
    print(f"Old weighted-RRF Hit@3: {old_hits}/{total} = {old_hits / total:.1%}")
    print(f"New evidence-aware Hit@3: {new_hits}/{total} = {new_hits / total:.1%}")
    print(f"Change: {(new_hits - old_hits):+d} questions ({(new_hits - old_hits) / total:+.1%})")
    print("\nNote: this is a fixed 15-question, brochure-specific test set.")
    print("Inspect the printed misses; a keyword hit is not a complete quality judgment.")


if __name__ == "__main__":
    main()
