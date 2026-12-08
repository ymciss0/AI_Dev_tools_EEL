"""All settings come from environment variables (see .env.example)."""
import os


def _get(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


# "openai" uses any OpenAI-compatible API (OpenAI, Azure, Ollama, vLLM...).
# "mock" runs with no API key: rule-based extraction and hashing embeddings.
LLM_PROVIDER = _get("LLM_PROVIDER", "openai" if _get("OPENAI_API_KEY") else "mock")
OPENAI_API_KEY = _get("OPENAI_API_KEY")
OPENAI_BASE_URL = _get("OPENAI_BASE_URL") or None
LLM_MODEL = _get("LLM_MODEL", "gpt-4o-mini")

# Embeddings (app/embeddings.py). Main choice: "local" = BAAI/bge-small-en-v1.5 run on
# this machine with fastembed, so documents are never sent to an API.
# "mock" (hashed words) is only for offline tests; "openai" only if set on purpose.
EMBED_PROVIDER = _get("EMBED_PROVIDER", "mock" if LLM_PROVIDER == "mock" else "local")
EMBED_MODEL = _get("EMBED_MODEL", "text-embedding-3-small" if EMBED_PROVIDER == "openai"
                   else "BAAI/bge-small-en-v1.5")
FASTEMBED_CACHE_PATH = _get("FASTEMBED_CACHE_PATH", os.path.expanduser("~/.cache/fastembed"))

# Vector store (app/store.py): FAISS, one folder per browser session under STORE_DIR.
# Folders not used for STORE_TTL_HOURS are deleted (privacy).
STORE_DIR = _get("STORE_DIR", ".vectorstore")
STORE_TTL_HOURS = float(_get("STORE_TTL_HOURS", "24"))

# Reranker (app/rerank.py): FAISS top RERANK_CANDIDATES -> cross-encoder -> top TOP_K.
# "local" runs on this machine; "none" keeps the FAISS order (offline tests).
RERANKER = _get("RERANKER", "none" if EMBED_PROVIDER == "mock" else "local")
RERANK_MODEL = _get("RERANK_MODEL", "Xenova/ms-marco-MiniLM-L-6-v2")
RERANK_CANDIDATES = int(_get("RERANK_CANDIDATES", "10"))

TOP_K = int(_get("TOP_K", "3"))
# Gap detection (app/match.py). Cosine score of the best chunk for a requirement:
#   >= MATCH_THRESHOLD -> covered;  WEAK_THRESHOLD..MATCH_THRESHOLD -> weak;  below -> gap.
# bge values from our labeled sample: real matches 0.69+, real gaps up to 0.665,
# non-tech CVs (two versions of a store manager CV) up to 0.611. Depends on the model:
# bge scores run higher than OpenAI's.
MATCH_THRESHOLD = float(_get("MATCH_THRESHOLD",
                             {"local": "0.68", "openai": "0.40"}.get(EMBED_PROVIDER, "0.20")))
WEAK_THRESHOLD = float(_get("WEAK_THRESHOLD",
                            "0.62" if EMBED_PROVIDER == "local" else str(MATCH_THRESHOLD)))
