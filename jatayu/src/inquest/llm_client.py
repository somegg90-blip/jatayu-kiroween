"""Real LLM backends for the JATAYU inquest crew.

Providers are selected with ``LLM_PROVIDER`` (openai | anthropic | openrouter |
fireworks | local | deterministic). Provider SDKs are optional dependencies
imported lazily so the offline demo works without them installed.
"""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Awaitable, Callable, Protocol

from src.config import Settings, get_settings

logger = logging.getLogger(__name__)

SETTINGS_KEY_FIELD: dict[str, str] = {
    "openai": "openai_api_key",
    "anthropic": "anthropic_api_key",
    "openrouter": "openrouter_api_key",
    "fireworks": "fireworks_api_key",
    "local": "openai_api_key",
}

DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-3-5-haiku-latest",
    "openrouter": "openai/gpt-4o-mini",
    "fireworks": "accounts/fireworks/models/llama-v3p1-8b-instruct",
    "local": "local-model",
}
DEFAULT_BASE_URLS: dict[str, str | None] = {
    "openai": None,
    "anthropic": None,
    "openrouter": "https://openrouter.ai/api/v1",
    "fireworks": "https://api.fireworks.ai/inference/v1",
    "local": None,
}
KEY_ENV: dict[str, str] = {
    "openai": "OPENAI_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "openrouter": "OPENROUTER_API_KEY",
    "fireworks": "FIREWORKS_API_KEY",
    "local": "LOCAL_API_KEY",
}
SUPPORTED_PROVIDERS = tuple(DEFAULT_MODELS) + ("deterministic",)
RETRY_DELAYS = (1, 2, 4)
_NON_RETRYABLE = {"AuthenticationError", "BadRequestError", "PermissionDeniedError", "PermissionError"}
_RETRYABLE = {"RateLimitError", "APIConnectionError", "APITimeoutError"}


class ConfigurationError(RuntimeError):
    """Raised when LLM configuration is missing or invalid."""


class LLMError(RuntimeError):
    """Raised when an LLM request fails after retries."""


class LLMClient(Protocol):
    """Interface implemented by every JATAYU LLM backend."""

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        """Return the raw text completion for the supplied prompts."""
        ...


def estimate_tokens(text: str) -> int:
    """Estimate tokens with a word-based heuristic."""
    return max(1, int(len(text.split()) * 1.3))


def _truncate(text: str, limit: int = 500) -> str:
    """Shorten text for debug logging."""
    return text if len(text) <= limit else f"{text[:limit]}… ({len(text)} chars)"


def _is_non_retryable(exc: Exception) -> bool:
    """Return True for errors that must not be retried."""
    return type(exc).__name__ in _NON_RETRYABLE


def _is_retryable(exc: Exception) -> bool:
    """Return True for transient API errors and 502/503 responses."""
    if type(exc).__name__ in _RETRYABLE:
        return True
    status = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    return status in {502, 503}


async def _with_retries(operation: Callable[[], Awaitable[str]], label: str) -> str:
    """Run an API call with exponential backoff on transient failures."""
    for attempt, delay in enumerate((*RETRY_DELAYS, 0)):
        try:
            result = await operation()
            logger.debug("llm %s succeeded on attempt %d", label, attempt + 1)
            return result
        except Exception as exc:
            if _is_non_retryable(exc):
                raise LLMError(f"{label}: non-retryable error: {exc}") from exc
            if not _is_retryable(exc) or attempt == len(RETRY_DELAYS):
                raise LLMError(f"{label} failed after {attempt + 1} attempts: {exc}") from exc
            logger.warning("llm %s failed (%s); retrying in %ds", label, exc, delay)
            await asyncio.sleep(delay)
    raise LLMError(f"{label} failed")  # pragma: no cover


class OpenAICompatibleClient:
    """OpenAI, OpenRouter, Fireworks, or any OpenAI-compatible endpoint."""

    def __init__(
        self,
        provider: str,
        api_key: str,
        model: str,
        base_url: str | None = None,
    ) -> None:
        """Initialize the client, loading the optional openai SDK lazily."""
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise ConfigurationError(
                "The 'openai' package is required for this provider. Install it with: pip install openai"
            ) from exc
        self.provider = provider
        self.model = model
        self.base_url = base_url
        headers = (
            {"HTTP-Referer": "https://jataayu.local", "X-Title": "JATAYU Inquest"}
            if provider == "openrouter"
            else None
        )
        self._client = AsyncOpenAI(api_key=api_key, base_url=base_url, default_headers=headers)

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        """Call chat.completions.create and return the assistant message text."""

        async def operation() -> str:
            kwargs: dict[str, Any] = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
            if response_format:
                kwargs["response_format"] = response_format
            response = await self._client.chat.completions.create(**kwargs)
            return response.choices[0].message.content or ""

        logger.debug(
            "llm request provider=%s model=%s tokens~%d system=%s user=%s",
            self.provider,
            self.model,
            estimate_tokens(system_prompt) + estimate_tokens(user_prompt),
            _truncate(system_prompt),
            _truncate(user_prompt),
        )
        text = await _with_retries(operation, f"{self.provider}:{self.model}")
        logger.debug("llm response: %s", _truncate(text))
        return text

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.close()


class AnthropicClient:
    """Anthropic Messages API backend."""

    def __init__(self, api_key: str, model: str, base_url: str | None = None) -> None:
        """Initialize the client, loading the optional anthropic SDK lazily."""
        try:
            from anthropic import AsyncAnthropic
        except ImportError as exc:
            raise ConfigurationError(
                "The 'anthropic' package is required for this provider. Install it with: pip install anthropic"
            ) from exc
        self.model = model
        self._client = AsyncAnthropic(api_key=api_key, base_url=base_url)

    async def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.3,
        max_tokens: int = 2000,
        response_format: dict[str, Any] | None = None,
    ) -> str:
        """Call messages.create and return the concatenated text blocks."""
        if response_format:
            user_prompt += "\n\nRespond with a single valid JSON object and no prose."

        async def operation() -> str:
            response = await self._client.messages.create(
                model=self.model,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return "".join(block.text for block in response.content if getattr(block, "text", None))

        logger.debug(
            "llm request provider=anthropic model=%s tokens~%d system=%s user=%s",
            self.model,
            estimate_tokens(system_prompt) + estimate_tokens(user_prompt),
            _truncate(system_prompt),
            _truncate(user_prompt),
        )
        text = await _with_retries(operation, f"anthropic:{self.model}")
        logger.debug("llm response: %s", _truncate(text))
        return text

    async def aclose(self) -> None:
        """Close the underlying HTTP client."""
        await self._client.close()


def _setting_key(settings: Settings, provider: str) -> str | None:
    """Read a provider key from pydantic settings (which loads .env files)."""
    field_name = SETTINGS_KEY_FIELD.get(provider)
    return getattr(settings, field_name, None) if field_name else None


def create_llm_client() -> LLMClient:
    """Build an LLM client from environment configuration.

    Environment variables:
        LLM_PROVIDER: openai | anthropic | openrouter | fireworks | local | deterministic
        OPENAI_API_KEY / ANTHROPIC_API_KEY / OPENROUTER_API_KEY / FIREWORKS_API_KEY: provider keys
        LLM_MODEL: model name override
        LLM_BASE_URL: endpoint override for OpenRouter, Fireworks, or local models

    Returns:
        A configured LLMClient implementation.

    Raises:
        ConfigurationError: On unsupported providers, missing keys, or missing SDKs.
    """
    settings: Settings = get_settings()
    provider = (settings.llm_provider or os.getenv("LLM_PROVIDER") or os.getenv("JATAYU_LLM_PROVIDER") or "").strip().lower()
    if not provider:
        # No explicit choice: use the first provider that has an API key, else the offline template client.
        provider = next(
            (
                name
                for name in ("openai", "anthropic", "openrouter", "fireworks")
                if _setting_key(settings, name) or os.getenv(KEY_ENV[name])
            ),
            "deterministic",
        )
    if provider == "deterministic":
        from src.inquest.engine import DeterministicLLMClient

        return DeterministicLLMClient()
    if provider not in DEFAULT_MODELS:
        raise ConfigurationError(
            f"Unsupported LLM provider '{provider}'. Supported providers: {', '.join(SUPPORTED_PROVIDERS)}"
        )

    key = _setting_key(settings, provider) or os.getenv(KEY_ENV[provider])
    if not key:
        raise ConfigurationError(
            f"{KEY_ENV[provider]} is not set for LLM provider '{provider}'. "
            "Set it, or use LLM_PROVIDER=deterministic for offline demos."
        )
    model = settings.llm_model or os.getenv("LLM_MODEL") or DEFAULT_MODELS[provider]
    base_url = settings.llm_base_url or os.getenv("LLM_BASE_URL") or DEFAULT_BASE_URLS[provider]
    if provider == "local" and not base_url:
        raise ConfigurationError("LLM_BASE_URL is required for the local provider")

    if provider == "anthropic":
        return AnthropicClient(api_key=key, model=model, base_url=base_url)
    return OpenAICompatibleClient(provider=provider, api_key=key, model=model, base_url=base_url)
