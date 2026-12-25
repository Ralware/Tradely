from pathlib import Path


def test_private_outputs_and_non_utf8_tokens(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import check_backup_limits as limits
    import check_secrets as guard

    for path in ("a.db.wal", "a.sqlite.bak", "research/results/run.json", "run.parquet",
                 "data.db.experiments/id", "x.research-bundle", "exports/x.json",
                 ".auth/chromium.json", "playwright/storage-state.json", "local_storage.export.json",
                 "session-storage.json", "User Data/Profile 1/Preferences", "server.log.1"):
        assert limits.forbidden_reason(path)
    assert not limits.forbidden_reason("frontend/src/utils/localStorage.test.ts")
    monkeypatch.setattr(guard, "entries", lambda root: [("test", "100644", "id")])
    for data in (("gh" + "p_" + "A"*36).encode("utf-16"), b"\xff gh" + b"p_" + b"A"*36):
        monkeypatch.setattr(guard, "objects", lambda *args, content: [data if content else len(data)])
        assert "GitHub token" in guard.scan(Path("."))[0]
