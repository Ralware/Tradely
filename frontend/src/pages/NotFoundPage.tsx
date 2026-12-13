import { Link } from 'react-router-dom';
import { PageHeader } from '../components/common/PageHeader';

export function NotFoundPage() {
  return (
    <div className="app-page">
      <PageHeader title="Page Not Found" />
      <div className="panel-surface flex flex-col items-start gap-3 p-4">
        <p className="text-xs text-terminal-muted">
          Check the address or return to your watchlist.
        </p>
        <Link to="/" className="primary-action interaction-surface rounded-control px-3 py-1.5 text-xs font-semibold">
          Back to Watchlist
        </Link>
      </div>
    </div>
  );
}
