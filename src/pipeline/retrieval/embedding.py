"""Embedding helper shared by ingestion and retrieval."""

from src.llm.client import get_embedder


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed texts with the configured embedder (blocking)."""
    return get_embedder().encode(texts, convert_to_numpy=True).tolist()
