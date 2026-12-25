from app.core.local_access import MAX_REQUEST_BYTES, LocalAccessMiddleware
from fastapi import Body, FastAPI
from fastapi.testclient import TestClient


def test_loopback_application_opens_without_credentials():
    from app.main import app

    with TestClient(app, base_url="http://localhost:8001", client=("127.0.0.1", 50000)) as client:
        document = client.get("/")
        assert document.status_code == 200
        policy = document.headers["content-security-policy"]
        assert "script-src 'self';" in policy and "connect-src 'self';" in policy
        assert "frame-ancestors 'none'" in policy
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
        assert (
            client.get("/api/echo", headers={"Origin": "http://localhost:9000"}).status_code == 403
        )
        assert client.get("/api/echo", headers={"Sec-Fetch-Site": "cross-site"}).status_code == 403
        write = client.post(
            "/api/echo", json={"ok": True}, headers={"Origin": "http://localhost:5173"}
        )
        assert write.json() == {"ok": True}
        assert write.headers["cross-origin-resource-policy"] == "same-origin"


def test_bounds_fixed_and_streamed_bodies_and_recovers_after_write_rate_limit():
    now = [100.0]
    with client_for(local_app(lambda: now[0])) as client:
        assert client.post("/api/echo", content=b"x" * (MAX_REQUEST_BYTES + 1)).status_code == 413
        assert (
            client.post(
                "/api/echo",
                content=iter([b"x" * MAX_REQUEST_BYTES, b"x"]),
                headers={"Content-Type": "application/json"},
            ).status_code
            == 413
        )
        assert client.post("/api/echo", content="x").status_code == 415
        for _ in range(117):
            assert client.post("/api/echo", json={}).status_code == 200
        assert client.post("/api/echo", json={}).status_code == 429
        now[0] += 60
        assert client.post("/api/echo", json={}).status_code == 200


def test_stream_pressure_does_not_starve_rest_and_cancellation_releases_slots():
    import asyncio

    async def scenario():
        blocked = asyncio.Event()

        async def handler(scope, receive, send):
            if scope["path"].endswith("/stream"):
                await blocked.wait()
            await send({"type": "http.response.start", "status": 200, "headers": []})

        middleware = LocalAccessMiddleware(handler)

        async def get(path):
            messages = []

            async def send(message):
                messages.append(message)

            await middleware(
                {
                    "type": "http",
                    "method": "GET",
                    "scheme": "http",
                    "path": path,
                    "client": ("127.0.0.1", 5010),
                    "headers": [(b"host", b"localhost")],
                },
                blocked.wait,
                send,
            )
            return messages[0]["status"]

        path = "/api/market/quotes/stream"
        streams = [asyncio.create_task(get(path)) for _ in range(8)]
        await asyncio.sleep(0)
        assert await get(path) == 429
        for endpoint in ("portfolio/snapshot", "market/candles", "analytics/on-demand/id/1d"):
            assert await get("/api/" + endpoint) == 200
        for stream in streams:
            stream.cancel()
        await asyncio.gather(*streams, return_exceptions=True)
        blocked.set()
        assert await get(path) == 200
        assert not any(middleware._in_flight.values())

    asyncio.run(scenario())


def test_concurrent_writes_share_one_budget_per_application():
    import asyncio

    from app.main import create_http_app
    from httpx import ASGITransport, AsyncClient

    async def scenario():
        for _ in range(2):
            transport = ASGITransport(app=create_http_app(), client=("127.0.0.1", 50000))
            async with AsyncClient(transport=transport, base_url="http://localhost") as client:
                # A missing route consumes the write budget without touching any services.
                for _ in range(6):
                    responses = await asyncio.gather(
                        *(client.post("/api/missing") for _ in range(20))
                    )
                    assert all(response.status_code == 404 for response in responses)
                rejected = await client.post("/api/missing")
                assert rejected.status_code == 429
                assert rejected.json()["detail"] == "Too many API write requests"
                assert (await client.get("/api/missing")).status_code == 404

    asyncio.run(scenario())


def test_backtest_history_and_job_status_have_independent_request_budgets():
    import asyncio

    from httpx import ASGITransport, AsyncClient
    from starlette.responses import JSONResponse

    async def scenario():
        archive = "/api/backtests/experiments"
        preflight = "/api/backtests/preflight"
        release = asyncio.Event()
        started: asyncio.Queue[str] = asyncio.Queue()

        async def app(scope, receive, send):
            if scope["path"] in {archive, preflight} and not release.is_set():
                started.put_nowait(scope["path"])
                await release.wait()
            await JSONResponse({"ok": True})(scope, receive, send)

        transport = ASGITransport(app=LocalAccessMiddleware(app), client=("127.0.0.1", 50000))
        async with AsyncClient(transport=transport, base_url="http://localhost") as client:
            tasks = [asyncio.create_task(client.get(archive)) for _ in range(2)]
            try:
                for _ in range(2):
                    assert await asyncio.wait_for(started.get(), timeout=2) == archive
                tasks.extend(asyncio.create_task(client.post(preflight, json={})) for _ in range(2))
                for _ in range(2):
                    assert await asyncio.wait_for(started.get(), timeout=2) == preflight
                busy = await client.post(preflight, json={})
                assert busy.status_code == 429
                assert busy.headers["retry-after"] == "1"
                assert busy.json()["detail"]["code"] == "concurrency_limit"
                assert (await client.get("/api/backtests/jobs/id")).status_code == 200
            finally:
                release.set()
                await asyncio.gather(*tasks)
            assert (await client.post(preflight, json={})).status_code == 200

    asyncio.run(scenario())


def test_history_preflight_does_not_consume_financial_write_budget():
    from starlette.responses import JSONResponse

    async def app(scope, receive, send):
        await JSONResponse({"ok": True})(scope, receive, send)

    client = TestClient(LocalAccessMiddleware(app), base_url="http://localhost", client=("127.0.0.1", 50000))
    for _ in range(120):
        assert client.post("/api/backtests/preflight", json={}).status_code == 200
    limited = client.post("/api/backtests/preflight", json={})
    assert limited.status_code == 429 and limited.json()["detail"]["code"] == "preflight_rate_limit"
    assert int(limited.headers["retry-after"]) > 0
    assert client.post("/api/portfolio/transactions", json={}).status_code == 200
