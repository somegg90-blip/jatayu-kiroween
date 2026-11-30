"""Tests for changepoint detection."""

from src.timeline.changepoint import detect_changepoints, health_series, rolling_average


def test_rolling_average_smooths_series() -> None:
    """Rolling average short-circuits correctly at the start."""
    assert rolling_average([1.0, 2.0, 3.0], window=2) == [1.0, 1.5, 2.5]


def test_detect_changepoints_finds_shift() -> None:
    """A sharp mean shift is detected."""
    points = detect_changepoints([1.0, 1.1, 1.0, 5.0, 5.1, 5.0], threshold=1.5)
    assert 3 in points


def test_health_series_produces_samples(sample_events: list) -> None:
    """Timeline events convert into pulse samples."""
    series = health_series(sample_events, bin_count=2)
    assert len(series) == 2
    assert all(0.0 <= item.health_score <= 1.0 for item in series)
