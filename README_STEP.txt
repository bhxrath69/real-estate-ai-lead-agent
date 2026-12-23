# Mana Dale BM25 query-expansion experiment

## What this tests
This experiment compares the existing BM25 query with a second BM25 query that
adds a small set of brochure-specific terms for each of the same 15 evaluation
questions.

It runs against both:
- `fixed_embeddings.json`
- `section_embeddings.json`

The experiment reports page-level Top-3 hit rate. A HIT means at least one of
the expected brochure pages appears in the top three distinct pages.

## What it does not change
- Does not edit `kb.py`.
- Does not edit `evaluate_retrieval.py`.
- Does not change the agent's live retrieval behavior.
- Does not generate new embeddings.
- Does not claim that retrieval hit rate equals answer correctness.

## Files needed
Place `evaluate_query_expansion.py` in `C:\lead_agent`, beside:
- `fixed_embeddings.json`
- `section_embeddings.json`

## Run in PowerShell
```powershell
cd C:\lead_agent
.\.venv\Scripts\Activate.ps1
python evaluate_query_expansion.py
```

## How to interpret
Compare Original BM25 and Expanded BM25 for each question and in the final
summary. If expansion improves some questions but hurts others, do not enable
it globally yet. Inspect the changed questions and decide whether to use
targeted expansion only for the relevant query categories.

The expansion terms are search vocabulary only. They must not be treated as
verified project facts by the answer-generation stage.
