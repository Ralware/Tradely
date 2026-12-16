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
    return <section role="alert" className="space-y-3 p-6 text-sm text-terminal-text">
      <h1 className="font-semibold">Workspace unavailable</h1>
      <p>{this.state.moduleFailed ? 'The workspace files could not load. Reload to request them again.'
        : 'This view stopped rendering. Retry to reset its temporary state.'}</p>
      <div className="flex gap-4">
        <button className="underline" onClick={() => this.state.moduleFailed
          ? window.location.reload() : this.setState({ failed: false })}>
          {this.state.moduleFailed ? 'Reload application' : 'Retry workspace'}
        </button>
        <Link to="/" className="underline">Watchlist</Link>
      </div>
    </section>;
  }
}
