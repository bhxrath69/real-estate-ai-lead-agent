RETRIEVAL UPGRADE — install and evaluate

Files
- kb.py: replacement hybrid retriever.
- evaluate_retrieval.py: compares the previous weighted-RRF ranking and the new
  evidence-aware ranking on the same 15 questions and same chunks.

What changed
1. The previous ranker fused BM25 and semantic ranks with weighted reciprocal
   rank fusion: 70% lexical and 30% semantic. RRF scores are ranking scores,
   not probabilities or confidence values.
2. The new ranker preserves that fusion, then adds a small evidence bonus only
   when a question is asking about unit count or location and a chunk contains
   direct brochure evidence (680 units / Kodathi / Survey No / Bengaluru etc.).
3. `search_legacy()` preserves the previous ranking so the evaluation compares
   old and new without building two embedding indexes.

Install
1. Back up your current kb.py:
   Copy-Item .\kb.py .\kb_backup_before_evidence.py
2. Extract this ZIP into your C:\lead_agent project folder and overwrite kb.py.
3. Keep evaluate_retrieval.py in the same folder.
4. Run:
   python test_offline.py
5. Then run:
   python evaluate_retrieval.py

Important
- The evaluation is a small project-specific test, not proof of general
  retrieval quality. Check the printed top-3 for any misses.
- This version uses the same raw-PDF extraction and 120-word chunks as the
  current live KB. It does not change brochure extraction, agent.py, tools.py,
  database, or UI.
- If the unit-count or address evidence is not present in a chunk because the
  PDF text extraction differs, the evidence bonus cannot help; inspect the
  brochure text and printed results before changing patterns.
