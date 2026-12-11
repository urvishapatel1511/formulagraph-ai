import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DATA_DIR = Path(os.getenv("FG_DATA_DIR", str(BASE_DIR / "data"))).resolve()
UPLOAD_DIR = DATA_DIR / "uploads"
DB_PATH = os.getenv("FG_DB_PATH", str(DATA_DIR / "formulagraph.rl"))
MAX_UPLOAD_BYTES = int(os.getenv("FG_MAX_UPLOAD_MB", "25")) * 1024 * 1024
CORS_ORIGINS = [o.strip() for o in os.getenv("FG_CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()]
FRONTEND_DIST = BASE_DIR.parent / "frontend" / "dist"

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "").strip().lower()
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
