"""Tests for the OpenAI adapter, OpenAI embedder, and provider selection."""

from unittest.mock import AsyncMock

import httpx
import pytest

from src.inference import providers
from src.inference.embeddings import InvalidEmbeddingDimensions
from src.inference.llm_adapters import LLMAuthError
from src.inference.openai_adapter import OpenAIAdapter
from src.inference.openai_embeddings import (
    OpenAIEmbeddingAuthError,
    OpenAIEmbeddingError,
    OpenAIEmbeddingService,
)


def _response(status: int, body: dict) -> httpx.Response:
    request = httpx.Request("POST", "https://api.openai.com/v1/test")
    return httpx.Response(status, json=body, request=request)


@pytest.fixture
def openai_settings(monkeypatch):
    monkeypatch.setattr("src.config.settings.openai_api_key", "sk-test")
    monkeypatch.setattr("src.config.settings.embed_dim", 3)
    monkeypatch.setattr("src.inference.openai_embeddings.asyncio.sleep", AsyncMock())


class TestOpenAIAdapter:
    @pytest.mark.asyncio
    async def test_sends_messages_and_returns_text(self, monkeypatch):
        monkeypatch.setattr("src.config.settings.openai_reasoning_effort", "low")
        adapter = OpenAIAdapter(model="m", token="sk-test")
        body = {"choices": [{"message": {"content": "  hello  "}}]}
        adapter._client.post = AsyncMock(return_value=_response(200, body))

        text = await adapter.generate([{"role": "user", "content": "hi"}], 50, 0.2)

        payload = adapter._client.post.call_args.kwargs["json"]
        assert text == "hello"
        assert payload["max_completion_tokens"] == 50
        assert payload["reasoning_effort"] == "low"
        assert "temperature" not in payload

    @pytest.mark.asyncio
    async def test_sends_temperature_when_not_reasoning(self, monkeypatch):
        monkeypatch.setattr("src.config.settings.openai_reasoning_effort", "none")
        adapter = OpenAIAdapter(model="m", token="sk-test")
        adapter._client.post = AsyncMock(return_value=_response(200, {"choices": []}))

        assert await adapter.generate([], 10, 0.3) == ""
        assert adapter._client.post.call_args.kwargs["json"]["temperature"] == 0.3

    @pytest.mark.asyncio
    async def test_raises_auth_error_on_401(self):
        adapter = OpenAIAdapter(model="m", token="bad")
        adapter._client.post = AsyncMock(return_value=_response(401, {}))
        with pytest.raises(LLMAuthError):
            await adapter.generate([], 10, 0.2)


class TestOpenAIEmbeddingService:
    def test_requires_api_key(self, monkeypatch):
        monkeypatch.setattr("src.config.settings.openai_api_key", "")
        with pytest.raises(OpenAIEmbeddingAuthError):
            OpenAIEmbeddingService()

    @pytest.mark.asyncio
    async def test_keeps_order_and_sends_dimensions(self, openai_settings):
        service = OpenAIEmbeddingService()
        body = {
            "data": [{"index": 1, "embedding": [4, 5, 6]}, {"index": 0, "embedding": [1, 2, 3]}]
        }
        service._client.post = AsyncMock(return_value=_response(200, body))

        vectors = await service.embed(["a", "b"])

        assert vectors == [[1, 2, 3], [4, 5, 6]]
        assert service._client.post.call_args.kwargs["json"]["dimensions"] == 3

    @pytest.mark.asyncio
    async def test_batches_requests(self, openai_settings):
        service = OpenAIEmbeddingService()
        service._client.post = AsyncMock(
            return_value=_response(200, {"data": [{"index": 0, "embedding": [1, 2, 3]}]})
        )
        await service.embed(["a", "b", "c"], batch_size=1)
        assert service._client.post.call_count == 3

    @pytest.mark.asyncio
    async def test_retries_429_then_succeeds(self, openai_settings):
        service = OpenAIEmbeddingService()
        ok = _response(200, {"data": [{"index": 0, "embedding": [1, 2, 3]}]})
        service._client.post = AsyncMock(side_effect=[_response(429, {}), ok])
        assert await service.embed(["a"]) == [[1, 2, 3]]

    @pytest.mark.asyncio
    async def test_raises_after_exhausted_retries(self, openai_settings):
        service = OpenAIEmbeddingService()
        service._client.post = AsyncMock(return_value=_response(503, {}))
        with pytest.raises(OpenAIEmbeddingError, match="503"):
            await service.embed(["a"])

    @pytest.mark.asyncio
    async def test_rejects_wrong_dimensions(self, openai_settings):
        service = OpenAIEmbeddingService()
        body = {"data": [{"index": 0, "embedding": [1, 2]}]}
        service._client.post = AsyncMock(return_value=_response(200, body))
        with pytest.raises(InvalidEmbeddingDimensions):
            await service.embed(["a"])


class TestProviders:
    def test_openai_is_selected_by_config(self, openai_settings, monkeypatch):
        monkeypatch.setattr("src.config.settings.llm_provider", "openai")
        monkeypatch.setattr("src.config.settings.embed_provider", "openai")
        assert isinstance(providers.create_embedder(), OpenAIEmbeddingService)
        assert isinstance(providers.create_judge_adapter(), OpenAIAdapter)

    def test_judge_needs_key_for_its_provider(self, monkeypatch):
        monkeypatch.setattr("src.config.settings.llm_provider", "openai")
        monkeypatch.setattr("src.config.settings.openai_api_key", "")
        assert providers.judge_available() is False
        with pytest.raises(RuntimeError, match="OPENAI_API_KEY"):
            providers.create_judge_adapter()

    def test_rag_generator_uses_openai(self, openai_settings, monkeypatch):
        from src.inference.rag_generator import create_rag_generator

        monkeypatch.setattr("src.config.settings.llm_provider", "openai")
        generator = create_rag_generator("claude")
        assert generator.resolved_llm == "openai"
        assert isinstance(generator._llm, OpenAIAdapter)
