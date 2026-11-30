import { memo, useMemo } from 'react';
import { asPercent, buildTracePath, cn, healthTone } from '@/utils';

interface PulseTraceProps {
  /** Latest health score as a 0-1 fraction. */
  healthScore: number;
  height?: number;
  className?: string;
  compact?: boolean;
}

/**
 * ECG-style readout of the repository's "heart". A healthy score produces
 * rhythmic QRS complexes; a dead score produces a near-flat line.
 */
function PulseTraceBase({ healthScore, height = 96, className, compact = false }: PulseTraceProps) {
  const width = 600;
  const tone = healthTone(healthScore);
  const alive = healthScore >= 0.4;
  const points = useMemo(() => buildTracePath(width, height, alive), [height, alive]);

  return (
    <div className={cn('relative overflow-hidden rounded-md border border-ink-700/70 bg-ink-950/80', className)}>
      <div className="pointer-events-none absolute inset-0 grid-backdrop opacity-60" aria-hidden="true" />

      {!compact && (
        <div className="absolute left-3 top-2 z-10 flex items-center gap-2">
          <span className={cn('h-1.5 w-1.5 rounded-full', alive ? 'bg-pulse' : 'bg-fatal', 'animate-flicker')} />
          <span className="forensic-label">PULSE TRACE / HEALTH {asPercent(healthScore)}</span>
        </div>
      )}

      <svg
        viewBox={`0 0 ${width} ${height}`}
        preserveAspectRatio="none"
        className="relative block h-full w-full"
        style={{ height }}
        role="img"
        aria-label={`Pulse trace. Repository health ${asPercent(healthScore)}. ${alive ? 'Active pulse detected.' : 'No activity: flatline.'}`}
      >
        <title>{alive ? 'Active pulse' : 'Flatline'} at {asPercent(healthScore)} health</title>
        <line x1="0" y1={height / 2} x2={width} y2={height / 2} stroke={tone.hex} strokeOpacity="0.12" strokeDasharray="4 6" />
        <polyline
          points={points}
          fill="none"
          stroke={tone.hex}
          strokeWidth={alive ? 2 : 1.4}
          strokeLinejoin="round"
          strokeLinecap="round"
          vectorEffect="non-scaling-stroke"
          className="animate-trace-draw drop-shadow-[0_0_6px_currentColor]"
          style={{ color: tone.hex, strokeDasharray: 1000 }}
        />
      </svg>

      {!compact && (
        <div className={cn('absolute bottom-2 right-3 font-mono text-[10px] uppercase tracking-widest', tone.text)}>
          {alive ? 'SIGNAL ACQUIRED' : 'FLATLINE — NO SIGNAL'}
        </div>
      )}
    </div>
  );
}

export const PulseTrace = memo(PulseTraceBase);
