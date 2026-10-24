"""Settings for the solver-ticket app. Reads .env, falls back to sane defaults."""

import os

from dotenv import load_dotenv

load_dotenv()


class Settings:
    # Chunking (solver-ticket uses bigger chunks than the base repo)
    CHUNK_SIZE: int = int(os.getenv("SOLVER_CHUNK_SIZE", "1200"))
    CHUNK_OVERLAP: int = int(os.getenv("SOLVER_CHUNK_OVERLAP", "150"))
    PARENT_MAX_CHARS: int = int(os.getenv("SOLVER_PARENT_MAX_CHARS", "2000"))

    # Hybrid retrieval weights
    W_VECTOR: float = float(os.getenv("SOLVER_W_VECTOR", "0.6"))
    W_KEYWORD: float = float(os.getenv("SOLVER_W_KEYWORD", "0.4"))
    EXACT_BONUS: float = float(os.getenv("SOLVER_EXACT_BONUS", "0.15"))
    CODE_BONUS: float = float(os.getenv("SOLVER_CODE_BONUS", "0.25"))
    TOP_K: int = int(os.getenv("SOLVER_TOP_K", "5"))
    QUERIES_MAX: int = int(os.getenv("SOLVER_QUERIES_MAX", "3"))

    # Note dedupe threshold (cosine similarity on note embeddings)
    NOTE_CONFLICT_THRESHOLD: float = float(os.getenv("SOLVER_NOTE_CONFLICT_THRESHOLD", "0.82"))

    # Which LLM runs each job (falls back to repo-level LLM_MODEL)
    ROUTER_MODEL: str = os.getenv("SOLVER_ROUTER_MODEL", "") or os.getenv("LLM_MODEL", "gpt-4o-mini")
    ANALYSIS_MODEL: str = os.getenv("SOLVER_ANALYSIS_MODEL", "") or os.getenv("LLM_MODEL", "gpt-4o-mini")
