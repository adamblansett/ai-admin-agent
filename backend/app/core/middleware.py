import json
import math
import time
import uuid
from collections import defaultdict, deque

from redis.asyncio import Redis
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.config import Settings


class SecurityHeadersMiddleware:
    """Pure ASGI middleware injecting X-Request-ID and baseline security headers."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id: str | None = None
        for key, value in scope.get("headers") or []:
            if key.decode("latin-1").lower() == "x-request-id":
                candidate = value.decode("latin-1", errors="ignore").strip()[:128]
                if candidate:
                    request_id = candidate
                    break
        resolved_id = request_id or str(uuid.uuid4())
        state = scope.setdefault("state", {})
        if isinstance(state, dict):
            state["request_id"] = resolved_id

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = list(message.get("headers") or [])
                existing = {k.lower() for k, _ in headers}

                def _set_header(name: bytes, val: bytes) -> None:
                    if name.lower() not in existing:
                        headers.append((name, val))
                        existing.add(name.lower())

                _set_header(b"x-request-id", resolved_id.encode("latin-1"))
                _set_header(b"x-content-type-options", b"nosniff")
                _set_header(b"x-frame-options", b"DENY")
                _set_header(b"referrer-policy", b"strict-origin-when-cross-origin")
                _set_header(
                    b"permissions-policy",
                    b"camera=(), microphone=(), geolocation=()",
                )
                if self.settings.app_env.strip().lower() == "production":
                    _set_header(
                        b"strict-transport-security",
                        b"max-age=31536000; includeSubDomains",
                    )
                message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_wrapper)


class RateLimitMiddleware:
    """Pure ASGI per-client-IP rate limiter using Redis with in-memory fallback."""

    def __init__(self, app: ASGIApp, settings: Settings) -> None:
        self.app = app
        self.settings = settings
        self._window_seconds = 60
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._redis_client: Redis | None = None
        self._redis_backoff_until = 0.0

    def _client_key(self, scope: Scope) -> str:
        for key, value in scope.get("headers") or []:
            if key.decode("latin-1").lower() == "x-forwarded-for":
                forwarded = value.decode("latin-1", errors="ignore").split(",")[0].strip()
                if forwarded:
                    return forwarded
        client = scope.get("client")
        if isinstance(client, tuple) and client:
            return str(client[0])
        return "unknown"

    def _get_redis(self) -> Redis | None:
        if not self.settings.redis_rate_limit_enabled or not self.settings.redis_url.strip():
            return None
        if time.monotonic() < self._redis_backoff_until:
            return None
        if self._redis_client is None:
            self._redis_client = Redis.from_url(
                self.settings.redis_url,
                socket_connect_timeout=0.35,
                socket_timeout=0.35,
                decode_responses=True,
            )
        return self._redis_client

    async def _check_redis_limit(self, client_id: str, limit: int) -> tuple[bool, int] | None:
        client = self._get_redis()
        if client is None:
            return None
        window_bucket = int(time.time() // self._window_seconds)
        key = f"{self.settings.app_slug}:ratelimit:{client_id}:{window_bucket}"
        try:
            count = int(await client.incr(key))
            if count == 1:
                await client.expire(key, self._window_seconds + 2)
            if count > limit:
                ttl = int(await client.ttl(key))
                return True, max(1, ttl if ttl > 0 else self._window_seconds)
            return False, 0
        except Exception:
            # Circuit-break Redis checks for 30s when Redis is offline in local dev/CI
            self._redis_backoff_until = time.monotonic() + 30.0
            return None

    def _check_memory_limit(self, client_id: str, limit: int) -> tuple[bool, int]:
        now = time.monotonic()
        cutoff = now - float(self._window_seconds)
        bucket = self._hits[client_id]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            retry_after = max(1, math.ceil(float(self._window_seconds) - (now - bucket[0])))
            return True, retry_after
        bucket.append(now)
        return False, 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.settings.rate_limit_enabled:
            await self.app(scope, receive, send)
            return

        path = str(scope.get("path", ""))
        prefix = self.settings.api_v1_prefix.rstrip("/")
        health_prefix = f"{prefix}/health"
        metrics_path = f"{prefix}/metrics"
        if path in (health_prefix, metrics_path, "/metrics") or path.startswith(
            f"{health_prefix}/"
        ):
            await self.app(scope, receive, send)
            return

        client_id = self._client_key(scope)
        limit = max(1, self.settings.rate_limit_requests_per_minute)
        redis_result = await self._check_redis_limit(client_id, limit)
        blocked, retry_after = (
            redis_result if redis_result is not None else self._check_memory_limit(client_id, limit)
        )

        if blocked:
            payload = json.dumps(
                {
                    "detail": "Rate limit exceeded. Please retry after the cooldown window.",
                    "retry_after_seconds": retry_after,
                }
            ).encode("utf-8")
            headers = [
                (b"content-type", b"application/json"),
                (b"retry-after", str(retry_after).encode("latin-1")),
                (b"content-length", str(len(payload)).encode("latin-1")),
            ]
            await send({"type": "http.response.start", "status": 429, "headers": headers})
            await send({"type": "http.response.body", "body": payload})
            return

        await self.app(scope, receive, send)
