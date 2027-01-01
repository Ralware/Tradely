from test_superview import *
from test_event_intelligence import fixtures
import os,threading,time
def test_bench(page,site,browser,write_window):
 print(browser.version)
 market_fixture(page);fixtures(page)
 c=page.context.new_cdp_session(page); c.send('Performance.enable')
 import ctypes,sqlite3
 from contextlib import closing
 from app import main
 page.set_default_timeout(15000)
 pending=set()
 page.on("request",lambda r:pending.add(r))
 page.on("requestfinished",lambda r:pending.discard(r))
 page.on("requestfailed",lambda r:pending.discard(r))
 path=Path(main.app.state.db.file_path)
 def rss():
  a=(ctypes.c_size_t*16)()
  assert ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(a),ctypes.sizeof(a))
  return a[2]//1024

 def measure(k,fn,end):
  t=perf_counter();fn();end();return round(1000*(perf_counter()-t))
 p=page.locator('.research-canvas')
 start=perf_counter()
 i=0
 while True:
  write_window["offset"]+=61
  nums=[]
  t0=perf_counter()
  watch=site+"/api/watchlist"
  assert page.request.post(watch,data={"instrument_id":"global:NASDAQ:MSFT"}).ok
  assert page.request.delete(watch+"/instruments/global%3ANASDAQ%3AMSFT").ok
  watch_ms=round((perf_counter()-t0)*1000)
  nums.append(measure('sv',lambda:page.goto(site+VIEW),lambda:expect(p).to_have_attribute("data-visible-from",re.compile(".+"))))
  for f in ('4h','2h','4h','2h'):
   nums.append(measure(f,lambda:page.get_by_role('button',name=f,exact=True).click(),lambda:expect(page.get_by_label("Chart readout")).to_contain_text('· '+f)))
  for s,d in [('BTC','ETH'),('ETH','BTC')]:
   page.get_by_role('button',name=s+'USDT',exact=True).click()
   nums.append(measure(d,lambda:page.get_by_role('option',name=d+'USDT').click(),lambda:expect(page.locator('[data-rise]')).to_be_visible()))
  page.get_by_label("News options",exact=True).click()
  page.get_by_role('button',name='News Events',exact=True).click()
  page.keyboard.press("Escape")
  wheel_zoom(page,p);drag_chart(page,p,30)
  if i%4==0:
   replay=page.get_by_role('button',name='Replay',exact=True)
   replay.click()
   click_closed_candle(page,page.locator(".superview"),p)
   replay.click()
  nums.append(measure('news' ,lambda:page.goto(site+'/news'),lambda:page.get_by_role('button',name='Event Intelligence').wait_for()))
  row=page.get_by_role('button',name='Example protocol upgrade')
  nums.append(measure('events',lambda:page.get_by_role('button',name='Event Intelligence').click(),row.wait_for))
  nums.append(measure('detail',row.click,page.locator('.event-price canvas').first.wait_for))
  page.keyboard.press('Escape')
  nums.append(measure('study',lambda:page.get_by_role('button',name='Historical study').click(),page.get_by_text('At least five non-overlapping',exact=False).wait_for))
  c.send("HeapProfiler.collectGarbage")
  stats={m["name"]:round(m["value"],2) for m in c.send('Performance.getMetrics')['metrics'] if m['name'] in ('JSHeapUsedSize','Nodes','JSEventListeners','TaskDuration')}
  with closing(sqlite3.connect(path)) as db:
   stats.update(watch_ms=watch_ms,rss=rss(),cpu=round(time.process_time(),1),pending=len(pending),db=path.stat().st_size,queue=db.execute("select count(*) from event_instruments where due is not null").fetchone()[0],workers=sum(t.name in ('news-index','news-reaction') for t in threading.enumerate()))
  if i%20==0:print('threads',[t.name for t in threading.enumerate()],flush=True)
  print('sample',i,round(perf_counter()-start),nums,stats,threading.active_count(),os.getpid(),flush=True)
  i+=1
  if i>=3 and perf_counter()-start>int(os.getenv("STAB","0")):break
def test_race(page,site):
 page.add_init_script("""const real = window.setTimeout;window.setTimeout=(fn,ms,...args)=>ms===140?0:real(fn,ms,...args)""")
 from test_chart_transitions import test_saved_historical_viewport_survives_switch_and_wheel_interaction
 test_saved_historical_viewport_survives_switch_and_wheel_interaction(page,site)

import pytest
@pytest.mark.parametrize("iteration",range(20))
def test_repeat(page,site,iteration):
 from test_chart_transitions import test_saved_historical_viewport_survives_switch_and_wheel_interaction
 test_saved_historical_viewport_survives_switch_and_wheel_interaction(page,site)
