"""OpenAI Embeddings API client that implements the shared embedder interface."""

import asyncio

import httpx

from src.config import settings
from src.inference.embeddings import validate_embedding_batch

_RETRY_STATUSES = (429, 500, 502, 503, 504)
_MAX_ATTEMPTS = 3


class OpenAIEmbeddingError(Exception):
    """Raised when the OpenAI embeddings request fails."""


class OpenAIEmbeddingAuthError(OpenAIEmbeddingError):
    """Raised when the OpenAI API key is missing or rejected."""


class OpenAIEmbeddingService:
    """Generate embeddings with OpenAI, sized to ``settings.embed_dim`` via ``dimensions``."""

    def __init__(self) -> None:
        """Create the HTTP client.

        Raises:
            OpenAIEmbeddingAuthError: If ``settings.openai_api_key`` is empty.
        """
        if not settings.openai_api_key:
            raise OpenAIEmbeddingAuthError("OPENAI_API_KEY is not set.")
        self._url = f"{settings.openai_base_url}/embeddings"
        self._client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {settings.openai_api_key}"},
            timeout=settings.openai_timeout,
        )

    async def _fetch_embeddings(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": settings.openai_embed_model,
            "input": texts,
            "dimensions": settings.embed_dim,
            "encoding_format": "float",
        }
        for attempt in range(_MAX_ATTEMPTS):
            is_last_attempt = attempt == _MAX_ATTEMPTS - 1
            try:
                response = await self._client.post(self._url, json=payload)
            except httpx.RequestError as exc:
                if is_last_attempt:
                    raise OpenAIEmbeddingError(f"Embedding request failed: {exc}") from exc
                await asyncio.sleep(2**attempt)
                continue

            if response.status_code in (401, 403):
                raise OpenAIEmbeddingAuthError("OpenAI API key is invalid or unauthorized")
            if response.status_code in _RETRY_STATUSES and not is_last_attempt:
                await asyncio.sleep(2**attempt)
                continue
            if response.status_code >= 400:
                raise OpenAIEmbeddingError(
                    f"OpenAI embeddings returned status {response.status_code}"
                )

            rows = sorted(response.json().get("data") or [], key=lambda row: row["index"])
            vectors = [row["embedding"] for row in rows]
            validate_embedding_batch(texts, vectors)
            return vectors

        raise OpenAIEmbeddingError("Failed to fetch embeddings after retries")

    async def embed(self, texts: list[str], batch_size: int | None = None) -> list[list[float]]:
        """Embed texts in batches, keeping input order.

        Args:
            texts: Input strings to embed. Empty strings are rejected by OpenAI.
            batch_size: Texts per request; defaults to ``settings.openai_embed_batch_size``.

        Returns:
            One vector of length ``settings.embed_dim`` per input text.

        Raises:
            ValueError: If ``batch_size`` is not a positive integer.
            OpenAIEmbeddingAuthError: If the API key is rejected.
            OpenAIEmbeddingError: If a request fails after retries.
            InvalidEmbeddingDimensions: If the response has the wrong count or length.
        """
        if not texts:
            return []
        size = batch_size or settings.openai_embed_batch_size
        if size < 1:
            raise ValueError("Batch size must be a positive integer.")
        batches = [texts[i : i + size] for i in range(0, len(texts), size)]
        results = await asyncio.gather(*[self._fetch_embeddings(batch) for batch in batches])
        return [vector for batch in results for vector in batch]
