"""Exercise the browser cache upgrade and eviction in a fresh Chromium context."""
import subprocess
from pathlib import Path

from playwright.sync_api import expect


def test_indexeddb_upgrade_and_byte_retention(page, tmp_path):
    frontend = Path(__file__).resolve().parents[2]
    output = tmp_path / "storage.mjs"
    # Bundle the same storage module used by Vite and expose it to this isolated page.
    subprocess.run([
        "node", "--input-type=module", "-e",
        "import {build} from 'esbuild'; await build({"
        "entryPoints:['src/services/snapshotDatabase.ts'],bundle:true,format:'esm',"
        "define:{'import.meta.env.VITE_SNAPSHOT_CACHE_MIB':'1','import.meta.env.VITE_API_BASE_URL':'\"\"'},outfile:process.argv[1]});",
        str(output),
    ], cwd=frontend, check=True)
    origin = "http://127.0.0.1:18971"
    page.route(origin + "/", lambda route: route.fulfill(body="<title>Storage test</title>", content_type="text/html"))
    page.route(origin + "/storage.mjs", lambda route: route.fulfill(path=output, content_type="text/javascript"))
    page.goto(origin)
    expect(page).to_have_title("Storage test")
    result = page.evaluate("""async () => {
      const name = 'tradely-prepared-analytics';
      const make = (id, size = 1) => ({
        instrumentId: id, interval: '1d', schemaVersion: 5,
        fingerprint: 'fp', syncedAt: '2020-01-01T00:00:00Z',
        payload: {fingerprint: 'fp', schema_version: 5, interval: '1d',
                  provenance: {instrument_id: id, provider_id: 'binance', provider_symbol: id,
                    adjustment_mode: 'unadjusted', session_policy: 'utc', aggregation_version: 'native',
                    dataset_revision: 1, action_basis_revision: 0, price_basis_status: 'verified'},
                  values: 'a'.repeat(size)}
      });
      await new Promise((resolve,reject) => {
        const open = indexedDB.open(name,1);
        open.onupgradeneeded = () => {
          const store = open.result.createObjectStore('snapshots', {keyPath:['instrumentId','interval']});
          store.createIndex('syncedAt','syncedAt');
          store.put({ ...make('legacy'), schemaVersion: 3 });
        };
        open.onsuccess = () => { open.result.close(); resolve(); };
        open.onerror = () => reject(open.error);
      });
      const { snapshotDatabase: db } = await import('/storage.mjs');
      const legacy = await db.get('legacy','1d');
      await db.put(make('big1', 600000));
      await db.put(make('big2', 600000));
      const after = await db.getMany([['legacy','1d'],['big1','1d'],['big2','1d']]);
      await db.put(make('oversize',1200000));
      const count = await db.count();
      db.close();
      return { migrated: legacy?.instrumentId, remaining: after.map(v=>v?.instrumentId ?? null), count };
    }""")
    assert result == {"migrated": None, "remaining": [None, None, "big2"], "count": 1}
