"""Tests for the resurrection spec generator."""

from src.specs.writer import SpecWriter
from src.types import Evidence, RepoConfig, Verdict


def _config() -> RepoConfig:
    """Build a repository configuration for spec tests."""
    return RepoConfig(id="acme-widget", full_name="acme/widget", url="https://github.com/acme/widget")


def test_writer_builds_tasks(sample_verdict: Verdict, sample_evidence: list[Evidence]) -> None:
    """A spec contains metadata, requirements, and ordered tasks."""
    spec = SpecWriter().write(sample_verdict, sample_evidence, _config())
    assert spec.repo_id == "acme-widget"
    assert spec.metadata.repo_name == "widget"
    assert len(spec.tasks) == 4
    assert spec.tasks[1].dependencies == ["T-001"]
    assert spec.tasks[1].parallel_group == "B"


def test_render_follows_template(sample_verdict: Verdict, sample_evidence: list[Evidence]) -> None:
    """Rendering emits all eight template sections and YAML tasks."""
    writer = SpecWriter()
    spec = writer.write(sample_verdict, sample_evidence, _config())
    markdown = writer.render(spec)
    for heading in (
        "## 1. Metadata",
        "## 2. Requirements",
        "## 3. Current State",
        "## 4. Target State",
        "## 5. Migration Strategy",
        "## 6. Tasks",
        "## 7. Rollback Plan",
        "## 8. Acceptance Criteria",
    ):
        assert heading in markdown
    assert "- id: T-001" in markdown
    assert "parallel_group: A" in markdown
    assert "xargs git revert --no-edit" in markdown
    assert "AC1 (R1)" in markdown
