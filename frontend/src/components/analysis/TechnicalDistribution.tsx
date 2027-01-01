import type { TechnicalCounts, TechnicalSummaryResponse } from '../../types/api';

const bands = ['var(--signal-sell)', '#b22833', '#aaa', 'var(--signal-buy)', '#5b9cf6'];

export function needleAngle(score: number | null) {
  return score !== null && Number.isFinite(score) && Math.abs(score) <= 1 ? score * 90 : null;
}

function Gauge({ title, counts }: { title: string; counts: TechnicalCounts }) {
  const angle = counts.available ? needleAngle(counts.score) : null;
  const valid = angle !== null && counts.action !== '-';
  return <div className="rating-gauge" aria-label={title} role="group">
    <svg viewBox="0 0 220 112" aria-hidden="true">
      {bands.map((color, i) => <path key={color} d="M5.25 102.68 A105 105 0 0 1 20.96 54.36"
        transform={`rotate(${i * 36} 110 110)`} stroke={color} strokeWidth="9" strokeLinecap="round" fill="none"/>)}
      {valid && <path transform={`rotate(${angle} 110 104)`} d="M109 27h2l4.5 77a5.5 5.5 0 0 1-11 0Z" fill="currentColor"/>}
    </svg>
    <h3>{title}</h3>
    <strong title={valid ? String(counts.score) : undefined}>{valid ? counts.action : 'Unavailable'}</strong>
    <dl>{(['sell','neutral','buy'] as const).map(key =>
      <div key={key}><dt>{key}</dt><dd>{counts[key]}</dd></div>)}</dl>
    {!!counts.unavailable && <small>{counts.available} of {counts.total} available</small>}
  </div>;
}

export function TechnicalDistribution({ summary }: Pick<TechnicalSummaryResponse, 'summary'>) {
  return <div className="rating-gauges">
    <Gauge title="Oscillators" counts={summary.oscillators}/>
    <Gauge title="Summary" counts={summary.overall}/>
    <Gauge title="Moving Averages" counts={summary.moving_averages}/>
  </div>;
}
