"""Restrict browser and HTTP access to the local owner installation."""
import re

from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_LOCAL_AUTHORITY = re.compile(r"(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]{1,5})?", re.I)


class LocalAccessMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = Headers(scope=scope)
            hosts = headers.getlist("host")
            if len(hosts) != 1 or not _LOCAL_AUTHORITY.fullmatch(hosts[0]):
                await JSONResponse({"detail": "Local host required"}, 400)(scope, receive, send)
                return
            origins = headers.getlist("origin")
            if origins:
                scheme, _, authority = origins[0].partition("://")
                if len(origins) != 1 or scheme not in {"http", "https"} or not _LOCAL_AUTHORITY.fullmatch(authority):
                    await JSONResponse({"detail": "Local browser origin required"}, 403)(scope, receive, send)
                    return
            if scope["method"] not in {"GET", "HEAD", "OPTIONS"} and headers.get("sec-fetch-site") == "cross-site":
                await JSONResponse({"detail": "Cross-site mutation refused"}, 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)
