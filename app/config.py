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

# Vector DB. If CHROMA_HOST is set we use the Chroma server (docker compose).
# Otherwise: local Chroma if installed, else a simple in-memory store.
CHROMA_HOST = _get("CHROMA_HOST")
CHROMA_PORT = int(_get("CHROMA_PORT", "8000"))
CHROMA_PATH = _get("CHROMA_PATH", ".chroma")

TOP_K = int(_get("TOP_K", "3"))
# Similarity needed to call a requirement "covered". Depends on the embedding model
# (bge scores run higher than OpenAI's). Temporary: steps 5-6 add a reranker.
MATCH_THRESHOLD = float(_get("MATCH_THRESHOLD",
                             {"local": "0.65", "openai": "0.40"}.get(EMBED_PROVIDER, "0.20")))
