"""Knowledge base: PDF text -> chunks -> embeddings -> cosine search (cosine written by hand).

Heavy imports (pypdf, sentence-transformers) are inside functions, so the offline tests run without them.
"""
import math
import re

from config import EMBED_MODEL_NAME, TOP_K


def cosine(a, b):
    """cos(a, b) = a . b / (|a| |b|). Returns 0.0 for a zero vector instead of dividing by zero."""
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0 or norm_b == 0:
        return 0.0
    return dot / (norm_a * norm_b)


def extract_text(pdf_path):
    from pypdf import PdfReader

    reader = PdfReader(pdf_path)
    text = "\n".join((page.extract_text() or "") for page in reader.pages).strip()
    if len(text) < 200:
        raise ValueError("Almost no text extracted; the brochure may be scanned. Use OCR or another PDF.")
    return text


def chunk_fixed(text, size=120, overlap=30):
    """Fixed-size chunks in words, with overlap between neighbours."""
    words = text.split()
    chunks = []
    step = size - overlap
    for start in range(0, len(words), step):
        piece = words[start:start + size]
        chunks.append(" ".join(piece))
        if start + size >= len(words):
            break
    return chunks


HEADING = re.compile(r"^(#{1,3}\s+.+|[A-Z][A-Za-z ,&/\-]{2,60})$")


def chunk_by_section(text, min_words=20):
    """Heuristic: start a new chunk at a heading-like line, once the current chunk has enough words.
    Check its output on the real brochure. Crude headings are a known limitation."""
    sections, current = [], []
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if HEADING.match(line) and current and len(" ".join(current).split()) >= min_words:
            sections.append(" ".join(current))
            current = [line]
        else:
            current.append(line)
    if current:
        sections.append(" ".join(current))
    return sections


class KnowledgeBase:
    """Plain Python list of vectors. Search is a linear scan: fine for one brochure."""

    def __init__(self, chunks, vectors, model):
        self.chunks = chunks
        self.vectors = vectors
        self.model = model

    @classmethod
    def build(cls, chunks):
        from sentence_transformers import SentenceTransformer

        model = SentenceTransformer(EMBED_MODEL_NAME)
        vectors = [v.tolist() for v in model.encode(chunks)]
        return cls(chunks, vectors, model)

    def embed(self, text):
        return self.model.encode(text).tolist()

    def search(self, query, k=TOP_K):
        q = self.embed(query)
        scored = [(cosine(q, vec), i) for i, vec in enumerate(self.vectors)]
        scored.sort(reverse=True)
        return [
            {"chunk_id": i, "score": round(score, 3), "text": self.chunks[i]}
            for score, i in scored[:k]
        ]
