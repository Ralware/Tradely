/** Shared browser-memory budget for analytics responses, candles, and snapshots. */
type Entry = { bytes: number; evict: () => void; pinned?: () => boolean };

export class AnalyticsMemoryBudget {
  private readonly entries = new Map<string, Entry>();
  private bytes = 0;

  constructor(private readonly maxBytes: number, private readonly maxEntries: number) {}

  remove(key: string): void {
    const entry = this.entries.get(key);
    if (!entry) return;
    this.bytes -= entry.bytes;
    this.entries.delete(key);
  }

  touch(key: string): void {
    const entry = this.entries.get(key);
    if (!entry) return;
    this.entries.delete(key);
    this.entries.set(key, entry);
  }

  reserve(key: string, entry: Entry): boolean {
    if (!Number.isFinite(entry.bytes) || entry.bytes <= 0 || entry.bytes > this.maxBytes) return false;
    const previous = this.entries.get(key);
    let bytes = this.bytes - (previous?.bytes ?? 0) + entry.bytes;
    let count = this.entries.size + (previous ? 0 : 1);
    const victims: Array<[string, Entry]> = [];
    for (const [id, candidate] of this.entries) {
      if (bytes <= this.maxBytes && count <= this.maxEntries) break;
      if (id === key || candidate.pinned?.()) continue;
      victims.push([id, candidate]);
      bytes -= candidate.bytes;
      count--;
    }
    if (bytes > this.maxBytes || count > this.maxEntries) return false;
    for (const [id, victim] of victims) {
      this.remove(id);
      victim.evict();
    }
    this.remove(key);
    this.entries.set(key, entry);
    this.bytes += entry.bytes;
    return true;
  }
}

export const analyticsMemory = new AnalyticsMemoryBudget(96 * 1024 ** 2, 160);

export function estimateAnalyticsBytes(value: unknown): number {
  try {
    // Serialized UTF-16 size is a comparable budget unit across stores.
    return JSON.stringify(value).length * 2;
  } catch {
    return Number.POSITIVE_INFINITY;
  }
}
