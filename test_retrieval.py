"""Compare top-3 semantic retrieval from fixed and section-based chunk sets."""
import json
import argparse
import numpy as np
from sentence_transformers import SentenceTransformer

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"

def load_records(path):
    with open(path, "r", encoding="utf-8") as f:
        records = json.load(f)
    if not records:
        raise SystemExit(f"{path} has no records.")
    return records

def retrieve(model, query, records, top_k=3):
    query_vector = model.encode(
        [query], convert_to_numpy=True, normalize_embeddings=True
    )[0]
    matrix = np.asarray([r["embedding"] for r in records], dtype=np.float32)
    scores = matrix @ query_vector
    indices = np.argsort(scores)[::-1][:top_k]
    return [(records[int(i)], float(scores[int(i)])) for i in indices]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--query", required=True, help="Question in English, Hindi, or Hinglish")
    args = parser.parse_args()

    print(f"Loading {MODEL_NAME} ...")
    model = SentenceTransformer(MODEL_NAME)

    for label, path in [
        ("FIXED-SIZE", "fixed_embeddings.json"),
        ("SECTION-BASED", "section_embeddings.json"),
    ]:
        records = load_records(path)
        print(f"\n===== {label} TOP RESULTS =====")
        for rank, (record, score) in enumerate(retrieve(model, args.query, records), 1):
            print(f"\n{rank}. page={record['page']} | chunk={record['chunk_id']} | score={score:.4f}")
            print(record["text"][:900].replace("\n", " "))

if __name__ == "__main__":
    main()
