import { memo, useLayoutEffect, useRef } from 'react';
import { AreaSeries, ColorType, createChart, CrosshairMode, LineStyle, type UTCTimestamp } from 'lightweight-charts';
import type { tone } from './presentation';
import { formatFixed } from '../../utils/format';

type Point = { time: number; value: number };
type Props = { identity: string; prices: Point[]; digits: number; previous?: number | null; intraday: boolean; tone: ReturnType<typeof tone> };

function createOverview(element: HTMLDivElement) {
  const style = getComputedStyle(element);
  const chart = createChart(element, {
    autoSize: true, layout: { background: { type: ColorType.Solid, color: style.backgroundColor },
      textColor: style.color, fontSize: 12, fontFamily: style.fontFamily },
    grid: { vertLines: { visible: false }, horzLines: { visible: false } },
    timeScale: { borderVisible: false, minBarSpacing: 0.01, secondsVisible: false, lockVisibleTimeRangeOnResize: true },
    rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.02, bottom: 0.02 } },
    handleScale: false, handleScroll: false,
    crosshair: { mode: CrosshairMode.Magnet, vertLine: { color: '#707070' }, horzLine: { color: '#707070' } },
  });
  const line = style.getPropertyValue('--label').trim();
  const series = chart.addSeries(AreaSeries, {
    lineColor: line, lastValueVisible: true, lineWidth: 2, topColor: line + '33', bottomColor: line + '00', priceLineVisible: false,
  });
  let prior: Point[] = [];
  let key = '';
  let precision = -1;
  let reference: ReturnType<typeof series.createPriceLine> | undefined;
  function sync({ prices, digits, identity, previous, intraday, tone }: Props) {
    const reset = key !== identity;
    if (reset || series.options().priceFormat.type !== 'custom' || precision !== digits) {
      precision = digits;
      series.applyOptions({ priceFormat: { type: 'custom', minMove: 10 ** -digits, formatter: (value: number) => formatFixed(value, digits) } });
      chart.timeScale().applyOptions({ timeVisible: intraday });
    }
    if (reference && reference.options().price !== previous) {
      series.removePriceLine(reference);
      reference = undefined;
    }
    if (!reference && previous != null && Number.isFinite(previous)) {
      reference = series.createPriceLine({ price: previous, title: 'Prev close', color: '#555555', lineWidth: 1, lineStyle: LineStyle.Dashed });
    }
    const color = getComputedStyle(element).getPropertyValue(tone === 'positive' ? '--up' : tone === 'negative' ? '--down' : '--label').trim();
    if (series.options().lineColor !== color) {
      series.applyOptions({ lineColor: color, topColor: color + '33', bottomColor: color + '00' });
    }
    if (prices === prior && !reset) return;
    const last = prices.at(-1)!;
    const appended = prices.length === prior.length + 1;
    const incremental = !reset && (appended || (prices.length === prior.length && last.time === prior.at(-1)?.time))
      && prior.every((p, i) => (!appended && i === prices.length - 1) || (prices[i].time === p.time && prices[i].value === p.value));
    if (incremental) series.update({ ...last, time: last.time as UTCTimestamp });
    else series.setData(prices.map(p => ({ ...p, time: p.time as UTCTimestamp })));
    if (reset || prices.length !== prior.length || prices[0].time !== prior[0]?.time) chart.timeScale().fitContent();
    prior = prices;
    key = identity;
  }
  return { sync, destroy: () => chart.remove() };
}

export const OverviewPriceChart = memo(function OverviewPriceChart(props: Props) {
  const element = useRef<HTMLDivElement>(null);
  const view = useRef<ReturnType<typeof createOverview> | null>(null);
  useLayoutEffect(() => {
    const instance = createOverview(element.current!);
    view.current = instance;
    return () => instance.destroy();
  }, []);
  useLayoutEffect(() => view.current?.sync(props), [props]);
  return <div className="overview-series" ref={element} role="img" aria-label={'Closing prices for ' + props.identity}/>;
});
