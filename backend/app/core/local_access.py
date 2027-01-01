"""Browser isolation and request limits for the loopback application."""
from __future__ import annotations

import asyncio
import ipaddress
import math
import re
import time
from collections import deque
from collections.abc import Callable

from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_LOCAL_AUTHORITY = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[1-9][0-9]{0,4})?", re.I)
MAX_REQUEST_BYTES = 256 * 1024
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_LIMITS = {"rest": 32, "stream": 8, "research": 2, "preflight": 2, "simulation": 1, "job_status": 4, "analytics": 4}
_RATE_LIMITS = {"write": 120, "preflight": 120, "research": 120}


def request_budget(path: str) -> str:
    path = path.rstrip("/")
    if path == "/api/backtests/preflight":
        return "preflight"
    if path == "/api/backtests/trend-breakout" or (
        path.startswith("/api/backtests/experiments/") and path.endswith("/reproduce")
    ):
        return "simulation"
    if path == "/api/backtests/jobs" or path.startswith("/api/backtests/jobs/"):
        return "job_status"
    if path == "/api/market/quotes/stream":
        return "stream"
    if path.startswith("/api/backtests/") and path != "/api/backtests/strategies":
        return "research"
    if path.startswith("/api/analytics/on-demand/") or path.endswith("/analytics-snapshot"):
        return "analytics"
    return "rest"


def _loopback(scope: Scope) -> bool:
    client = scope.get("client")
    if not client:
        return False
    try:
        return ipaddress.ip_address(client[0]).is_loopback
    except ValueError:
        return False


def _allowed_browser_request(headers: Headers, authority: str, scheme: str, method: str, *, is_api: bool) -> bool:
    origins = headers.getlist("origin")
    origin = f"{scheme}://{authority.lower()}"
    if origins and (len(origins) != 1 or origins[0].lower() != origin):
        return False
    source = headers.get("sec-fetch-site")
    if source in {"cross-site", "same-site"}:
        # Permit direct document navigation from an outside link, without
        # allowing the referring site to open an API response.
        return (
            not is_api and method in {"GET", "HEAD"} and not origins
            and headers.get("sec-fetch-mode") == "navigate" and headers.get("sec-fetch-dest") == "document"
        )
    return source in {None, "same-origin", "none"}


class LocalAccessMiddleware:
    def __init__(self, app: ASGIApp, *, monotonic: Callable[[], float] = time.monotonic):
        self.app = app
        self._monotonic = monotonic
        self._requests: dict[str, deque[float]] = {budget: deque() for budget in _RATE_LIMITS}
        self._in_flight = dict.fromkeys(_LIMITS, 0)

    def _rate_limit(self, budget: str) -> int:
        requests = self._requests[budget]
        now = self._monotonic()
        while requests and requests[0] <= now - 60:
            requests.popleft()
        if len(requests) >= _RATE_LIMITS[budget]:
            return max(1, math.ceil(requests[0] + 60 - now))
        requests.append(now)
        return 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def reject(status: int, detail: str | dict[str, str], extra: dict[str, str] | None = None) -> None:
            headers = {"Cache-Control": "no-store", **(extra or {})}
            await JSONResponse({"detail": detail}, status, headers)(scope, receive, send)

        headers = Headers(scope=scope)
        hosts = headers.getlist("host")
        if (
            not _loopback(scope) or len(hosts) != 1 or not _LOCAL_AUTHORITY.fullmatch(hosts[0])
            or (hosts[0].rsplit(":", 1)[-1].isdigit() and int(hosts[0].rsplit(":", 1)[-1]) > 65535)
        ):
            await reject(400, "Loopback connection and local Host required")
            return
        method, path, scheme = scope["method"], scope["path"], scope["scheme"]
        is_api = path == "/api" or path.startswith("/api/")
        if not _allowed_browser_request(headers, hosts[0], scheme, method, is_api=is_api):
            await reject(403, "Same-origin browser request required")
            return
        async def protected_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                response_headers = MutableHeaders(scope=message)
                if is_api:
                    response_headers["Cache-Control"] = "no-store, no-transform"
                response_headers["Cross-Origin-Resource-Policy"] = "same-origin"
                response_headers["X-Content-Type-Options"] = "nosniff"
                response_headers["X-Frame-Options"] = "DENY"
                if not is_api and path not in {"/docs", "/redoc", "/docs/oauth2-redirect"} and response_headers.get("content-type", "").startswith("text/html"):
                    response_headers["Content-Security-Policy"] = (
                        "default-src 'none'; script-src 'self'; connect-src 'self'; "
                        "img-src 'self' data: blob: https://s.yimg.com/ny/api/res/ "
                        "https://media.zenfs.com/en/; font-src 'self'; style-src 'self' 'unsafe-inline'; "
                        "worker-src 'self' blob:; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
                    )
                response_headers["Referrer-Policy"] = "no-referrer"
            await send(message)

        if not is_api:
            await self.app(scope, receive, protected_send)
            return
        budget = request_budget(path)
        if self._in_flight[budget] >= _LIMITS[budget]:
            await reject(429, {
                "code": "concurrency_limit",
                "message": "The local server is busy. Try again shortly.",
            }, {"Retry-After": "1"})
            return
        if method not in _SAFE_METHODS:
            rate_budget = (
                "preflight" if budget == "preflight" else
                "research" if budget in {"simulation", "job_status"} or path.rstrip("/") in {
                    "/api/backtests/studies", "/api/backtests/research-datasets",
                } else "write"
            )
            retry = self._rate_limit(rate_budget)
            if retry:
                detail: str | dict[str, str] = "Too many API write requests" if rate_budget == "write" else {
                    "code": f"{rate_budget}_rate_limit", "message": "Too many research requests. Try again later.",
                }
                await reject(429, detail, {"Retry-After": str(retry)})
                return
        self._in_flight[budget] += 1
        try:
            lengths = headers.getlist("content-length")
            if lengths and (len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,10}", lengths[0])):
                await reject(400, "Invalid Content-Length")
                return
            if lengths and int(lengths[0]) > MAX_REQUEST_BYTES:
                await reject(413, "Request body is too large")
                return
            if method not in _SAFE_METHODS:
                body = bytearray()
                try:
                    async with asyncio.timeout(10):
                        while True:
                            message = await receive()
                            if message["type"] == "http.disconnect":
                                return
                            chunk = message.get("body", b"")
                            if len(body) + len(chunk) > MAX_REQUEST_BYTES:
                                await reject(413, "Request body is too large")
                                return
                            body.extend(chunk)
                            if not message.get("more_body"):
                                break
                except TimeoutError:
                    await reject(408, "Request body timed out")
                    return
                if body and headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/json":
                    await reject(415, "JSON request body required")
                    return
                received = False

                async def bounded_receive() -> Message:
                    nonlocal received
                    if received:
                        return await receive()
                    received = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}

                await self.app(scope, bounded_receive, protected_send)
            else:
                await self.app(scope, receive, protected_send)
        finally:
            self._in_flight[budget] -= 1
