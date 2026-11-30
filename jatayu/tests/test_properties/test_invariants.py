"""Property-based tests for JATAYU's safety and integrity invariants (Hypothesis).

These back the claims in KIRO_USAGE.md: acyclic task graphs, bounded pulse samples,
safe repository parsing, and a locked-down sandbox command line.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from src.api.exceptions import JataayuError
from src.defibrillator.sandbox import DockerSandbox
from src.hooks.pipeline import topological_levels, validate_tasks
from src.timeline.changepoint import health_series
from src.types import Severity, Task, TaskRisk, TimelineEvent, TimelineEventType
from src.validation import is_valid_repo_id, parse_github_repo


def _task(index: int, deps: list[str]) -> Task:
    return Task(
        id=f"T-{index:03d}",
        description=f"task {index}",
        files_affected=["src/"],
        risk=TaskRisk.LOW,
        rollback_command="git revert HEAD",
        dependencies=deps,
        acceptance_criteria="done",
    )


@st.composite
def acyclic_tasks(draw: st.DrawFn) -> list[Task]:
    """Tasks whose dependencies only point at earlier tasks, so no cycle can exist."""
    size = draw(st.integers(min_value=1, max_value=12))
    tasks: list[Task] = []
    for index in range(size):
        pool = [f"T-{i:03d}" for i in range(index)]
        deps = draw(st.lists(st.sampled_from(pool), unique=True, max_size=len(pool))) if pool else []
        tasks.append(_task(index, deps))
    return tasks


@given(acyclic_tasks())
def test_acyclic_task_graph_validates_and_sorts(tasks: list[Task]) -> None:
    """Every acyclic graph validates, and every dependency lands in an earlier level."""
    assert validate_tasks(tasks) == []
    levels = topological_levels(tasks)
    position = {task_id: level for level, ids in enumerate(levels) for task_id in ids}
    assert set(position) == {task.id for task in tasks}
    for task in tasks:
        assert all(position[dep] < position[task.id] for dep in task.dependencies)


@given(acyclic_tasks())
def test_back_edge_is_always_reported_as_a_cycle(tasks: list[Task]) -> None:
    """Making the first task depend on the last one creates a cycle that must be caught."""
    if len(tasks) < 2:
        return
    last = tasks[-1]
    # Force a path first -> ... -> last, then close the loop.
    chain = [_task(i, [f"T-{i - 1:03d}"] if i else []) for i in range(len(tasks))]
    chain[0] = _task(0, [last.id])
    assert any("cycle" in problem for problem in validate_tasks(chain))


@settings(max_examples=60)
@given(
    st.lists(
        st.tuples(st.integers(min_value=0, max_value=3000), st.sampled_from(list(TimelineEventType)), st.sampled_from(list(Severity))),
        min_size=1,
        max_size=40,
    ),
    st.integers(min_value=1, max_value=20),
)
def test_health_series_is_bounded_and_chronological(
    raw: list[tuple[int, TimelineEventType, Severity]], bins: int
) -> None:
    """Pulse samples stay within [0, 1], never exceed the bin count, and never go back in time."""
    base = datetime(2020, 1, 1, tzinfo=UTC)
    events = [
        TimelineEvent(
            id=f"e{i}",
            type=kind,
            timestamp=base + timedelta(days=day),
            severity=severity,
            actor="a",
            description="d",
            source_ref=f"commit:{i}",
        )
        for i, (day, kind, severity) in enumerate(raw)
    ]
    series = health_series(events, bin_count=bins)
    assert 1 <= len(series) <= bins
    assert all(0.0 <= sample.health_score <= 1.0 for sample in series)
    dates = [sample.date for sample in series]
    assert dates == sorted(dates)


@settings(max_examples=300)
@given(st.text(max_size=120))
def test_repo_parser_never_returns_unsafe_parts(value: str) -> None:
    """Whatever the input, the parser either rejects it or returns parts safe for paths and URLs."""
    try:
        owner, name = parse_github_repo(value)
    except JataayuError:
        return
    for part in (owner, name):
        assert part and ".." not in part and "/" not in part and "\\" not in part
        assert not part.startswith("-") and not any(ch.isspace() for ch in part)
    assert is_valid_repo_id(f"{owner}-{name}") or name.startswith((".", "_"))


@given(st.text(alphabet=st.characters(blacklist_categories=("Cs",)), max_size=40))
def test_repo_id_check_rejects_traversal(value: str) -> None:
    """Identifiers accepted for file paths never contain separators or '..'."""
    if is_valid_repo_id(value):
        assert "/" not in value and "\\" not in value and ".." not in value
        assert value[0].isalnum()


@given(
    st.text(min_size=1, max_size=30, alphabet="abc123_-"),
    st.booleans(),
    st.one_of(st.none(), st.text(min_size=1, max_size=20, alphabet="abc123")),
    st.booleans(),
)
def test_sandbox_command_is_always_locked_down(
    container: str, network: bool, volume: str | None, stdin: bool
) -> None:
    """No generated docker command is privileged, mounts the socket or a host path, or keeps capabilities."""
    argv = DockerSandbox().build_argv(
        ["npm", "test"], "node:20-slim", f"jatayu-{container}",
        volume=f"jatayu-ws-{volume}" if volume else None, network=network, stdin=stdin,
    )
    joined = " ".join(argv)
    assert "--privileged" not in argv
    assert "--cap-add" not in argv
    assert "docker.sock" not in joined
    assert "-v" not in argv and "--volume" not in argv
    assert "type=bind" not in joined
    assert argv[argv.index("--cap-drop") + 1] == "ALL"
    assert "no-new-privileges" in joined
    assert "--read-only" in argv
    assert argv[argv.index("--network") + 1] == ("bridge" if network else "none")
    assert argv[argv.index("--user") + 1] == "1000:1000"
    if volume:
        assert f"type=volume,src=jatayu-ws-{volume},dst=/workspace" in argv
