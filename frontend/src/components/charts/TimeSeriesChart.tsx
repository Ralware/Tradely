import { useEffect, useMemo, useRef } from 'react';
import type { PointerEvent } from 'react';
import { clamp } from '../../utils/format';
import { EmptyState } from '../common/States';
import { Button } from '../common/Button';
import { tokens } from '../../styles/theme';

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
  benchmark?: TimeSeriesPoint[];
  intraday?: boolean;
  cursor?: EventTarget;
  range: [number, number];
  onRangeChange: (value: [number, number]) => void;
  logarithmic?: boolean;
  minFloor?: number;
}

function shortDate(timestamp: string | number, intraday: boolean): string {
  const date = new Date(timestamp);
  if (Number.isNaN(date.getTime())) {
    return String(timestamp);
  }
  return new Intl.DateTimeFormat(undefined, {
    month: 'short', day: 'numeric', year: '2-digit', timeZone: 'UTC',
    ...(intraday ? { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' } : {}),
  }).format(date);
}

export function TimeSeriesChart({
  points,
  height = 220,
  color = tokens.chart.seriesBlue,
  baseline,
  valueFormatter = (value) => value.toFixed(2),
  ariaLabel = 'Time series chart',
  benchmark,
  intraday = false,
  cursor,
  range,
  onRangeChange,
  logarithmic = false,
  minFloor,
}: TimeSeriesChartProps) {
  const crosshairRef = useRef<SVGLineElement | null>(null);
  const markerRef = useRef<SVGCircleElement | null>(null);
  const tooltipRef = useRef<HTMLSpanElement | null>(null);
  const frameRef = useRef<number | null>(null);

  const geometry = useMemo(() => {
    const all = points.map(point => ({ ...point, time: Date.parse(point.timestamp) })).filter(
      point => Number.isFinite(point.value) && Number.isFinite(point.time),
    );
    if (!all.length) return null;
    const first = all[0].time;
    const extent = Math.max(1, all[all.length - 1].time - first);
    const start = first + extent * range[0];
    const end = first + extent * range[1];
    let left = all.findIndex(point => point.time >= start);
    if (left < 0) left = all.length - 1;
    const firstAfter = all.findIndex(point => point.time > end);
    const valid = all.slice(Math.max(0, left - 1), firstAfter < 0 ? undefined : firstAfter + 1);
    const comparison = (benchmark ?? []).map(point => ({ ...point, time: Date.parse(point.timestamp) }))
      .filter(point => point.time >= start && point.time <= end);
    let lo = Infinity;
    let hi = -Infinity;
    for (const point of [...valid, ...comparison]) {
      lo = Math.min(lo, point.value);
      hi = Math.max(hi, point.value);
    }
    if (baseline !== undefined) {
      lo = Math.min(lo, baseline);
      hi = Math.max(hi, baseline);
    }
    const log = logarithmic && lo > 0;
    if (log) {
      lo = Math.log(lo);
      hi = Math.log(hi);
    }
    if (hi === lo) {
      hi += 1;
      lo -= 1;
    }
    const padding = (hi - lo) * 0.08;
    const rawMin = lo - padding;
    const min = !log
      ? (minFloor !== undefined ? Math.max(minFloor, rawMin) : lo >= 0 ? Math.max(0, rawMin) : rawMin)
      : rawMin;
    const max = hi + padding;
    const span = max - min || 1;

    const x = (time: number) => (time - start) / Math.max(1, end - start) * 100;
    const y = (value: number) => (1 - ((log ? Math.log(value) : value) - min) / span) * 100;

    const line = (series: typeof valid) => series
      .map((point, index) => `${index === 0 ? 'M' : 'L'}${x(point.time).toFixed(3)},${y(point.value).toFixed(3)}`)
      .join(' ');

    const ticks = [0, 0.25, 0.5, 0.75, 1].map((fraction) => ({
      position: fraction * 100,
      value: log ? Math.exp(max - fraction * span) : max - fraction * span,
    }));

    return { valid, line: line(valid), comparison: line(comparison), ticks, x, y, start, end };
  }, [points, baseline, benchmark, range, logarithmic, minFloor]);

  useEffect(() => {
    function draw(time?: number) {
      if (!geometry) return;
      const { valid, start, end, x, y } = geometry;
      const visible = time !== undefined && time >= start && time <= end;
      let lower = 0;
      let upper = valid.length - 1;
      if (visible) while (lower < upper) {
        const i = Math.floor((lower + upper) / 2);
        if (valid[i].time < time) lower = i + 1;
        else upper = i;
      }
      if (visible && lower > 0 && time - valid[lower - 1].time < valid[lower].time - time) lower -= 1;
      const point = visible ? valid[lower] : valid[valid.length - 1];
      const chartX = x(point.time);
      crosshairRef.current?.setAttribute('x1', String(chartX));
      crosshairRef.current?.setAttribute('x2', String(chartX));
      crosshairRef.current?.setAttribute('opacity', visible ? '1' : '0');
      markerRef.current?.setAttribute('cx', `${chartX}%`);
      markerRef.current?.setAttribute('cy', `${y(point.value)}%`);
      markerRef.current?.setAttribute('opacity', visible ? '1' : '0');
      if (tooltipRef.current) tooltipRef.current.textContent = `${shortDate(point.time, intraday)} UTC · ${valueFormatter(point.value)}`;
    }
    const move = (event: Event) => draw((event as CustomEvent<number | undefined>).detail);
    draw();
    const target = cursor ?? tooltipRef.current;
    target?.addEventListener('research-cursor', move);
    return () => target?.removeEventListener('research-cursor', move);
  }, [geometry, valueFormatter, intraday, cursor]);

  useEffect(() => () => {
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
    }
  }, []);

  if (!geometry) {
    return <EmptyState title="No series data" icon="chart" />;
  }

  const { line, comparison, ticks, y, start, end } = geometry;
  const span = range[1] - range[0];

  function viewport(width: number, center: number) {
    const left = clamp(center - width / 2, 0, Math.max(0, 1 - width));
    onRangeChange([left, left + width]);
  }

  function handleMove(event: PointerEvent<HTMLDivElement>) {
    const element = event.currentTarget;
    const clientX = event.clientX;
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
    }
    frameRef.current = requestAnimationFrame(() => {
      const rect = element.getBoundingClientRect();
      const plotWidth = Math.max(1, rect.width - 64);
      const fraction = clamp((clientX - rect.left) / plotWidth, 0, 1);
      (cursor ?? tooltipRef.current)?.dispatchEvent(new CustomEvent('research-cursor', { detail: start + fraction * (end - start) }));
      frameRef.current = null;
    });
  }

  function handleLeave() {
    if (frameRef.current !== null) {
      cancelAnimationFrame(frameRef.current);
      frameRef.current = null;
    }
    (cursor ?? tooltipRef.current)?.dispatchEvent(new CustomEvent('research-cursor'));
  }

  return (
    <div className="workstation-chart-surface workstation-chart-surface--inset">
      <div className="mb-2 flex flex-wrap items-center justify-end gap-1">
        {benchmark && <span className="mr-auto text-2xs text-terminal-muted">Dashed line · Buy and hold</span>}
        <Button aria-label={`Zoom in ${ariaLabel}`} disabled={span <= 0.02} onClick={() => viewport(span / 2, range[0] + span / 2)}>+</Button>
        <Button aria-label={`Zoom out ${ariaLabel}`} disabled={span >= 1} onClick={() => viewport(Math.min(1, span * 2), range[0] + span / 2)}>−</Button>
        <Button aria-label={`Pan earlier ${ariaLabel}`} disabled={range[0] <= 0} onClick={() => viewport(span, range[0])}>‹</Button>
        <Button aria-label={`Pan later ${ariaLabel}`} disabled={range[1] >= 1} onClick={() => viewport(span, range[1])}>›</Button>
      </div>
      <div
        className="relative w-full select-none"
        style={{ height }}
        role="img"
        aria-label={ariaLabel}
        onPointerMove={handleMove}
        onPointerLeave={handleLeave}
      >
        <div className="absolute inset-y-0 left-0 right-16">
          <svg
            viewBox="0 0 100 100"
            preserveAspectRatio="none"
            className="h-full w-full overflow-hidden"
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
                stroke={tokens.chart.crosshair}
                strokeWidth="1"
                strokeDasharray="3 3"
                vectorEffect="non-scaling-stroke"
              />
            ) : null}

            {comparison && <path d={comparison} fill="none" stroke={tokens.colors.muted}
              strokeWidth="1.2" strokeDasharray="4 3" vectorEffect="non-scaling-stroke" />}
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
            <span ref={tooltipRef} className="num rounded border border-chart-border bg-chart-tooltip px-2 py-0.5 text-2xs text-terminal-text" />
          </div>
        </div>

        <div className="pointer-events-none absolute inset-y-0 right-0 w-16">
          {ticks.map((tick) => (
            <span
              key={tick.position}
              className="num absolute right-0 -translate-y-1/2 text-2xs text-chart-axisText"
              style={{ top: `${tick.position}%` }}
            >
              {valueFormatter(tick.value)}
            </span>
          ))}
        </div>

        <div className="pointer-events-none absolute inset-x-0 bottom-0 flex justify-between pr-14 text-2xs text-chart-axisText">
          <span>{shortDate(start, intraday)}</span>
          <span>{shortDate(end, intraday)}</span>
        </div>
      </div>
    </div>
  );
}
