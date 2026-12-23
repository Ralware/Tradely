import { afterEach, expect, it, vi } from 'vitest';
import { apiRequest } from './api';
import { instrumentService } from './instrumentService';

vi.mock('./api', () => ({ apiRequest: vi.fn() }));
const api = vi.mocked(apiRequest);

afterEach(() => {
  instrumentService.invalidate();
  api.mockReset();
  vi.useRealTimers();
});

it('shares searches, cancels consumers independently and expires results', async () => {
  vi.useFakeTimers();
  api.mockResolvedValue({ items: [] });
  const abort = new AbortController();
  const first = instrumentService.search('ABC', abort.signal);
  const second = instrumentService.search(' ABC ');
  abort.abort();
  await expect(first).rejects.toMatchObject({ name: 'AbortError' });
  await second;
  await instrumentService.search('ABC');
  expect(api).toHaveBeenCalledTimes(1);
  await instrumentService.search('ABC', undefined, { limit: 5 });
  vi.advanceTimersByTime(30_001);
  await instrumentService.search('ABC');
  expect(api).toHaveBeenCalledTimes(3);
});

it('does not repopulate the cache with a late invalidated response', async () => {
  let finish!: (value: unknown) => void;
  api.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const old = instrumentService.get('A');
  instrumentService.invalidate('A');
  api.mockResolvedValue({ symbol: 'new' });
  await instrumentService.get('A');
  finish({ symbol: 'old' });
  await old;
  expect(instrumentService.getCached('A')?.symbol).toBe('new');
});
