"""HTTP request helpers."""
from fastapi import Request
from app.config import settings


def get_client_ip(request: Request) -> str | None:
    """
    Return the client IP for audit logging.

    X-Forwarded-For is client-controllable, so it is only consulted when
    TRUSTED_PROXY_COUNT > 0. In that case the entry appended by the outermost
    trusted proxy is used (counting from the right), which a client cannot forge.
    """
    proxies = settings.TRUSTED_PROXY_COUNT
    if proxies > 0:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            hops = [h.strip() for h in forwarded.split(",") if h.strip()]
            if len(hops) >= proxies:
                return hops[-proxies][:45]
    if request.client:
        return request.client.host
    return None
