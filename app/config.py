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
EMBED_MODEL = _get("EMBED_MODEL", "text-embedding-3-small")

# Vector DB. If CHROMA_HOST is set we use the Chroma server (docker compose).
# Otherwise: local Chroma if installed, else a simple in-memory store.
CHROMA_HOST = _get("CHROMA_HOST")
CHROMA_PORT = int(_get("CHROMA_PORT", "8000"))
CHROMA_PATH = _get("CHROMA_PATH", ".chroma")

TOP_K = int(_get("TOP_K", "3"))
# Similarity needed to call a requirement "covered". Tune it on your test cases.
MATCH_THRESHOLD = float(_get("MATCH_THRESHOLD", "0.40" if LLM_PROVIDER != "mock" else "0.20"))
