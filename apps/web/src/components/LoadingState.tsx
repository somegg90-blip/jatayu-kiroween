interface LoadingStateProps {
  /** Render a named skeleton for each certificate section. */
  sections?: boolean;
}

/** Skeleton shown while the inquest engine is processing a case. */
export function LoadingState({ sections = false }: LoadingStateProps) {
  return (
    <div className="space-y-4" aria-busy="true" aria-live="polite">
      <div className="panel animate-pulse p-6">
        <div className="h-4 w-32 rounded bg-ink-700" />
        <div className="mt-5 h-12 w-64 rounded bg-ink-700" />
        <div className="mt-4 h-3 w-full max-w-xl rounded bg-ink-800" />
        <div className="mt-2 h-3 w-3/4 max-w-lg rounded bg-ink-800" />
        <div className="mt-6 h-24 w-full rounded bg-ink-800" />
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        {[0, 1].map((i) => (
          <div key={i} className="panel animate-pulse space-y-3 p-5" style={{ animationDelay: `${i * 120}ms` }}>
            <div className="h-3 w-40 rounded bg-ink-700" />
            <div className="h-3 w-full rounded bg-ink-800" />
            <div className="h-3 w-5/6 rounded bg-ink-800" />
            <div className="h-20 w-full rounded bg-ink-800" />
          </div>
        ))}
      </div>

      {sections && (
        <div className="grid gap-4 lg:grid-cols-2">
          {['PulseTrace', 'Claims', 'InquestLog', 'ProofOfLife'].map((section) => (
            <div key={section} className="panel animate-pulse space-y-3 p-5" aria-label={`${section} loading`}>
              <div className="forensic-label">{section}</div>
              <div className="h-3 w-4/5 rounded bg-ink-800" />
              <div className="h-3 w-3/5 rounded bg-ink-800" />
              <div className="h-16 w-full rounded bg-ink-800" />
            </div>
          ))}
        </div>
      )}

      <p className="text-center font-mono text-[10px] uppercase tracking-[0.3em] text-slate-400">
        Opening case file · sampling evidence…
      </p>
    </div>
  );
}
