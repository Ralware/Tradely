import { describe, expect, it } from 'vitest';
import { clusterMarkers } from './NewsMarkers';
import { eventKey, horizonLabel, number, utc, type MarketEvent } from '../../services/eventService';
import type { ReconciledCandle } from './candleReconcile';

function item(stamp: number) {
  return {event_id:String(stamp),instrument_id:'test',published_at:stamp,first_seen_at:stamp,calculated_at:stamp+2,
    reaction:{status:'pending'}} as MarketEvent;
}
const candles = [10,20,80].map(time=>({time,expected_close_at:new Date((time+10)*1000).toISOString()} as ReconciledCandle));
const events=[item(12),item(21),item(44)];
describe('news events',()=>{
  it('clusters close markers by pixel spacing and maps a closed session forward',()=>{
    const narrow=clusterMarkers(events,candles,t=>t,300);
    expect(narrow.map(g=>[g.x,g.items.length])).toEqual([[10,2],[80,1]]);
    expect(clusterMarkers(events,candles,t=>t*3,300)).toHaveLength(3);
    expect(clusterMarkers(events,candles,()=>null,300)).toEqual([]);
  });
  it('excludes future headlines, later snapshots and unrevealed opens',()=>{
    expect(clusterMarkers(events,candles,t=>t,300,13)).toHaveLength(0);
    expect(clusterMarkers(events,candles,t=>t,300,22)[0].items).toEqual([events[0]]);
    expect(clusterMarkers(events,candles,t=>t,300,60)).toHaveLength(1);
  });
  it('preserves listing identity and missing observations',()=>{
    expect(eventKey(events[0])).toBe('test/12');
    expect(number(null,'%')).toBe('—');
    expect(utc(null)).toBe('Unavailable');
    expect([5,60,1440].map(horizonLabel)).toEqual(['5m','1h','1d']);
  });
});
