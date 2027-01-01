"""Execute a JSONL manifest of independent study requests against local datasets."""
import argparse
import hashlib
import json
import sqlite3
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from pathlib import Path

from app.research.experiments import LIMIT, encode
from app.research.studies import study_engine_digest
from app.research.study_requests import StudyRequest, run_study


def ingest(db: sqlite3.Connection, manifest: Path, budget: int) -> tuple[int, int]:
    if manifest.stat().st_size > LIMIT:
        raise ValueError("Batch manifest exceeds 128 MiB")
    total = 0
    duplicates = 0
    with manifest.open("rb") as source:
        db.execute("BEGIN IMMEDIATE")
        with db:
            db.execute("UPDATE queue SET selected=0")
            for line_number, line in enumerate(source, start=1):
                if not line.strip():
                    continue
                try:
                    if len(line) > 65536:
                        raise ValueError("Study request exceeds 64 KiB")
                    request = StudyRequest.model_validate_json(line)
                    planned = request.planned(len(request.configurations()))
                except ValueError as exc:
                    raise ValueError(f"Invalid study at line {line_number}: {exc}") from exc
                payload = encode(request.model_dump(mode="json"))
                identity = hashlib.sha256(study_engine_digest().encode() + payload).hexdigest()
                row = db.execute("SELECT selected FROM queue WHERE id=?", (identity,)).fetchone()
                if row and row[0]:
                    duplicates += 1
                    continue
                total += planned
                if total > budget:
                    raise ValueError("Batch exceeds the declared maximum simulation attempts")
                db.execute("INSERT INTO queue(id,request,selected) VALUES(?,?,1) "
                           "ON CONFLICT(id) DO UPDATE SET selected=1", (identity, payload))
    if not total:
        raise ValueError("The batch contains no studies")
    return total, duplicates


def execute(database: Path, identity: str, body: bytes) -> tuple[str, bytes]:
    request = StudyRequest.model_validate_json(body)
    return identity, encode(run_study(database, request, request.configurations()))


def run(database: Path, manifest: Path, ledger: Path, budget: int, workers: int) -> dict:
    if not 1 <= workers <= 4 or not 1 <= budget <= 1_000_000:
        raise ValueError("Choose 1 to 4 worker processes and an attempt budget up to 1,000,000")
    if ledger.is_symlink() or ledger.resolve() == database.resolve():
        raise ValueError("Choose a separate batch ledger")
    with closing(sqlite3.connect(ledger)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS queue (
            id TEXT PRIMARY KEY, request BLOB NOT NULL, selected INTEGER NOT NULL, outcome BLOB
        )""")
        db.execute("CREATE TABLE IF NOT EXISTS workspace (id INTEGER PRIMARY KEY, path TEXT NOT NULL)")
        with db:
            db.execute("INSERT OR IGNORE INTO workspace VALUES(1,?)", (str(database.resolve()),))
        if db.execute("SELECT path FROM workspace WHERE id=1").fetchone()[0] != str(database.resolve()):
            raise ValueError("Batch ledger belongs to a different workspace")
        planned, duplicates = ingest(db, manifest, budget)
        ran = executed = failed = reused = 0
        with ProcessPoolExecutor(max_workers=workers) as pool:
            while rows := db.execute(
                "SELECT id,request FROM queue WHERE selected=1 AND outcome IS NULL ORDER BY id LIMIT ?", (workers * 2,),
            ).fetchall():
                futures = [pool.submit(execute, database, identity, request) for identity, request in rows]
                for future in futures:
                    identity, outcome = future.result()
                    metrics = json.loads(outcome)
                    with db:
                        db.execute("UPDATE queue SET outcome=? WHERE id=?", (outcome, identity))
                    ran += 1
                    executed += metrics["executed_trials"]
                    failed += sum("error" in row and not row["checkpoint_reused"] for row in metrics["trials"])
                    reused += metrics["reused_trials"]
        completed = db.execute("SELECT count(*) FROM queue WHERE selected=1 AND outcome IS NOT NULL").fetchone()[0]
        failed_requests, observed_trials = db.execute(
            """SELECT coalesce(sum(json_extract(outcome,'$.study_status') = 'no_valid_trials'), 0),
                      coalesce(sum(json_extract(outcome,'$.executed_trials') + json_extract(outcome,'$.reused_trials')), 0)
               FROM queue WHERE selected=1 AND outcome IS NOT NULL"""
        ).fetchone()
    return {"planned_attempts": planned, "study_requests": completed, "executed_requests": ran,
            "resumed_requests": completed - ran, "deduplicated_requests": duplicates,
            "failed_requests": failed_requests, "executed_trials": executed, "failed_trials": failed,
            "checkpoint_trials_reused": reused, "ledger_trials_reused": observed_trials - executed - reused}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path, help="Local portfolio database associated with the registered datasets")
    parser.add_argument("manifest", type=Path, help="One study request per JSON line")
    parser.add_argument("ledger", type=Path, help="Separate SQLite file for batch outcomes and resume")
    parser.add_argument("--budget", type=int, required=True)
    parser.add_argument("--workers", type=int, default=1)
    options = parser.parse_args()
    print(json.dumps(run(options.database, options.manifest, options.ledger, options.budget, options.workers)))


if __name__ == "__main__":
    main()
