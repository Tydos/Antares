"""Pick the LLM and embedding providers from config, so callers never name a vendor."""

from src.config import settings
from src.inference.embeddings import HuggingFaceEmbeddingService
from src.inference.llm_adapters import HuggingFaceAdapter, LLMAdapter
from src.inference.openai_adapter import OpenAIAdapter
from src.inference.openai_embeddings import OpenAIEmbeddingService
from src.interfaces import EmbedderProtocol


def uses_openai_llm() -> bool:
    """Return True when LLM calls are configured to go to OpenAI."""
    return settings.llm_provider.strip().lower() == "openai"


def uses_openai_embeddings() -> bool:
    """Return True when embedding calls are configured to go to OpenAI."""
    return settings.embed_provider.strip().lower() == "openai"


def create_embedder() -> EmbedderProtocol:
    """Build the embedding service named by ``settings.embed_provider``."""
    if uses_openai_embeddings():
        return OpenAIEmbeddingService()
    return HuggingFaceEmbeddingService()


def embed_model_name() -> str:
    """Return the embedding model id in use, for run metadata."""
    if uses_openai_embeddings():
        return settings.openai_embed_model
    return settings.hf_embed_model


def judge_model_name() -> str:
    """Return the judge model id in use, for run metadata and the UI."""
    if uses_openai_llm():
        return settings.openai_judge_model
    return settings.hf_judge_model


def judge_max_tokens() -> int:
    """Return the token budget for judge and gold-set calls."""
    if uses_openai_llm():
        return settings.openai_max_tokens
    return settings.hf_judge_max_tokens


def judge_available() -> bool:
    """Return True when the configured judge provider has an API key."""
    if uses_openai_llm():
        return bool(settings.openai_api_key.strip())
    return bool(settings.hf_token.strip())


def create_judge_adapter(timeout: int = 90) -> LLMAdapter:
    """Build the LLM used for judging answers and writing gold-set questions.

    Raises:
        RuntimeError: If the configured provider has no API key.
    """
    if not judge_available():
        key_name = "OPENAI_API_KEY" if uses_openai_llm() else "HF_TOKEN"
        raise RuntimeError(f"{key_name} is not configured.")
    if uses_openai_llm():
        return OpenAIAdapter(
            model=settings.openai_judge_model, token=settings.openai_api_key, timeout=timeout
        )
    return HuggingFaceAdapter(
        model=settings.hf_judge_model, token=settings.hf_token, timeout=timeout
    )
