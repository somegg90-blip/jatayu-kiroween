"""Changepoint detection for historical health series."""

from __future__ import annotations

import math
from datetime import UTC, datetime, timedelta

from src.timeline.scorer import score_event
from src.types import ActivityChangepoint, PulseSample, TimelineEvent


def rolling_average(values: list[float], window: int = 3) -> list[float]:
    """Compute a trailing rolling average.

    Args:
        values: Input series.
        window: Number of samples per window.

    Returns:
        Smoothed series with the same length as the input.
    """
    if window < 1:
        raise ValueError("window must be at least 1")
    result: list[float] = []
    for index in range(len(values)):
        start = max(0, index - window + 1)
        chunk = values[start : index + 1]
        result.append(round(sum(chunk) / len(chunk), 4))
    return result


def detect_changepoints(values: list[float], threshold: float = 2.0) -> list[int]:
    """Locate indices where the mean shifts significantly.

    Args:
        values: Input series.
        threshold: Minimum absolute difference between adjacent window means.

    Returns:
        Indices of detected changepoints.
    """
    if len(values) < 3:
        return []
    points: list[int] = []
    window = 3
    for index in range(1, len(values)):
        prior = values[max(0, index - window) : index]
        following = values[index : index + window]
        if not prior or not following:
            continue
        previous_mean = rolling_average(prior, window=len(prior))[-1]
        current_mean = rolling_average(following, window=len(following))[-1]
        scale = max(abs(previous_mean), 0.05)
        if abs(current_mean - previous_mean) / scale >= threshold:
            points.append(index)
    return points


def health_series(
    events: list[TimelineEvent],
    bin_count: int = 12,
    dormant_since: datetime | None = None,
) -> list[PulseSample]:
    """Bin timeline events into chronological pulse samples.

    The span between the first and last event is split into equal time windows.
    A window's health is ``1 - worst event score / 100``. A window with no events
    carries the previous window's health forward. When ``dormant_since`` is
    supplied (the last real commit), health after that date is additionally
    capped by an exponential decay so a repo with no new commits trends toward
    flatline even if GitHub still emits low-severity issues or PRs.

    Args:
        events: Timeline events in any order.
        bin_count: Maximum number of samples to emit.
        dormant_since: Timestamp of the last commit, when known.

    Returns:
        Pulse samples in date order with 0-1 health scores.
    """
    if not events:
        return []
    ordered = sorted(events, key=lambda item: item.timestamp)
    windows = max(1, min(bin_count, len(ordered)))
    start = ordered[0].timestamp
    span = (ordered[-1].timestamp - start).total_seconds()
    buckets: list[list[TimelineEvent]] = [[] for _ in range(windows)]
    for event in ordered:
        position = 0 if span == 0 else int((event.timestamp - start).total_seconds() / span * windows)
        buckets[min(position, windows - 1)].append(event)
    samples: list[PulseSample] = []
    previous = 1.0
    for index, bucket in enumerate(buckets):
        if bucket:
            previous = round(max(0.0, 1.0 - max(score_event(event) for event in bucket) / 100), 3)
        window_start = start + (ordered[-1].timestamp - start) * index / windows
        health = previous
        if dormant_since is not None and window_start > dormant_since:
            idle_days = max(0, (window_start - dormant_since).days)
            health = min(health, max(0.05, 0.6 * math.exp(-idle_days / 365.0)))
        samples.append(PulseSample(date=window_start.date().isoformat(), health_score=round(health, 3)))
    return samples


def detect_activity_changepoints(
    commit_times: list[datetime],
    until: datetime | None = None,
    window_weeks: int = 8,
    min_confidence: float = 0.5,
    min_rate: float = 1.0,
) -> list[ActivityChangepoint]:
    """Find sustained shifts in weekly commit activity.

    Weekly commit counts run from the first commit to ``until`` (default: the newest commit).
    For each week, the mean of the ``window_weeks`` before is compared with the mean of the
    ``window_weeks`` after. Confidence is the shift as a fraction of the larger mean, so a
    drop from 6 commits a week to 0.3 scores 0.95. Only the strongest shift within each
    window is kept.

    Args:
        commit_times: Commit timestamps in any order.
        until: End of the observation period. Pass the current time to see a repository
            that went silent as a decline.
        window_weeks: Weeks compared on each side of a candidate.
        min_confidence: Smallest shift to report.
        min_rate: Ignore shifts where both sides are under this many commits a week.

    Returns:
        Changepoints in date order. Empty when there is too little history.
    """
    if not commit_times:
        return []
    times = sorted(item if item.tzinfo else item.replace(tzinfo=UTC) for item in commit_times)
    end = until if until is None or until.tzinfo else until.replace(tzinfo=UTC)
    end = end or times[-1]
    first = times[0].replace(hour=0, minute=0, second=0, microsecond=0)
    week0 = first - timedelta(days=first.weekday())
    weeks = max(1, (end - week0).days // 7 + 1)
    if weeks < 2 * window_weeks:
        return []

    counts = [0] * weeks
    for moment in times:
        index = (moment - week0).days // 7
        if 0 <= index < weeks:
            counts[index] += 1
    prefix = [0]
    for value in counts:
        prefix.append(prefix[-1] + value)

    scored: list[tuple[float, int, float, float]] = []
    for index in range(window_weeks, weeks - window_weeks + 1):
        before = (prefix[index] - prefix[index - window_weeks]) / window_weeks
        after = (prefix[index + window_weeks] - prefix[index]) / window_weeks
        peak = max(before, after)
        if peak < min_rate:
            continue
        confidence = abs(after - before) / peak
        if confidence >= min_confidence:
            scored.append((confidence, index, before, after))

    kept: list[tuple[float, int, float, float]] = []
    for item in sorted(scored, key=lambda entry: (-entry[0], entry[1])):
        if all(abs(item[1] - other[1]) >= window_weeks for other in kept):
            kept.append(item)
    return [
        ActivityChangepoint(
            timestamp=week0 + timedelta(weeks=index),
            direction="decline" if after < before else "increase",
            confidence=round(confidence, 3),
            mean_before=round(before, 2),
            mean_after=round(after, 2),
        )
        for confidence, index, before, after in sorted(kept, key=lambda entry: entry[1])
    ]
