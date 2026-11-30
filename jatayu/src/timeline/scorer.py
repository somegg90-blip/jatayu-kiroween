"""Severity scoring, time-of-death detection and phase classification."""

from __future__ import annotations

import logging
from bisect import bisect_left, bisect_right
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from src.types import (
    ActivityChangepoint,
    Severity,
    TimelineEvent,
    TimelineEventType,
    TimelinePhase,
    TimeOfDeath,
)

logger = logging.getLogger(__name__)

EVENT_WEIGHTS: dict[TimelineEventType, float] = {
    TimelineEventType.CORE_FILE_DELETED: 1.0,
    TimelineEventType.LARGE_DELETION: 0.9,
    TimelineEventType.AUTHOR_CHURN: 0.8,
    TimelineEventType.REVERT_CHAIN: 0.6,
    TimelineEventType.MERGE_CONFLICT: 0.5,
    TimelineEventType.COMMIT_FREQUENCY_DROP: 0.95,
    TimelineEventType.STALLED_ISSUE: 0.55,
    TimelineEventType.ABANDONED_PR: 0.5,
    TimelineEventType.CRITICAL_BUG: 0.9,
    TimelineEventType.HELP_WANTED_ROT: 0.6,
    TimelineEventType.DUPLICATE_CLUSTER: 0.35,
    TimelineEventType.HIGH_COMMENT_VOLUME: 0.3,
    TimelineEventType.CI_FAILURE: 0.85,
    TimelineEventType.FLAKY_TEST: 0.45,
    TimelineEventType.BUILD_BREAK: 0.9,
    TimelineEventType.TEST_REGRESSION: 0.8,
    TimelineEventType.ENVIRONMENT_DRIFT: 0.65,
    TimelineEventType.DURATION_SPIKE: 0.4,
    TimelineEventType.COMMIT_FREQUENCY_CHANGE: 0.5,
}
_SEVERITY_MULTIPLIER = {Severity.CRITICAL: 1.0, Severity.WARNING: 0.7, Severity.INFO: 0.45}

# Time-of-death tuning. A candidate event is "the death" only if commit activity in the
# window after it falls below DROP_THRESHOLD of the activity in the window before it.
ACTIVITY_WINDOW_DAYS = 90
ACTIVITY_DROP_THRESHOLD = 0.3
# "Low activity" also means low in absolute terms. Without this, the end of an unusually busy
# sprint (bower: 747 commits in 90 days in 2013, then 220) passes the ratio test while the
# project is still very much alive. Measured on bower/bower: ratio alone picks 2013-08; with
# this floor it picks 2016-06, when activity fell from 99 to 5 commits per 90 days.
MAX_COMMITS_PER_WEEK_AFTER_DEATH = 2.0
_DEATH_SEVERITIES = {Severity.CRITICAL, Severity.WARNING}

# Phase boundaries, relative to the time of death.
HEALTHY_LEAD_DAYS = 30
DECLINE_TAIL_DAYS = 90


def score_event(event: TimelineEvent) -> float:
    """Score a single event on a 0-100 scale.

    Args:
        event: Event to score.

    Returns:
        Weighted severity score.
    """
    return round(EVENT_WEIGHTS.get(event.type, 0.5) * _SEVERITY_MULTIPLIER[event.severity] * 100, 2)


def score_all(events: Iterable[TimelineEvent]) -> dict[str, float]:
    """Score every event.

    Args:
        events: Events to score.

    Returns:
        Mapping of event id to its 0-100 score.
    """
    return {event.id: score_event(event) for event in events}


def score_events(events: list[TimelineEvent]) -> list[TimelineEvent]:
    """Reclassify events by score into severity bands.

    Args:
        events: Events to reclassify.

    Returns:
        Copy of the events with updated severity values.
    """
    scored: list[TimelineEvent] = []
    for event in events:
        score = score_event(event)
        severity = Severity.CRITICAL if score >= 70 else Severity.WARNING if score >= 40 else Severity.INFO
        scored.append(event.model_copy(update={"severity": severity}))
    return scored


def repository_health_score(events: list[TimelineEvent]) -> float:
    """Derive a 0-1 health score from the severity of timeline events.

    Args:
        events: Events to aggregate.

    Returns:
        Health score where 1 is healthy and 0 is deceased.
    """
    if not events:
        return 1.0
    worst = max(score_event(event) for event in events)
    return round(max(0.0, 1.0 - worst / 100), 3)


def _aware(moment: datetime) -> datetime:
    """Return ``moment`` as a timezone-aware UTC datetime."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def activity_around(
    commit_times: list[datetime], moment: datetime, window_days: int = ACTIVITY_WINDOW_DAYS
) -> tuple[int, int]:
    """Count commits in the window before and after a moment.

    The "before" window is ``[moment - window, moment)`` and the "after" window is
    ``(moment, moment + window]``. A commit at exactly ``moment`` is counted in neither.

    Args:
        commit_times: Commit timestamps, sorted ascending and timezone-aware.
        moment: The instant to measure around.
        window_days: Window size on each side.

    Returns:
        ``(commits_before, commits_after)``.
    """
    delta = timedelta(days=window_days)
    before = bisect_left(commit_times, moment) - bisect_left(commit_times, moment - delta)
    after = bisect_right(commit_times, moment + delta) - bisect_right(commit_times, moment)
    return before, after


def _is_sustained_drop(
    before: int, after: int, threshold: float, max_after: float | None
) -> bool:
    """True when activity afterwards is both a sharp drop and low.

    Sharp drop: under ``threshold`` of the activity before. Low: at most ``max_after``
    commits in the after-window (``None`` disables that check). With no activity before
    there is nothing to have died, so the answer is False.
    """
    if before <= 0 or after >= before * threshold:
        return False
    return max_after is None or after <= max_after


def _result(
    timestamp: datetime,
    commit_times: list[datetime],
    *,
    event: TimelineEvent | None,
    method: str,
    confidence: float,
    window_days: int,
    note: str | None = None,
) -> TimeOfDeath:
    """Assemble a TimeOfDeath, measuring activity around the chosen moment."""
    before, after = activity_around(commit_times, timestamp, window_days)
    return TimeOfDeath(
        timestamp=timestamp,
        event=event,
        method=method,
        confidence=round(max(0.0, min(100.0, confidence)), 1),
        activity_before=before,
        activity_after=after,
        activity_ratio=round(after / before, 4) if before else 0.0,
        note=note,
    )


def get_time_of_death(
    events: list[TimelineEvent],
    commit_times: list[datetime],
    changepoints: list[ActivityChangepoint] | None = None,
    *,
    now: datetime | None = None,
    window_days: int = ACTIVITY_WINDOW_DAYS,
    drop_threshold: float = ACTIVITY_DROP_THRESHOLD,
    max_after_per_week: float | None = MAX_COMMITS_PER_WEEK_AFTER_DEATH,
    fallback: datetime | None = None,
) -> TimeOfDeath:
    """Find the moment a repository's activity actually collapsed.

    The last commit date is not the time of death: a repository can limp along for years
    after the event that broke it. This looks for the highest-scored critical or warning
    event that is followed by a sustained drop in commit activity.

    Algorithm:
        1. Consider critical and warning events, highest score first, earliest first on ties.
        2. Accept the first event whose following ``window_days`` have fewer than
           ``drop_threshold`` times the commits of the preceding ``window_days`` and no more
           than ``max_after_per_week`` commits per week. Events whose after-window is not
           fully observed yet (it ends after ``now``) cannot be validated.
        3. Otherwise use the decline changepoint with the highest confidence.
        4. Otherwise use the highest-scored critical event, unvalidated.
        5. Otherwise fall back to the last commit date, with a note and a log warning.

    Args:
        events: Scored timeline events.
        commit_times: Commit timestamps in any order.
        changepoints: Weekly-activity changepoints, as from ``detect_activity_changepoints``.
        now: End of the observation period. Defaults to the current time.
        window_days: Size of the before and after windows.
        drop_threshold: Activity after must be below this fraction of activity before.
        max_after_per_week: Activity after must also be at most this many commits per week.
            ``None`` disables the check.
        fallback: Timestamp for the last-resort fallback. Defaults to the newest commit,
            else the newest event.

    Returns:
        The chosen time of death with its method, confidence and activity measurements.
    """
    observed_until = _aware(now) if now else datetime.now(UTC)
    times = sorted(_aware(moment) for moment in commit_times)
    delta = timedelta(days=window_days)
    max_after = None if max_after_per_week is None else max_after_per_week * window_days / 7
    scores = score_all(events)
    candidates = sorted(
        (event for event in events if event.severity in _DEATH_SEVERITIES),
        key=lambda event: (-scores[event.id], _aware(event.timestamp), event.id),
    )

    for event in candidates:
        moment = _aware(event.timestamp)
        if moment + delta > observed_until:
            continue
        before, after = activity_around(times, moment, window_days)
        if _is_sustained_drop(before, after, drop_threshold, max_after):
            return _result(
                moment, times, event=event, method="scored_event",
                confidence=scores[event.id], window_days=window_days,
            )

    declines = [point for point in (changepoints or []) if point.direction == "decline"]
    if declines:
        best = max(declines, key=lambda point: (point.confidence, -_aware(point.timestamp).timestamp()))
        return _result(
            _aware(best.timestamp), times, event=None, method="changepoint",
            confidence=best.confidence * 100, window_days=window_days,
            note="No event was followed by a sustained activity drop; using the strongest activity decline.",
        )

    critical = [event for event in candidates if event.severity == Severity.CRITICAL]
    if critical:
        event = critical[0]
        return _result(
            _aware(event.timestamp), times, event=event, method="fallback",
            confidence=scores[event.id], window_days=window_days,
            note="No activity drop confirmed any event; using the highest-scored critical event, unvalidated.",
        )

    last = fallback or (times[-1] if times else None)
    if last is None and events:
        last = max(_aware(event.timestamp) for event in events)
    if last is None:
        last = observed_until
    note = "Time of death could not be determined from activity; using the last commit date."
    logger.warning("time of death: %s", note)
    return _result(
        _aware(last), times, event=None, method="fallback", confidence=0.0,
        window_days=window_days, note=note,
    )


def classify_phase(moment: datetime, time_of_death: datetime) -> TimelinePhase:
    """Place a moment in the healthy, declining or deceased phase.

    Healthy runs up to 30 days before death. Declining runs from there to 90 days after
    death. Deceased is everything later.

    Args:
        moment: The timestamp to classify.
        time_of_death: The validated time of death.

    Returns:
        The phase the moment falls in.
    """
    moment, death = _aware(moment), _aware(time_of_death)
    if moment < death - timedelta(days=HEALTHY_LEAD_DAYS):
        return TimelinePhase.HEALTHY
    if moment <= death + timedelta(days=DECLINE_TAIL_DAYS):
        return TimelinePhase.DECLINING
    return TimelinePhase.DECEASED
