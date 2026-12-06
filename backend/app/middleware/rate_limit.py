import time
from collections import defaultdict, deque
from threading import Lock

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import JSONResponse, Response


class InMemoryRateLimitMiddleware(BaseHTTPMiddleware):
    """Small single-process limiter; production multi-worker deployments should use a shared store."""

    def __init__(self, app, enabled: bool = True):
        super().__init__(app)
        self.enabled = enabled
        self._requests: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    async def dispatch(self, request: Request, call_next) -> Response:
        if not self.enabled or request.method in {"OPTIONS", "GET", "HEAD"} and request.url.path == "/health":
            return await call_next(request)
        path = request.url.path
        if path in {"/api/v1/auth/login", "/api/v1/auth/register"}:
            limit = 10
        elif path == "/api/v1/auth/resend-verification":
            limit = 3
        elif path == "/api/v1/auth/verify-email":
            limit = 5
        elif path.endswith("/verification-challenge") or path == "/api/v1/notifications/test":
            limit = 3
        elif path == "/api/v1/evidence/upload":
            limit = 10
        else:
            limit = 120
        client_ip = request.client.host if request.client else "unknown"
        key = f"{client_ip}:{path}"
        now = time.monotonic()
        with self._lock:
            bucket = self._requests[key]
            while bucket and now - bucket[0] > 60:
                bucket.popleft()
            if len(bucket) >= limit:
                retry = max(1, int(60 - (now - bucket[0])))
                return JSONResponse(
                    status_code=429,
                    headers={"Retry-After": str(retry)},
                    content={"error": {"code": "RATE_LIMITED", "message": "Too many requests.", "request_id": None}},
                )
            bucket.append(now)
        return await call_next(request)
