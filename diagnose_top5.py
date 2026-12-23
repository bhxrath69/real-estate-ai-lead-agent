"""
Top-5 retrieval diagnostic for Mana Dale.

Run from C:\\lead_agent:
    python diagnose_top5.py

This script reads the existing embedding JSON files and prints the top 5
semantic and BM25 chunks for five previously evaluated questions.

BM25 here is a transparent, standalone implementation. Its exact scores/ranks
may differ slightly from evaluate_retrieval.py if that file uses different
tokenization or BM25 parameters. It does not modify any project files.
"""
import json
import math
import re
from pathlib import Path
from collections import Counter

BASE = Path(__file__).resolve().parent
QUESTIONS = [
    "Where is Mana Dale located?",
    "What apartment configurations are available?",
    "What environmental features does Mana Dale offer?",
    "Does Mana Dale have a gym and spa?",
    "Does Mana Dale have indoor sports facilities?",
]

def tokenize(text):
    return re.findall(r"[a-z0-9]+", str(text).lower())

def load_records(filename):
    path = BASE / filename
    if not path.exists():
        raise FileNotFoundError(
            f"Missing {filename}. Run build_embeddings.py first."
        )
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if isinstance(data, dict):
        # Support common wrappers used by embedding-export scripts.
        for key in ("chunks", "records", "data", "items"):
            if key in data and isinstance(data[key], list):
                data = data[key]
                break
    if not isinstance(data, list) or not data:
        raise ValueError(f"{filename} does not contain a non-empty list.")
    return data

def get_text(record):
    return str(record.get("text", record.get("content", "")))

def get_page(record):
    metadata = record.get("metadata", {})
    if isinstance(metadata, dict):
        return metadata.get("page", record.get("page", "?"))
    return record.get("page", "?")

def get_embedding(record):
    value = record.get("embedding", record.get("vector"))
    if value is None:
        raise ValueError("A chunk has no 'embedding' or 'vector' field.")
    return value

def semantic_top(records, query, top_n=5):
    qvec = None
    # Load the same multilingual model used to create the vectors.
    from sentence_transformers import SentenceTransformer
    global MODEL
    if MODEL is None:
        print("Loading paraphrase-multilingual-MiniLM-L12-v2 ...")
        MODEL = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
    qvec = MODEL.encode([query], normalize_embeddings=True)[0]
    ranked = []
    for rec in records:
        vec = get_embedding(rec)
        if len(vec) != len(qvec):
            raise ValueError("Embedding dimension mismatch in JSON file.")
        score = sum(float(a) * float(b) for a, b in zip(qvec, vec))
        ranked.append((score, rec))
    return sorted(ranked, key=lambda x: x[0], reverse=True)[:top_n]

def bm25_top(records, query, top_n=5, k1=1.5, b=0.75):
    docs = [tokenize(get_text(r)) for r in records]
    query_terms = tokenize(query)
    n_docs = len(docs)
    lengths = [len(doc) for doc in docs]
    avgdl = sum(lengths) / max(n_docs, 1)
    frequencies = [Counter(doc) for doc in docs]
    df = Counter()
    for freq in frequencies:
        for term in freq:
            df[term] += 1

    scores = []
    for i, freq in enumerate(frequencies):
        score = 0.0
        dl = lengths[i]
        for term in query_terms:
            f = freq.get(term, 0)
            if f == 0:
                continue
            # BM25+ style positive IDF avoids negative scores for common terms.
            idf = math.log(1 + (n_docs - df[term] + 0.5) / (df[term] + 0.5))
            denom = f + k1 * (1 - b + b * dl / max(avgdl, 1))
            score += idf * (f * (k1 + 1)) / denom
        scores.append((score, records[i]))
    return sorted(scores, key=lambda x: x[0], reverse=True)[:top_n]

def print_results(label, ranked):
    print(f"\n  {label}")
    for rank, (score, rec) in enumerate(ranked, 1):
        page = get_page(rec)
        text = " ".join(get_text(rec).split())
        if len(text) > 650:
            text = text[:650] + " ..."
        print(f"    {rank}. page {page} | score={score:.4f}")
        print(f"       {text}")

MODEL = None

def main():
    files = {
        "Fixed-size": "fixed_embeddings.json",
        "Section-based": "section_embeddings.json",
    }
    all_data = {label: load_records(filename) for label, filename in files.items()}
    for question in QUESTIONS:
        print("\n" + "=" * 100)
        print("QUESTION:", question)
        print("=" * 100)
        for label, records in all_data.items():
            print(f"\n--- {label} chunks ---")
            print_results("SEMANTIC TOP 5", semantic_top(records, question))
            print_results("BM25 TOP 5", bm25_top(records, question))

if __name__ == "__main__":
    main()
