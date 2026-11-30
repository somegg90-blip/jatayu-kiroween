"""Tests for real and fallback LLM clients."""

from __future__ import annotations

import json

import pytest

from src.config import get_settings
from src.inquest.engine import DeterministicLLMClient
from src.inquest.llm_client import (
    ConfigurationError,
    _with_retries,
    create_llm_client,
    estimate_tokens,
)


def test_factory_defaults_to_deterministic(monkeypatch: pytest.MonkeyPatch) -> None:
    """No configuration selects the offline deterministic client."""
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_provider", None)
    for field in ("openai_api_key", "anthropic_api_key", "openrouter_api_key", "fireworks_api_key"):
        monkeypatch.setattr(settings, field, None)
    assert isinstance(create_llm_client(), DeterministicLLMClient)


def test_factory_rejects_unknown_provider(monkeypatch: pytest.MonkeyPatch) -> None:
    """An unknown provider raises a configuration error listing supported ones."""
    monkeypatch.setattr(get_settings(), "llm_provider", "bogus")
    with pytest.raises(ConfigurationError, match="Unsupported LLM provider"):
        create_llm_client()


def test_factory_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """A real provider without a key raises a clear configuration error."""
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "openai_api_key", None)
    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_llm_client()


def test_factory_requires_fireworks_key(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fireworks reports its own API key variable when no key is configured."""
    settings = get_settings()
    monkeypatch.setattr(settings, "llm_provider", "fireworks")
    monkeypatch.setattr(settings, "fireworks_api_key", None)
    with pytest.raises(ConfigurationError, match="FIREWORKS_API_KEY"):
        create_llm_client()


def test_estimate_tokens() -> None:
    """Token estimation uses a word-based heuristic."""
    assert estimate_tokens("one two three") == 3


class TransientError(Exception):
    """Fake transient API error with a 503 status."""

    status_code = 503


class FatalError(Exception):
    """Fake non-retryable API error."""

    status_code = 401


async def test_retry_on_transient_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """Transient errors are retried with backoff."""

    async def no_sleep(_seconds: float) -> None:
        return None

    monkeypatch.setattr("src.inquest.llm_client.asyncio.sleep", no_sleep)
    calls: list[int] = []

    async def operation() -> str:
        calls.append(1)
        if len(calls) < 3:
            raise TransientError("busy")
        return "ok"

    assert await _with_retries(operation, "test") == "ok"
    assert len(calls) == 3


async def test_no_retry_on_fatal_error() -> None:
    """Non-retryable errors fail immediately."""
    calls: list[int] = []

    async def operation() -> str:
        calls.append(1)
        raise FatalError("bad credentials")

    with pytest.raises(Exception, match="non-retryable|failed after"):
        await _with_retries(operation, "test")
    assert len(calls) == 1


async def test_deterministic_client_returns_schema_json() -> None:
    """The fallback client works with the engine's new call signature."""
    client = DeterministicLLMClient()
    text = await client.complete(
        "You are the Forensic agent on the JATAYU Inquest crew.",
        "CASE CONTEXT:\n{}",
        temperature=0.3,
        response_format={"type": "json_object"},
    )
    payload = json.loads(text)
    assert payload["agent"] == "forensic"
    assert "confidence" in payload
