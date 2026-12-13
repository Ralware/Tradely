import { useEffect, useMemo, useRef } from 'react';
import type { PointerEvent } from 'react';
import { clamp } from '../../utils/format';
import { EmptyState } from '../common/States';
import tokens from '../../styles/tokens.json';

export interface TimeSeriesPoint {
  timestamp: string;
  value: number;
}

interface TimeSeriesChartProps {
  points: TimeSeriesPoint[];
  height?: number;
  color?: string;
  baseline?: number;
  valueFormatter?: (value: number) => string;
  ariaLabel?: string;
}

function shortDate(timestamp: string): string {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) {
    return timestamp;
  }
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: '2-digit' });
}

export function TimeSeriesChart({
  points,
  height = 220,
  color = '#268bff',
  baseline,
  valueFormatter = (value) => value.toFixed(2),
  ariaLabel = 'Time series chart',
}: TimeSeriesChartProps) {
  const crosshairRef = useRef<SVGLineElement | null>(null);
  const markerRef = useRef<SVGCircleElement | null>(null);
  const tooltipRef = useRef<HTMLSpanElement | null>(null);
  const frameRef = useRef<number | null>(null);

  const geometry = useMemo(() => {
    const valid = points.filter((point) => Number.isFinite(point.value));
    if (valid.length === 0) {
      return null;
    }

    const values = valid.map((point) => point.value);
    let lo = Math.min(...values);
    let hi = Math.max(...values);
    if (baseline !== undefined) {
      lo = Math.min(lo, baseline);
      hi = Math.max(hi, baseline);
    }
    if (hi === lo) {
      hi += 1;
      lo -= 1;
    }
    const padding = (hi - lo) * 0.08;
    const min = lo - padding;
    const max = hi + padding;
    const span = max - min || 1;

    const x = (index: number) => (valid.length === 1 ? 0 : (index / (valid.length - 1)) * 100);
    const y = (value: number) => (1 - (value - min) / span) * 100;

    const line = valid
      .map((point, index) => `${index === 0 ? 'M' : 'L'}${x(index).toFixed(3)},${y(point.value).toFixed(3)}`)
      .join(' ');

    const ticks = [0, 0.25, 0.5, 0.75, 1].map((fraction) => ({
      position: fraction * 100,
      value: max - fraction * span,
    }));

    return { valid, line, ticks, x, y };
  }, [points, baseline]);

  useEffect(() => {
    crosshairRef.current?.setAttribute('opacity', '0');
    markerRef.current?.setAttribute('opacity', '0');
    if (tooltipRef.current && geometry) {
      const last = geometry.valid[geometry.valid.length - 1];
      tooltipRef.current.textContent = `${shortDate(last.timestamp)} · ${valueFormatter(last.value)}`;
    }
  }, [geometry, valueFormatter]);

  useEffect(() => () => {
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
    }
  }, []);

  if (!geometry) {
    return <EmptyState title="No series data" icon="chart" />;
  }

  const { valid, line, ticks, x, y } = geometry;
  const last = valid[valid.length - 1];

  function handleMove(event: PointerEvent<HTMLDivElement>) {
    const element = event.currentTarget;
    const clientX = event.clientX;
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
    }
    frameRef.current = requestAnimationFrame(() => {
      const rect = element.getBoundingClientRect();
      const plotWidth = Math.max(1, rect.width - 56);
      const fraction = clamp((clientX - rect.left) / plotWidth, 0, 1);
      const index = Math.round(fraction * (valid.length - 1));
      const point = valid[index];
      if (!point) return;
      const chartX = x(index);
      const chartY = y(point.value);
      crosshairRef.current?.setAttribute('x1', String(chartX));
      crosshairRef.current?.setAttribute('x2', String(chartX));
      crosshairRef.current?.setAttribute('opacity', '1');
      markerRef.current?.setAttribute('cx', `${chartX}%`);
      markerRef.current?.setAttribute('cy', `${chartY}%`);
      markerRef.current?.setAttribute('opacity', '1');
      if (tooltipRef.current) {
        tooltipRef.current.textContent = `${shortDate(point.timestamp)} · ${valueFormatter(point.value)}`;
      }
      frameRef.current = null;
    });
  }

  function handleLeave() {
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
    crosshairRef.current?.setAttribute('opacity', '0');
    markerRef.current?.setAttribute('opacity', '0');
    if (tooltipRef.current) {
      tooltipRef.current.textContent = `${shortDate(last.timestamp)} · ${valueFormatter(last.value)}`;
    }
  }

  return (
    <div className="workstation-chart-surface workstation-chart-surface--inset">
      <div
        className="relative w-full select-none"
        style={{ height }}
        role="img"
        aria-label={ariaLabel}
        onPointerMove={handleMove}
        onPointerLeave={handleLeave}
      >
        <div className="absolute inset-y-0 left-0 right-14">
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="h-full w-full overflow-visible"
          >
            {ticks.map((tick) => (
              <line
                key={tick.position}
                x1="0"
                x2="100"
                y1={tick.position}
                y2={tick.position}
                stroke={tokens.chart.grid}
                strokeWidth="1"
                vectorEffect="non-scaling-stroke"
              />
            ))}

            {baseline !== undefined ? (
              <line
                x1="0"
                x2="100"
                y1={y(baseline)}
                y2={y(baseline)}
                stroke={tokens.colors.borderStrong}
                strokeWidth="1"
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke"
              />
            ) : null}

            <path
              d={line}
              fill="none"
              stroke={color}
              strokeWidth="1.6"
              vectorEffect="non-scaling-stroke"
              strokeLinejoin="round"
            />
            <line
              ref={crosshairRef}
              x1="0"
              x2="0"
              y1="0"
              y2="100"
              stroke={tokens.chart.crosshair}
              strokeWidth="1"
              strokeDasharray="3 3"
              vectorEffect="non-scaling-stroke"
              opacity="0"
            />
          </svg>
          <svg aria-hidden="true" className="pointer-events-none absolute inset-0 h-full w-full overflow-visible">
            <circle
              ref={markerRef}
              cx="0"
              cy="0"
              r="3"
              fill={color}
              opacity="0"
            />
          </svg>

          <div className="pointer-events-none absolute inset-x-0 top-0 flex justify-end">
            <span ref={tooltipRef} className="num rounded border border-terminal-border bg-terminal-surface2/95 px-2 py-0.5 text-2xs text-terminal-text">
              {shortDate(last.timestamp)} · {valueFormatter(last.value)}
            </span>
          </div>
        </div>

        <div className="pointer-events-none absolute inset-y-0 right-0 w-14">
          {ticks.map((tick) => (
            <span
              key={tick.position}
              className="num absolute right-0 -translate-y-1/2 text-2xs text-terminal-muted"
              style={{ top: `${tick.position}%` }}
            >
              {valueFormatter(tick.value)}
            </span>
          ))}
        </div>

        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex justify-between pr-14 text-2xs text-terminal-muted">
          <span>{shortDate(valid[0].timestamp)}</span>
          <span>{shortDate(valid[Math.floor(valid.length / 2)].timestamp)}</span>
          <span>{shortDate(last.timestamp)}</span>
        </div>
      </div>
    </div>
  );
}
