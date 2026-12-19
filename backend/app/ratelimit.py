"""rack-attack equivalent: throttle every request by client IP."""

import ipaddress

from limits import parse
from limits.storage import MemoryStorage
from limits.strategies import FixedWindowRateLimiter
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

# Rack's trusted proxies (Rack::Request trusted_proxies): loopback, 10/8,
# 172.16/12, 192.168/16, fc00::/7, "localhost" and unix sockets.
_TRUSTED_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in ("127.0.0.0/8", "::1/128", "fc00::/7", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)


def _trusted(addr: str) -> bool:
    lowered = addr.lower()
    if lowered == "localhost" or lowered == "unix" or lowered.startswith("unix:"):
        return True
    try:
        ip = ipaddress.ip_address(addr)
    except ValueError:
        return False
    return any(ip in net for net in _TRUSTED_NETWORKS)


def client_ip(request: Request) -> str:
    """Rack::Request#ip, which rack-attack's `req.ip` uses.

    X-Forwarded-For is only honoured when the direct peer is a trusted
    proxy (loopback / private range), e.g. Fly's edge proxy.
    """
    remote = request.client.host if request.client else ""
    if remote and not _trusted(remote):
        return remote
    forwarded = [a.strip() for a in request.headers.get("x-forwarded-for", "").split(",") if a.strip()]
    if forwarded:
        external = [a for a in forwarded if not _trusted(a)]
        return external[-1] if external else forwarded[0]
    return remote


class RateLimitMiddleware:
    """Throttle every HTTP request per client IP, like rack-attack's `req/ip`.

    Built on `limits` (the library slowapi wraps). slowapi's own middleware
    only counts requests it can match to a route and, with current FastAPI,
    matches none of them, so it would never throttle; rack-attack also counts
    requests to unknown paths.
    """

    def __init__(self, app: ASGIApp, limit: str, enabled: bool = True) -> None:
        self.app = app
        self.limit = parse(limit)
        self.enabled = enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not self.enabled:
            await self.app(scope, receive, send)
            return
        key = client_ip(Request(scope))
        if not limiter.hit(self.limit, "req/ip", key):
            await PlainTextResponse("Retry later\n", status_code=429)(scope, receive, send)
            return
        await self.app(scope, receive, send)


# Fixed window in process memory, like rack-attack with a memory store.
storage = MemoryStorage()
limiter = FixedWindowRateLimiter(storage)


def reset() -> None:
    storage.reset()
