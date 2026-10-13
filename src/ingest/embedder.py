"""Embedding backends. NOTE: this file is duplicated in src/retrieve/ and src/api/app/ so each container is self-contained.

Keep the copies identical (`make sync-embedder` copies ingest -> retrieve, api).
"""
import math
import re
import zlib


class HashEmbedder:
    """Deterministic bag-of-words hashing embedder. For smoke tests ONLY (EMBED_MODEL=stub)."""

    def __init__(self, dim=256):
        self.dim = dim

    def _vec(self, text):
        v = [0.0] * self.dim
        for token in re.findall(r"[a-z0-9']+", text.lower()):
            v[zlib.crc32(token.encode()) % self.dim] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / norm for x in v]

    def embed_documents(self, texts):
        return [self._vec(t) for t in texts]

    def embed_queries(self, texts):
        return [self._vec(t) for t in texts]


class SentenceTransformerEmbedder:
    """Real embeddings, e.g. Qwen/Qwen3-Embedding-0.6B (frozen, not trained)."""

    def __init__(self, model_name):
        from sentence_transformers import SentenceTransformer  # heavy import, load lazily
        self.model = SentenceTransformer(model_name)

    def embed_documents(self, texts):
        return self.model.encode(texts, normalize_embeddings=True, batch_size=32,
                                 show_progress_bar=False).tolist()

    def embed_queries(self, texts):
        kwargs = {}
        if "query" in (getattr(self.model, "prompts", None) or {}):
            kwargs["prompt_name"] = "query"  # Qwen3-Embedding uses a query instruction prompt
        return self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False,
                                 **kwargs).tolist()


def get_embedder(model_name):
    return HashEmbedder() if model_name == "stub" else SentenceTransformerEmbedder(model_name)


def collection_name(model_name, base="peer_posts"):
    """One collection per embedding model so vectors of different sizes never mix."""
    slug = re.sub(r"[^a-zA-Z0-9]+", "_", model_name).strip("_").lower()
    return f"{base}__{slug}"[:60]
