import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

/**
 * Top-level UI boundary catching unexpected React render failures cleanly
 * without rendering stack traces or internal component trees to operators.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    if (import.meta.env.DEV) {
      console.error("ShilpVani console render failure:", error, info.componentStack);
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div
          role="alert"
          className="flex min-h-[100dvh] items-center justify-center bg-surface-canvas px-4 text-ink-primary"
        >
          <div className="max-w-md rounded-card border border-status-danger/50 bg-surface-panel p-6">
            <h1 className="text-base font-semibold text-status-danger">
              Console encountered an unexpected error
            </h1>
            <p className="mt-2 text-sm text-ink-secondary">
              Something went wrong displaying the workspace. Reload the page to recover cleanly.
            </p>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="mt-4 min-h-[44px] rounded-control bg-voice-live px-4 py-2 text-sm font-semibold text-surface-canvas"
            >
              Reload Console
            </button>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
