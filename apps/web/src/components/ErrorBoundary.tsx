import { Component, type ErrorInfo, type ReactNode } from 'react';

interface ErrorBoundaryProps {
  children: ReactNode;
  /** Changing this value clears a previous error (for example when the repo changes). */
  resetKey?: string;
}

interface ErrorBoundaryState {
  failed: boolean;
}

/** Catches render errors so one broken section cannot blank the whole page. */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  override state: ErrorBoundaryState = { failed: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { failed: true };
  }

  override componentDidUpdate(previous: ErrorBoundaryProps): void {
    if (this.state.failed && previous.resetKey !== this.props.resetKey) {
      this.setState({ failed: false });
    }
  }

  override componentDidCatch(error: Error, info: ErrorInfo): void {
    if (import.meta.env.DEV) {
      console.error('Render error in JATAYU UI', error, info.componentStack);
    }
  }

  override render(): ReactNode {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="panel border-fatal/40 bg-fatal/[0.04] p-8 text-center" role="alert">
        <h2 className="font-mono text-sm font-semibold uppercase tracking-widest text-fatal">Display error</h2>
        <p className="mx-auto mt-2 max-w-md text-xs leading-relaxed text-slate-300">
          This certificate could not be displayed. The data may be incomplete. Try another repository or reload the page.
        </p>
        <button
          type="button"
          onClick={() => window.location.reload()}
          className="mt-5 min-h-[44px] rounded border border-fatal/40 bg-fatal/10 px-4 py-2 font-mono text-[11px] uppercase tracking-widest text-fatal hover:bg-fatal/20"
        >
          Reload
        </button>
      </div>
    );
  }
}
