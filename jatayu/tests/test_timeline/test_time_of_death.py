"""Tests for time-of-death detection and phase classification."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from src.timeline.builder import build_dag, summarize_phases, tag_phases
from src.timeline.changepoint import detect_activity_changepoints
from src.timeline.scorer import (
    activity_around,
    classify_phase,
    get_time_of_death,
    score_all,
)
from src.types import Severity, TimelineEvent, TimelineEventType, TimelinePhase

NOW = datetime(2026, 11, 18, tzinfo=UTC)


def _event(event_id: str, when: datetime, kind: TimelineEventType, severity: Severity) -> TimelineEvent:
    return TimelineEvent(
        id=event_id,
        type=kind,
        timestamp=when,
        severity=severity,
        actor="dev",
        description=f"{kind.value} at {when.date()}",
        source_ref=f"commit:{event_id}",
    )


def _bower_like() -> tuple[list[TimelineEvent], list[datetime], datetime]:
    """Busy development until a destructive cluster in late 2015, then near silence.

    Commits: 5 per week from 2013 to the end of November 2015, then one every 90 days,
    then a final commit in October 2024 (the date the old code reported as death).
    """
    commits: list[datetime] = []
    day = datetime(2013, 1, 1, tzinfo=UTC)
    cluster_end = datetime(2015, 11, 30, tzinfo=UTC)
    while day <= cluster_end:
        commits.extend(day + timedelta(hours=8 * k) for k in range(5))
        day += timedelta(days=7)
    trickle = cluster_end + timedelta(days=90)
    last = datetime(2024, 10, 13, tzinfo=UTC)
    while trickle < last:
        commits.append(trickle)
        trickle += timedelta(days=90)
    commits.append(last)

    death_event = _event("c6d89b7", datetime(2015, 11, 20, tzinfo=UTC), TimelineEventType.CORE_FILE_DELETED, Severity.CRITICAL)
    events = [
        _event("early01", datetime(2014, 3, 1, tzinfo=UTC), TimelineEventType.REVERT_CHAIN, Severity.WARNING),
        _event("early02", datetime(2014, 6, 1, tzinfo=UTC), TimelineEventType.MERGE_CONFLICT, Severity.WARNING),
        _event("20a6190", datetime(2015, 10, 12, tzinfo=UTC), TimelineEventType.LARGE_DELETION, Severity.CRITICAL),
        _event("2a91dc5", datetime(2015, 10, 25, tzinfo=UTC), TimelineEventType.LARGE_DELETION, Severity.CRITICAL),
        death_event,
        _event("late001", datetime(2019, 5, 1, tzinfo=UTC), TimelineEventType.STALLED_ISSUE, Severity.WARNING),
        # The newest commit. It must NOT become the time of death.
        _event("last001", last, TimelineEventType.COMMIT_FREQUENCY_CHANGE, Severity.INFO),
    ]
    return events, sorted(commits), death_event.timestamp


def test_bower_like_timeline_dies_in_2015_not_at_last_commit() -> None:
    """The validated time of death is the 2015 core-file deletion, not the 2024 last commit."""
    events, commits, expected = _bower_like()
    result = get_time_of_death(events, commits, detect_activity_changepoints(commits, until=NOW), now=NOW)

    assert result.method == "scored_event"
    assert result.timestamp == expected
    assert result.timestamp.year == 2015
    assert result.timestamp != commits[-1]
    assert result.event is not None and result.event.id == "c6d89b7"
    assert result.confidence == score_all(events)["c6d89b7"]
    assert result.activity_before > 0
    assert result.activity_ratio < 0.3
    assert result.activity_ratio == pytest.approx(result.activity_after / result.activity_before, abs=1e-4)


def test_higher_score_wins_but_only_if_activity_really_drops() -> None:
    """A top-scored event in the middle of healthy activity is rejected in favor of a validated one."""
    events, commits, expected = _bower_like()
    # Score 100: a core file deletion in the busy middle of 2014. Activity continues after it.
    events.append(_event("busy001", datetime(2014, 9, 1, tzinfo=UTC), TimelineEventType.CORE_FILE_DELETED, Severity.CRITICAL))
    result = get_time_of_death(events, commits, now=NOW)
    assert result.event is not None and result.event.id != "busy001"
    assert result.timestamp == expected


def test_end_of_a_sprint_is_not_death() -> None:
    """A 70% drop from a huge sprint to normal activity is not a death (the bower 2013 case).

    Real bower/bower data: 747 commits in the 90 days before 2013-08-07 and 220 after. The
    ratio passes, but 220 commits in 90 days is a healthy project.
    """
    commits: list[datetime] = []
    day = datetime(2013, 5, 1, tzinfo=UTC)
    while day < datetime(2013, 8, 1, tzinfo=UTC):  # sprint: 50 a week
        commits.extend(day + timedelta(hours=k * 3) for k in range(50))
        day += timedelta(days=7)
    while day < datetime(2016, 6, 1, tzinfo=UTC):  # normal: 10 a week (a 80% drop from the sprint)
        commits.extend(day + timedelta(hours=k * 10) for k in range(10))
        day += timedelta(days=7)
    commits.append(datetime(2018, 1, 1, tzinfo=UTC))
    sprint_end = _event("sprint1", datetime(2013, 8, 1, tzinfo=UTC), TimelineEventType.LARGE_DELETION, Severity.CRITICAL)
    real_death = _event("death01", datetime(2016, 6, 1, tzinfo=UTC), TimelineEventType.LARGE_DELETION, Severity.CRITICAL)

    result = get_time_of_death([sprint_end, real_death], sorted(commits), now=NOW)
    assert result.event is not None and result.event.id == "death01"

    ratio_only = get_time_of_death([sprint_end, real_death], sorted(commits), now=NOW, max_after_per_week=None)
    assert ratio_only.event is not None and ratio_only.event.id == "sprint1"


def test_earlier_event_wins_ties() -> None:
    """Among equally scored, validated events the earliest is chosen."""
    commits = [datetime(2020, 1, 1, tzinfo=UTC) + timedelta(days=d) for d in range(0, 200)]
    a = _event("aaaaaaa", datetime(2020, 7, 10, tzinfo=UTC), TimelineEventType.CORE_FILE_DELETED, Severity.CRITICAL)
    b = _event("bbbbbbb", datetime(2020, 7, 18, tzinfo=UTC), TimelineEventType.CORE_FILE_DELETED, Severity.CRITICAL)
    result = get_time_of_death([b, a], commits, now=NOW)
    assert result.event is not None and result.event.id == "aaaaaaa"


def test_info_events_are_ignored() -> None:
    """An info event is never chosen by the scored-event step."""
    commits = [datetime(2020, 1, 1, tzinfo=UTC) + timedelta(days=d) for d in range(0, 200)]
    info = _event("info001", datetime(2020, 7, 18, tzinfo=UTC), TimelineEventType.COMMIT_FREQUENCY_CHANGE, Severity.INFO)
    result = get_time_of_death([info], commits, now=NOW)
    assert result.method != "scored_event"
    assert result.event is None or result.event.id != "info001"


def test_unobserved_after_window_cannot_validate() -> None:
    """An event less than 90 days before 'now' has no complete after-window, so it is skipped."""
    commits = [NOW - timedelta(days=d) for d in range(30, 400)]
    recent = _event("recent1", NOW - timedelta(days=30), TimelineEventType.CORE_FILE_DELETED, Severity.CRITICAL)
    result = get_time_of_death([recent], commits, now=NOW)
    assert result.method != "scored_event"


def test_falls_back_to_decline_changepoint() -> None:
    """With no validated event, the strongest decline changepoint is used."""
    commits: list[datetime] = []
    day = datetime(2019, 1, 1, tzinfo=UTC)
    while day < datetime(2020, 6, 1, tzinfo=UTC):
        commits.extend(day + timedelta(hours=k) for k in range(4))
        day += timedelta(days=7)
    # Only warning events in the busy period: none is followed by a drop.
    events = [_event("warn001", datetime(2019, 6, 1, tzinfo=UTC), TimelineEventType.STALLED_ISSUE, Severity.WARNING)]
    changepoints = detect_activity_changepoints(commits, until=NOW)
    result = get_time_of_death(events, commits, changepoints, now=NOW)
    assert result.method == "changepoint"
    assert result.event is None
    assert datetime(2020, 4, 1, tzinfo=UTC) <= result.timestamp <= datetime(2020, 7, 1, tzinfo=UTC)
    assert 0 < result.confidence <= 100
    assert result.note


def test_falls_back_to_top_critical_event_unvalidated() -> None:
    """No validated event and no changepoint: the highest-scored critical event, labelled fallback."""
    commits = [datetime(2020, 1, 1, tzinfo=UTC) + timedelta(days=d) for d in range(0, 400)]
    crit = _event("crit001", datetime(2020, 5, 1, tzinfo=UTC), TimelineEventType.CORE_FILE_DELETED, Severity.CRITICAL)
    result = get_time_of_death([crit], commits, [], now=NOW)
    assert result.method == "fallback"
    assert result.event is not None and result.event.id == "crit001"
    assert result.note


def test_last_resort_is_last_commit_with_note(caplog: pytest.LogCaptureFixture) -> None:
    """Nothing to go on: the old behavior (last commit) with a warning."""
    commits = [datetime(2021, 3, 1, tzinfo=UTC), datetime(2021, 4, 1, tzinfo=UTC)]
    with caplog.at_level("WARNING"):
        result = get_time_of_death([], commits, [], now=NOW)
    assert result.method == "fallback"
    assert result.timestamp == commits[-1]
    assert result.confidence == 0.0
    assert result.note and "last commit" in result.note
    assert any("time of death" in record.message for record in caplog.records)


def test_activity_window_boundaries() -> None:
    """The moment itself is excluded; window edges are inclusive on the outer side only after."""
    moment = datetime(2022, 1, 1, tzinfo=UTC)
    commits = sorted([
        moment - timedelta(days=90),  # before: counted
        moment - timedelta(days=91),  # before: outside
        moment,                       # neither
        moment + timedelta(days=90),  # after: counted
        moment + timedelta(days=91),  # after: outside
    ])
    assert activity_around(commits, moment) == (1, 1)


def test_classify_phase_boundaries() -> None:
    """Healthy before death - 30d, declining through death + 90d, deceased after."""
    death = datetime(2015, 11, 20, tzinfo=UTC)
    assert classify_phase(death - timedelta(days=31), death) == TimelinePhase.HEALTHY
    assert classify_phase(death - timedelta(days=30), death) == TimelinePhase.DECLINING
    assert classify_phase(death, death) == TimelinePhase.DECLINING
    assert classify_phase(death + timedelta(days=90), death) == TimelinePhase.DECLINING
    assert classify_phase(death + timedelta(days=91), death) == TimelinePhase.DECEASED


def test_phase_tagging_and_summaries_agree() -> None:
    """DAG nodes carry phases, and the summaries count the same events."""
    events, commits, death = _bower_like()
    dag = build_dag(events, time_of_death=death)
    tagged = {event.id: event.phase for event in dag.events()}
    assert tagged["early01"] == TimelinePhase.HEALTHY
    # 2015-10-12 is 39 days before death: still healthy under the 30-day rule.
    assert tagged["20a6190"] == TimelinePhase.HEALTHY
    assert tagged["2a91dc5"] == TimelinePhase.DECLINING
    assert tagged["c6d89b7"] == TimelinePhase.DECLINING
    assert tagged["last001"] == TimelinePhase.DECEASED
    assert all(event.phase is None for event in events)  # input untouched

    summaries = summarize_phases(events, commits, death)
    assert [item.phase for item in summaries] == [TimelinePhase.HEALTHY, TimelinePhase.DECLINING, TimelinePhase.DECEASED]
    assert sum(item.event_count for item in summaries) == len(events)
    by_phase = {item.phase: item for item in summaries}
    phased = tag_phases(events, death)
    for phase, summary in by_phase.items():
        members = [event for event in phased if event.phase == phase]
        assert summary.event_count == len(members)
        assert summary.critical_count == sum(1 for event in members if event.severity == Severity.CRITICAL)
    assert by_phase[TimelinePhase.HEALTHY].avg_commit_frequency_per_week > 4
    assert by_phase[TimelinePhase.DECEASED].avg_commit_frequency_per_week < 0.2
    assert summaries[0].start_date <= summaries[0].end_date <= summaries[1].end_date <= summaries[2].end_date


def test_build_dag_without_time_of_death_leaves_phase_unset(sample_events: list[TimelineEvent]) -> None:
    """The old call signature still works and does not tag phases."""
    assert all(event.phase is None for event in build_dag(sample_events).events())
