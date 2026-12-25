import { Button } from '../common/Button';

export function JobTrackingActions({ job }: {
  job: { trackingPaused: boolean; retryTracking: () => void; stopTracking: () => void };
}) {
  if (!job.trackingPaused) return null;
  return <>
    <Button type="button" onClick={job.retryTracking}>Retry job status</Button>
    <Button type="button" onClick={job.stopTracking}>Stop tracking</Button>
  </>;
}
