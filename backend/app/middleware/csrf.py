import hmac
import json
import logging
from http.cookies import SimpleCookie

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger("garden.security")

_PROTECTED_METHODS = {b"POST", b"PUT", b"PATCH", b"DELETE"}


class CSRFMiddleware:
    """
    Pure ASGI middleware that enforces CSRF protection for authenticated
    mutation requests.

    For any request with method in {POST, PUT, PATCH, DELETE} where an
    "access_token" cookie is present, the "X-CSRF-Token" request header
    must exactly match the "csrf_token" cookie value. Mismatch or absence
    of the header returns 403.

    Paths starting with "/auth/" are exempt: login, register, and logout
    have no established session to protect.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method = scope.get("method", "").encode()
        path = scope.get("path", "")

        if method in _PROTECTED_METHODS and not path.startswith("/auth/"):
            headers = dict(scope.get("headers", []))
            cookie_header = headers.get(b"cookie", b"").decode("latin-1")

            cookies: dict[str, str] = {}
            if cookie_header:
                c: SimpleCookie = SimpleCookie()
                c.load(cookie_header)
                cookies = {k: v.value for k, v in c.items()}

            if cookies.get("access_token"):
                csrf_token_cookie = cookies.get("csrf_token", "")
                csrf_header_value = headers.get(b"x-csrf-token", b"").decode("latin-1")

                # Constant-time comparison. Both values are str; compare their
                # UTF-8 bytes, since compare_digest rejects non-ASCII str and
                # these come from latin-1-decoded headers. Equal bytes iff equal
                # str, so the outcome matches the former `!=` check exactly.
                tokens_match = hmac.compare_digest(
                    csrf_header_value.encode("utf-8"),
                    csrf_token_cookie.encode("utf-8"),
                )
                if not csrf_token_cookie or not tokens_match:
                    logger.warning(
                        "CSRF validation failed on %s %s",
                        scope.get("method", ""),
                        path,
                        extra={"event_type": "csrf_failed"},
                    )
                    body = json.dumps({"detail": "CSRF validation failed."}).encode()
                    response = JSONResponse(
                        status_code=403,
                        content={"detail": "CSRF validation failed."},
                    )
                    await response(scope, receive, send)
                    return

        await self.app(scope, receive, send)
