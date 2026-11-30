"""Run the Crew on a small synthetic timeline and write the full trace to JSON.

Usage (from jatayu/):  python scripts/export_crew_trace.py [output.json]

With no LLM key set, the deterministic template client answers, and the trace says so.
Set LLM_PROVIDER and the matching key to record a real debate. The input timeline is
synthetic and is labelled as such in the output.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.api.routes import _build_evidence  # noqa: E402
from src.inquest.engine import DeterministicLLMClient, InquestContext, InquestEngine  # noqa: E402
from src.timeline.scorer import score_events  # noqa: E402
from src.types import Severity, TimelineEvent, TimelineEventType  # noqa: E402

DEFAULT_OUTPUT = Path(__file__).resolve().parents[2] / ".kiro" / "crew" / "sample-trace.json"

SYNTHETIC = [
    (TimelineEventType.AUTHOR_CHURN, Severity.WARNING, "Lead maintainer stopped committing", "commit:a1b2c3d"),
    (TimelineEventType.COMMIT_FREQUENCY_DROP, Severity.CRITICAL, "Weekly commits fell from 14 to 1", "analysis:cadence"),
    (TimelineEventType.CI_FAILURE, Severity.CRITICAL, "Workflow run 4492 failure", "ci:4492"),
    (TimelineEventType.CI_FAILURE, Severity.CRITICAL, "Workflow run 4510 failure", "ci:4510"),
    (TimelineEventType.STALLED_ISSUE, Severity.WARNING, "Issue #118 open 400 days: Build fails on Node 18", "issue:118"),
    (TimelineEventType.ABANDONED_PR, Severity.WARNING, "PR #131 open 380 days: Bump dependencies", "pr:131"),
    (TimelineEventType.CORE_FILE_DELETED, Severity.CRITICAL, "package-lock.json deleted", "commit:e5f6a7b"),
]


async def main(output: Path) -> None:
    """Run the Crew and save the trace."""
    start = datetime(2023, 1, 10, tzinfo=UTC)
    events = score_events(
        [
            TimelineEvent(
                id=f"{ref.split(':')[0]}-{index + 1:04d}",
                type=kind,
                timestamp=start + timedelta(days=45 * index),
                severity=severity,
                actor="maintainer",
                description=description,
                source_ref=ref,
            )
            for index, (kind, severity, description, ref) in enumerate(SYNTHETIC)
        ]
    )
    evidence = _build_evidence(events, "example/dead-project")
    engine = InquestEngine()
    result = await engine.run(InquestContext(repo_id="example-dead-project", evidence=evidence, events=events))
    trace = {
        "note": "Input timeline is synthetic. Output comes from the client named below.",
        "llm_client": type(engine.llm).__name__,
        "is_deterministic_template": isinstance(engine.llm, DeterministicLLMClient),
        "input_events": [event.model_dump(mode="json", by_alias=True) for event in events],
        "log": [entry.model_dump(mode="json", by_alias=True) for entry in result.log.entries],
        "verdict": result.verdict.model_dump(mode="json", by_alias=True),
        "consensus_rule": (
            "confidence = mean(Architect, Product, Forensic-after-rebuttal) - 0.25 * Skeptic confidence"
        ),
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(trace, indent=2), encoding="utf-8")
    print(f"wrote {output} ({trace['llm_client']})")


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_OUTPUT))
