# Mana Dale hybrid retrieval test

This step adds a standalone diagnostic script. It does not overwrite your existing `test_retrieval.py`, embeddings, or agent code.

## What it compares
- Semantic retrieval: your existing Sentence Transformer vectors and cosine similarity.
- BM25: keyword retrieval, including exact numeric tokens such as `680` and `6`.
- Hybrid RRF: combines the two rankings using Reciprocal Rank Fusion (RRF, k=60).

BM25 is implemented directly in Python, so this script does not require installing another package.

## Run
1. Extract `test_hybrid_retrieval.py` into `C:\lead_agent`.
2. Activate your virtual environment:

   `\.venv\Scripts\Activate.ps1`

3. Run:

   `python test_hybrid_retrieval.py --query "680 units"`

4. Also run:

   `python test_hybrid_retrieval.py --query "6 towers"`

5. Finally run:

   `python test_hybrid_retrieval.py --query "What facilities are available in the clubhouse?"`

Send the HYBRID RRF TOP 3 sections for these queries. Also keep the BM25 TOP 3 sections visible so we can diagnose ranking behaviour.

## Important
A high keyword match is not proof that a fact is correct. Check the returned chunk text against the brochure. This is an experiment, not yet the final production retrieval pipeline.
