"""Tests for inquest orchestration."""

from src.inquest.engine import InquestContext, InquestEngine
from src.types import Evidence, TimelineEvent


async def test_engine_produces_verdict_and_log(
    sample_evidence: list[Evidence], sample_events: list[TimelineEvent]
) -> None:
    """A run produces claims, a verdict, and an audit log."""
    result = await InquestEngine().run(
        InquestContext(repo_id="acme-widget", evidence=sample_evidence, events=sample_events)
    )
    assert len(result.claims) == len(InquestEngine().agents)
    assert result.verdict.repo_id == "acme-widget"
    assert result.log.final_verdict.id == result.verdict.id
    # One extra log entry: the Forensic agent's rebuttal to the Skeptic.
    assert len(result.log.entries) == len(result.claims) + 1
