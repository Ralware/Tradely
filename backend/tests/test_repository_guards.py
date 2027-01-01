from pathlib import Path


def test_private_outputs_and_non_utf8_tokens(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import check_backup_limits as limits
    import check_secrets as guard

    token = "eyJ" + "a"*16 + "." + "b"*20 + "." + "c"*24
    findings = guard.scan_text("snapshot.html", token)
    assert "signed token" in findings[0] and token not in findings[0]
    for path in ("frontend/dist/index.html", "TradingView UI Extraction/saved.html", "TradingView Chart Capture/DOM.txt",
                 "a.db.wal", "a.sqlite.bak", "research/results/run.json", "run.parquet",
                 "data.db.experiments/id", "x.research-bundle", "exports/x.json",
                 ".auth/chromium.json", "playwright/storage-state.json", "local_storage.export.json",
                 "session-storage.json", "User Data/Profile 1/Preferences", "server.log.1"):
        assert limits.forbidden_reason(path)
    assert not limits.forbidden_reason("frontend/src/utils/localStorage.test.ts")
    monkeypatch.setattr(guard, "entries", lambda root: [("test", "100644", "id")])
    for data in (("gh" + "p_" + "A"*36).encode("utf-16"), b"\xff gh" + b"p_" + b"A"*36):
        monkeypatch.setattr(guard, "objects", lambda *args, content: [data if content else len(data)])
        assert "GitHub token" in guard.scan(Path("."))[0]


def test_capture_guards_and_ignore_rules(tmp_path, monkeypatch):
    import shutil
    import subprocess

    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "scripts"))
    import check_backup_limits as limits
    import check_secrets as guard

    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    shutil.copy(root / ".gitignore", tmp_path)
    for name in ("Default/Network/Cookies", "Profile 2/Login Data", "session.json", "screenshots/private.png",
                 "nested/page.html", "page.mhtml", "localStorage.json", "nested/.env.production", "store.db-wal"):
        assert limits.forbidden_reason(name)
        subprocess.run(["git", "check-ignore", "-q", name], cwd=tmp_path, check=True)
    for name in ("frontend/index.html", "frontend/preferences.html"):
        assert not limits.forbidden_reason(name)
    value = "v" * 28
    for text in ('"auth_token": "' + value + '"', "Set-Cook" + "ie: sid=" + value,
                 '"refreshToken": "' + value + '"', "ya" + "29." + value,
                 '"is_authenticated": ' + "true", '"cookies": [' + "{}]"):
        findings = guard.scan_text("fixture.dat", text)
        assert findings and value not in str(findings)
    assert guard.financial_content(bytes.fromhex("89504e470d0a1a0a"))
    assert guard.financial_content(bytes.fromhex("ffd8ff"))
    assert guard.financial_content(b'{\n  "cookies": [\n    {}\n  ]\n}')
    monkeypatch.setattr(limits, "MAX_ANY_FILE_BYTES", 4)

    unsafe = tmp_path / "page.mhtml"
    unsafe.write_text("synthetic")
    subprocess.run(["git", "add", "-f", unsafe.name], cwd=tmp_path, check=True)
    report = limits.check(tmp_path)
    assert report.oversized and report.forbidden


def test_privacy_rules(monkeypatch):
    import base64

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "scripts"))
    import check_backup_limits as limits
    import check_secrets as guard

    for path in ("report.csv", "arbitrary.xlsx", "saved.json", "nested/data.zst", "keys.der"):
        assert limits.forbidden_reason(path)
    address = "fixture" + "@" + "invalid.test"
    for value in (
        address, address.replace("@", "%40"), "C:" + "/Users/" + "Fixture/Documents",
        base64.b64encode(("contact " + address).encode()).decode(),
        "".join(chr(65 + i) + str(i % 10) + chr(122 - i) for i in range(20)),
    ):
        findings = guard.scan_text("notes.md", value)
        assert findings and value not in str(findings)
    monkeypatch.setattr(limits, "entries", lambda root: [("linked", "120000", "oid")])
    assert not limits.check(Path(".")).ok
