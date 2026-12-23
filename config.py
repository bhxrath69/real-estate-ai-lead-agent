"""Central settings. Secrets come from environment variables, never from code."""
import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = os.getenv("DB_PATH", str(BASE_DIR / "leads.db"))
BROCHURE_PATH = os.getenv("BROCHURE_PATH", str(BASE_DIR / "brochure.pdf"))

# Gemini Developer API configuration.
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")

MAX_AGENT_STEPS = 6          # hard cap on model calls per caller message
EMBED_MODEL_NAME = "paraphrase-multilingual-MiniLM-L12-v2"
TOP_K = 3
