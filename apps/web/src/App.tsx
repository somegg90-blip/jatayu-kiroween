import { useEffect, useId, useState, type FormEvent } from 'react';
import { CertificatePage, ErrorBoundary } from '@/components';
import { isValidRepo, normalizeRepo } from '@/api/client';

/** Well-known deprecated or archived projects, offered as starting points. */
const EXAMPLE_REPOS = [
  'kriskowal/q',
  'bower/bower',
  'request/request',
  'left-pad/left-pad',
  'petkaantonov/bluebird',
  'sass/node-sass',
];

/** Read a shareable ?repo= parameter on first mount. The default is empty. */
function initialRepo(): string {
  return new URLSearchParams(window.location.search).get('repo') ?? '';
}

export default function App() {
  const [input, setInput] = useState(initialRepo);
  const [repo, setRepo] = useState(() => (isValidRepo(initialRepo()) ? initialRepo() : ''));
  const [fieldError, setFieldError] = useState<string | null>(null);
  const errorId = useId();
  const repoId = repo ? normalizeRepo(repo).replace('/', '-') : '';

  // Keep the URL shareable: /?repo=owner/name can be opened directly.
  useEffect(() => {
    const url = new URL(window.location.href);
    if (repo) url.searchParams.set('repo', repo);
    else url.searchParams.delete('repo');
    window.history.replaceState({}, '', url);
  }, [repo]);

  function load(value: string) {
    const next = value.trim();
    if (!isValidRepo(next)) {
      setFieldError('Enter a GitHub repository as owner/name, for example request/request.');
      return;
    }
    setFieldError(null);
    setInput(next);
    setRepo(next);
  }

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    load(input);
  }

  return (
    <div className="min-h-screen">
      <div className="pointer-events-none fixed inset-0 grid-backdrop opacity-40" aria-hidden="true" />

      <main className="relative mx-auto w-full max-w-6xl px-4 py-8 sm:px-6 lg:py-12">
        <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
          <div className="flex min-w-0 items-center gap-3">
            <div className="relative flex h-9 w-9 shrink-0 items-center justify-center rounded border border-pulse/40 bg-pulse/10">
              <span className="font-mono text-lg font-bold text-pulse text-glow" aria-hidden="true">J</span>
              <span className="absolute -right-1 -top-1 h-2 w-2 animate-ping-slow rounded-full bg-pulse" aria-hidden="true" />
            </div>
            <div className="min-w-0">
              <p className="font-mono text-base font-bold tracking-[0.18em] text-slate-100">JATAYU</p>
              <p className="forensic-label truncate" title={repo || undefined}>
                {repo || 'Forensic resurrection engine for dead software'}
              </p>
            </div>
          </div>
          <span className="rounded border border-ink-700 bg-ink-900/70 px-3 py-1.5 font-mono text-[10px] uppercase tracking-widest text-slate-400">
            Death Certificate Terminal
          </span>
        </div>

        <form onSubmit={handleSubmit} className="panel mb-3 flex flex-col gap-3 p-4 sm:flex-row sm:items-center" noValidate>
          <label htmlFor="repo" className="forensic-label shrink-0">
            Subject repo
          </label>
          <input
            id="repo"
            value={input}
            onChange={(event) => setInput(event.target.value)}
            placeholder="owner/repository"
            spellCheck={false}
            autoComplete="off"
            aria-invalid={fieldError ? true : undefined}
            aria-describedby={fieldError ? errorId : undefined}
            className="min-h-[44px] min-w-0 flex-1 rounded border border-ink-600 bg-ink-950 px-3 py-2 font-mono text-xs text-slate-200 placeholder:text-slate-400 focus:border-trace/60"
          />
          <button
            type="submit"
            className="min-h-[44px] shrink-0 rounded border border-pulse/40 bg-pulse/10 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-pulse transition-colors hover:bg-pulse/20"
          >
            Load certificate
          </button>
        </form>
        {fieldError && (
          <p id={errorId} role="alert" className="mb-3 font-mono text-[11px] text-fatal">
            {fieldError}
          </p>
        )}

        <div className="mb-6 flex flex-wrap items-center gap-2">
          <span className="forensic-label mr-1">Try:</span>
          {EXAMPLE_REPOS.map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => load(item)}
              aria-pressed={repo === item}
              className={`min-h-[44px] rounded border px-3 py-2 font-mono text-[11px] transition-colors sm:min-h-[36px] ${
                repo === item
                  ? 'border-trace/50 bg-trace/10 text-trace'
                  : 'border-ink-700 text-slate-400 hover:border-ink-600 hover:text-slate-200'
              }`}
            >
              {item}
            </button>
          ))}
        </div>

        {repoId ? (
          <ErrorBoundary resetKey={repoId}>
            <CertificatePage repoId={repoId} repoFullName={repo} />
          </ErrorBoundary>
        ) : (
          <section className="panel p-8 text-center">
            <h1 className="font-mono text-sm font-semibold uppercase tracking-widest text-slate-200">
              Read the black box of a dead repository
            </h1>
            <p className="mx-auto mt-2 max-w-md text-xs leading-relaxed text-slate-300">
              Enter a GitHub repository. JATAYU reconstructs its decline, debates the cause of death, and
              reports what it can verify.
            </p>
          </section>
        )}
      </main>
    </div>
  );
}
