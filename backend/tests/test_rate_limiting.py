"""
Tests for HTTP rate limiting (slowapi integration).

Rate limiting is disabled when ENV=test (the two-mechanism guard in rate_limiting.py
and main.py is the whole point). These tests use a self-contained mini FastAPI app
with rate limiting deliberately enabled, so they exercise the real middleware and
exception-handler configuration without the test-mode gating getting in the way.
"""
import pytest
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

ALLOWED_ORIGIN = "http://localhost:5173"

# ── Mini app with rate limiting enabled ───────────────────────────────────────

_limiter = Limiter(key_func=get_remote_address, default_limits=["120/minute"])

_app = FastAPI()
_app.state.limiter = _limiter

# SlowAPIMiddleware added first (innermost), then CORS — mirrors production ordering.
_app.add_middleware(SlowAPIMiddleware)
_app.add_middleware(
    CORSMiddleware,
    allow_origins=[ALLOWED_ORIGIN],
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)


@_app.exception_handler(RateLimitExceeded)
def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={"detail": "Too many requests. Please try again later."},
    )


@_app.post("/auth/login")
@_limiter.limit("10/minute")
def login(request: Request):
    return {"ok": True}


@_app.post("/auth/register")
@_limiter.limit("5/hour")
def register(request: Request):
    return {"ok": True}


@_app.get("/health")
def health(request: Request):
    return {"status": "ok"}


_client = TestClient(_app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def _reset_storage():
    """Clear in-memory rate-limit counters between tests."""
    yield
    _limiter._storage.reset()


# ── Login: 10/minute ──────────────────────────────────────────────────────────

class TestLoginRateLimit:
    def test_first_ten_requests_succeed(self):
        for i in range(10):
            r = _client.post("/auth/login")
            assert r.status_code == 200, f"Request {i + 1} unexpectedly blocked"

    def test_eleventh_request_returns_429(self):
        for _ in range(10):
            _client.post("/auth/login")
        r = _client.post("/auth/login")
        assert r.status_code == 429

    def test_429_body_matches_detail_shape(self):
        for _ in range(10):
            _client.post("/auth/login")
        r = _client.post("/auth/login")
        assert r.json() == {"detail": "Too many requests. Please try again later."}

    def test_429_content_type_is_json(self):
        for _ in range(10):
            _client.post("/auth/login")
        r = _client.post("/auth/login")
        assert "application/json" in r.headers.get("content-type", "")


# ── Register: 5/hour ─────────────────────────────────────────────────────────

class TestRegisterRateLimit:
    def test_first_five_requests_succeed(self):
        for i in range(5):
            r = _client.post("/auth/register")
            assert r.status_code == 200, f"Request {i + 1} unexpectedly blocked"

    def test_sixth_request_returns_429(self):
        for _ in range(5):
            _client.post("/auth/register")
        r = _client.post("/auth/register")
        assert r.status_code == 429

    def test_429_body_matches_detail_shape(self):
        for _ in range(5):
            _client.post("/auth/register")
        r = _client.post("/auth/register")
        assert r.json() == {"detail": "Too many requests. Please try again later."}


# ── Global default: 120/minute on undecorated endpoint ───────────────────────

class TestGlobalDefaultLimit:
    def test_health_endpoint_is_rate_limited_by_default(self):
        # Exhaust the 120/minute default on /health
        for _ in range(120):
            _client.get("/health")
        r = _client.get("/health")
        assert r.status_code == 429

    def test_global_429_body_matches_detail_shape(self):
        for _ in range(120):
            _client.get("/health")
        r = _client.get("/health")
        assert r.json() == {"detail": "Too many requests. Please try again later."}


# ── CORS headers on 429 (middleware-ordering check) ──────────────────────────

class TestCorsOnRateLimitedResponse:
    def test_429_includes_cors_header_for_allowed_origin(self):
        for _ in range(10):
            _client.post("/auth/login", headers={"Origin": ALLOWED_ORIGIN})
        r = _client.post("/auth/login", headers={"Origin": ALLOWED_ORIGIN})
        assert r.status_code == 429
        assert r.headers.get("access-control-allow-origin") == ALLOWED_ORIGIN

    def test_429_does_not_include_cors_header_for_unknown_origin(self):
        for _ in range(10):
            _client.post("/auth/login", headers={"Origin": "http://evil.example.com"})
        r = _client.post("/auth/login", headers={"Origin": "http://evil.example.com"})
        assert r.status_code == 429
        # CORS must not allow cross-origin reads from untrusted origins
        assert r.headers.get("access-control-allow-origin") != "http://evil.example.com"
