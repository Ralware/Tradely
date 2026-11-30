from app.core.local_access import MAX_REQUEST_BYTES, LocalAccessMiddleware
from fastapi import Body, FastAPI
from fastapi.testclient import TestClient


def test_loopback_application_opens_without_credentials():
    from app.main import app

    with TestClient(app, base_url="http://localhost:8001", client=("127.0.0.1", 50000)) as client:
        document = client.get("/")
        assert document.status_code == 200
        assert "www-authenticate" not in document.headers
        assert "set-cookie" not in document.headers
        assert client.get("/api/watchlist").status_code == 200
        assert client.get("/api/health").json()["access_policy"] == "loopback"


def local_app(clock=None):
    app = FastAPI()
    app.add_middleware(LocalAccessMiddleware, **({"monotonic": clock} if clock else {}))

    @app.post("/api/echo")
    def post(payload: dict = Body()) -> dict:
        return payload

    @app.get("/api/echo")
    def get() -> dict:
        return {"ok": True}

    return app


def client_for(app, peer="127.0.0.1"):
    return TestClient(app, base_url="http://localhost:5173", client=(peer, 50000))


def test_restricts_peer_host_and_exact_browser_origin():
    app = local_app()
    with client_for(app, peer="192.0.2.2") as remote:
        assert remote.get("/api/echo").status_code == 400
    with client_for(app) as client:
        assert client.get("/api/echo", headers={"Host": "example.org"}).status_code == 400
        assert client.get("/api/echo", headers={"Origin": "http://localhost:9000"}).status_code == 403
        assert client.get("/api/echo", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        write = client.post("/api/echo", json={"ok": True}, headers={"Origin": "http://localhost:5173"})
        assert write.json() == {"ok": True}
        assert write.headers["cross-origin-resource-policy"] == "same-origin"


def test_bounds_fixed_and_streamed_bodies_and_recovers_after_write_rate_limit():
    now = [100.0]
    with client_for(local_app(lambda: now[0])) as client:
        assert client.post("/api/echo", content=b"x" * (MAX_REQUEST_BYTES + 1)).status_code == 413
        assert client.post(
            "/api/echo", content=iter([b"x" * MAX_REQUEST_BYTES, b"x"]),
            headers={"Content-Type": "application/json"},
        ).status_code == 413
        assert client.post("/api/echo", content="x").status_code == 415
        for _ in range(117):
            assert client.post("/api/echo", json={}).status_code == 200
        assert client.post("/api/echo", json={}).status_code == 429
        now[0] += 60
        assert client.post("/api/echo", json={}).status_code == 200
