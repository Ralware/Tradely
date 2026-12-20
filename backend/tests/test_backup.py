"""Tests for portable backups, restoration, retention and SQLite maintenance."""

from __future__ import annotations

import gzip
import json
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path

import pytest
from app.backup.classification import ESSENTIAL_TABLE_NAMES, REGENERABLE_TABLES
from app.backup.manager import (
    BackupBusy,
    BackupLimitExceeded,
    BackupLimits,
    BackupManager,
)
from app.backup.portable import (
    BackupSchemaError,
    BackupValidationError,
    build_envelope,
    decode_envelope,
    encode_envelope,
    export_essential,
    validate_envelope,
)
from app.backup.restore import restore_file
from app.core.config import Settings
from app.core.database import SCHEMA_VERSION, Database
from app.services.database_maintenance import (
    duplicate_candle_report,
    prune_analytics_snapshots,
    snapshot_storage_stats,
)

NOW = "2026-11-27T10:00:00+00:00"


def _settings(tmp_path: Path) -> Settings:
    return Settings(
        database_path=str(tmp_path / "active.sqlite3"),
        backup_git_dir=str(tmp_path / "git-backups"),
        backup_local_dir=str(tmp_path / "local-backups"),
        backup_on_startup=False,
        backup_on_shutdown=False,
        backup_lock_timeout_seconds=0.2,
    )


def _seed(db: Database) -> None:
    connection = db.connect()
    try:
        connection.execute(
            """INSERT INTO instruments (
                   instrument_id, symbol, name, market, exchange, currency,
                   asset_type, provider, provider_symbol, created_at, updated_at
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "global:NASDAQ:MSFT", "MSFT", "Microsoft", "global", "NASDAQ",
                "USD", "equity", "tradingview", "NASDAQ:MSFT", NOW, NOW,
            ),
        )
        connection.execute(
            "INSERT INTO instrument_aliases (alias, instrument_id, kind, created_at) VALUES (?,?,?,?)",
            ("MICROSOFT", "global:NASDAQ:MSFT", "alias", NOW),
        )
        connection.execute(
            """INSERT INTO watchlist (
                   symbol, market, exchange, display_name, created_at, instrument_id,
                   currency, asset_type, provider, provider_symbol, resolution_status
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "MSFT", "global", "NASDAQ", "Microsoft", NOW, "global:NASDAQ:MSFT",
                "USD", "equity", "tradingview", "NASDAQ:MSFT", "resolved",
            ),
        )
        connection.execute(
            """INSERT INTO holding_transactions (
                   symbol, market, side, quantity, price, trade_time, currency, fees,
                   notes, instrument_id, instrument_name, exchange, asset_type, provider,
                   provider_symbol, amount, actual_amount, quote_provider, quote_time,
                   quote_type, quote_status, quote_currency, idempotency_key,
                   resolution_status, intent, direction, action
               ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "MSFT", "global", "BUY", 0.1, 12345678.9012345, NOW, "USD",
                0.000000123456789, "first lot", "global:NASDAQ:MSFT", "Microsoft",
                "NASDAQ", "equity", "tradingview", "NASDAQ:MSFT",
                1234567.89012345, 1234567.89012345, "tradingview", NOW, "delayed",
                "ok", "USD", "seed-msft-1", "resolved", "BUY", "LONG", "OPEN",
            ),
        )
        connection.execute(
            "INSERT INTO catalogue_meta (key, value, updated_at) VALUES (?,?,?)",
            ("version", "2026-11-27", NOW),
        )
        connection.commit()
    finally:
        connection.close()


def _manager(tmp_path: Path, **limit_overrides) -> tuple[Database, BackupManager]:
    settings = _settings(tmp_path)
    db = Database(Path(settings.database_path))
    _seed(db)
    limits = BackupLimits(**limit_overrides) if limit_overrides else BackupLimits()
    return db, BackupManager(db, settings, limits=limits)


def _create(manager: BackupManager, **kwargs):
    results = manager.create(targets=("local",), force=kwargs.pop("force", False), **kwargs)
    assert results
    assert results[0].error is None, results[0].error
    return results[0]


# 1. Selective export -------------------------------------------------------
def test_export_contains_only_essential_tables(tmp_path):
    db, _ = _manager(tmp_path)
    with closing(db.connect()) as connection, connection:
        data = export_essential(connection)
    assert set(data) == set(ESSENTIAL_TABLE_NAMES)
    assert not (set(data) & set(REGENERABLE_TABLES))
    assert len(data["watchlist"]) == 1
    assert len(data["holding_transactions"]) == 1
    assert len(data["instruments"]) == 1


# 2. Compression ------------------------------------------------------------
def test_backup_is_gzip_compressed_json(tmp_path):
    _, manager = _manager(tmp_path)
    result = _create(manager)
    raw = Path(result.path).read_bytes()
    assert raw[:2] == b"\x1f\x8b"
    envelope = decode_envelope(raw)
    assert envelope["format"] == "tradely-portable-backup"
    assert len(raw) < len(json.dumps(envelope).encode())


# 3. Checksum ---------------------------------------------------------------
def test_checksum_detects_tampering(tmp_path):
    db, _ = _manager(tmp_path)
    with closing(db.connect()) as connection, connection:
        data = export_essential(connection)
    envelope = build_envelope(data, schema_version=SCHEMA_VERSION)
    envelope["data"]["watchlist"][0]["symbol"] = "EVIL"
    with pytest.raises(BackupValidationError, match="checksum"):
        validate_envelope(envelope, current_schema_version=SCHEMA_VERSION)


# 4. Restore ----------------------------------------------------------------
def test_restore_into_fresh_database(tmp_path):
    _, manager = _manager(tmp_path)
    result = _create(manager)
    target = Database(tmp_path / "restored.sqlite3")
    assert target.ledger_snapshot()[1].performance["total_trades_taken"] == 0
    report = restore_file(target, result.path)
    assert target.ledger_snapshot()[1].performance["total_trades_taken"] == 1
    assert report["inserted"] >= 5
    assert report["backup"]["format_version"] == 1
    assert len(target.get_watchlist()) == 1
    assert len(target.list_transactions()) == 1
    assert target.catalogue_version() == "2026-11-27"


# 5. Decimal precision ------------------------------------------------------
def test_financial_values_round_trip_without_float_noise(tmp_path):
    db, manager = _manager(tmp_path)
    with closing(db.connect()) as connection, connection:
        data = export_essential(connection)
    row = data["holding_transactions"][0]
    assert isinstance(row["quantity"], str)
    assert row["quantity"] == "0.1"
    assert row["price"] == "12345678.9012345"
    result = _create(manager)
    target = Database(tmp_path / "restored.sqlite3")
    restore_file(target, result.path)
    restored = target.list_transactions()[0]
    assert restored["quantity"] == 0.1
    assert restored["price"] == 12345678.9012345
    assert restored["fees"] == 0.000000123456789


# 6. Foreign keys and validation -------------------------------------------
def test_restore_preserves_instrument_links_and_rejects_missing_tables(tmp_path):
    _, manager = _manager(tmp_path)
    result = _create(manager)
    target = Database(tmp_path / "restored.sqlite3")
    restore_file(target, result.path)
    transaction = target.list_transactions()[0]
    assert target.get_instrument(transaction["instrument_id"]) is not None
    assert target.get_watchlist()[0]["instrument_id"] == transaction["instrument_id"]

    envelope = decode_envelope(Path(result.path).read_bytes())
    filtered = {
        key: value for key, value in envelope["data"].items() if key != "watchlist"
    }
    incomplete = build_envelope(filtered, schema_version=SCHEMA_VERSION)
    with pytest.raises(BackupValidationError, match="missing essential tables"):
        validate_envelope(incomplete, current_schema_version=SCHEMA_VERSION)


# 7. Schema compatibility ---------------------------------------------------
def test_newer_schema_is_rejected_and_older_is_accepted(tmp_path):
    db, _ = _manager(tmp_path)
    with closing(db.connect()) as connection, connection:
        data = export_essential(connection)
    newer = build_envelope(data, schema_version=SCHEMA_VERSION + 1)
    with pytest.raises(BackupSchemaError):
        validate_envelope(newer, current_schema_version=SCHEMA_VERSION)
    older = build_envelope(data, schema_version=max(0, SCHEMA_VERSION - 1))
    summary = validate_envelope(older, current_schema_version=SCHEMA_VERSION)
    assert summary["schema_version"] == max(0, SCHEMA_VERSION - 1)


# 8. Interrupted backup -----------------------------------------------------
def test_interrupted_write_leaves_no_partial_or_final_file(tmp_path, monkeypatch):
    _, manager = _manager(tmp_path)
    import app.backup.manager as manager_module

    def explode(*args, **kwargs):
        raise BackupValidationError("simulated interruption")

    monkeypatch.setattr(manager_module, "load_and_validate", explode)
    envelope = manager._build_document()[0]
    directory = tmp_path / "git-backups"
    with pytest.raises(BackupValidationError):
        manager._write_and_validate(
            directory, encode_envelope(envelope), "tradely-backup.json.gz"
        )
    assert list(directory.glob("*.json.gz")) == []
    assert list(directory.glob("*.tmp")) == []


# 9. Concurrency ------------------------------------------------------------
def test_concurrent_backup_is_rejected_while_lock_is_held(tmp_path):
    _, manager = _manager(tmp_path)
    with manager._lock():
        with pytest.raises(BackupBusy):
            manager.create(targets=("local",))


# 10. Duplicate detection ---------------------------------------------------
def test_restoring_twice_does_not_duplicate_rows(tmp_path):
    _, manager = _manager(tmp_path)
    result = _create(manager)
    target = Database(tmp_path / "restored.sqlite3")
    restore_file(target, result.path)
    restore_file(target, result.path)
    assert len(target.get_watchlist()) == 1
    assert len(target.list_transactions()) == 1
    assert len(target.list_aliases()) == 1


# 11. Oversized rejection ---------------------------------------------------
def test_oversized_backup_is_rejected(tmp_path):
    _, manager = _manager(
        tmp_path, max_single_bytes=10, max_total_bytes=100, warning_bytes=5
    )
    with pytest.raises(BackupLimitExceeded):
        manager.create(targets=("local",), force=True)


# 12. Retention -------------------------------------------------------------
def test_retention_keeps_newest_and_never_deletes_the_only_valid_backup(tmp_path):
    _, manager = _manager(tmp_path, git_retention=2, local_retention=2)
    for _ in range(3):
        _create(manager, force=True)
        time.sleep(0.01)
    files = sorted((tmp_path / "local-backups").glob("*.json.gz"))
    assert len(files) == 2
    status = manager.status()["targets"]["local"]
    assert status["latest"] is not None

    _, single = _manager(tmp_path / "single", local_retention=1)
    _create(single, force=True)
    removed = single.prune(targets=("local",))
    assert removed["local"] == []
    assert len(list((tmp_path / "single" / "local-backups").glob("*.json.gz"))) == 1


# 13. Data preservation -----------------------------------------------------
def test_all_essential_fields_survive_round_trip(tmp_path):
    db, manager = _manager(tmp_path)
    with closing(db.connect()) as connection, connection:
        before = export_essential(connection)
    result = _create(manager)
    target = Database(tmp_path / "restored.sqlite3")
    restore_file(target, result.path)
    with closing(target.connect()) as connection, connection:
        after = export_essential(connection)
    assert after == before


# 14. Post-restore functionality -------------------------------------------
def test_application_reads_work_after_restore(tmp_path):
    _, manager = _manager(tmp_path)
    result = _create(manager)
    target = Database(tmp_path / "restored.sqlite3")
    restore_file(target, result.path)
    watchlist = target.get_watchlist()
    assert watchlist[0]["symbol"] == "MSFT"
    assert target.available_quantity("global:NASDAQ:MSFT", "USD", NOW) == 0.1
    assert target.list_instruments()[0]["symbol"] == "MSFT"
    assert target.search_instruments("MSFT")


# Maintenance ---------------------------------------------------------------
def _insert_snapshot(
    db: Database, snapshot_id: str, generated_at: str, payload: bytes = b"x" * 1024
) -> None:
    connection = db.connect()
    try:
        connection.execute(
            """INSERT INTO market_analytics_snapshots VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                snapshot_id, "global:NASDAQ:MSFT", "1d", snapshot_id, "ind-v1",
                "dep-v1", "rating-v1", "provider", "source", "adjusted", NOW, 10,
                generated_at, generated_at, 2, "READY", payload, "checksum",
            ),
        )
        connection.commit()
    finally:
        connection.close()


def test_snapshot_retention_keeps_newest_and_reports_released_payload(tmp_path):
    db = Database(tmp_path / "maintenance.sqlite3")
    _insert_snapshot(db, "old", "2026-11-20T10:00:00+00:00")
    _insert_snapshot(db, "new", "2026-11-27T10:00:00+00:00")
    report = prune_analytics_snapshots(db, keep_per_series=1)
    assert report.snapshots_deleted == 1
    assert report.payload_bytes_released == 1024
    with closing(db.connect()) as connection, connection:
        remaining = [row[0] for row in connection.execute("SELECT snapshot_id FROM market_analytics_snapshots")]
    assert remaining == ["new"]
    stats = snapshot_storage_stats(db)
    assert stats["total_rows"] == 1


def test_duplicate_candle_report_distinguishes_variants(tmp_path):
    db = Database(tmp_path / "candles.sqlite3")
    with closing(db.connect()) as connection, connection:
        row = (
            "global:NASDAQ:MSFT", "1d", NOW, 1.0, 2.0, 0.5, 1.5, 100.0,
            "tradingview", "adjusted", NOW,
        )
        connection.execute("INSERT INTO market_bars VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
        connection.execute(
            "INSERT INTO market_bars VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (*row[:9], "unknown", NOW),
        )
        connection.commit()
    report = duplicate_candle_report(db)
    assert report["exact_duplicate_groups"] == 0
    assert report["overlapping_variant_groups"] == 1


def test_git_guard_rejects_financial_backups_and_forbidden_paths(tmp_path):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    forbidden = [
        ".env", "nested/.ENV.LIVE", "data/tradely.sqlite3-wal", "nested/Alternate.DB3.bak",
        "nested/node_modules/pkg/index.js", "backups/portable/ok.json.gz",
        "nested/live.env", "private_reports/summary.html", "data/notes.csv", "browser.har",
        "exports/transactions.csv", "secrets.json", "settings.private.json",
        "exports/ledger.json.gz", "backend/tmp_bench.py", "nested/backup.part",
    ]
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name in (*forbidden, ".env.example", "nested/.env.example"):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("fixture", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=tmp_path, check=True)
    for name in forbidden:
        (tmp_path / name).unlink()
    result = subprocess.run(
        [sys.executable, scripts / "check_backup_limits.py", "--root", tmp_path, "--json"],
        capture_output=True, text=True, check=False,
    )
    assert result.returncode == 1
    report = json.loads(result.stdout)
    assert not report["ok"]
    assert {entry["path"] for entry in report["forbidden"]} == set(forbidden)


def test_secret_guard_checks_staged_and_intermediate_blobs_without_echoing_values(tmp_path):
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    token = "gh" + "p_" + "A" * 36
    provider_session = "r" * 32
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)

    def git(*args):
        return subprocess.check_output(
            ["git", "-c", "user.email=fixture@example.org", "-c", "user.name=Fixture", *args],
            cwd=tmp_path, text=True,
        ).strip()

    source = tmp_path / "notes.txt"
    source.write_text("starting point", encoding="utf-8")
    git("add", ".")
    git("commit", "-qm", "initial")
    base = git("rev-parse", "HEAD")
    source.write_text(
        f"example comment plus staged token {token}\nTRADINGVIEW_SESSION={provider_session}\n",
        encoding="utf-8",
    )
    disguised = tmp_path / "sample.dat"
    disguised.write_bytes(b"SQLite format 3\0fixture")
    git("add", ".")
    source.write_text("safe working copy", encoding="utf-8")
    command = [sys.executable, scripts / "check_secrets.py", "--root", tmp_path]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    assert result.returncode == 1
    assert "GitHub token" in result.stdout and "SQLite database signature" in result.stdout
    assert "credential assignment" in result.stdout
    assert token not in result.stdout + result.stderr
    assert provider_session not in result.stdout + result.stderr
    git("commit", "-qm", "intermediate")
    disguised.unlink()
    git("add", "-A")
    git("commit", "-qm", "clean tip")
    assert subprocess.run(command, capture_output=True, check=False).returncode == 0
    history = subprocess.run([*command, "--range", f"{base}..HEAD"], capture_output=True, text=True, check=False)
    assert history.returncode == 1
    assert token not in history.stdout + history.stderr

def test_distinct_keyed_and_identical_legacy_rows_survive_repeated_restore(tmp_path):
    from app.backup.restore import restore_backup

    db, _ = _manager(tmp_path)
    with closing(db.connect()) as connection, connection:
        data = export_essential(connection)
    row = data["holding_transactions"][0]
    data["holding_transactions"] = [
        {**row, "id": i, "idempotency_key": key}
        for i, key in enumerate(("first", "second", "", ""), 1)
    ]
    envelope = build_envelope(data, schema_version=SCHEMA_VERSION)
    target = Database(tmp_path / "restore.sqlite3")
    for _ in range(2):
        restore_backup(target, envelope)
        assert len(target.list_transactions()) == 4

    # Source id 1 collides with another target row. Overwrite by the matched key.
    data["holding_transactions"] = [{**row, "id": 1, "idempotency_key": "second", "notes": "updated"}]
    restore_backup(target, build_envelope(data, schema_version=SCHEMA_VERSION), overwrite=True)
    saved = target.list_transactions()
    assert [r["idempotency_key"] for r in saved if r["notes"] == "updated"] == ["second"]


def test_expanded_backup_limit(monkeypatch):
    monkeypatch.setattr("app.backup.portable.MAX_DOCUMENT_BYTES", 32)
    with pytest.raises(BackupValidationError, match="Expanded backup"):
        decode_envelope(gzip.compress(b" " * 33))


def test_portable_cli_recovery_workflow(monkeypatch, tmp_path, capsys):
    from app.backup import cli

    db, manager = _manager(tmp_path)
    monkeypatch.setattr(cli, "get_settings", lambda: _settings(tmp_path))

    def invoke(*args):
        assert cli.main(args) == 0
        return json.loads(capsys.readouterr().out)

    assert invoke("status")["database"]
    assert invoke("classify")
    assert invoke("stats")["duplicate_candles"]["exact_duplicate_groups"] == 0
    path = invoke("create", "--force")["results"][0]["path"]
    assert invoke("verify", path)
    assert invoke("restore", path, "--dry-run")
    assert invoke("maintain", "--dry-run", "--duplicates")
    assert invoke("prune")
    assert manager.verify(Path(path))


def test_backup_http_boundaries(monkeypatch, tmp_path):
    from app.backup.manager import BackupBusy, BackupError, BackupLimitExceeded
    from app.main import app
    from conftest import loopback_client

    db, manager = _manager(tmp_path)
    monkeypatch.setattr(app.state, "backup_manager", manager)
    client = loopback_client(app)

    def send(action, **body):
        return client.post("/api/backup/" + action, json=body, headers={"Origin": "http://127.0.0.1"})

    assert client.get("/api/backup/status").status_code == 200
    assert client.get("/api/backup/storage").json()["duplicate_candles"]["exact_duplicate_groups"] == 0
    path = send("create", force=True).json()["results"][0]["path"]
    assert send("verify", path=path).status_code == 200
    assert send("verify", path="../outside").status_code == 400
    assert send("verify", path=path + ".absent").status_code == 404
    assert send("restore", path=path).status_code == 428
    assert send("restore", path=path, dry_run=True).status_code == 200
    assert send("restore", path=path, confirm=True).status_code == 200
    assert send("prune").status_code == 200
    damaged = manager.local_dir / "broken.json.gz"
    damaged.write_bytes(b"broken")
    assert send("verify", path=str(damaged)).status_code == 422
    assert send("restore", path=str(damaged), confirm=True).status_code == 422

    def fail(error):
        def operation(*args, **kwargs):
            raise error("fixture")
        return operation

    for problem, code in [(BackupBusy, 409), (BackupLimitExceeded, 413), (BackupError, 400)]:
        monkeypatch.setattr(manager, "create", fail(problem))
        response = send("create")
        assert response.status_code == code and "fixture" not in response.text
    for method in ["restore", "prune"]:
        monkeypatch.setattr(manager, method, fail(BackupBusy))
        assert send(method, path=str(damaged), confirm=True).status_code == 409
    app.state.backup_manager = None
    assert client.get("/api/backup/status").status_code == 503


def test_secondary_backup_write_is_atomic_and_cleans_failed_temp_files(tmp_path, monkeypatch):
    from app.backup import portable

    target = tmp_path / "secondary" / "backup.gz"
    envelope = build_envelope({}, schema_version=SCHEMA_VERSION)
    assert portable.write_backup_file(target, envelope) == target.stat().st_size
    saved = target.read_bytes()
    assert portable.read_envelope(target) == envelope

    def fail(*args):
        raise OSError("replace failed")

    monkeypatch.setattr(portable.os, "replace", fail)
    with pytest.raises(OSError, match="replace failed"):
        portable.write_backup_bytes(target, b"new")
    assert target.read_bytes() == saved
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize("key,value,message", [
    ("format", "other", "format"), ("format_version", -1, "version"),
    ("created_at", "", "missing"), ("created_at", "yesterday", "ISO-8601"),
    ("created_at", "2025-01-01", "timezone"), ("application_version", None, "application_version"),
    ("schema_version", -1, "schema_version"), ("checksum", None, "checksum"),
])
def test_invalid_backup_metadata_fails_before_restore(key, value, message):
    envelope = build_envelope({}, schema_version=SCHEMA_VERSION)
    envelope[key] = value
    with pytest.raises(BackupValidationError, match=message):
        validate_envelope(envelope, current_schema_version=SCHEMA_VERSION)


def test_maintenance_respects_dry_run_space_limits_and_preserves_user_data(tmp_path):
    from app.services.database_maintenance import checkpoint, optimize_database

    db = Database(tmp_path / "maintenance.sqlite3")
    _seed(db)
    before = db.ledger_snapshot()
    dry = optimize_database(db, dry_run=True, vacuum_enabled=True, report_duplicates=True)
    assert "duplicate_candles" in dry and dry["checkpoint"] is None and not dry["vacuumed"] and "vacuum" not in dry
    limited = optimize_database(db, vacuum_enabled=True, min_free_bytes=10**20)
    assert any("VACUUM skipped" in warning for warning in limited["warnings"])
    assert not limited["vacuumed"]
    rebuilt = optimize_database(db, vacuum_enabled=True)
    assert rebuilt["vacuumed"] and rebuilt["checkpoint_after_vacuum"]["busy"] == 0
    assert db.ledger_snapshot() == before
    with pytest.raises(ValueError, match="Unsupported"):
        checkpoint(db, "unknown")


@pytest.mark.parametrize("table,rows,message", [
    ("watchlist", {}, "not a list"),
    ("unrecognized", [], "Unknown backup table"),
    ("watchlist", [None], "not an object"),
    ("watchlist", [{}], "missing required column"),
])
def test_checksummed_backup_rejects_malformed_tables(table, rows, message):
    envelope = build_envelope({table: rows}, schema_version=SCHEMA_VERSION)
    with pytest.raises(BackupValidationError, match=message):
        validate_envelope(envelope, current_schema_version=SCHEMA_VERSION, require_all=False)


@pytest.mark.parametrize("quantity,message", [
    (1.5, "decimal string"), ("bad", "not a decimal"), ("NaN", "not finite"), ("Infinity", "not finite"),
])
def test_checksummed_backup_rejects_invalid_financial_values(quantity, message):
    row = dict(symbol="ABC", market="global", side="BUY", quantity=quantity, price="20",
               trade_time=NOW, currency="USD")
    envelope = build_envelope({"holding_transactions": [row]}, schema_version=SCHEMA_VERSION)
    with pytest.raises(BackupValidationError, match=message):
        validate_envelope(envelope, current_schema_version=SCHEMA_VERSION, require_all=False)
