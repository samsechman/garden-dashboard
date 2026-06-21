import logging

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger("garden.security")

# Required headers on every HTTP response.
_SECURITY_HEADERS: dict[str, str] = {
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": "default-src 'self'",
    # Two-year HSTS — browsers will refuse plain HTTP after the first visit.
    "Strict-Transport-Security": "max-age=63072000; includeSubDomains",
    "Referrer-Policy": "no-referrer",
}


class SecurityHeadersMiddleware:
    """
    Pure ASGI middleware that:
      1. Injects security headers into every HTTP response by intercepting
         the http.response.start message.
      2. Catches unhandled exceptions that would otherwise reach
         ServerErrorMiddleware, which uses the raw transport send and bypasses
         our header injection. FastAPI routes @app.exception_handler(Exception)
         to ServerErrorMiddleware, so unhandled exceptions must be intercepted
         here to guarantee headers on 500 responses.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def _send_with_headers(message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in _SECURITY_HEADERS.items():
                    headers[name] = value
            await send(message)

        try:
            await self.app(scope, receive, _send_with_headers)
        except Exception as exc:
            client_ip = scope.get("client", ("unknown",))[0]
            path = scope.get("path", "unknown")
            method = scope.get("method", "UNKNOWN")
            logger.error(
                "Unhandled exception on %s %s from %s",
                method,
                path,
                client_ip,
                extra={"event_type": "unhandled_exception", "client_ip": client_ip},
                exc_info=exc,
            )
            response = JSONResponse(
                status_code=500,
                content={"detail": "An internal error occurred."},
            )
            await response(scope, receive, _send_with_headers)
