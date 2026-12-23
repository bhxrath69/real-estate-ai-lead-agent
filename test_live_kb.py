"""Smoke-test the production KnowledgeBase used by ui.py/tools.py."""
import argparse

import kb
from config import BROCHURE_PATH, TOP_K

DEFAULT_QUERIES = [
    "How many residential units are there?",
    "Where is Mana Dale located?",
    "What facilities are available in the clubhouse?",
    "Does the project have a swimming pool?",
    "What construction technology is used?",
    "Are there apartments with three bedrooms?",
    "What green and sustainable features are included?",
    # Unseen-style paraphrases to check concept expansion beyond exact test wording.
    "Tell me about the number of homes in this development.",
    "Can you share the project's address?",
    "What can residents do for recreation and fitness?",
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", help="Run one custom question instead of the default set")
    parser.add_argument("--top-k", type=int, default=TOP_K)
    args = parser.parse_args()

    print(f"Loading brochure: {BROCHURE_PATH}")
    text = kb.extract_text(BROCHURE_PATH)
    chunks = kb.chunk_fixed(text)
    print(f"Extracted {len(text.split())} words; built {len(chunks)} chunks.")
    print("Loading embedding model and building hybrid index...")
    index = kb.KnowledgeBase.build(chunks)
    print("Hybrid index ready.\n")

    queries = [args.query] if args.query else DEFAULT_QUERIES
    for number, query in enumerate(queries, 1):
        print("=" * 88)
        print(f"Q{number}: {query}")
        results = index.search(query, k=args.top_k)
        if not results:
            print("NO RESULTS")
            continue
        for rank, item in enumerate(results, 1):
            preview = " ".join(item["text"].split())
            if len(preview) > 420:
                preview = preview[:417] + "..."
            print(f"\n  {rank}. chunk_id={item['chunk_id']} fused_score={item['score']}")
            print(f"     {preview}")
    print("\nDone. Check whether each result contains evidence that answers its question.")


if __name__ == "__main__":
    main()
