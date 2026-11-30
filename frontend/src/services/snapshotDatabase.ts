import { isOlderSnapshot, type PreparedSnapshot } from './snapshotStore';

const DB_NAME = 'tradely-prepared-analytics';
const DB_VERSION = 2;
const STORE = 'snapshots';
const META = 'snapshotAccess';
const MAX_BUNDLES = 64;
const configuredMiB = Number(import.meta.env.VITE_SNAPSHOT_CACHE_MIB ?? 96);
const MAX_BYTES = (Number.isFinite(configuredMiB) && configuredMiB > 0 ? configuredMiB : 96) * 1024 ** 2;

type Access = { instrumentId: string; interval: string; bytes: number; accessed: number };

function measure(bundle: StoredBundle): number {
  return new Blob([JSON.stringify(bundle)]).size;
}

// Select the least recently read bundles until both limits are satisfied.
// Entries that cannot fit on their own never displace the rest of the cache.
export function evictions(rows: Access[], maxEntries: number, maxBytes: number): Access[] {
  const ordered = [...rows].sort((a, b) => b.accessed - a.accessed);
  let bytes = 0;
  let count = 0;
  return ordered.filter((row) => {
    if (row.bytes > maxBytes - bytes || count >= maxEntries) return true;
    bytes += row.bytes;
    count++;
    return false;
  });
}

export type StoredBundle = {
  instrumentId: string;
  interval: string;
  fingerprint: string;
  schemaVersion: number;
  syncedAt: string;
  payload: PreparedSnapshot;
};

export type SnapshotKey = readonly [instrumentId: string, interval: string];

let connection: Promise<IDBDatabase> | undefined;

/**
 * One reusable connection for the whole application. Opening and closing
 * IndexedDB for every snapshot read/write adds latency and blocks other tabs
 * during upgrades; the connection is recreated only if it is closed or a newer
 * tab requests a version change.
 */
function openDatabase(): Promise<IDBDatabase> {
  if (connection) return connection;
  const opening = new Promise<IDBDatabase>((resolve, reject) => {
    if (!('indexedDB' in globalThis)) {
      reject(new Error('IndexedDB is unavailable'));
      return;
    }
    const request = indexedDB.open(DB_NAME, DB_VERSION);
    request.onupgradeneeded = () => {
      const db = request.result;
      const meta = db.createObjectStore(META, { keyPath: ['instrumentId', 'interval'] });
      meta.createIndex('accessed', 'accessed');
      if (!db.objectStoreNames.contains(STORE)) {
        db.createObjectStore(STORE, { keyPath: ['instrumentId', 'interval'] });
      } else {
        const cursor = request.transaction!.objectStore(STORE).openCursor();
        cursor.onsuccess = () => {
          const row = cursor.result;
          if (!row) return;
          const bundle: StoredBundle = row.value;
          if (validBundle(bundle)) {
            meta.put({ instrumentId: bundle.instrumentId, interval: bundle.interval,
              bytes: measure(bundle), accessed: Date.parse(bundle.syncedAt) || 0 });
          } else row.delete();
          row.continue();
        };
      }
    };
    request.onsuccess = () => {
      const db = request.result;
      db.onversionchange = () => {
        db.close();
        connection = undefined;
      };
      db.onclose = () => {
        connection = undefined;
      };
      resolve(db);
    };
    request.onerror = () => reject(request.error ?? new Error('Unable to open snapshot database'));
    request.onblocked = () => reject(new Error('Snapshot database upgrade is blocked by another tab'));
  });
  opening.catch(() => {
    if (connection === opening) connection = undefined;
  });
  connection = opening;
  return opening;
}

function validBundle(value: StoredBundle | undefined): value is StoredBundle {
  if (!value?.payload || !value.fingerprint) return false;
  // The database schema version and the analytics payload schema version are
  // independent. Comparing them (the previous behaviour) discarded every
  // valid payload whose analytics schema had advanced, forcing a refetch.
  const payloadSchema = Number(value.payload.schema_version);
  return Number.isFinite(payloadSchema)
    && payloadSchema === value.schemaVersion
    && value.instrumentId === value.payload.provenance?.instrument_id
    && value.interval === value.payload.interval
    && value.payload.fingerprint === value.fingerprint;
}

function requestResult<T>(request: IDBRequest<T>): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error ?? new Error('IndexedDB request failed'));
  });
}

async function removeKeys(keys: SnapshotKey[]): Promise<void> {
  if (keys.length === 0) return;
  const db = await openDatabase();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction([STORE, META], 'readwrite');
    for (const [instrumentId, interval] of keys) {
      tx.objectStore(STORE).delete([instrumentId, interval]);
      tx.objectStore(META).delete([instrumentId, interval]);
    }
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error('Snapshot delete failed'));
    tx.onabort = () => reject(tx.error ?? new Error('Snapshot delete aborted'));
  });
}

async function writeBundles(items: StoredBundle[]): Promise<void> {
  const deduped = new Map<string, StoredBundle>();
  for (const item of items) {
    const id = `${item.instrumentId}\u0000${item.interval}`;
    if (!isOlderSnapshot(item.payload, deduped.get(id)?.payload)) deduped.set(id, item);
  }
  const bundles = [...deduped.values()].map((bundle) => ({ bundle, bytes: measure(bundle) }));
  if (bundles.length === 0) return;
  const db = await openDatabase();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction([STORE, META], 'readwrite');
    const store = tx.objectStore(STORE);
    const meta = tx.objectStore(META);
    let remaining = bundles.length;
    for (const { bundle, bytes } of bundles) {
      const prior = store.get([bundle.instrumentId, bundle.interval]);
      prior.onsuccess = () => {
        const previous = prior.result as StoredBundle | undefined;
        if (bytes <= MAX_BYTES && (!validBundle(previous) || previous.schemaVersion !== bundle.schemaVersion
          || !isOlderSnapshot(bundle.payload, previous.payload))) {
          store.put(bundle);
          meta.put({ instrumentId: bundle.instrumentId, interval: bundle.interval, bytes, accessed: Date.now() });
        }
        if (--remaining === 0) pruneTransaction(tx, MAX_BUNDLES, MAX_BYTES);
      };
    }
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error('Snapshot bundle transaction failed'));
    tx.onabort = () => reject(tx.error ?? new Error('Snapshot bundle transaction aborted'));
  });
}

function pruneTransaction(tx: IDBTransaction, maxEntries: number, maxBytes: number, done?: (n: number) => void) {
  const meta = tx.objectStore(META);
  const request = meta.getAll();
  request.onsuccess = () => {
    const expired = evictions(request.result, maxEntries, maxBytes);
    for (const row of expired) {
      const key = [row.instrumentId, row.interval];
      tx.objectStore(STORE).delete(key);
      meta.delete(key);
    }
    done?.(expired.length);
  };
}

async function evictOldestBundles(count: number): Promise<void> {
  if (count <= 0) return;
  const db = await openDatabase();
  await new Promise<void>((resolve, reject) => {
    const tx = db.transaction([STORE, META], 'readwrite');
    const index = tx.objectStore(META).index('accessed');
    let removed = 0;
    const cursor = index.openCursor();
    cursor.onsuccess = () => {
      const value = cursor.result;
      if (!value || removed >= count) return;
      tx.objectStore(STORE).delete(value.primaryKey);
      value.delete();
      removed += 1;
      value.continue();
    };
    tx.oncomplete = () => resolve();
    tx.onerror = () => reject(tx.error ?? new Error('Snapshot eviction failed'));
    tx.onabort = () => reject(tx.error ?? new Error('Snapshot eviction aborted'));
  });
}

export const snapshotDatabase = {
  async get(instrumentId: string, interval: string): Promise<StoredBundle | undefined> {
    const [bundle] = await this.getMany([[instrumentId, interval]]);
    return bundle;
  },

  async getMany(keys: SnapshotKey[]): Promise<Array<StoredBundle | undefined>> {
    if (keys.length === 0) return [];
    const db = await openDatabase();
    const results = await new Promise<Array<StoredBundle | undefined>>((resolve, reject) => {
      const tx = db.transaction([STORE, META], 'readwrite');
      const store = tx.objectStore(STORE);
      const meta = tx.objectStore(META);
      const requests = keys.map(([instrumentId, interval]) => {
        const key = [instrumentId, interval];
        const read = store.get(key);
        read.onsuccess = () => {
          if (!read.result) return;
          if (!validBundle(read.result)) {
            store.delete(key);
            meta.delete(key);
            return;
          }
          const access = meta.get(key);
          access.onsuccess = () => {
            if (access.result) meta.put({ ...access.result, accessed: Date.now() });
          };
        };
        return read;
      });
      tx.oncomplete = () => resolve(requests.map(({result}) => validBundle(result) ? result : undefined));
      tx.onerror = () => reject(tx.error ?? new Error('Snapshot read failed'));
      tx.onabort = () => reject(tx.error ?? new Error('Snapshot read aborted'));
    });
    return results;
  },

  async put(bundle: StoredBundle): Promise<void> {
    await this.putMany([bundle]);
  },

  async putMany(items: StoredBundle[]): Promise<void> {
    if (items.length === 0) return;
    try {
      await writeBundles(items);
    } catch (error) {
      if (error instanceof DOMException && error.name === 'QuotaExceededError') {
        await evictOldestBundles(Math.max(2, Math.ceil(items.length / 2)));
        await writeBundles(items);
      } else {
        throw error;
      }
    }
  },

  async remove(instrumentId: string, interval: string): Promise<void> {
    await removeKeys([[instrumentId, interval]]);
  },

  async evictOldest(count = 1): Promise<void> {
    await evictOldestBundles(count);
  },

  async prune(maxEntries = MAX_BUNDLES, maxBytes = MAX_BYTES): Promise<number> {
    const db = await openDatabase();
    return new Promise((resolve, reject) => {
      const tx = db.transaction([STORE, META], 'readwrite');
      let removed = 0;
      pruneTransaction(tx, maxEntries, maxBytes, (n) => { removed = n; });
      tx.oncomplete = () => resolve(removed);
      tx.onabort = () => reject(tx.error ?? new Error('Snapshot prune aborted'));
    });
  },

  async count(): Promise<number> {
    const db = await openDatabase();
    return requestResult(db.transaction(STORE, 'readonly').objectStore(STORE).count());
  },

  /** Close and forget the cached connection (tests and full app teardown). */
  close(): void {
    const pending = connection;
    connection = undefined;
    void pending?.then((db) => db.close()).catch(() => undefined);
  },
};
