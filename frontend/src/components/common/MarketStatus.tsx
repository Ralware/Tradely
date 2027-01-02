import { useSyncExternalStore } from 'react';
import { quoteHub } from '../../services/quoteHub';

const labels = {
  live: 'Live', closed: 'Market closed', connecting: 'Connecting',
  stale: 'Stale or delayed data', disconnected: 'Disconnected',
};
type State = keyof typeof labels;

export function marketState({ market, freshness, pending, failed, stale }: {
  market?: string; freshness?: string; pending?: boolean; failed?: boolean; stale?: boolean;
}): State {
  if (market === 'closed') return 'closed';
  if (failed || freshness === 'disconnected') return 'disconnected';
  if (stale || freshness === 'stale' || freshness === 'delayed') return 'stale';
  if (pending || freshness === 'reconnecting' || freshness === 'connecting') return 'connecting';
  if (freshness === 'live' && (!market || market === 'open' || market === '24/7')) return 'live';
  return !freshness || freshness === 'unavailable' ? 'disconnected' : 'stale';
}

const subscribe = (notify: () => void) => quoteHub.subscribe(notify);
export function useQuoteFeedIssue(id: string) {
  return useSyncExternalStore(subscribe, () => quoteHub.feedIssue(id));
}

export function MarketStatus({ state }: { state: State }) {
  return <i className="market-status" role="img" aria-label={labels[state]}
    data-tooltip={labels[state]} data-state={state} />;
}
