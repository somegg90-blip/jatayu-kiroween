"""Tests for the timeline DAG builder."""

import pytest

from src.timeline.builder import TimelineDAG, build_dag


def test_build_dag_returns_chronological_order(sample_events: list) -> None:
    """Chronological linking yields a valid topological order."""
    dag = build_dag(sample_events)
    assert len(dag) == 2
    order = dag.topological_order()
    assert [event.id for event in order] == ["tl-001", "tl-002"]


def test_dag_detects_cycles(sample_events: list) -> None:
    """A cycle raises a ValueError during traversal."""
    dag = TimelineDAG()
    for event in sample_events:
        dag.add_event(event)
    dag.add_dependency("tl-001", "tl-002")
    dag.add_dependency("tl-002", "tl-001")
    with pytest.raises(ValueError, match="cycle"):
        dag.topological_order()
