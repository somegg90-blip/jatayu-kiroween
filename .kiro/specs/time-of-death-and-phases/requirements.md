# Requirements Document

## Introduction

For `bower/bower`, the Death Certificate reported a time of death of 13 October 2024. That was simply the last commit. A repository often limps on for years after the event that killed it, so the last commit date is the wrong answer. The timeline UI had a related problem: a dense burst of warning events from an active period buried the long, quiet period after death.

This spec defines a validated time of death and a three-phase timeline (healthy, declining, deceased).

> Status: implemented. Measured on the real `bower/bower` history (2,793 commits): the old behavior reported 2024-10-13; the new algorithm reports 2016-06-12 (commit `9317bb6`, LARGE_DELETION), where commits in the next 90 days fell from 99 to 5, a 95% drop.

## Glossary

- **Candidate**: a timeline event with severity `critical` or `warning`.
- **Activity window**: commits in the 90 days before (`[t-90d, t)`) or after (`(t, t+90d]`) a moment `t`.
- **Activity ratio**: commits after divided by commits before. 0.0 when there were none before.
- **Activity changepoint**: a sustained shift in weekly commit counts, with a direction and a confidence from 0 to 1.

## Requirements

### Requirement 1

**User Story:** As a forensic analyst, I want the time of death to be the event after which activity collapsed, so that the certificate points at the cause rather than the last sign of life.

#### Acceptance Criteria

1. WHEN determining the time of death THEN THE SYSTEM SHALL consider only candidates, ordered by score descending and then by timestamp ascending.
2. WHEN a candidate's after-window has fewer than 30% of the commits in its before-window THEN THE SYSTEM SHALL treat the drop as sharp.
3. WHEN a candidate's after-window has more than 2 commits per week on average THEN THE SYSTEM SHALL NOT treat it as a death, even if the drop is sharp.
4. WHEN a candidate's after-window ends after the current time THEN THE SYSTEM SHALL NOT use it, because the outcome is not yet observed.
5. WHEN a candidate passes criteria 2 to 4 THEN THE SYSTEM SHALL return its timestamp with method `scored_event` and confidence equal to its score.

### Requirement 2

**User Story:** As a forensic analyst, I want graceful fallbacks, so that a certificate is always produced and always says how its time of death was found.

#### Acceptance Criteria

1. WHEN no candidate validates THEN THE SYSTEM SHALL use the decline changepoint with the highest confidence, with method `changepoint` and confidence equal to 100 times the changepoint confidence.
2. WHEN no candidate validates and there is no decline changepoint THEN THE SYSTEM SHALL use the highest-scored critical event, unvalidated, with method `fallback`.
3. WHEN none of the above applies THEN THE SYSTEM SHALL use the last commit date with method `fallback`, confidence 0, and a note, and SHALL log a warning.
4. WHEN a fallback is used THEN THE SYSTEM SHALL add the note to the verdict's contributing factors.

### Requirement 3

**User Story:** As a reader of the certificate, I want to see the evidence behind the time of death, so that I can judge it myself.

#### Acceptance Criteria

1. THE SYSTEM SHALL include in the certificate `timeOfDeath`, `timeOfDeathEvent`, `timeOfDeathMethod`, `timeOfDeathConfidence`, `activityBeforeDeath`, `activityAfterDeath` and `activityRatio`.
2. THE SYSTEM SHALL use the validated time of death for the vitals and the verdict, and SHALL keep the last commit date as a separate field.
3. WHEN the time of death came from an event THEN THE SYSTEM SHALL show a subtitle such as "Identified from commit 9317bb6 · 90% confidence · activity dropped 95% (99 → 5 commits in 90 days)".
4. WHERE a certificate predates these fields THE SYSTEM SHALL still load it and display the verdict's time of death.

### Requirement 4

**User Story:** As a reader, I want the timeline split into phases, so that the decline is visible and is not buried by healthy-period noise.

#### Acceptance Criteria

1. THE SYSTEM SHALL tag each timeline event `healthy` when it is more than 30 days before the time of death, `declining` from 30 days before to 90 days after, and `deceased` after that.
2. THE SYSTEM SHALL provide one summary per phase with start date, end date, event count, critical, warning and info counts, and average commits per week.
3. THE SYSTEM SHALL serve the summaries at `GET /repos/{repo_id}/timeline/phases` and embed them in the certificate.
4. WHEN the certificate predates phase analysis THEN THE SYSTEM SHALL return 404 from the phases endpoint with a hint to re-run the autopsy.
5. THE SYSTEM SHALL keep existing timeline endpoints and fields unchanged and only add the `phase` field.

### Requirement 5

**User Story:** As a judge watching the demo, I want the interesting part of the timeline in front of me, so that I do not scroll through hundreds of routine events.

#### Acceptance Criteria

1. THE SYSTEM SHALL group timeline events under phase headers: "Active Development" (green), "Decline Period · N critical events" (amber), "Deceased · N events over D" (red).
2. THE SYSTEM SHALL collapse the healthy phase to 3 events and the deceased phase to 2 events by default, and expand the declining phase.
3. WHILE a phase is collapsed THE SYSTEM SHALL still show the time-of-death event.
4. THE SYSTEM SHALL provide a "Jump to Decline" button and the filters "Show All", "Decline Only" and "Death & Aftermath".
5. THE SYSTEM SHALL shade the health history chart by phase.
6. WHERE events carry no phase THE SYSTEM SHALL render the plain timeline list as before.
