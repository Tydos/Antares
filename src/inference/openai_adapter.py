"""OpenAI Chat Completions client that implements the shared LLMAdapter interface."""

import httpx

from src.config import settings
from src.inference.llm_adapters import LLMAdapter, _check_response_auth


class OpenAIAdapter(LLMAdapter):
    """Generate text with the OpenAI Chat Completions API."""

    def __init__(self, model: str, token: str, timeout: int | None = None) -> None:
        """Create the HTTP client.

        Args:
            model: OpenAI model id, e.g. ``settings.openai_chat_model``.
            token: OpenAI API key.
            timeout: Request timeout in seconds; defaults to ``settings.openai_timeout``.
        """
        self._model = model
        self._url = f"{settings.openai_base_url}/chat/completions"
        self._client = httpx.AsyncClient(
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout or settings.openai_timeout,
        )

    async def generate(self, messages: list[dict], max_tokens: int, temperature: float) -> str:
        """Send chat messages and return the reply text.

        Args:
            messages: Chat messages with ``role`` and ``content``; system messages pass through.
            max_tokens: Upper bound on generated tokens, sent as ``max_completion_tokens``.
            temperature: Sent only when ``settings.openai_send_temperature`` is true, because
                some OpenAI models reject a custom temperature.

        Returns:
            The first choice's text, stripped; empty string when the model returns none.

        Raises:
            LLMAuthError: On HTTP 401 or 403.
            httpx.HTTPStatusError: On any other error status.
        """
        payload: dict = {
            "model": self._model,
            "messages": messages,
            "max_completion_tokens": max_tokens,
        }
        if settings.openai_send_temperature:
            payload["temperature"] = temperature

        response = await self._client.post(self._url, json=payload)
        _check_response_auth(response)
        response.raise_for_status()
        choices = response.json().get("choices") or []
        if not choices:
            return ""
        return (choices[0].get("message", {}).get("content") or "").strip()
