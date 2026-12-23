"""Create local Sentence Transformer embeddings for both chunking experiments."""
import json
from pathlib import Path
from sentence_transformers import SentenceTransformer

MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
INPUTS = {
    "fixed_chunks.json": "fixed_embeddings.json",
    "section_chunks.json": "section_embeddings.json",
}

def main():
    print(f"Loading embedding model: {MODEL_NAME}")
    print("The first run may download the model and take a few minutes.")
    model = SentenceTransformer(MODEL_NAME)

    for input_name, output_name in INPUTS.items():
        source = Path(input_name)
        if not source.exists():
            raise SystemExit(f"Missing {input_name}. Run prepare_knowledge_base.py first.")

        chunks = json.loads(source.read_text(encoding="utf-8"))
        if not chunks:
            raise SystemExit(f"{input_name} contains no chunks.")

        texts = [item["text"] for item in chunks]
        vectors = model.encode(
            texts,
            convert_to_numpy=True,
            normalize_embeddings=True,
            show_progress_bar=True,
        )

        records = []
        for chunk, vector in zip(chunks, vectors):
            records.append({
                **chunk,
                "embedding": vector.tolist()
            })

        Path(output_name).write_text(
            json.dumps(records, ensure_ascii=False),
            encoding="utf-8"
        )
        print(f"Created {output_name}: {len(records)} vectors, dimension {vectors.shape[1]}")

    print("Embedding generation complete.")

if __name__ == "__main__":
    main()
