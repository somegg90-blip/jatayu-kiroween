"""Kiro-visible entry point for the JATAYU runtime pipeline hooks.

The implementation lives in ``jatayu/src/hooks/pipeline.py`` so the API can import it.
These are JATAYU pipeline events, not Kiro IDE triggers. The IDE hooks are the JSON files
next to this one.

    ingestion.completed      post_ingestion       build Decline Timeline
    timeline.built           post_timeline        score events + changepoint detection
    inquest.requested        pre_inquest          gate: >= 10 events (JATAYU_INQUEST_MIN_EVENTS)
    inquest.completed        post_inquest         verdict -> resurrection spec
    defibrillator.requested  pre_defibrillator    gate: valid, acyclic task graph
    defibrillator.completed  post_defibrillator   Death Certificate + proof-of-life reports
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "jatayu"))

from src.hooks.pipeline import HOOKS, HookEvent, HookResult, HookStatus, emit, run_hook  # noqa: E402

__all__ = ["HOOKS", "HookEvent", "HookResult", "HookStatus", "emit", "run_hook"]