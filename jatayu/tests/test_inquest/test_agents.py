"""Tests for agent definitions and prompts."""

import pytest

from src.inquest.agents import AGENT_REGISTRY, build_prompt, get_agent
from src.types import ClaimCategory


def test_registry_lookup() -> None:
    """Known agents resolve with a claim category."""
    agent = get_agent("git-examiner")
    assert agent.focus == ClaimCategory.HUMAN
    with pytest.raises(KeyError):
        get_agent("unknown")


def test_build_prompt_includes_context() -> None:
    """Prompts embed the supplied case context."""
    prompt = build_prompt(AGENT_REGISTRY[0], "EVIDENCE: abc")
    assert "EVIDENCE: abc" in prompt
    assert AGENT_REGISTRY[0].system_prompt in prompt
