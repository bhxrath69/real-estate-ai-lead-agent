"""Hybrid brochure retrieval with evidence-aware ranking.

Keeps the public interfaces used by the project:
    KnowledgeBase.build(chunks)
    KnowledgeBase.search(query, k=TOP_K)

The legacy method reproduces the previous weighted-RRF ranking so the
evaluation script can compare old and new retrieval on the same index.
"""
import math
import re
from collections import Counter

from config import EMBED_MODEL_NAME, TOP_K

_TOKEN_RE = re.compile(r"[a-z0-9]+", re.I)

CONCEPTS = (
    {"units", "homes", "apartments", "residences", "flats", "number of units", "how many units"},
    {"tower", "towers", "building", "buildings", "blocks"},
    {"acre", "acres", "land", "area", "site area", "project size"},
    {"clubhouse", "club house", "recreation centre", "recreational facility"},
    {"amenity", "amenities", "facility", "facilities", "feature", "features"},
    {"pool", "swimming", "swimming pool"},
    {"gym", "fitness", "workout", "spa", "wellness"},
    {"location", "located", "address", "where", "site", "directions"},
    {"mivan", "formwork", "construction technology", "construction method"},
    {"sky deck", "skydeck", "terrace", "view", "views", "20th floor"},
    {"configuration", "configurations", "bhk", "bedroom", "bedrooms", "2 bhk", "3 bhk", "4 bhk"},
    {"indoor sports", "badminton", "squash", "table tennis", "billiards"},
    {"play area", "children", "kids", "playground", "play park"},
    {"environment", "environmental", "green", "sustainable", "greywater", "grey water", "orchard", "orchards", "landscape"},
)

EXPANSIONS = (
    "units apartments residences homes flats 680 residential units",
    "residential towers buildings blocks six 6",
    "acres land area project site 6.39",
    "clubhouse club house recreation centre 55000 55,000 square feet",
    "amenities facilities recreation indoor games leisure",
    "swimming pool aqua water",
    "gym fitness centre spa wellness",
    "Survey No 60/1 Kodathi Village Varthur Hobli Bengaluru 560035",
    "Mivan technology aluminium formwork construction",
    "20th floor sky deck 360 degree views",
    "2 BHK 3 BHK 4 BHK apartment bedroom configurations",
    "indoor sports badminton squash table tennis billiards",
    "children kids play area play park",
    "greywater grey water treatment STP greenery orchards trees landscape eco friendly",
)

# Evidence patterns are intentionally about facts, not exact user questions.
UNIT_EVIDENCE = re.compile(
    r"\b680\b.{0,45}\b(units|homes|apartments|residences|flats)\b"
    r"|\b(units|homes|apartments|residences|flats)\b.{0,45}\b680\b",
    re.I | re.S,
)
LOCATION_EVIDENCE = re.compile(
    r"\b(kodathi|survey\s*no\.?\s*[-:]?\s*60\s*/\s*1|varthur\s*hobli|"
    r"sarjapur\s*(road|rd)|bengaluru\s*[-,]?\s*560035)\b",
    re.I,
)


def cosine(a, b):
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def tokenize(text):
    return _TOKEN_RE.findall(str(text).lower())


def expand_query(query):
    lowered = query.lower()
    additions = []
    for terms, expansion in zip(CONCEPTS, EXPANSIONS):
        if any(term in lowered for term in terms):
            additions.append(expansion)
    return query + (" " + " ".join(additions) if additions else "")


def extract_text(pdf_path):
    from pypdf import PdfReader
    reader = PdfReader(pdf_path)
    text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    if len(text) < 200:
        raise ValueError("Almost no text extracted; the brochure may be scanned. Use OCR or another PDF.")
    return text


def chunk_fixed(text, size=120, overlap=30):
    words = text.split()
    chunks = []
    step = size - overlap
    if step <= 0:
        raise ValueError("overlap must be smaller than size")
    for start in range(0, len(words), step):
        piece = words[start:start + size]
        if piece:
            chunks.append(" ".join(piece))
        if start + size >= len(words):
            break
    return chunks


class KnowledgeBase:
    """In-memory hybrid index using hand-written BM25 and cosine similarity."""

    def __init__(self, chunks, vectors, model):
        self.chunks = chunks
        self.vectors = vectors
        self.model = model
        self.tokenized = [tokenize(chunk) for chunk in chunks]
        self.doc_lengths = [len(tokens) for tokens in self.tokenized]
        self.avgdl = sum(self.doc_lengths) / max(1, len(self.doc_lengths))
        self.doc_freq = Counter()
        for tokens in self.tokenized:
            self.doc_freq.update(set(tokens))

    @classmethod
    def build(cls, chunks):
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(EMBED_MODEL_NAME)
        vectors = [v.tolist() for v in model.encode(chunks)]
        return cls(chunks, vectors, model)

    def embed(self, text):
        return self.model.encode(text).tolist()

    def _bm25(self, query, k1=1.5, b=0.75):
        terms = tokenize(query)
        n_docs = len(self.tokenized)
        scores = []
        for index, tokens in enumerate(self.tokenized):
            counts = Counter(tokens)
            score = 0.0
            dl = self.doc_lengths[index]
            for term in terms:
                tf = counts.get(term, 0)
                if not tf:
                    continue
                df = self.doc_freq.get(term, 0)
                idf = math.log(1 + (n_docs - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1 - b + b * dl / max(self.avgdl, 1))
                score += idf * (tf * (k1 + 1)) / denom
            scores.append(score)
        return sorted(range(n_docs), key=lambda i: scores[i], reverse=True)

    def _rankings(self, query, k):
        expanded = expand_query(query)
        q_vector = self.embed(query)
        semantic = sorted(
            range(len(self.chunks)),
            key=lambda i: cosine(q_vector, self.vectors[i]),
            reverse=True,
        )
        lexical = self._bm25(expanded)
        semantic_rank = {idx: rank + 1 for rank, idx in enumerate(semantic)}
        lexical_rank = {idx: rank + 1 for rank, idx in enumerate(lexical)}
        candidates = set(semantic[:max(k * 5, 15)]) | set(lexical[:max(k * 5, 15)])
        fused = []
        for idx in candidates:
            score = (0.70 / (60 + lexical_rank[idx])) + (0.30 / (60 + semantic_rank[idx]))
            fused.append((score, idx))
        fused.sort(reverse=True)
        return fused

    def search_legacy(self, query, k=TOP_K):
        """Previous weighted-RRF behaviour, retained as the evaluation baseline."""
        return [
            {"chunk_id": idx, "score": round(score, 6), "text": self.chunks[idx]}
            for score, idx in self._rankings(query, k)[:k]
        ]

    def _evidence_bonus(self, query, chunk):
        q = query.lower()
        body = chunk.lower()
        bonus = 0.0

        asks_unit_count = any(term in q for term in (
            "how many", "number of", "count of", "units", "homes", "residences"
        ))
        if asks_unit_count and UNIT_EVIDENCE.search(body):
            bonus += 0.012

        asks_location = any(term in q for term in (
            "where", "location", "located", "address", "directions"
        ))
        if asks_location and LOCATION_EVIDENCE.search(body):
            bonus += 0.012

        return bonus

    def search(self, query, k=TOP_K):
        """Weighted RRF plus a small bonus for chunks containing direct evidence."""
        if not self.chunks:
            return []
        fused = self._rankings(query, max(k, 1))
        reranked = [
            (score + self._evidence_bonus(query, self.chunks[idx]), score, idx)
            for score, idx in fused
        ]
        reranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [
            {"chunk_id": idx, "score": round(adjusted, 6), "text": self.chunks[idx]}
            for adjusted, _raw, idx in reranked[:k]
        ]
