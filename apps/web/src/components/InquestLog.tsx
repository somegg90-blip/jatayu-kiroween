import type { InquestLogEntry } from '@/types';
import { formatDateTime, scorePercent } from '@/utils';

interface InquestLogProps {
  entries: InquestLogEntry[];
}

/** Terminal-style audit log of the multi-agent inquest. */
export function InquestLog({ entries }: InquestLogProps) {
  return (
    <section className="panel overflow-hidden">
      <div className="flex items-center gap-2 border-b border-ink-700/60 bg-ink-950/60 px-4 py-2.5">
        <span className="h-2 w-2 rounded-full bg-fatal/80" />
        <span className="h-2 w-2 rounded-full bg-caution/80" />
        <span className="h-2 w-2 rounded-full bg-pulse/80" />
        <span className="ml-2 font-mono text-[10px] uppercase tracking-widest text-slate-400">inquest.log</span>
      </div>

      <div className="max-h-80 space-y-2 overflow-y-auto p-4 font-mono text-[11px] leading-relaxed">
        {entries.map((entry) => (
          <div key={`${entry.round}-${entry.agentName}`} className="border-b border-ink-800/60 pb-2 last:border-0">
            <div className="flex flex-wrap items-center gap-x-2 text-[10px]">
              <span className="text-slate-400">R{entry.round}</span>
              <span className="text-slate-400">{formatDateTime(entry.timestamp)}</span>
              <span className="text-trace">{entry.agentName}</span>
              <span className="text-slate-400">({entry.agentRole})</span>
              {entry.confidence !== undefined && (
                <span className="text-caution">{scorePercent(entry.confidence)}</span>
              )}
            </div>
            {entry.hypothesis && (
              <p className="mt-1 text-slate-300">
                <span className="text-pulse">hypothesis:</span> {entry.hypothesis}
              </p>
            )}
            <p className="mt-0.5 text-slate-400">{entry.rationale}</p>
          </div>
        ))}
      </div>
    </section>
  );
}
