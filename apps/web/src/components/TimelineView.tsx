import { memo, useMemo, useRef, useState } from 'react';
import type { TimelineEvent, TimelinePhase, TimelinePhaseSummary } from '@/types';
import { cn, formatDate, formatDateTime, severityTone } from '@/utils';

interface TimelineViewProps {
  events: TimelineEvent[];
  /** Per-phase summaries from the certificate. Optional: counts are derived from events otherwise. */
  phases?: TimelinePhaseSummary[];
  /** Id of the event chosen as the time of death. It is always shown, even in a collapsed phase. */
  timeOfDeathEventId?: string | null;
}

type PhaseFilter = 'all' | 'decline' | 'death';

const PHASE_ORDER: TimelinePhase[] = ['healthy', 'declining', 'deceased'];
/** Events shown when a phase is collapsed. */
const COLLAPSED_PREVIEW: Record<TimelinePhase, number> = { healthy: 3, declining: Infinity, deceased: 2 };
/** Phases expanded by default. Declining is the interesting part. */
const DEFAULT_EXPANDED: Record<TimelinePhase, boolean> = { healthy: false, declining: true, deceased: false };
/** Render at most this many events per phase at once, to keep thousand-event timelines fast. */
const PAGE_SIZE = 100;

const PHASE_STYLE: Record<TimelinePhase, { border: string; bg: string; text: string; dot: string }> = {
  healthy: { border: 'border-l-pulse', bg: 'bg-pulse/[0.04]', text: 'text-pulse', dot: 'bg-pulse' },
  declining: { border: 'border-l-caution', bg: 'bg-caution/[0.05]', text: 'text-caution', dot: 'bg-caution' },
  deceased: { border: 'border-l-fatal', bg: 'bg-fatal/[0.04]', text: 'text-fatal', dot: 'bg-fatal' },
};

const FILTERS: Array<{ value: PhaseFilter; label: string; phases: TimelinePhase[] }> = [
  { value: 'all', label: 'Show All', phases: PHASE_ORDER },
  { value: 'decline', label: 'Decline Only', phases: ['declining'] },
  { value: 'death', label: 'Death & Aftermath', phases: ['declining', 'deceased'] },
];

function durationLabel(start: string, end: string): string {
  const days = Math.max(0, Math.round((+new Date(end) - +new Date(start)) / 86_400_000));
  if (days >= 365) return `${(days / 365).toFixed(1)} years`;
  if (days >= 60) return `${Math.round(days / 30)} months`;
  return `${days} days`;
}

function phaseHeading(phase: TimelinePhase, count: number, critical: number, summary?: TimelinePhaseSummary): string {
  switch (phase) {
    case 'healthy':
      return 'Active Development';
    case 'declining':
      return `Decline Period · ${critical} critical ${critical === 1 ? 'event' : 'events'}`;
    case 'deceased':
      return summary
        ? `Deceased · ${count} ${count === 1 ? 'event' : 'events'} over ${durationLabel(summary.startDate, summary.endDate)}`
        : `Deceased · ${count} ${count === 1 ? 'event' : 'events'}`;
  }
}

function EventItem({ event, isDeath, muted }: { event: TimelineEvent; isDeath: boolean; muted: boolean }) {
  return (
    <li
      className={cn(
        'relative',
        isDeath && 'rounded-md border border-fatal/50 bg-fatal/10 p-2',
        muted && !isDeath && 'opacity-70',
      )}
    >
      <span
        aria-hidden="true"
        className={cn(
          'absolute -left-[1.62rem] top-1 h-2.5 w-2.5 rounded-full ring-4 ring-ink-900',
          isDeath && 'top-3',
          event.severity === 'critical' ? 'bg-fatal' : event.severity === 'warning' ? 'bg-caution' : 'bg-trace',
        )}
      />
      {isDeath && (
        <p className="mb-1 font-mono text-[10px] font-semibold uppercase tracking-widest text-fatal">
          ✝ Time of death
        </p>
      )}
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <span className="break-all font-mono text-[11px] font-semibold text-slate-100">{event.type}</span>
        <time dateTime={event.timestamp} className="font-mono text-[10px] text-slate-400">
          {formatDateTime(event.timestamp)}
        </time>
      </div>
      <p className="mt-0.5 break-words text-[11px] leading-relaxed text-slate-300">{event.description}</p>
      <div className="mt-1 flex flex-wrap items-center gap-2">
        <span className={cn('rounded border px-1.5 py-0.5 font-mono text-[10px] uppercase tracking-wider', severityTone(event.severity))}>
          {event.severity}
        </span>
        <span className="font-mono text-[10px] text-slate-400">actor: {event.actor}</span>
        <span className="truncate font-mono text-[10px] text-slate-400">ref: {event.sourceRef}</span>
      </div>
    </li>
  );
}

interface PhaseSectionProps {
  phase: TimelinePhase;
  events: TimelineEvent[];
  summary?: TimelinePhaseSummary;
  deathEventId?: string | null;
  headingRef?: React.Ref<HTMLHeadingElement>;
}

function PhaseSection({ phase, events, summary, deathEventId, headingRef }: PhaseSectionProps) {
  const [expanded, setExpanded] = useState(DEFAULT_EXPANDED[phase]);
  const [limit, setLimit] = useState(PAGE_SIZE);
  const style = PHASE_STYLE[phase];
  const critical = summary?.criticalCount ?? events.filter((event) => event.severity === 'critical').length;
  const sectionId = `timeline-phase-${phase}`;

  const shown = useMemo(() => {
    if (expanded) return events.slice(0, limit);
    const preview = events.slice(0, COLLAPSED_PREVIEW[phase]);
    // The time-of-death event is always visible, even when its phase is collapsed.
    const death = deathEventId ? events.find((event) => event.id === deathEventId) : undefined;
    return death && !preview.includes(death) ? [...preview, death] : preview;
  }, [expanded, events, limit, phase, deathEventId]);
  const hidden = events.length - shown.length;

  return (
    <section className={cn('rounded-md border-l-4 py-3 pl-4 pr-3', style.border, style.bg)} aria-labelledby={`${sectionId}-heading`}>
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h3
          id={`${sectionId}-heading`}
          ref={headingRef}
          tabIndex={-1}
          className={cn('scroll-mt-4 font-mono text-[11px] font-semibold uppercase tracking-widest', style.text)}
        >
          {phaseHeading(phase, events.length, critical, summary)}
        </h3>
        {summary && (
          <span className="font-mono text-[10px] text-slate-400">
            {formatDate(summary.startDate)} → {formatDate(summary.endDate)} · {summary.avgCommitFrequencyPerWeek} commits/wk
          </span>
        )}
      </div>

      {events.length === 0 ? (
        <p className="font-mono text-[11px] text-slate-400">No events in this phase.</p>
      ) : (
        <ol id={sectionId} className="relative space-y-4 border-l border-ink-600 pl-5">
          {shown.map((event) => (
            <EventItem key={event.id} event={event} isDeath={event.id === deathEventId} muted={phase === 'deceased'} />
          ))}
        </ol>
      )}

      {!expanded && hidden > 0 && (
        <button
          type="button"
          onClick={() => setExpanded(true)}
          aria-controls={sectionId}
          aria-expanded={false}
          className="mt-3 min-h-[44px] w-full rounded border border-ink-600 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-slate-300 hover:text-white"
        >
          Show {hidden} more
        </button>
      )}
      {expanded && events.length > limit && (
        <button
          type="button"
          onClick={() => setLimit((count) => count + PAGE_SIZE)}
          className="mt-3 min-h-[44px] w-full rounded border border-ink-600 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-slate-300 hover:text-white"
        >
          Show {Math.min(PAGE_SIZE, events.length - limit)} more of {events.length - limit} remaining
        </button>
      )}
      {expanded && DEFAULT_EXPANDED[phase] === false && (
        <button
          type="button"
          onClick={() => {
            setExpanded(false);
            setLimit(PAGE_SIZE);
          }}
          aria-controls={sectionId}
          aria-expanded
          className="mt-2 min-h-[44px] w-full rounded px-4 py-2 font-mono text-[10px] uppercase tracking-widest text-slate-400 hover:text-slate-200"
        >
          Collapse
        </button>
      )}
    </section>
  );
}

/** Forensic timeline grouped into healthy, declining and deceased phases. */
function TimelineViewBase({ events, phases = [], timeOfDeathEventId }: TimelineViewProps) {
  const [filter, setFilter] = useState<PhaseFilter>('all');
  const declineRef = useRef<HTMLHeadingElement>(null);

  const sorted = useMemo(
    () => [...events].sort((a, b) => +new Date(a.timestamp) - +new Date(b.timestamp)),
    [events],
  );
  const grouped = useMemo(() => {
    const groups: Record<TimelinePhase, TimelineEvent[]> = { healthy: [], declining: [], deceased: [] };
    for (const event of sorted) if (event.phase) groups[event.phase].push(event);
    return groups;
  }, [sorted]);
  const hasPhases = sorted.some((event) => event.phase);
  const summaries = useMemo(() => new Map(phases.map((item) => [item.phase, item])), [phases]);
  const visiblePhases = FILTERS.find((item) => item.value === filter)?.phases ?? PHASE_ORDER;

  function jumpToDecline() {
    if (!visiblePhases.includes('declining')) setFilter('all');
    // Wait for the section to render if the filter just changed.
    requestAnimationFrame(() => {
      declineRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
      declineRef.current?.focus({ preventScroll: true });
    });
  }

  return (
    <section className="panel p-5" aria-labelledby="timeline-heading">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <h2 id="timeline-heading" className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">
          Life Timeline
        </h2>
        {hasPhases && (
          <button
            type="button"
            onClick={jumpToDecline}
            className="min-h-[36px] rounded border border-caution/40 bg-caution/10 px-3 py-1.5 font-mono text-[10px] uppercase tracking-widest text-caution hover:bg-caution/20"
          >
            Jump to Decline
          </button>
        )}
      </div>

      {hasPhases && (
        <div role="group" aria-label="Filter timeline by phase" className="mb-4 flex flex-wrap gap-1.5">
          {FILTERS.map((item) => (
            <button
              key={item.value}
              type="button"
              onClick={() => setFilter(item.value)}
              aria-pressed={filter === item.value}
              className={cn(
                'min-h-[36px] rounded border px-3 py-1.5 font-mono text-[10px] uppercase tracking-widest transition-colors',
                filter === item.value
                  ? 'border-trace/50 bg-trace/10 text-trace'
                  : 'border-ink-700 text-slate-400 hover:border-ink-600 hover:text-slate-200',
              )}
            >
              {item.label}
            </button>
          ))}
        </div>
      )}

      {sorted.length === 0 ? (
        <p className="py-6 text-center font-mono text-[11px] text-slate-400">No timeline events recorded.</p>
      ) : hasPhases ? (
        <div className="max-h-[640px] space-y-3 overflow-y-auto pr-1">
          {PHASE_ORDER.filter((phase) => visiblePhases.includes(phase)).map((phase) => (
            <PhaseSection
              key={phase}
              phase={phase}
              events={grouped[phase]}
              summary={summaries.get(phase)}
              deathEventId={timeOfDeathEventId}
              headingRef={phase === 'declining' ? declineRef : undefined}
            />
          ))}
        </div>
      ) : (
        // Certificates created before phase analysis: plain list, as before.
        <FlatTimeline events={sorted} deathEventId={timeOfDeathEventId} />
      )}
    </section>
  );
}

function FlatTimeline({ events, deathEventId }: { events: TimelineEvent[]; deathEventId?: string | null }) {
  const [visible, setVisible] = useState(PAGE_SIZE);
  return (
    <>
      <ol className="relative max-h-96 space-y-4 overflow-y-auto border-l border-ink-600 pl-5">
        {events.slice(0, visible).map((event) => (
          <EventItem key={event.id} event={event} isDeath={event.id === deathEventId} muted={false} />
        ))}
      </ol>
      {events.length > visible && (
        <button
          type="button"
          onClick={() => setVisible((count) => count + PAGE_SIZE)}
          className="mt-4 min-h-[44px] w-full rounded border border-ink-600 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-slate-300 hover:text-white"
        >
          Show {Math.min(PAGE_SIZE, events.length - visible)} more of {events.length - visible} remaining
        </button>
      )}
    </>
  );
}

export const TimelineView = memo(TimelineViewBase);
