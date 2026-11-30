"""Tests for severity scoring."""

from src.timeline.scorer import repository_health_score, score_event, score_events
from src.types import Severity


def test_score_event_weights_types(sample_events: list) -> None:
    """Critical cadence drops score higher than stalled issues."""
    assert score_event(sample_events[0]) > score_event(sample_events[1])


def test_score_events_reclassifies(sample_events: list) -> None:
    """Scoring assigns severity bands."""
    scored = score_events(sample_events)
    assert scored[0].severity == Severity.CRITICAL
    assert repository_health_score(scored) < 1.0
