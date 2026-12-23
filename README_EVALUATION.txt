# Mana Dale retrieval evaluation

## What this script does
Runs 15 brochure questions against both `fixed_embeddings.json` and
`section_embeddings.json`. It compares semantic retrieval, BM25, and the
current equal-weight RRF baseline. It prints the top 3 distinct brochure pages
for each method and the Top-3 Hit Rate.

## Install / run
Keep `evaluate_retrieval.py` in `C:\lead_agent`, alongside:
- `fixed_embeddings.json`
- `section_embeddings.json`

Activate your environment and run:

```powershell
.\.venv\Scripts\Activate.ps1
python evaluate_retrieval.py
```

It uses the already-installed `sentence-transformers` and NumPy packages.
The BM25 calculation is implemented inside this script, so it does not require
another package.

## Important benchmark note
The expected page numbers are provisional and based on the current extraction
and retrieval tests. Check the brochure pages before treating the score as a
formal benchmark. A hit means at least one expected page appears in the top 3.
The script removes duplicate pages from the top 3 so one page with multiple
chunks cannot occupy every result.

The RRF candidate pool is top 10 from semantic and top 10 from BM25, then
fused using k=60 and equal weights. This is a baseline, not weighted RRF.
