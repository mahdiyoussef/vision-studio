import { Component, type ReactNode, useEffect, useState } from 'react';
import { ApiError, isAbortError } from '@/services/apiClient';
import { Button } from '@/shared/components/ui/button';

export class AppErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error) {
    console.error('VisionStudio renderer failed', error.name);
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <section className="space-y-3 p-6 text-slate-100">
        <p role="alert" className="text-sm text-rose-300">This screen stopped unexpectedly.</p>
        <Button size="sm" onClick={() => this.setState({ failed: false })}>Reopen screen</Button>
      </section>
    );
  }
}

export function UnhandledOperationNotice() {
  const [error, setError] = useState('');
  useEffect(() => {
    const onRejection = (event: PromiseRejectionEvent) => {
      const cause: unknown = event.reason;
      if (isAbortError(cause)) {
        event.preventDefault();
        return;
      }
      console.error('VisionStudio operation failed', cause instanceof ApiError ? cause.code : 'unexpected_error');
      setError(cause instanceof ApiError ? cause.message : 'An operation stopped unexpectedly. Try it again.');
      event.preventDefault();
    };
    window.addEventListener('unhandledrejection', onRejection);
    return () => window.removeEventListener('unhandledrejection', onRejection);
  }, []);
  if (!error) return null;
  return (
    <div className="fixed bottom-4 right-4 z-50 flex max-w-md items-center gap-3 rounded-lg border border-rose-500/40 bg-slate-950 p-3 shadow-lg">
      <p role="alert" className="text-sm text-rose-300">{error}</p>
      <Button size="sm" variant="outline" onClick={() => setError('')}>Dismiss error</Button>
    </div>
  );
}
