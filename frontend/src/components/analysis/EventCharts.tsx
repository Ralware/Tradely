import { useLayoutEffect, useRef } from 'react';
import { CandlestickSeries, createChart, createSeriesMarkers, HistogramSeries, type UTCTimestamp } from 'lightweight-charts';
import { chartStyle } from '../charts/seriesColors';
import { horizonLabel, number, utc, type EventBar, type MarketEvent, type Study } from '../../services/eventService';

export function EventPrice({ bars, publication, interval, unit }: {
  bars: EventBar[]; publication: number; interval?: string; unit?: string;
}) {
  const host = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    if (!host.current) return;
    const chart = createChart(host.current, { ...chartStyle, autoSize: true,
      timeScale: { timeVisible: true, secondsVisible: false, minBarSpacing: .5 },
      rightPriceScale: { scaleMargins: { top: .2, bottom: .08 } } });
    const price = chart.addSeries(CandlestickSeries, { upColor: '#2962ff', downColor: '#fff',
      wickUpColor: '#2962ff', wickDownColor: '#fff', borderVisible: false, priceLineVisible: false,
      priceFormat: { type: 'custom', minMove: .00000001, formatter: (p: number) => number(p) } });
    const volume = chart.addSeries(HistogramSeries, { priceFormat: { type: 'volume' }, priceLineVisible: false }, 1);
    price.setData(bars.map(b => ({ ...b, time: b.time as UTCTimestamp })));
    volume.setData(bars.flatMap(b => b.volume == null ? [] : [{ time: b.time as UTCTimestamp, value: b.volume,
      color: b.time < publication ? '#888' : '#2962ff' }]));
    chart.panes()[1]?.setHeight(80);
    const step = interval === '1h' ? 3600 : parseInt(interval ?? '1') * 60;
    const marker = bars.find(b => b.time <= publication && b.time + step > publication)
      ?? bars.find(b => b.time >= publication);
    if (marker) createSeriesMarkers(price, [{ time: marker.time as UTCTimestamp, position: 'aboveBar',
      shape: 'arrowDown', color: '#98baff', text: marker.time > publication ? 'After publication' : 'Published' }]);
    chart.timeScale().fitContent();
    return () => chart.remove();
  }, [bars, publication, interval]);
  return <figure><figcaption>{interval} price · Volume ({unit ?? 'unavailable'}) · UTC</figcaption>
    <div role="img" aria-label={'Price and volume around ' + utc(publication)} ref={host} className="event-price" />
    <small>White and blue candles · Volume before publication in grey and from the next open in blue</small></figure>;
}

type Point = { name: string; value?: number | null; comparison?: number | null };
function Bars({ title, rows, unit = '', compare }: { title: string; rows: Point[]; unit?: string; compare?: string }) {
  const scale = Math.max(...rows.flatMap(r => [Math.abs(r.value ?? 0),Math.abs(r.comparison ?? 0)]),1e-12);
  return <figure><figcaption>{title}</figcaption>{compare && <small>Blue · {compare} &nbsp; Grey · benchmark</small>}
    {rows.map(r => <div key={r.name} className="event-bar">
      <span>{r.name}</span>
      <div aria-hidden="true">{(compare ? [r.value,r.comparison] : [r.value]).map((v,i) =>
        <i key={i} style={{ width: Math.abs(v ?? 0) / scale * 50 + '%', marginLeft: 50 + Math.min(v ?? 0,0) / scale * 50 + '%' }} />)}</div>
      <b>{number(r.value,unit)}{compare && <> / {number(r.comparison,unit)}</>}</b>
    </div>)}</figure>;
}

export function ReactionCharts({ item }: { item: MarketEvent }) {
  const { reaction: r } = item;
  const m = r.metrics ?? {};
  const rows = r.horizons ?? [];
  return <>
    {!!r.chart?.length && item.published_at && <EventPrice bars={r.chart} publication={item.published_at} interval={r.resolution} unit={m.volume_unit} />}
    <div className="event-grid">
      <Bars title="Observed returns" compare={item.symbol} unit="%" rows={rows.map(h => ({
        name: horizonLabel(h.minutes) + (h.status === 'partial' ? '*' : ''), value: h.return_pct, comparison: h.benchmark_pct }))} />
      <div><Bars title={'Mean volume per bar · ' + (m.volume_unit ?? 'unavailable')}
        rows={[{name: m.volume_basis ?? 'Before', value: m.pre_volume}, {name: 'After', value: m.post_volume}]} />
        <Bars title="Realized volatility · 60 trading minutes" unit="%"
          rows={[{name:'Before',value:m.pre_volatility},{name:'After',value:m.post_volatility}]} />
        <p>Relative volume {number(m.relative_volume,'×')} · Volatility expansion {number(m.expansion,'×')}</p>
        <p>ATR {number(m.pre_atr)} → {number(m.post_atr)} · Gap {number(m.gap_pct,'%')}</p>
        <p>Window {m.status ?? 'unavailable'} · * Incomplete coverage</p>
      </div>
    </div>
    <div className="event-scroll" tabIndex={0} role="region" aria-label="Reaction table">
      <table><caption>Observed movement · {r.clock} · {r.resolution} {r.source}</caption>
        <thead><tr>{['Horizon','Raw','Benchmark','Difference','Direction','Adjusted','Status','Coverage','Reference','Observed','Close time (UTC)','Elapsed'].map(k=><th key={k}>{k}</th>)}</tr></thead>
        <tbody>{rows.map(h => <tr key={h.minutes}>
          <th>{horizonLabel(h.minutes)}</th><td data-direction={h.direction}>{number(h.return_pct,'%')}</td>
          <td>{number(h.benchmark_pct,'%')}</td><td>{number(h.adjusted_pct,' pp')}</td><td>{h.direction}</td>
          <td>{h.adjusted_direction}</td><td>{h.status.replaceAll('_',' ')}</td>
          <td>{number(h.completeness * 100,'%')}</td><td title={utc(h.reference_at)}>{number(h.reference_price)}</td>
          <td>{number(h.price)}</td><td>{utc(h.observed_at)}</td><td>{number(h.elapsed_seconds,' s')}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {r.clock==='regular trading minutes' && <p>Only regular trading time counts. A day here means 1,440 open minutes across sessions.</p>}
    <p>Reference close {utc(rows[0]?.reference_at)} · Benchmark {r.benchmark ?? 'unavailable'}. Difference is a simple subtraction in percentage points. Neutral band ±{number(r.threshold_pct,'%')}.</p>
    <details><summary>Excursions, volatility and volume</summary>
      <p>Through {utc(m.path_end)} · {m.path_complete ? 'Complete path' : 'Incomplete path'}</p>
      <p>Up {number(m.up_pct,'%')} at {number(m.up_seconds,' s')} · Down {number(m.down_pct,'%')} at {number(m.down_seconds,' s')} · Close drawdown {number(m.drawdown_pct,'%')} · Largest candle {number(m.largest_move_pct,'%')}</p>
      <p>60-minute trend {number(m.pre_trend_pct,'%')} → {number(m.post_trend_pct,'%')} · Largest price range {number(m.max_range)}</p>
      <p>Volume change {number(m.volume_change_pct,'%')} · Peak {number(m.peak_volume)} · Z-score {number(m.volume_z)} · Spikes {m.spikes?.map(utc).join(', ') || '—'}</p>
      <p>Excursions use full candles after publication. Volatility is the root sum of squared log returns, without annualization. ATR averages true range in price units. Missing values are shown as dashes.</p>
    </details>
  </>;
}

export function StudyCharts({ study }: { study: Study }) {
  const s = study.statistics;
  return <section className="event-study">
    <h3>Historical study · {horizonLabel(study.minutes)}</h3>
    <p>{study.matched} listing records · {study.independent_events} distinct eligible events · {study.overlaps} overlapping windows excluded · Effective n = {study.effective_n}</p>
    {!s ? <p>At least five non-overlapping observations are needed for summary statistics.</p> : <>
      <p>Mean {number(s.mean,'%')} · Median {number(s.median,'%')} · SD {number(s.sd,'%')} · Positive {number(s.positive_pct,'%')} · Negative {number(s.negative_pct,'%')}</p>
      <p>Mean difference {number(s.mean_adjusted,' pp')} (n = {s.adjusted_n}) · Relative volume {number(s.relative_volume,'×')} (n = {s.relative_volume_n}) · Volatility expansion {number(s.expansion,'×')} (n = {s.expansion_n})</p>
      <p>Percentiles 5 / 25 / 50 / 75 / 95 · {s.percentiles.map(p=>number(p,'%')).join(' / ')}</p>
      {s.mean_ci && <p>95% bootstrap interval for mean · {s.mean_ci.map(v=>number(v,'%')).join(' to ')}</p>}
      <div className="event-grid">
        <Bars title="Return distribution · events" rows={s.distribution.map((bin,i) => ({name: (i+1) + ' · ' + number(bin.low,'%')+' to '+number(bin.high,'%'),value:bin.count}))} />
        <figure><figcaption>Average response · %</figcaption>
          <ResponseCurve points={s.curve} />
          <p>{s.curve.map(p=>horizonLabel(p.minutes)+' '+number(p.mean,'%')+' (n='+p.n+')').join(' · ')}</p>
        </figure>
      </div>
    </>}
    <details><summary>Event timeline · last {study.timeline.length} observations</summary>
      {study.timeline.map(t=><p key={t.event_id}>{utc(t.published_at)} · {number(t.return_pct,'%')} · {t.title}</p>)}
    </details>
    <p>Available records only. Coverage and selection bias, concurrent news and correlated markets limit interpretation. Historical observations cannot establish cause or predict future returns.</p>
  </section>;
}

function ResponseCurve({points}: {points: { minutes: number; mean: number }[]}) {
  const high = Math.max(...points.map(p=>Math.abs(p.mean)),.000001);
  const coords = points.map((p,i)=>({x:12+276*i/Math.max(1,points.length-1),y:60-p.mean/high*48}));
  return <svg role="img" aria-label="Mean returns by horizon, equally spaced" viewBox="0 0 300 120">
    <path d="M0 60H300" stroke="#555" />
    <polyline fill="none" stroke="#2962ff" strokeWidth="2" points={coords.map(p=>p.x+','+p.y).join(' ')} />
    {coords.map((p,i)=><circle key={i} cx={p.x} cy={p.y} r="3" fill="#98baff" />)}
  </svg>;
}
