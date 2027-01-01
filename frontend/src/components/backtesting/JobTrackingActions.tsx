import { RefreshCw, Square } from 'lucide-react';
import { Button } from '../common/Button';

export function JobTrackingActions({ job }: {
  job: { trackingPaused: boolean; retryTracking: () => void; stopTracking: () => void };
}) {
  if (!job.trackingPaused) return null;
  return <>
    <Button type="button" onClick={job.retryTracking}><RefreshCw aria-hidden="true" />Retry job status</Button>
    <Button type="button" onClick={job.stopTracking}><Square aria-hidden="true" />Stop tracking</Button>
  </>;
}
