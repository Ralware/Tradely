import { validate, rules } from './query';
import { scanItem, type Job, type Message } from './scan';
import { retrieve } from './retrieval';
import { classify } from './diagnostics';

const send = (message: Message) => self.postMessage(message);
async function execute(job: Job) {
  const { token, items, query, cutoff } = job;
  validate(query);
  const start = performance.now(),
    at = cutoff ?? Date.now();
  if (!Number.isFinite(at) || at > Date.now() || (cutoff !== undefined && query.developing))
    throw Error('Use a past time with confirmed candles');
  if (items.length * rules(query.root).length > 2000000) throw Error('Narrow the universe or use fewer conditions');
  let cursor = 0, serialization = 0;
  const unique = [...new Map(items.map(item => [item.instrument_id, item])).values()];
  async function consume() {
    while (cursor < unique.length) {
      const item = unique[cursor++];
      send({ token, started: item.instrument_id });
      const row = await scanItem(job, item, (frame, info) => retrieve(job, item, frame, info),
        query.developing ? Date.now : at);
      const before = performance.now();
      send({ row, token });
      serialization += performance.now() - before;
    }
  }
  await Promise.all(Array.from({ length: 3 }, consume));
  send({ token, done: true, serialization, elapsed: performance.now() - start });
}
self.onmessage = ({ data }: MessageEvent<Job>) => {
  void execute(data).catch((e) => send({ token: data.token, error: classify(e, 'Worker').message }));
};
