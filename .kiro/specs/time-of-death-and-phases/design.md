# Design Document: Time of Death and Timeline Phases

## Overview

The pipeline already scores events. This design adds one input, commit timestamps, and uses it to check each candidate against what actually happened next. The chosen moment then splits the timeline into three phases. The algorithm is deterministic, needs no LLM, and records how it reached its answer.

## Architecture

```mermaid
flowchart TD
    Clone[clone] --> Times[git.commit_times]
    Clone --> Ingest[git.ingest_git_history]
    Ingest --> Hook1[post_ingestion hook] --> Hook2[post_timeline hook: score_events]
    Times --> CP[changepoint.detect_activity_changepoints]
    Hook2 --> TOD[scorer.get_time_of_death]
    Times --> TOD
    CP --> TOD
    TOD --> Tag[builder.tag_phases]
    TOD --> Sum[builder.summarize_phases]
    Tag --> Cert[DeathCertificate]
    Sum --> Cert
    Cert --> API["GET /repos/{id}/timeline/phases"]
    Cert --> UI[TimelineView, TimeOfDeath, HealthHistory]
```

## Algorithm

```
candidates = events with severity in {critical, warning}
sort by (-score, timestamp, id)
for event in candidates:
    if event.timestamp + 90d > now: continue          # outcome not observed yet
    before, after = commits in [t-90d, t), (t, t+90d]
    if before > 0 and after < 0.3 * before and after <= 2 * 90/7:
        return event, method="scored_event", confidence=score
best decline changepoint  -> method="changepoint", confidence = 100 * cp.confidence
top critical event        -> method="fallback" (unvalidated), with note
last commit date          -> method="fallback", confidence 0, note, logged warning
```

### Why the absolute floor (Requirement 1.3)

The ratio test alone failed on real data. On `bower/bower` it picked 2013-08-07: the end of a sprint, 747 commits in the 90 days before and 220 after. A 70% drop, but 220 commits in 90 days is a healthy project. Adding "at most 2 commits per week afterwards" makes the rule mean what the requirement says, a sustained period of low activity. The constant is `MAX_COMMITS_PER_WEEK_AFTER_DEATH` and can be disabled with `max_after_per_week=None`.

| Rule on `bower/bower` | Result |
| --- | --- |
| Last commit (old behavior) | 2024-10-13 |
| Ratio < 0.3 only | 2013-08-07 (747 → 220) |
| Ratio < 0.3 and ≤ 2 commits/week after | **2016-06-12 (99 → 5)** |

The original report suggested the Oct-Nov 2015 cluster. Activity rose after it (126 → 204 commits around 2015-11-15), so it fails the drop test under any of these rules.

### Activity changepoints

Weekly commit counts from the first commit to `now`. For each week, compare the mean of the 8 weeks before with the 8 weeks after. Confidence is `|after - before| / max(before, after)`. Shifts below 0.5 confidence, or where both sides are under 1 commit a week, are ignored. Only the strongest shift within any 8-week span is kept.

## Components and Interfaces

| Function | File | Notes |
| --- | --- | --- |
| `commit_times(repo_path, limit)` | `jatayu/src/ingestion/git.py` | Committer timestamps, oldest first; empty on error |
| `score_all(events) -> dict[str, float]` | `jatayu/src/timeline/scorer.py` | |
| `activity_around(times, moment, window_days)` | `jatayu/src/timeline/scorer.py` | Binary search; the moment itself is in neither window |
| `get_time_of_death(events, commit_times, changepoints, *, now, window_days, drop_threshold, max_after_per_week, fallback) -> TimeOfDeath` | `jatayu/src/timeline/scorer.py` | |
| `classify_phase(moment, time_of_death)` | `jatayu/src/timeline/scorer.py` | |
| `detect_activity_changepoints(commit_times, until, ...)` | `jatayu/src/timeline/changepoint.py` | |
| `tag_phases(events, time_of_death)` | `jatayu/src/timeline/builder.py` | Returns copies |
| `build_dag(events, time_of_death=None)` | `jatayu/src/timeline/builder.py` | Old signature still works; tags phases when given |
| `summarize_phases(events, commit_times, time_of_death)` | `jatayu/src/timeline/builder.py` | Always three summaries in life-cycle order |

## Data Models

Defined in `jatayu/src/types.py`:

- `TimelinePhase`: `healthy | declining | deceased`.
- `TimelineEvent.phase: TimelinePhase | None` (new, optional).
- `TimeOfDeath`: timestamp, event, method, confidence 0-100, activity before and after, ratio, note.
- `TimelinePhaseSummary`: phase, start and end, event and severity counts, average commits per week.
- `ActivityChangepoint`: timestamp, direction, confidence, mean before and after.
- `DeathCertificate`: seven time-of-death fields and `timelinePhases`, all optional for backward compatibility.

## Frontend

- `apps/web/src/components/TimeOfDeath.tsx` renders the date and the explanation from `describeTimeOfDeath()` in `utils.ts`.
- `ProjectVitals` replaces "Dormant window" (which went negative once death preceded the last commit) with "Afterlife": death to last commit.
- `TimelineView` groups by phase with collapse rules, a pinned time-of-death item, "Jump to Decline" and three filters; falls back to the flat list for old certificates.
- `HealthHistory` shades each sample by the phase whose date range contains it.

## Error Handling

- No git history (empty `commit_times`): no candidate can validate, no changepoints, so the chain ends at the last-event fallback with a note.
- Old certificates: all new fields are optional; the phases endpoint returns 404 with a re-run hint rather than numbers computed without commit data.

## Testing Strategy

Unit tests in `jatayu/tests/test_timeline/test_time_of_death.py`:

- A synthetic bower-like history dies at the 2015 core-file deletion, not the 2024 last commit.
- A top-scored event inside healthy activity is rejected.
- The end of a sprint is not a death; with the floor disabled it would be.
- Ties go to the earlier event; info events are ignored; an unobserved after-window cannot validate.
- Each fallback in order, including the logged last-commit fallback.
- Window and phase boundaries; phase tags agree with summaries; the old `build_dag` call leaves phases unset.

API tests in `jatayu/tests/test_api/test_routes.py` check the new certificate fields and the phases endpoint.
