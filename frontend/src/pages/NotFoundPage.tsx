import { Link } from 'react-router-dom';
import { PageHeader } from '../components/common/PageHeader';

export function NotFoundPage() {
  return (
    <div>
      <PageHeader title="Page Not Found" />
      <div>
        <p>
          Check the address or return to your watchlist.
        </p>
        <Link to="/">
          Back to Watchlist
        </Link>
      </div>
    </div>
  );
}
