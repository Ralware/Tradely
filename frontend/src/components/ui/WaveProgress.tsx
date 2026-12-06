import { useId } from 'react';

export function WaveProgress({ completed, total, active, status }: {
  completed: number;
  total: number;
  active: boolean;
  status: string;
}) {
  const pattern = useId();
  const percent = total > 0 ? Math.min(100, Math.max(0, completed / total * 100)) : 0;
  return <div className="sync-wave relative" role="progressbar" aria-label="Market synchronization"
    aria-valuenow={Number(percent.toFixed(2))} aria-valuemin={0} aria-valuemax={100}
    aria-valuetext={`${completed} of ${total} series ready. ${status}`}>
    <div data-testid="sync-wave-fill" className="sync-wave-fill absolute inset-y-0 overflow-hidden"
      style={{ width: `${percent}%` }} data-active={active && percent > 0 && percent < 100} data-complete={percent === 100}>
      <svg aria-hidden="true" className="sync-wave-drawing" height="8">
        <defs><pattern id={pattern} width="20" height="8" patternUnits="userSpaceOnUse">
          <path d="M0 4 C 2.5 4 2.5 2 5 2 S 7.5 4 10 4 S 12.5 6 15 6 S 17.5 4 20 4"
            stroke="white" strokeWidth="1.5" fill="none" />
        </pattern></defs>
        <rect width="100%" height="8" fill={`url(#${pattern})`} />
      </svg>
      <div aria-hidden="true" className="sync-wave-straight" />
    </div>
  </div>;
}
