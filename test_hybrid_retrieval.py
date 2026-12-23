"""Compare semantic, BM25 keyword, and fused RRF retrieval for brochure chunks."""
import argparse
import json
import math
import re
from collections import Counter
from pathlib import Path

import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
RRF_K = 60


def tokenize(text):
    # Keep numbers as tokens so exact facts such as 680 and 6 can match.
    return re.findall(r"[a-zA-Z]+|\d+(?:[.,]\d+)?", text.lower())


def load_records(path):
    path = Path(path)
    if not path.exists():
        raise SystemExit(f"Missing {path}. Make sure you are in C:\\lead_agent.")
    records = json.loads(path.read_text(encoding="utf-8"))
    if not records:
        raise SystemExit(f"{path} contains no records.")
    if "embedding" not in records[0]:
        raise SystemExit(f"{path} does not contain embeddings. Run build_embeddings.py first.")
    return records


def semantic_ranking(model, query, records):
    q = model.encode([query], convert_to_numpy=True, normalize_embeddings=True)[0]
    matrix = np.asarray([r["embedding"] for r in records], dtype=np.float32)
    scores = matrix @ q
    order = np.argsort(scores)[::-1]
    return [(int(i), float(scores[i])) for i in order]


def bm25_ranking(query, records):
    docs = [tokenize(r["text"]) for r in records]
    query_terms = tokenize(query)
    n = len(docs)
    lengths = [len(d) for d in docs]
    avgdl = sum(lengths) / max(n, 1)
    df = Counter(term for doc in docs for term in set(doc))
    k1, b = 1.5, 0.75
    scores = []
    for i, doc in enumerate(docs):
        frequencies = Counter(doc)
        score = 0.0
        for term in query_terms:
            tf = frequencies[term]
            if not tf:
                continue
            idf = math.log(1 + (n - df[term] + 0.5) / (df[term] + 0.5))
            denom = tf + k1 * (1 - b + b * lengths[i] / max(avgdl, 1))
            score += idf * (tf * (k1 + 1)) / denom
        scores.append(score)
    order = sorted(range(n), key=lambda i: scores[i], reverse=True)
    return [(i, float(scores[i])) for i in order]


def fused_ranking(semantic, keyword):
    fused = {}
    for rank, (idx, _) in enumerate(semantic, 1):
        fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + rank)
    for rank, (idx, _) in enumerate(keyword, 1):
        fused[idx] = fused.get(idx, 0.0) + 1.0 / (RRF_K + rank)
    return sorted(fused.items(), key=lambda item: item[1], reverse=True)


def show(title, ranking, records, top_k):
    print(f"\n===== {title} TOP {top_k} =====")
    for rank, (idx, score) in enumerate(ranking[:top_k], 1):
        r = records[idx]
        print(f"\n{rank}. page={r.get('page')} | chunk={r.get('chunk_id')} | score={score:.4f}")
        print(r["text"][:1100].replace("\n", " "))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True, help="Question in English, Hindi, or Hinglish")
    parser.add_argument("--top-k", type=int, default=3)
    args = parser.parse_args()

    print(f"Loading {MODEL_NAME} ...")
    model = SentenceTransformer(MODEL_NAME)
    for label, filename in [("FIXED-SIZE", "fixed_embeddings.json"), ("SECTION-BASED", "section_embeddings.json")]:
        records = load_records(filename)
        semantic = semantic_ranking(model, args.query, records)
        keyword = bm25_ranking(args.query, records)
        fused = fused_ranking(semantic, keyword)
        print(f"\n\n######## {label} CHUNKS ########")
        show("SEMANTIC", semantic, records, args.top_k)
        show("BM25 KEYWORD", keyword, records, args.top_k)
        show("HYBRID RRF", fused, records, args.top_k)


if __name__ == "__main__":
    main()
