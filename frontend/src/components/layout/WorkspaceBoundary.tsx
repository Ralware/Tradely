import { Component, type ReactNode } from 'react';
import { Link } from 'react-router-dom';

export class WorkspaceBoundary extends Component<{ route: string; children: ReactNode }> {
  state = { failed: false, moduleFailed: false };

  static getDerivedStateFromError(error: unknown) {
    return { failed: true, moduleFailed: error instanceof Error &&
      /dynamically imported module|module script|loading chunk/i.test(error.message) };
  }

  componentDidCatch(error: unknown) {
    console.error('Workspace failed', { route: this.props.route,
      type: this.state.moduleFailed ? 'module' : error instanceof Error ? error.name : 'unknown' });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return <section role="alert" className="common-state flex min-h-full flex-col items-center justify-center gap-3 p-6 text-center text-xs text-terminal-muted">
      <h1 className="text-[13px] font-medium text-terminal-text">Workspace unavailable</h1>
      <p className="max-w-md leading-5">{this.state.moduleFailed ? 'The workspace files could not load. Reload to request them again.'
        : 'This view stopped rendering. Retry to reset its temporary state.'}</p>
      <div className="flex items-center gap-4">
        <button className="interaction-surface rounded px-2 py-1 text-terminal-accent hover:bg-terminal-hover" onClick={() => this.state.moduleFailed
          ? window.location.reload() : this.setState({ failed: false })}>
          {this.state.moduleFailed ? 'Reload application' : 'Retry workspace'}
        </button>
        <Link to="/" className="text-terminal-accent hover:underline">Watchlist</Link>
      </div>
    </section>;
  }
}
