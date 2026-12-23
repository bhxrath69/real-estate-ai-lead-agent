MANA DALE RETRIEVAL FIX EXPERIMENT
=================================

This package replaces your existing evaluate_retrieval.py with an improved
evaluation script. It does NOT overwrite your other project files.

WHAT CHANGED
------------
The script now compares four methods using one consistent BM25 implementation:

1. Semantic retrieval
2. BM25 keyword retrieval
3. Equal-weight RRF (1:1)
4. Weighted RRF (default semantic:BM25 = 1:2)

Weighted RRF gives BM25 twice the contribution of semantic retrieval.
It is an experiment, not a guaranteed improvement.

INSTALL
-------
1. Extract evaluate_retrieval.py into C:\lead_agent.
2. Keep these files in the same folder:
   - fixed_embeddings.json
   - section_embeddings.json
3. Replace the old evaluate_retrieval.py when Windows asks.
4. Run:

   .\.venv\Scripts\Activate.ps1
   python evaluate_retrieval.py

OPTIONAL SETTINGS
-----------------
Try a different weighting:

   python evaluate_retrieval.py --semantic-weight 1 --bm25-weight 3

Use a larger candidate pool:

   python evaluate_retrieval.py --candidate-k 20

WHAT TO SEND BACK
-----------------
Send the complete output, especially the TOP-3 HIT RATE and COMPARISON SUMMARY.

IMPORTANT
---------
The expected page numbers are provisional and based on the current brochure
extraction. Verify them against the brochure before reporting a formal score.

This script evaluates whether a relevant page appears in the top 3. It does
not measure answer correctness or factual faithfulness. Also, this is still
page-level retrieval evaluation, not a full RAG answer-quality evaluation.
