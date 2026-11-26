import hashlib
import math
import re

import httpx

from app.core.config import Settings
from app.llm.pii import PiiRedactor


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity between two equal-length vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = sum(a * b for a, b in zip(vec_a, vec_b, strict=False))
    norm_a = math.sqrt(sum(a * a for a in vec_a))
    norm_b = math.sqrt(sum(b * b for b in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _deterministic_embedding(text: str, dimensions: int) -> list[float]:
    """Generate a deterministic L2-normalized feature-hashed text embedding."""
    dim = max(32, dimensions)
    vec = [0.0] * dim
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    features: list[str] = list(tokens)
    for tok in tokens:
        if len(tok) >= 3:
            for idx in range(len(tok) - 2):
                features.append(tok[idx : idx + 3])

    if not features:
        return vec

    for feat in features:
        digest = hashlib.blake2b(feat.encode("utf-8"), digest_size=8).digest()
        bucket = int.from_bytes(digest[:4], "big") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[bucket] += sign

    norm = math.sqrt(sum(val * val for val in vec))
    if norm == 0.0:
        return vec
    return [round(val / norm, 6) for val in vec]


class EmbeddingService:
    """Generates dense vector embeddings via deterministic hashing, Ollama, or Gemini."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.redactor = PiiRedactor()

    async def embed_text(self, text: str) -> list[float]:
        """Return a dense embedding vector with graceful deterministic fallback."""
        provider = self.settings.embedding_provider
        dim = self.settings.embedding_dimensions

        if provider == "ollama":
            url = f"{self.settings.ollama_base_url.rstrip('/')}/api/embeddings"
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    res = await client.post(
                        url,
                        json={"model": self.settings.ollama_default_model, "prompt": text},
                    )
                    res.raise_for_status()
                    data = res.json()
                    emb = data.get("embedding")
                    if isinstance(emb, list) and emb:
                        return [float(x) for x in emb]
            except (httpx.HTTPError, ValueError):
                pass

        elif provider == "gemini" and self.settings.gemini_api_key.strip():
            clean_text = (
                self.redactor.redact(text).redacted_text
                if self.settings.llm_redact_pii_for_cloud
                else text
            )
            url = (
                "https://generativelanguage.googleapis.com/v1beta/models/"
                "text-embedding-004:embedContent"
            )
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    res = await client.post(
                        url,
                        headers={"x-goog-api-key": self.settings.gemini_api_key.strip()},
                        json={"content": {"parts": [{"text": clean_text}]}},
                    )
                    res.raise_for_status()
                    data = res.json()
                    values = data.get("embedding", {}).get("values")
                    if isinstance(values, list) and values:
                        return [float(x) for x in values]
            except (httpx.HTTPError, ValueError):
                pass

        return _deterministic_embedding(text, dim)
