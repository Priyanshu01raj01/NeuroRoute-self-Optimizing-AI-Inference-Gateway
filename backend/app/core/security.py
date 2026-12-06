"""Rate limiting and request size limits (in-process; swap for a shared store when scaling out)."""
from __future__ import annotations

import time
from collections import defaultdict, deque

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Sliding-window limit per client IP for /api routes."""

    def __init__(self, app, per_minute: int):
        super().__init__(app)
        self.per_minute = per_minute
        self.hits: dict[str, deque] = defaultdict(deque)

    async def dispatch(self, request: Request, call_next):
        if self.per_minute > 0 and request.url.path.startswith("/api") and request.method != "OPTIONS":
            ip = request.client.host if request.client else "unknown"
            now = time.monotonic()
            q = self.hits[ip]
            while q and now - q[0] > 60:
                q.popleft()
            if len(q) >= self.per_minute:
                return JSONResponse({"error": "rate_limited", "detail": "Too many requests, slow down."}, status_code=429,
                                    headers={"Retry-After": "10"})
            q.append(now)
        return await call_next(request)


class BodySizeLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, max_bytes: int):
        super().__init__(app)
        self.max_bytes = max_bytes

    async def dispatch(self, request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            cl = request.headers.get("content-length")
            if cl is not None and cl.isdigit() and int(cl) > self.max_bytes:
                return JSONResponse({"error": "payload_too_large", "detail": f"Body exceeds {self.max_bytes} bytes."}, status_code=413)
            body = await request.body()
            if len(body) > self.max_bytes:
                return JSONResponse({"error": "payload_too_large", "detail": f"Body exceeds {self.max_bytes} bytes."}, status_code=413)
        return await call_next(request)
