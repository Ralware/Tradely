"""Measure Tradely's native chart renderer against the running Vite development server."""

import argparse
import json

from playwright.sync_api import sync_playwright

BENCHMARK = r"""
async ({ counts, iterations }) => {
  const displayModule = '/src/components/charts/chartDisplay.ts';
  const { ChartDisplay } = await import(displayModule);
  const transformed = await (await fetch(displayModule)).text();
  const libraryPath = transformed.match(/from\s+['"]([^'"]*lightweight-charts[^'"]*)['"]/)?.[1];
  if (!libraryPath) throw new Error('Start the Tradely Vite development server before benchmarking');
  const lwc = await import(libraryPath);
  const { syncChartSeries } = await import('/src/components/charts/chartSeriesSync.ts');
  const { DrawingPrimitive } = await import('/src/components/charts/drawing/DrawingPrimitive.ts');
  const { newDrawing } = await import('/src/components/charts/drawing/drawingStore.ts');
  const colors = { up: '#1685ff', down: '#f5f5f5', neutral: '#929292',
    volumeUp: '#1685ff', volumeDown: '#f5f5f5', volumeNeutral: '#929292' };
  const target = document.querySelector('#chart');
  const afterPaint = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const heap = () => performance.memory?.usedJSHeapSize ?? null;
  const rounded = number => Number(number.toFixed(3));
  const percentile = (values, p) => rounded(values.toSorted((a, b) => a - b)[Math.floor(p * (values.length - 1))]);
  const results = [];
  for (const count of counts) {
    const rows = Array.from({ length: count + iterations }, (_, index) => {
      const time = 1600000000 + index * 3600;
      const open = 100 + Math.sin(index / 24) * 10;
      const close = open + Math.cos(index) * 3;
      return { time, timestamp: new Date(time * 1000).toISOString(), open, close,
        high: Math.max(open, close) + 1, low: Math.min(open, close) - 1, volume: 1000 + index % 250, status: 'final' };
    });
    const live = rows.slice(0, -iterations);
    async function render() {
      const start = performance.now();
      const chart = lwc.createChart(target, { width: 1200, height: 700, timeScale: { shiftVisibleRangeOnNewBar: false } });
      const main = chart.addSeries(lwc.CandlestickSeries);
      const display = new ChartDisplay(chart, main, colors);
      display.setType('candlestick', null);
      const sync = (candles, previous) => syncChartSeries({ key: 'benchmark', candles, previous,
        candleSeries: display.candles, colors });
      const initial = sync(live, null);
      chart.timeScale().setVisibleLogicalRange({ from: live.length - 120, to: live.length + 6 });
      const ingest = performance.now() - start;
      await afterPaint();
      return { chart, main, display, sync, initial, ingest, painted: performance.now() - start };
    }

    const first = await render();
    first.chart.remove();
    await afterPaint();
    const cached = await render();
    const canvases = target.querySelectorAll('canvas').length;
    const beforeBytes = heap();
    const samples = [];
    let state = cached.initial;
    for (let offset = 1; offset <= iterations; offset++) {
      const start = performance.now();
      state = cached.sync(rows.slice(0, live.length + offset), state);
      samples.push(performance.now() - start);
      if (offset % 10 === 0) await afterPaint();
    }
    const rewindStart = performance.now();
    state = cached.sync(live, state);
    const rewindMs = performance.now() - rewindStart;
    const switchedStart = performance.now();
    for (const type of ['bar', 'line', 'area', 'baseline', 'volume', 'candlestick']) cached.display.setType(type, state);
    await afterPaint();
    const switchAndPaint = performance.now() - switchedStart;
    const pane = cached.chart.panes()[0];
    const surface = { chart: cached.chart, pane, priceScale: {
      priceToCoordinate: price => cached.main.priceToCoordinate(price),
      coordinateToPrice: y => cached.main.coordinateToPrice(y),
    } };
    const drawing = new DrawingPrimitive(surface);
    const scope = { instrumentId: 'benchmark', timeframe: '1h', basis: 'benchmark' };
    const objects = Array.from({ length: 50 }, (_, i) => {
      const start = live[live.length - 100 + i];
      const end = live[live.length - 80 + i];
      return newDrawing('trend', scope, [{ time: start.time, price: start.close }, { time: end.time, price: end.close }], i);
    });
    pane.attachPrimitive(drawing);
    drawing.set(objects, live, objects.at(-1).id);
    await afterPaint();
    const point = drawing.toPoint(objects.at(-1).anchors[0]);
    const size = cached.chart.paneSize(0);
    const hitSamples = [];
    for (let i = 0; i < iterations; i++) {
      const start = performance.now();
      const cursor = { x: point.x + i % 37, y: point.y + i % 13 };
      drawing.hit(cursor, size);
      drawing.toAnchor(cursor, true);
      hitSamples.push(performance.now() - start);
    }
    pane.detachPrimitive(drawing);
    const afterBytes = heap();
    results.push({ count, actualInitialBars: live.length, initialIngestMs: rounded(first.ingest),
      initialPaintMs: rounded(first.painted), cachedIngestMs: rounded(cached.ingest), cachedPaintMs: rounded(cached.painted),
      stepMedianMs: percentile(samples, .5), stepP95Ms: percentile(samples, .95), rewindMs: rounded(rewindMs),
      drawingMedianMs: percentile(hitSamples, .5), drawingP95Ms: percentile(hitSamples, .95),
      switchesAndPaintMs: rounded(switchAndPaint), beforeBytes, afterBytes, canvases,
      endCanvases: target.querySelectorAll('canvas').length });
    cached.chart.remove();
    if (target.querySelector('canvas')) throw new Error('Chart retained a canvas after cleanup');
  }
  return results;
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:5173")
    parser.add_argument("--channel", default="msedge")
    parser.add_argument("--iterations", type=int, default=200)
    args = parser.parse_args()
    if not 10 <= args.iterations <= 5_000:
        parser.error("iterations must be between 10 and 5,000")
    endpoint = f"{args.url.rstrip('/')}/chart-engine-benchmark"
    with sync_playwright() as browser_context:
        browser = browser_context.chromium.launch(channel=args.channel, args=["--enable-precise-memory-info"])
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        page_errors = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.route(endpoint, lambda route: route.fulfill(content_type="text/html", body='<div id="chart"></div>'))
        page.goto(endpoint)
        results = page.evaluate(BENCHMARK, {"counts": [1_000, 10_000, 50_000], "iterations": args.iterations})
        if page_errors:
            raise RuntimeError("Chart benchmark encountered a browser error: " + ", ".join(page_errors))
        print(json.dumps({"browser": browser.version, "steps": args.iterations, "results": results}, indent=2))
        browser.close()


if __name__ == "__main__":
    main()
