"""Directed acyclic graph construction and phase tagging for forensic timelines."""

from __future__ import annotations

from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

from src.timeline.scorer import DECLINE_TAIL_DAYS, HEALTHY_LEAD_DAYS, classify_phase
from src.types import Severity, TimelineEvent, TimelinePhase, TimelinePhaseSummary


class TimelineDAG:
    """A minimal DAG of timeline events with topological traversal."""

    def __init__(self) -> None:
        """Initialize an empty graph."""
        self._nodes: dict[str, TimelineEvent] = {}
        self._edges: dict[str, set[str]] = defaultdict(set)
        self._parents: dict[str, set[str]] = defaultdict(set)

    def add_event(self, event: TimelineEvent) -> None:
        """Add a node to the graph.

        Args:
            event: Timeline event to add.
        """
        self._nodes[event.id] = event
        self._edges.setdefault(event.id, set())
        self._parents.setdefault(event.id, set())

    def add_dependency(self, before_id: str, after_id: str) -> None:
        """Record that one event precedes another.

        Args:
            before_id: Identifier of the earlier event.
            after_id: Identifier of the later event.

        Raises:
            KeyError: If either event is unknown.
        """
        if before_id not in self._nodes or after_id not in self._nodes:
            raise KeyError("Both events must be added before linking them")
        self._edges[before_id].add(after_id)
        self._parents[after_id].add(before_id)

    def parents(self, event_id: str) -> set[str]:
        """Return identifiers of events directly preceding the given event."""
        return set(self._parents.get(event_id, set()))

    def children(self, event_id: str) -> set[str]:
        """Return identifiers of events directly following the given event."""
        return set(self._edges.get(event_id, set()))

    def events(self) -> list[TimelineEvent]:
        """Return all nodes in insertion order."""
        return list(self._nodes.values())

    def topological_order(self) -> list[TimelineEvent]:
        """Return nodes in dependency order using Kahn's algorithm.

        Raises:
            ValueError: If a cycle is detected.
        """
        indegree = {node_id: len(self._parents[node_id]) for node_id in self._nodes}
        queue = deque(node_id for node_id, degree in indegree.items() if degree == 0)
        ordered: list[TimelineEvent] = []
        while queue:
            node_id = queue.popleft()
            ordered.append(self._nodes[node_id])
            for child in self._edges[node_id]:
                indegree[child] -= 1
                if indegree[child] == 0:
                    queue.append(child)
        if len(ordered) != len(self._nodes):
            raise ValueError("Timeline DAG contains a cycle")
        return ordered

    def __len__(self) -> int:
        """Return the number of nodes in the graph."""
        return len(self._nodes)


def _aware(moment: datetime) -> datetime:
    """Return ``moment`` as a timezone-aware UTC datetime."""
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def tag_phases(events: list[TimelineEvent], time_of_death: datetime) -> list[TimelineEvent]:
    """Return copies of the events with ``phase`` set relative to the time of death.

    Args:
        events: Timeline events.
        time_of_death: The validated time of death.

    Returns:
        New events, each tagged healthy, declining or deceased. The input is not modified.
    """
    return [
        event.model_copy(update={"phase": classify_phase(event.timestamp, time_of_death)})
        for event in events
    ]


def build_dag(events: list[TimelineEvent], time_of_death: datetime | None = None) -> TimelineDAG:
    """Build a DAG by linking events in chronological order.

    Args:
        events: Unordered timeline events.
        time_of_death: When given, each node is tagged with its life-cycle phase.

    Returns:
        A DAG whose edges follow timestamp order.
    """
    ordered = sorted(tag_phases(events, time_of_death) if time_of_death else events, key=lambda item: item.timestamp)
    dag = TimelineDAG()
    for event in ordered:
        dag.add_event(event)
    ordered_ids = [event.id for event in ordered]
    for before, after in zip(ordered_ids, ordered_ids[1:]):
        dag.add_dependency(before, after)
    return dag


def summarize_phases(
    events: list[TimelineEvent],
    commit_times: list[datetime],
    time_of_death: datetime,
) -> list[TimelinePhaseSummary]:
    """Summarize the healthy, declining and deceased phases.

    All three phases are always returned, in life-cycle order, even when one is empty. A
    phase's date range is clamped to the observed history (first to last event or commit).
    Events and commits are assigned to phases with ``classify_phase``, so the counts agree
    with the tags written by ``tag_phases``.

    Args:
        events: Timeline events.
        commit_times: Analyzed commit timestamps, used for commit frequency.
        time_of_death: The validated time of death.

    Returns:
        Three summaries.
    """
    death = _aware(time_of_death)
    moments = [_aware(event.timestamp) for event in events] + [_aware(item) for item in commit_times]
    first = min(moments, default=death)
    last = max(moments, default=death)

    healthy_end = min(max(death - timedelta(days=HEALTHY_LEAD_DAYS), first), last)
    declining_end = max(healthy_end, min(death + timedelta(days=DECLINE_TAIL_DAYS), last))
    ranges = {
        TimelinePhase.HEALTHY: (first, healthy_end),
        TimelinePhase.DECLINING: (healthy_end, declining_end),
        TimelinePhase.DECEASED: (declining_end, max(declining_end, last)),
    }

    summaries: list[TimelinePhaseSummary] = []
    for phase, (start, end) in ranges.items():
        members = [event for event in events if classify_phase(event.timestamp, death) == phase]
        commits = sum(1 for item in commit_times if classify_phase(item, death) == phase)
        weeks = max((end - start).total_seconds() / (7 * 86400), 1.0)
        summaries.append(
            TimelinePhaseSummary(
                phase=phase,
                start_date=start,
                end_date=end,
                event_count=len(members),
                critical_count=sum(1 for event in members if event.severity == Severity.CRITICAL),
                warning_count=sum(1 for event in members if event.severity == Severity.WARNING),
                info_count=sum(1 for event in members if event.severity == Severity.INFO),
                avg_commit_frequency_per_week=round(commits / weeks, 2),
            )
        )
    return summaries
