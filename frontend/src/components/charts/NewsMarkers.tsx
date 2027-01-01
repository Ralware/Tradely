import { useLayoutEffect, useState } from 'react';
import { Rss, X } from 'lucide-react';
import type { UTCTimestamp } from 'lightweight-charts';
import { eventKey, horizonLabel, number, utc, useEventRequest, type EventPage, type MarketEvent } from '../../services/eventService';
import { EventDialog, EventSummary } from '../analysis/EventIntelligence';
import type { ReconciledCandle } from './candleReconcile';
import type { DrawingSurface } from './drawing/DrawingPrimitive';

type Group = { x: number; items: MarketEvent[] };

export function clusterMarkers(events: MarketEvent[], candles: ReconciledCandle[],
  coordinate: (time: number) => number|null, width: number, asOf?: number) {
  const groups: Group[]=[];
  for (const event of [...events].sort((a,b)=>(a.published_at ?? 0)-(b.published_at ?? 0))) {
    const stamp = event.published_at;
    if (!candles.length || stamp == null || (asOf != null &&
      (stamp > asOf || event.first_seen_at > asOf || (event.calculated_at ?? 0)>asOf))) continue;
    const aligned=Math.max(stamp,event.reaction.scheduled_open ?? stamp);
    if (aligned < candles[0].time || (asOf!=null && aligned>asOf)) continue;
    let lo=0, hi=candles.length;
    while(lo<hi) {
      const mid=(lo+hi)>>>1;
      if(candles[mid].time<=aligned) lo=mid+1;
      else hi=mid;
    }
    const bar=candles[lo-1];
    const end=bar.expected_close_at ? Date.parse(bar.expected_close_at)/1000 : candles[lo]?.time;
    // A session gap belongs to the next tradable candle, never the prior close.
    const target=aligned>=end ? candles[lo] : bar;
    if (!target || (asOf != null && target.time > asOf)) continue;
    const x=coordinate(target.time);
    if (x==null || x<0 || x>width) continue;
    const last=groups.at(-1);
    if (last && Math.abs(x-last.x)<30) last.items.push(event);
    else groups.push({x,items:[event]});
  }
  return groups;
}

export function NewsMarkers({instrumentId,asOf,surface,candles,category,relevance}:{
  category:string;relevance:string;
  instrumentId:string;asOf?:number;surface:DrawingSurface;candles:ReconciledCandle[];
}) {
  const [range,setRange]=useState<{from:string;to:string}>();
  const [selection,setSelection]=useState<{key:string;items:MarketEvent[]}>();
  const [detail,setDetail]=useState<{key:string;item:MarketEvent}>();
  const [layout,setLayout]=useState<{key:string;groups:Group[];y:number}>();
  const key=JSON.stringify([instrumentId,asOf,category,relevance]);
  const response=useEventRequest<EventPage>('events',{instrument_id:instrumentId,as_of:asOf,category,
    min_relevance:relevance,page_size:100,date_from:range?.from,date_to:range?.to},asOf?0:30000,!!range);
  const data=response?.data;
  useLayoutEffect(()=>{
    const axis=surface.chart.timeScale();
    let frame=0, timer=0;
    const redraw=()=>{
      cancelAnimationFrame(frame);
      frame=requestAnimationFrame(()=>{
        const visible=axis.getVisibleRange();
        if (visible && typeof visible.from==='number' && typeof visible.to==='number') {
          const day=86400;
          const from=new Date((Math.floor(visible.from/day)-7)*day*1000).toISOString();
          const to=new Date((Math.ceil(visible.to/day)+32)*day*1000).toISOString();
          window.clearTimeout(timer);
          timer=window.setTimeout(()=>setRange(old=>old?.from===from && old.to===to ? old : {from,to}),120);
        }
        const {width,height}=surface.chart.paneSize(0);
        const groups=clusterMarkers(data?.items.filter(e=>e.instrument_id===instrumentId) ?? [],candles,
          t=>axis.timeToCoordinate(t as UTCTimestamp),width,asOf);
        setLayout({key,groups,y:height-26});
      });
    };
    redraw();
    axis.subscribeVisibleLogicalRangeChange(redraw);
    axis.subscribeSizeChange(redraw);
    const resize=new ResizeObserver(redraw);
    const pane=surface.pane.getHTMLElement();
    if (pane) resize.observe(pane);
    return ()=>{
      resize.disconnect();window.clearTimeout(timer);cancelAnimationFrame(frame);
      axis.unsubscribeVisibleLogicalRangeChange(redraw);
      axis.unsubscribeSizeChange(redraw);
    };
  },[surface,candles,key,data,asOf,instrumentId]);
  return <>
    <aside className="event-markers" aria-label="Chart news events">
      {response?.error && <span role="status">{response.error}</span>}
      {layout?.key===key && layout.groups.map(({x,items})=>
        <button className="event-pin" key={eventKey(items[0])} style={{left:x,top:layout.y}}
          aria-label={items.length>1 ? items.length+' news events' : 'News event '+items[0].title}
          onClick={()=>setSelection({key,items})}>
          <span aria-hidden="true">{items.length>1 ? items.length : <Rss aria-hidden="true" />}</span>
        </button>)}
    </aside>
    {selection?.key===key && <section className="event-card" aria-label="Selected news events">
      <button aria-label="Close event summary" onClick={()=>setSelection(undefined)}><X aria-hidden="true" /></button>
      {selection.items.map(item=><article key={eventKey(item)}>
        <small>{utc(item.published_at)} · {item.category} · {item.confirmation}</small>
        <h3>{item.title}</h3>
        <p>{item.publishers.join(' · ')}</p><EventSummary item={item} />
        <p>{item.reaction.horizons?.filter(h=>h.return_pct!=null).map(h=>horizonLabel(h.minutes)+' '+number(h.return_pct,'%')).join(' · ')}</p>
        <button onClick={()=>setDetail({key,item})}>Full event intelligence</button>
      </article>)}
    </section>}
    {detail?.key===key && <EventDialog event={detail.item} asOf={asOf} close={()=>setDetail(undefined)} />}
  </>;
}
