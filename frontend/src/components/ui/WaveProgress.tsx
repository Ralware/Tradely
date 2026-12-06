import { WaveTrack } from './WaveTrack';

export function WaveProgress({ completed, total, active, status }: {
  completed: number;
  total: number;
  active: boolean;
  status: string;
}) {
  const ratio = total > 0 ? Math.min(1, Math.max(0, completed / total)) : 0;
  return <div className="wave-track" role="progressbar" aria-label="Market synchronization"
    aria-valuenow={Number((ratio * 100).toFixed(2))} aria-valuemin={0} aria-valuemax={100}
    aria-valuetext={`${completed} of ${total} series ready. ${status}`}>
    <WaveTrack left={0} width={ratio} color="white" running={active} testId="sync-wave-fill" />
  </div>;
}
