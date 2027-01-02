import { ThemedSelect } from '../common/ThemedSelect';
import { Activity, ChevronLeft, ChevronRight, ExternalLink, RefreshCw, X } from 'lucide-react';
import { useState } from 'react';
import { Dialog } from '../common/Dialog';
import { safeArticleHref } from '../../services/newsService';
import { apiRequest, type QueryParams } from '../../services/api';
import { eventKey, horizonLabel, number, utc, useEventRequest,
  type EventPage, type MarketEvent, type IntelligenceStatus, type Study } from '../../services/eventService';
import { ReactionCharts, StudyCharts } from './EventCharts';
import '../../styles/events.css';

export function EventSummary({ item }: { item: MarketEvent }) {
  const r = item.reaction;
  const h = r.horizons?.find(h => h.minutes === 60) ?? r.horizons?.[0];
  return <span className="event-summary">
    <strong>{item.symbol}</strong>{item.hypotheses?.length ? " · Research hypothesis: " + item.hypotheses.join(", ") : ""} · {item.subtype} · {item.source_count} {item.source_count === 1 ? 'source' : 'sources'}
    {' · '}Headline {item.direction} · {h && horizonLabel(h.minutes) + ' '}
    <b data-direction={h?.direction}>{h?.return_pct != null ? number(h.return_pct,'%') + ' ' + h.direction : (h?.status ?? r.status).replaceAll('_',' ')}</b>
    {' · '}RVOL {number(r.metrics?.relative_volume,'×')} · {r.status.replaceAll('_',' ')}
  </span>;
}

export function EventButton({item,open}:{item:MarketEvent;open:(item:MarketEvent)=>void}) {
  return <button type="button" className="event-compact" onClick={()=>open(item)}>
    <Activity aria-hidden="true" /><EventSummary item={item} />
  </button>;
}

function StudyPanel({params,minutes}:{params:QueryParams;minutes:number}) {
  const result=useEventRequest<Study>('event-studies',{...params,horizon:minutes},60000);
  if (result?.error) return <p role="alert">{result.error}</p>;
  return result?.data?.status === 'ready' ? <StudyCharts study={result.data} /> : <p role="status">Preparing historical observations…</p>;
}

export function EventList({params,open,revision}:{revision:number;params:QueryParams;open:(item:MarketEvent)=>void}) {
  const [page,setPage]=useState(1);
  const [divergent,setDivergent]=useState(false);
  const [quality,setQuality]=useState('1');
  const [benchmark,setBenchmark]=useState('');
  const [study,setStudy]=useState(false);
  const [minutes,setMinutes]=useState<number>();
  const [category,setCategory]=useState('');
  const [status,setStatus]=useState('');
  const [subtype,setSubtype]=useState('');
  const [relevance,setRelevance]=useState('');
  const info=useEventRequest<IntelligenceStatus>('intelligence/status',{});
  const [search,setSearch]=useState('');
  const filters={...params,category,divergent,confirmation:status,subtype,min_relevance:relevance,q:search};
  const result=useEventRequest<EventPage>('events',{...filters,page},page===1?10000:0,true,revision);
  const data=result?.data;
  const categories=info?.data?.categories ?? {};
  const horizons=info?.data?.horizons ?? [];
  const selected=minutes ?? (horizons.includes(60)?60:horizons[0]);
  return <div className="event-list">
    <div className="event-tools" onChange={()=>setPage(1)}>
      <input type="search" aria-label="Search events" placeholder="Search events" value={search} maxLength={120} onChange={e=>setSearch(e.target.value)} />
      <ThemedSelect aria-label="Event category" value={category} onChange={e=>{setCategory(e.target.value);setSubtype('');}}>
        <option value="">All events</option>{Object.keys(categories).map(k=><option key={k}>{k}</option>)}
      </ThemedSelect>
      <ThemedSelect aria-label="Event subtype" value={subtype} onChange={e=>setSubtype(e.target.value)}>
        <option value="">All types</option>{(categories[category] ?? Object.values(categories).flat()).map(k=><option key={k}>{k}</option>)}
      </ThemedSelect>
      <ThemedSelect aria-label="Event confirmation" value={status} onChange={e=>setStatus(e.target.value)}>
        <option value="">All evidence</option>{['confirmed','reported','rumour','forecast','commentary','opinion','official statement','correction','allegation','unverified','disputed'].map(k=><option key={k}>{k}</option>)}
      </ThemedSelect>
      <ThemedSelect aria-label="Minimum relevance" value={relevance} onChange={e=>setRelevance(e.target.value)}>
        <option value="">All relevance</option><option value="60">60+</option><option value="80">80+</option>
      </ThemedSelect>
      <label><input type="checkbox" checked={divergent} onChange={e=>setDivergent(e.target.checked)} /> Opposite reaction</label>
      <button aria-expanded={study} onClick={()=>setStudy(!study)}><Activity aria-hidden="true" />Historical study</button>
    </div>
    {info?.data?.running===false && <p role="status">Analysis worker offline. Showing stored observations.</p>}
    {study && selected && <>
      <label>Reaction horizon <ThemedSelect value={selected} onChange={e=>setMinutes(Number(e.target.value))}>
        {horizons.map(m=><option key={m} value={m}>{horizonLabel(m)}</option>)}</ThemedSelect></label>
      <label> Minimum coverage <ThemedSelect value={quality} onChange={e=>setQuality(e.target.value)}>
        <option value="1">100%</option><option value="0.95">95%</option><option value="0.9">90%</option>
      </ThemedSelect></label>
      <label> Benchmark <ThemedSelect value={benchmark} onChange={e=>setBenchmark(e.target.value)}>
        <option value="">All</option>
        {Array.from(new Set([benchmark,...(data?.items.map(e=>e.reaction.benchmark) ?? [])])).filter(Boolean).map(id=><option key={id}>{id}</option>)}
      </ThemedSelect></label>
      <StudyPanel params={{...filters,benchmark,min_quality:quality}} minutes={selected} />
    </>}
    {result?.error ? <p role="alert">{result.error}</p> : !data ? <p role="status">Loading events…</p> :
      !data.items.length ? <div className="empty"><h3>No matching events</h3>
        <p>Try different filters. Only dated headlines linked to a supported listing can produce observations.</p></div> :
      <>
        <p>{data.count} listing {data.count === 1 ? 'observation' : 'observations'} · Publication times in UTC</p>
        <ul>{data.items.map(item=><li key={eventKey(item)}>
          <button className="event-row" onClick={()=>open(item)}>
            <small>{utc(item.published_at)} · {item.category} · {item.confirmation} · Relevance {item.relevance}</small>
            <strong>{item.title}</strong><EventSummary item={item} />
          </button>
        </li>)}</ul>
        <div className="event-tools"><button disabled={page===1} onClick={()=>setPage(page-1)}><ChevronLeft aria-hidden="true"/>Previous</button>
          Page {page}<button disabled={page*data.page_size>=data.count} onClick={()=>setPage(page+1)}>Next<ChevronRight aria-hidden="true"/></button></div>
      </>}
  </div>;
}

export function EventDialog({event,close,asOf}:{event:MarketEvent;close:()=>void;asOf?:number}) {
  const [selected,setSelected]=useState(event);
  const [message,setMessage]=useState('');
  const path='events/'+encodeURIComponent(selected.event_id);
  const query={instrument_id:selected.instrument_id,as_of:asOf};
  const detail=useEventRequest<MarketEvent>(path,query,asOf?0:15000);
  const similar=useEventRequest<EventPage>(path+'/similar',{...query,page_size:5});
  const item=detail?.data;
  const r=item?.reaction;
  async function refresh() {
    setMessage('Requesting…');
    try {
      const response=await apiRequest<{status:string}>('/api/news/'+path+'/refresh',{method:'POST',query});
      setMessage(response.status==='queued'?'Analysis queued.':'Recently updated or already queued.');
    } catch { setMessage('Could not queue the update.'); }
  }
  return <Dialog title="Event Intelligence" onClose={close} initialFocus="heading">
    <div className="event-detail">
      <button className="event-close icon-button" aria-label="Close event" onClick={close}><X aria-hidden="true" /></button>
      {detail?.error ? <p role="alert">{detail.error}</p> : !item || !r ? <p role="status">Loading event…</p> : <>
        <h2>{item.title}</h2>
        <EventSummary item={item} />
        {!!item.divergent_minutes?.length && <p>Opposite to the headline at {item.divergent_minutes.map(horizonLabel).join(', ')}</p>}
        {r.session_closed_at_publication && <p>Published outside the session · Next scheduled open {utc(r.scheduled_open)}</p>}
        <p>{item.category} · {item.confirmation} · Rule confidence {number(item.confidence*100,'%')} · Relevance {item.relevance}/100</p>
        <div className="event-times">
          <div>Published <time>{utc(item.published_at)}</time></div>
          <div>First seen <time>{utc(item.first_seen_at)}</time></div>
          <div>First full bar <time>{utc(r.first_tradable_at)}</time></div>
          <div>Last report <time>{utc(item.latest_publication)}</time></div>
        </div>
        <p>Publication quality {item.timestamp_quality} · Occurrence {utc(item.occurred_at)} · Analyzed {utc(item.calculated_at)}</p>
        {r.dataset && <p>{r.dataset.adjustment} · Basis {r.dataset.basis_status} · Revision {r.dataset.revision}
          {r.dataset.cache_only && ' · Local history only'}{r.dataset.provider_unavailable && ' · Provider unavailable'}
          {r.calendar_estimated && ' · Estimated calendar'}{r.reduced_precision && ' · Reduced time precision'}</p>}
        {!!r.horizons?.length && <ReactionCharts item={item} />}
        <h3>Related reporting</h3>
        {item.articles?.map(article=>{
          const url=safeArticleHref(article.article_url);
          return <article key={article.article_id}><small>{article.publisher} · {utc(article.published_at)}</small>
            {url && !asOf ? <a href={url} target="_blank" rel="noopener noreferrer">{article.title} <ExternalLink aria-hidden="true"/></a>:<p>{article.title}</p>}</article>;
        })}
        <h3>Earlier {item.subtype.toLowerCase()} events</h3>
        {similar?.error || (!similar?.data?.items.length && <p>No earlier observations available.</p>)}
        {similar?.data?.items.map(e=><button key={eventKey(e)} className="event-row" onClick={()=>{setSelected(e);setMessage('');}}>
          {utc(e.published_at)} · {e.title}<EventSummary item={e} /></button>)}
        {!asOf && <><button disabled={!!message} onClick={()=>void refresh()}><RefreshCw aria-hidden="true"/>Refresh analysis</button>
          <p role="status">{message}</p></>}
        <p>Publication may follow the underlying event. Other news and broader market moves can overlap these windows.</p>
      </>}
    </div>
  </Dialog>;
}
